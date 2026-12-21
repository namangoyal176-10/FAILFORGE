import os
import asyncio
import csv
import io
import json
import math
import sqlite3
import subprocess
import sys
import time
import uuid

import httpx
import pytest
import api

engine = httpx.Client(
    base_url="http://127.0.0.1:8712",
    trust_env=False,
    timeout=35,
    headers={"Authorization": "Bearer " + os.environ["FAILFORGE_TOKEN"]},
)
store = httpx.Client(base_url="http://127.0.0.1:8711", trust_env=False)
project = dict(name="QA", port=8711, path="/fixed/health")


@pytest.mark.parametrize(
    "invalid",
    [
        {"name": "  "},
        {"path": "//localhost"},
        {"path": "https://example.com"},
        {"path": "/../admin"},
        {"path": "/%2Fadmin"},
        {"path": "/other"},
        {"port": 65536},
        {"port": 80},
        {"port": 8712},
        {"status": 600},
        {"host": "169.254.169.254"},
        {"url": "http://192.168.1.1"},
        {"expected": []},
    ],
)
def test_invalid_registration(invalid):
    assert engine.post("/projects", json=project | invalid).status_code in (403, 422)


def test_no_echo():
    for client, path in [(engine, "/projects"), (store, "/fixed/events")]:
        response = client.post(path, json={"credential": "QA_SENTINEL"})
        assert response.status_code == 422 and "QA_SENTINEL" not in response.text


def test_browser_boundaries():
    assert engine.get("/runs", headers={"Host": "example.com"}).status_code == 400
    assert (
        engine.get("/projects", headers={"Sec-Fetch-Site": "cross-site"}).status_code
        == 403
    )
    assert (
        engine.get("/projects", headers={"Origin": "http://127.0.0.1:5173"}).headers[
            "access-control-allow-origin"
        ]
        == "http://127.0.0.1:5173"
    )
    assert engine.post("/run/99999999", json={}).status_code == 403


@pytest.mark.parametrize(
    "fault,broken,fixed",
    [
        ("database", 500, 503),
        ("dependency", 502, 503),
        ("offline", 503, 503),
        ("intermittent", 503, 503),
        ("malformed", 200, 200),
        ("slow", 200, 200),
        ("timeout", 200, 200),
    ],
)
def test_fault_scope(fault, broken, fixed):
    for mode, status in [("broken", broken), ("fixed", fixed)]:
        url = f"/{mode}/health"
        start = time.monotonic()
        r = store.get(url, params={"fault": fault})
        elapsed = time.monotonic() - start
        assert r.status_code == status
        if fault == "slow":
            assert 0.14 <= elapsed < 0.5
        if fault == "timeout":
            assert elapsed >= 0.8
        if fault == "malformed":
            if mode == "broken":
                with pytest.raises(ValueError):
                    r.json()
            else:
                assert r.json() == {"ok": True}
        if fault == "intermittent":
            assert store.get(url + "?fault=intermittent&step=1").status_code == 200
        assert store.get(url).json() == {"ok": True}


@pytest.mark.parametrize("kind", ["payment", "subscription", "order", "user"])
def test_ledger_isolation(kind):
    user = uuid.uuid4().hex
    for mode in ["broken", "fixed"]:
        for i in [1, 2]:
            response = store.post(
                f"/{mode}/events",
                json=dict(user=user, kind=kind, ref="qa", abort=kind == "order"),
            )
            expected = i if mode == "broken" else int(kind != "order")
            assert response.json() == dict(count=expected, accepted=kind != "order")
            with sqlite3.connect("store.db") as db:
                assert (
                    db.execute(
                        "select count(*) from ledger where user=? and mode=?",
                        (user, mode),
                    ).fetchone()[0]
                    == expected
                )


def test_custom_contract_and_persistence():
    pid = engine.post("/projects", json=project | {"expected": False}).json()
    result = engine.post(f"/run/{pid}?n=3", json={}).json()
    assert result["errors"] == 3 and result["rates"]["Availability"] == 0.5
    with sqlite3.connect("forge.db") as db:
        assert (
            json.loads(
                db.execute("select data from runs order by id desc limit 1").fetchone()[
                    0
                ]
            )
            == result
        )
    assert engine.get(f"/report/{result['at']}/json").json() == result
    rows = list(
        csv.DictReader(io.StringIO(engine.get(f"/report/{result['at']}/csv").text))
    )
    assert [r["test"] for r in rows] == [x["test"] for x in result["checks"]]
    pdf = engine.get(f"/report/{result['at']}/pdf").content
    assert pdf.startswith(b"%PDF") and pdf.rstrip().endswith(b"%%EOF")


@pytest.mark.parametrize("args", [[], ["oops"], ["2", "101"], ["0"]])
def test_cli_errors(args):
    result = subprocess.run([sys.executable, "cli.py", *args], capture_output=True)
    assert result.returncode == 2 and b"Traceback" not in result.stderr


def test_contract_mutation_redirect_and_timing():
    times = []

    def handler(request):
        assert request.url.host == "127.0.0.1"
        times.append(time.monotonic())
        if len(times) == 1:
            return httpx.Response(200, stream=httpx.ByteStream(b'{"ok": true}'))
        if len(times) == 2:
            return httpx.Response(
                302,
                stream=httpx.ByteStream(b""),
                headers={"Location": "http://127.0.0.1:9000/other"},
            )
        if len(times) == 3:
            return httpx.Response(200, stream=httpx.ByteStream(b'{"ok": 1}'))
        return httpx.Response(200, stream=httpx.ByteStream(b"x" * 65537))

    async def drive():
        api.stop.clear()
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler), follow_redirects=False
        ) as client:
            return await api.execute(
                client,
                dict(
                    id=9,
                    name="mock",
                    port=9000,
                    path="/",
                    status=200,
                    field="ok",
                    expected=True,
                ),
                4,
            )

    result = asyncio.run(drive())
    assert len(times) == 4 and all(b - a >= 0.1 for a, b in zip(times, times[1:]))
    assert result["errors"] == 3 and result["score"] == 0 and result["coverage"] == 45
    assert result["rates"]["Business"] is None
    assert not any(x["passed"] for x in result["checks"])


@pytest.mark.parametrize("pid", [1, 2])
def test_evidence(pid):
    result = engine.post(f"/run/{pid}?n=5", json={}).json()
    failures = {x["test"] for x in result["checks"] if not x["passed"]}
    expected = {
        "Replay payment",
        "Replay subscription",
        "Rollback",
        "Simulated database",
        "Simulated dependency",
        "Simulated malformed",
    }
    assert failures == (expected if pid == 1 else set())
    assert result["score"] == (80.7 if pid == 1 else 100)
    assert result["recovery"] > 0 and result["coverage"] == 100
    assert any(
        x["test"] == "Simulated timeout" and "timeout in" in x["evidence"]
        for x in result["checks"]
    )
    samples = sorted(result["samples"])
    for k in (50, 95, 99):
        assert result[f"P{k}"] == samples[math.ceil(len(samples) * k / 100) - 1]


def test_hundred_samples():
    start = time.monotonic()
    r = engine.post("/run/2?n=100", json={}).json()
    assert len(r["samples"]) == 100 and r["errors"] == 0
    assert 10 <= time.monotonic() - start < 30


def test_cancel_final_request(monkeypatch):
    async def finish(client, p, n):
        api.stop.set()
        return {"unexpected": "saved"}

    monkeypatch.setattr(api, "execute", finish)
    before = api.total()
    try:
        with pytest.raises(api.HTTPException) as error:
            asyncio.run(api.run(1, 1))
        assert error.value.status_code == 409 and api.total() == before
    finally:
        api.stop.clear()
