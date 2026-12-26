"""Loopback only. All server and agent state lives in pytest's disposable workspace."""
import asyncio
import concurrent.futures
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import httpx
import pytest

import agent
import local_agent
import outbox
import vault
from adapter import Project
from test_agent import connect, pending, server


def test_approval_default(monkeypatch):
    monkeypatch.delenv("FORGE_REQUIRE_AGENT", raising=False)
    monkeypatch.delenv("FORGE_QA_DIRECT", raising=False)
    assert local_agent.Gate().required


@pytest.mark.parametrize("mode", ["tamper", "permissions", "symlink", "swap", "full"])
def test_protected_outbox(tmp_path, monkeypatch, mode):
    monkeypatch.chdir(tmp_path)
    check = dict(test="HTTP status", passed=True, evidence="private synthetic measurement")
    sample = dict(version=1, job="a"*32, binding="b"*64, mac="c"*64,
                  result=dict(samples=[3.0], errors=0, observations=[check, check],
                              timeline=[], recovery=None, revision=None, changes=None))
    if mode == "symlink":
        vault.ROOT.symlink_to(tmp_path)
        with pytest.raises(PermissionError):
            outbox.put(sample)
        return
    outbox.put(sample)
    assert list(outbox.pending()) == [sample]
    assert vault.ROOT.stat().st_mode & 0o077 == 0
    for name in ("agent.key", "outbox.db"):
        file = vault.ROOT / name
        assert file.stat().st_mode & 0o077 == 0
        assert b"private synthetic measurement" not in file.read_bytes()
    if mode == "permissions":
        (vault.ROOT / "agent.key").chmod(0o644)
        with pytest.raises(PermissionError):
            list(outbox.pending())
        return
    if mode == "full":
        monkeypatch.setattr(outbox, "LIMIT", 1)
        with pytest.raises(ValueError):
            outbox.put(dict(sample, job="b"*32))
        return
    with outbox.connect() as db:
        if mode == "tamper":
            db.execute("update packets set sealed=randomblob(80)")
        else:
            db.execute("update packets set job=?", ("b"*32,))
    assert list(outbox.pending()) == []
    assert outbox.status() == {"blocked": 1}


@pytest.mark.parametrize("mode", ["recover", "lost", "revoke", "cancel", "expire", "resume"])
def test_offline_restart(server, monkeypatch, mode):
    owner, device = server
    key = connect(owner, device)
    real_post = device.post
    sent = []

    def interrupt(path, **kwargs):
        if path != "/device/result":
            return real_post(path, **kwargs)
        sent.append(kwargs["json"])
        if mode == "lost" and len(sent) == 1:
            real_post(path, **kwargs).raise_for_status()
        raise httpx.ReadTimeout("offline")

    with concurrent.futures.ThreadPoolExecutor() as pool:
        future = pool.submit(owner.post, "/agent/run/2?n=1", json={})
        jid = pending(device)
        job = device.get("/device").json()["pending"]
        device.post("/device", json=dict(action="approve", job=jid)).raise_for_status()
        with monkeypatch.context() as patch:
            patch.setattr(device, "post", interrupt)
            outcome = asyncio.run(agent.run_job(device, job, Project(**job["config"]), key))
        assert outcome == "queued for delivery"
        assert len(sent) == 4 and all(p == sent[0] for p in sent)
        assert list(outbox.pending()) == [sent[0]]
        assert not {"config", "headers", "body", "token"} & sent[0].keys()
        assert outbox.status() == {"pending": 1}
        agent.heartbeat(device)
        assert owner.get("/agent").json()["queued"] == 1
        if mode == "resume":
            agent.flush(device)
            agent.heartbeat(device)
            assert future.result().raise_for_status().json()["job_id"] == jid
            assert outbox.status() == {"synced": 1}
            assert owner.get("/agent").json()["queued"] == 0
            assert len(owner.get("/runs").json()) == 1
            return
        if mode == "revoke":
            owner.delete("/agent").raise_for_status()
        else:
            if mode == "cancel":
                owner.delete("/active").raise_for_status()
            device.delete("/device").raise_for_status()
        assert future.result().status_code == (200 if mode == "lost" else 409)
    assert device.post("/device/result", json=sent[0]).status_code == 403
    assert owner.get("/agent").json()["outstanding"] == int(mode in ("recover", "expire"))
    if mode == "expire":
        with sqlite3.connect("forge.db") as db:
            db.execute("update deliveries set deadline=0")
    # New interpreter, new pairing, no old signing key or bearer passed to child.
    code = owner.post("/agent", json={}).raise_for_status().json()["code"]
    subprocess.run([sys.executable, "-c", """
import sys, httpx, agent
with httpx.Client(base_url=sys.argv[1], trust_env=False) as c:
    reply = agent.pair(c, input()).raise_for_status().json()
    c.headers["Authorization"] = "Bearer " + reply["token"]
    agent.flush(c)
    agent.flush(c)
    agent.heartbeat(c)
""", str(owner.base_url)], input=code+"\n", text=True, check=True, timeout=15,
        env=dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parent)))
    accepted = mode in ("recover", "lost")
    assert outbox.status() == {"synced" if accepted else "blocked": 1}
    status = owner.get("/agent").json()
    assert status["queued"] == 0 and status["blocked"] == int(not accepted)
    reports = owner.get("/runs").json()
    assert len(reports) == int(accepted)
    if accepted:
        assert reports[0]["job_id"] == jid
        assert reports[0]["recovered"] == (mode == "recover")
        assert reports[0]["score"] == 100


def test_cli_waits_for_terminal(server, monkeypatch, capsys):
    import json
    import runpy

    owner, device = server
    key = connect(owner, device)
    monkeypatch.setenv("FAILFORGE_TOKEN", owner.headers["Authorization"].split()[1])
    monkeypatch.setattr(sys, "argv", ["cli.py", "2", "1"])

    # Route only the CLI's fixed dashboard address to the isolated server.
    def route(fn):
        def redirected(url, **kwargs):
            assert url.startswith("http://127.0.0.1:8712/")
            return fn(url.replace("http://127.0.0.1:8712", str(owner.base_url).rstrip("/")), **kwargs)
        return redirected

    monkeypatch.setattr(httpx, "get", route(httpx.get))
    monkeypatch.setattr(httpx, "post", route(httpx.post))
    with concurrent.futures.ThreadPoolExecutor() as pool:
        future = pool.submit(runpy.run_path, str(Path(__file__).with_name("cli.py")))
        jid = pending(device)
        assert not future.done() and not owner.get("/runs").json()
        job = device.get("/device").json()["pending"]
        device.post("/device", json=dict(job=jid, action="approve")).raise_for_status()
        assert asyncio.run(agent.run_job(device, job, Project(**job["config"]), key)) == "synced"
        with pytest.raises(SystemExit) as exit_status:
            future.result()
        assert exit_status.value.code == 0
        assert json.loads(capsys.readouterr().out)["job_id"] == jid
