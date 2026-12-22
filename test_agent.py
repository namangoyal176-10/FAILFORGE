"""Each integration test has a real loopback API and a disposable account database."""

import concurrent.futures
import os
import secrets
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

import agent
import accounts
import local_agent
from adapter import Project


@pytest.fixture
def server(tmp_path, monkeypatch):
    root = Path(__file__).resolve().parent
    monkeypatch.chdir(tmp_path)
    password = secrets.token_urlsafe(24)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "api:app",
                "--app-dir",
                str(root),
                "--fd",
                str(sock.fileno()),
                "--no-access-log",
                "--no-proxy-headers",
            ],
            pass_fds=(sock.fileno(),),
            env=dict(os.environ, FORGE_REQUIRE_AGENT="1"),
        )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=12
        ) as owner:
            for _ in range(100):
                try:
                    if owner.get("/setup/status").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.1)
            creds = dict(name="operator", password=password)
            owner.post(
                "/setup",
                json=dict(creds, confirm=password, token=accounts.issue("setup")),
            ).raise_for_status()
            owner.headers["Authorization"] = (
                "Bearer "
                + owner.post("/login", json=creds).raise_for_status().json()["token"]
            )
            with httpx.Client(base_url=owner.base_url, trust_env=False) as device:
                yield owner, device
    finally:
        process.terminate()
        process.wait(timeout=10)


def connect(owner, device):
    code = owner.post("/agent", json={}).raise_for_status().json()["code"]
    assert (
        device.post(
            "/device/pair", json={}, headers={"Authorization": "Bearer " + code}
        ).status_code
        == 403
    )
    pairing = agent.pair(device, code).raise_for_status().json()
    token = pairing["token"]
    assert agent.pair(device, code).status_code == 403
    device.headers["Authorization"] = "Bearer " + token
    assert not list(Path.cwd().glob(".approval-*"))
    assert owner.get("/agent").json()["connected"]
    return bytes.fromhex(pairing["sync_key"])


def pending(device):
    for _ in range(50):
        job = device.get("/device").raise_for_status().json()["pending"]
        if job:
            return job["job"]
        time.sleep(0.05)
    pytest.fail("No approval request")


def test_pair_scope_and_logout(server):
    owner, device = server
    assert owner.post("/run/1", json={}).status_code == 409
    assert device.get("/agent").status_code == 401
    connect(owner, device)
    assert device.get("/runs").status_code == 401
    assert (
        device.get("/device", headers={"Origin": "http://127.0.0.1:5173"}).status_code
        == 403
    )
    assert device.post("/device", json={"command": "anything"}).status_code == 422
    assert owner.post("/agent/run/1?n=101", json={}).status_code == 422
    assert owner.post("/agent/run/999", json={}).status_code == 403
    assert owner.delete("/logout").is_success
    assert device.get("/device").status_code == 403


def test_denial_change_revoke(server):
    owner, device = server
    connect(owner, device)
    project = dict(name="Ready", port=18991, path="/fixture")
    pid = owner.post("/projects", json=project).raise_for_status().json()
    with concurrent.futures.ThreadPoolExecutor() as pool:
        for step in ("deny", "change", "revoke"):
            future = pool.submit(owner.post, f"/agent/run/{pid}", json={})
            job = pending(device)
            if step == "revoke":
                owner.delete("/agent").raise_for_status()
                assert device.get("/device").status_code == 403
            else:
                if step == "change":
                    owner.put(
                        f"/projects/{pid}", json=dict(project, expected=False)
                    ).raise_for_status()
                action = {"job": job, "action": "deny" if step == "deny" else "approve"}
                device.post("/device", json=action).raise_for_status()
                assert device.post("/device", json=action).status_code == 409
            assert future.result().status_code == 409
    assert owner.get("/runs").json() == []
    assert owner.post("/run/1", json={}).status_code == 409


def test_real_terminal_and_reports(server):
    import pty
    import re
    import select

    owner, device = server
    code = owner.post("/agent", json={}).json()["code"]
    master, slave = pty.openpty()
    child = subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import agent,sys; assert 'api' not in sys.modules and 'accounts' not in sys.modules; agent.BASE=sys.argv[1]; agent.main()",
            str(owner.base_url),
        ],
        start_new_session=True,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent)),
    )
    os.close(slave)

    def wait(pattern):
        data = b""
        while not re.search(pattern, data):
            assert select.select([master], [], [], 8)[0]
            data += os.read(master, 4096)
        return re.search(pattern, data)

    try:
        wait(b"dashboard code:")
        os.write(master, code.encode() + b"\n")
        wait(b"Connected")
        with concurrent.futures.ThreadPoolExecutor() as pool:
            future = pool.submit(owner.post, "/agent/run/2?n=2", json={})
            phrase = wait(rb"Type (approve [0-9a-f]{6})").group(1)
            assert owner.get("/total").json() == 0
            os.write(master, phrase + b"\n")
            result = future.result().raise_for_status().json()
        assert result["execution"] == "agent" and result["job_id"].startswith(phrase.decode().split()[1])
        assert result["score"] == 100 and result["approval"] == "local terminal"
        assert owner.get("/runs").json() == [result]
        for fmt in ("pdf", "csv", "json"):
            reply = owner.get(f"/report/{result['at']}/{fmt}").raise_for_status()
            assert code.encode() not in reply.content
            assert (
                reply.content.startswith(b"%PDF")
                if fmt == "pdf"
                else b"local terminal" in reply.content
            )
        owner.delete("/agent").raise_for_status()
        wait(b"Disconnected")
    finally:
        child.terminate()
        child.wait(timeout=5)
        os.close(master)


def test_expired_gate(monkeypatch):
    now = [0]
    monkeypatch.setattr(local_agent, "clock", lambda: now[0])
    monkeypatch.setattr(
        accounts, "sessions", {"key": dict(role="owner", until=500, idle=500)}
    )
    gate = local_agent.Gate()
    gate.issue("key")
    now[0] = 120
    assert not gate.status("key")["pairing"]
    gate.issue("key")
    gate.device = b"test"
    gate.seen = 120
    job = gate.queue("key", 1, Project(name="Test", port=8711, path="/fixed/health"), 1)
    now[0] = 132
    assert not gate.valid(job)


def test_revoke_mid_run_and_competing_requests(server):
    owner, device = server
    connect(owner, device)
    with concurrent.futures.ThreadPoolExecutor() as pool:
        future = pool.submit(owner.post, "/agent/run/2?n=100", json={})
        job = pending(device)
        assert owner.post("/agent/run/2", json={}).status_code == 409
        assert (
            device.post(
                "/device", json=dict(job=job, action="approve", command="invalid")
            ).status_code
            == 422
        )
        device.post("/device", json=dict(job=job, action="approve")).raise_for_status()
        for _ in range(50):
            if owner.get("/agent").json()["state"] == "running":
                break
            time.sleep(0.05)
        else:
            pytest.fail("Run never started")
        device.delete("/device").raise_for_status()
        assert future.result().status_code == 409
    assert owner.get("/runs").json() == []


def test_agent_status_never_renews_session(monkeypatch):
    import asyncio
    import api

    token = secrets.token_urlsafe(32)
    item = dict(role="owner", idle=time.monotonic() + 80, until=time.monotonic() + 120)
    original = item["idle"]
    monkeypatch.setattr(accounts, "sessions", {accounts.digest(token): item})

    async def check():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app),
            base_url="http://127.0.0.1:8712",
            headers={"Authorization": "Bearer " + token},
        ) as client:
            assert (await client.get("/agent")).is_success
            assert item["idle"] == original
            item["role"] = "viewer"
            assert (await client.get("/agent")).status_code == 403
            assert (await client.post("/agent", json={})).status_code == 403

    asyncio.run(check())


def test_approval_deadline_and_owner_binding(monkeypatch):
    now = [1]
    monkeypatch.setattr(local_agent, "clock", lambda: now[0])
    monkeypatch.setattr(
        accounts, "sessions", {"owner": dict(role="owner", until=500, idle=500)}
    )
    gate = local_agent.Gate()
    gate.issue("owner")
    gate.device = b"test"
    gate.seen = 1
    p = Project(name="Local", port=8711, path="/fixed/health")
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as denied:
        gate.queue("other", 1, p, 1)
    assert denied.value.status_code == 403
    job = gate.queue("owner", 1, p, 1)
    now[0] = 61
    gate.seen = 60
    assert not gate.valid(job)
    assert gate.status("owner")["connected"]


def test_reconnect_and_stop_on_revocation(monkeypatch):
    calls = []
    def respond(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            raise httpx.ConnectError("temporary")
        if len(calls) == 2:
            return httpx.Response(503)
        if len(calls) == 3:
            return httpx.Response(200, json={"pending": None})
        return httpx.Response(403)

    monkeypatch.setattr(agent.time, "sleep", lambda seconds: None)
    with httpx.Client(base_url=agent.BASE, transport=httpx.MockTransport(respond)) as client:
        assert agent.exchange(client) == {"pending": None}
        with pytest.raises(httpx.HTTPStatusError):
            agent.exchange(client)
    assert calls == ["/device"] * 4


def test_signed_sync_cancel_failure_and_replay(server):
    import asyncio
    import protocol

    owner, device = server
    key = connect(owner, device)
    def submit(packet):
        return device.post("/device/result", json=packet)

    with concurrent.futures.ThreadPoolExecutor() as pool:
        for mode in ("cancel", "failure", "success"):
            future = pool.submit(owner.post, "/agent/run/2?n=1", json={})
            jid = pending(device)
            job = device.get("/device").json()["pending"]
            device.post("/device", json=dict(action="approve", job=jid)).raise_for_status()
            for _ in range(40):
                if device.get("/device").json().get("active") == jid:
                    break
                time.sleep(0.05)
            else:
                pytest.fail("No grant")
            failed = protocol.packet(job, None, key)
            if mode == "cancel":
                assert owner.delete("/active").json()["active"]
                assert submit(failed).status_code == 409
            elif mode == "failure":
                assert submit(failed).json()["state"] == "failed"
            else:
                async def measure():
                    async with httpx.AsyncClient(trust_env=False) as client:
                        return await agent.engine.execute(client, dict(job["config"], id=2), 1)

                measured = asyncio.run(measure())
                packet = protocol.packet(job, measured, key)
                assert submit(dict(packet, mac="0"*64)).status_code == 403
                assert submit(protocol.packet(dict(job, samples=2), measured, key)).status_code == 409
                assert submit(protocol.packet(job, dict(measured, errors=2), key)).status_code == 422
                assert owner.get("/runs").json() == []
                ack = submit(packet).raise_for_status().json()
                assert ack["state"] == "synced"
                assert submit(packet).json() == ack
                assert submit(failed).status_code == 409
                saved = future.result().raise_for_status().json()
                assert saved["score"] == measured["score"]
                assert owner.get("/runs").json() == [saved]
                owner.delete("/agent").raise_for_status()
                assert submit(packet).status_code == 403
                continue
            assert future.result().status_code == 409
            assert owner.get("/runs").json() == []


def test_adapter_lost_ack_and_mid_suite_cancellation(server, monkeypatch):
    import asyncio
    import forge_link

    owner, device = server
    key = connect(owner, device)
    config = Project(name="Checkout", port=18992, path="/health",
                     scenarios=list(forge_link.SCENARIOS))
    pid = owner.post("/projects", json=config.model_dump()).raise_for_status().json()
    post = device.post
    send = httpx.AsyncClient.send
    deliveries = []
    requests = []

    def lose_first_ack(path, **kwargs):
        response = post(path, **kwargs)
        if path == "/device/result":
            deliveries.append(kwargs["json"])
            if len(deliveries) == 1:
                response.raise_for_status()
                raise httpx.ReadTimeout("lost acknowledgement")
        return response

    async def observe(client, request, **kwargs):
        assert request.url.host == "127.0.0.1" and request.url.port == 18992
        assert "authorization" not in request.headers
        response = await send(client, request, **kwargs)
        requests.append(request.url.path)
        if len(requests) == 1:
            owner.delete("/active").raise_for_status()
        return response

    monkeypatch.setattr(device, "post", lose_first_ack)
    monkeypatch.setattr(httpx.AsyncClient, "send", observe)
    with concurrent.futures.ThreadPoolExecutor() as pool:
        for cancel in (True, False):
            future = pool.submit(owner.post, f"/agent/run/{pid}?n=2", json={})
            jid = pending(device)
            job = device.get("/device").json()["pending"]
            device.post("/device", json=dict(action="approve", job=jid)).raise_for_status()
            outcome = asyncio.run(agent.run_job(device, job, config, key))
            if cancel:
                assert outcome == "cancelled" and len(requests) == 1
                assert future.result().status_code == 409 and not deliveries
                continue
            assert outcome == "synced"
            report = future.result().raise_for_status().json()
            assert report["score"] == 100 and report["coverage"] == 100
            assert len(report["timeline"]) == 2 and report["recovery"] > 0
            assert len(deliveries) == 2 and deliveries[0] == deliveries[1]
            assert requests.count("/health") == 2
            assert owner.get("/runs").json() == [report]


@pytest.mark.parametrize("change", [
    {"job": "invalid"}, {"pid": -1}, {"samples": True}, {"samples": 101},
    {"command": "unsupported"},
])
def test_agent_grant_rejects_unexpected_instructions(change):
    from pydantic import ValidationError
    grant = dict(job="a"*32, pid=1, samples=1, config={})
    with pytest.raises(ValidationError):
        agent.protocol.Grant.model_validate(grant | change)
