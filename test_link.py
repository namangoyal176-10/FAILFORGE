import asyncio, io, csv, subprocess
import httpx, pytest
from fastapi import FastAPI
from test_regression import engine
import api, forge_link, example_service

contract = dict(
    name="Checkout sandbox",
    port=18992,
    path="/health",
    scenarios=list(forge_link.SCENARIOS),
)


def test_signed_link():
    pid = engine.post("/projects", json=contract).raise_for_status().json()
    result = engine.post(f"/run/{pid}?n=3", json={}).raise_for_status().json()
    assert result["score"] == 100 and result["coverage"] == 100
    assert any(
        "dependency cancelled: True" in check["evidence"] for check in result["checks"]
    )
    assert len(result["timeline"]) == 2 and result["recovery"] >= 190
    assert (
        result["revision"]
        == subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    )
    assert {x["test"] for x in result["checks"] if x["category"] == "Handling"} == {
        "Adapter timeout",
        "Adapter dependency",
    }
    again = engine.post(f"/run/{pid}?n=2", json={}).raise_for_status().json()
    comparison = again["comparison"]
    assert comparison["same_config"] and comparison["revision"] == result["revision"]
    assert not comparison["regressions"]
    path = f"/report/{again['at']}/"
    rows = list(csv.DictReader(io.StringIO(engine.get(path + "csv").text)))
    assert (
        rows[0]["revision"] == result["revision"]
        and rows[0]["previous_revision"] == result["revision"]
    )
    assert engine.get(path + "json").json() == again
    assert engine.get(path + "pdf").content.startswith(b"%PDF")
    assert engine.delete(f"/projects/{pid}").is_success


@pytest.mark.parametrize(
    "changes",
    [
        {"port": 18991, "path": "/fixture"},
        {"port": 8711, "path": "/fixed/health"},
        {"method": "POST"},
        {"scenarios": ["recovery"]},
        {"scenarios": ["other"]},
        {"scenarios": ["timeout", "timeout"]},
        {"path": "/__failforge", "scenarios": []},
        {"headers": {"x-FORGE-Mac": "fake"}},
    ],
)
def test_rejected(changes):
    assert engine.post("/projects", json=contract | changes).status_code in (403, 422)


def test_proof_and_replay():
    url = "http://127.0.0.1:18992/__failforge"
    secret = forge_link.key(18992)
    h = forge_link.challenge(secret, 18992, "hello")
    with httpx.Client(trust_env=False) as c:
        assert c.get(url).status_code == 403
        assert c.get(url, headers=h | {"X-Forge-Action": "timeout"}).status_code == 403
        r = c.get(url, headers=h).raise_for_status().json()
        assert forge_link.verified(secret, 18992, h, r)
        assert not forge_link.verified(secret, 18992, h, r | {"result": {}})
        assert c.get(url, headers=h).status_code == 409


def test_key_permissions(tmp_path, monkeypatch):
    monkeypatch.setenv("FORGE_LINKS", str(tmp_path))
    tmp_path.chmod(0o700)
    forge_link.pair(18994)
    with pytest.raises(FileExistsError):
        forge_link.pair(18994)
    forge_link.keyfile(18994).chmod(0o644)
    with pytest.raises(ValueError):
        forge_link.key(18994)


def test_opt_in_and_regression(tmp_path, monkeypatch):
    def commit(name):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=Fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "commit",
                "--allow-empty",
                "-qm",
                name,
            ],
            cwd=tmp_path,
            check=True,
        )
        return forge_link.revision(tmp_path)

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    pid = asyncio.run(api.add(api.Project(**contract)))
    real = httpx.AsyncClient

    def serve(broken, enabled):
        app = FastAPI()
        app.get("/health")(example_service.health)

        async def ready():
            return not broken

        def sandbox():
            rows = []

            async def checkout(k, dependency):
                try:
                    await dependency()
                except ConnectionError:
                    return 500, 0
                rows.append(k)
                return 200, len(rows)

            return checkout

        forge_link.mount(
            app,
            port=18992,
            enabled=enabled,
            sandbox=sandbox if broken else example_service.sandbox,
            ready=ready,
            repo=tmp_path,
        )
        monkeypatch.setattr(
            api.httpx,
            "AsyncClient",
            lambda **kw: real(transport=httpx.ASGITransport(app=app), **kw),
        )

    api.stop.clear()
    serve(False, ["business"])
    with pytest.raises(api.HTTPException) as err:
        asyncio.run(api.run(pid, 1))
    assert err.value.status_code == 403
    first = commit("first")
    serve(False, forge_link.SCENARIOS)
    assert asyncio.run(api.run(pid, 1))["score"] == 100
    second = commit("second")
    serve(True, forge_link.SCENARIOS)
    broken = asyncio.run(api.run(pid, 1))
    assert (
        broken["revision"] == second != first
        and broken["comparison"]["revision"] == first
    )
    assert broken["score"] == 45 and len(broken["timeline"]) == 5
    assert set(broken["comparison"]["regressions"]) == {
        "Adapter timeout",
        "Adapter dependency",
        "Adapter duplicate replay",
        "Adapter recovery",
    }
    serve(False, forge_link.SCENARIOS)
    fixed = asyncio.run(api.run(pid, 1))
    assert fixed["comparison"]["fixed"] == broken["comparison"]["regressions"]
    asyncio.run(api.remove(pid))


def test_revocation_and_forged_response(monkeypatch, tmp_path):
    pid = asyncio.run(api.add(api.Project(**contract)))
    before = api.total()
    original = httpx.AsyncClient
    calls = []

    def impostor(req):
        calls.append(req.url.path)
        return httpx.Response(
            200,
            stream=httpx.ByteStream(
                b'{"result":{"enabled":["dependency"]},"mac":"invalid"}'
            ),
        )

    monkeypatch.setattr(
        api.httpx,
        "AsyncClient",
        lambda **kw: original(transport=httpx.MockTransport(impostor), **kw),
    )
    with pytest.raises(api.HTTPException) as exc:
        asyncio.run(api.run(pid, 1))
    assert exc.value.status_code == 409 and calls == ["/__failforge"]
    monkeypatch.setenv("FORGE_LINKS", str(tmp_path))
    with pytest.raises(api.HTTPException) as exc:
        asyncio.run(api.run(pid, 1))
    assert exc.value.status_code == 403 and len(calls) == 1 and api.total() == before
    asyncio.run(api.remove(pid))


def test_environment_authorization(monkeypatch):
    monkeypatch.setenv("FORGE_PORT", "18992")
    monkeypatch.setenv("FORGE_ROUTES", "GET:18992:/health")
    with pytest.raises(api.HTTPException) as exc:
        api.authorize(api.Project(**contract))
    assert exc.value.status_code == 403
    api.authorize(api.Project(**(contract | dict(scenarios=[]))))
