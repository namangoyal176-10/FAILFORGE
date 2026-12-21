import httpx, os, sqlite3, json, threading, pytest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from test_regression import engine
from accounts import hasher


def login(name="qa"):
    r = httpx.post(
        str(engine.base_url) + "/login",
        json=dict(name=name, password=os.environ["QA_PASSWORD"]),
        trust_env=False,
    )
    return httpx.Client(
        base_url=engine.base_url,
        headers={"Authorization": "Bearer " + r.raise_for_status().json()["token"]},
        trust_env=False,
    )


def test_session():
    assert (
        httpx.get(str(engine.base_url) + "/projects", trust_env=False).status_code
        == 401
    )
    with login() as c:
        assert c.get("/me").json()["role"] == "owner"
        assert c.delete("/logout").status_code == 200
        assert c.get("/runs").status_code == 401
    with sqlite3.connect("forge.db") as db:
        digest = db.execute("select digest from accounts where name='qa'").fetchone()[0]
        assert digest.startswith("$argon2id$") and hasher.verify(
            digest, os.environ["QA_PASSWORD"]
        )
    r = engine.post("/login", json=dict(name="qa", password="invalid-password"))
    assert r.status_code == 401 and "invalid-password" not in r.text


def test_viewer():
    with login("reader") as c:
        assert c.get("/runs").is_success
        assert all(
            "headers" not in p and "body" not in p for p in c.get("/projects").json()
        )
        assert c.delete("/projects/3").status_code == 403
        assert c.post("/run/1", json={}).status_code == 403
        assert c.post("/projects", json={}).status_code == 403
    assert engine.delete("/projects/1").status_code == 403


config = dict(
    name="adapter",
    port=18991,
    path="/fixture",
    field="data.0.ok",
    headers={"X-Test": "qa"},
    environment="sandbox",
    response_schema={
        "type": "object",
        "required": ["data"],
        "properties": {"data": {"type": "array", "items": {"type": "object"}}},
    },
)


@pytest.fixture(scope="module")
def fixture():
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def reply(self):
            calls.append(
                (
                    self.command,
                    self.path,
                    self.headers.get("X-Test"),
                    self.rfile.read(int(self.headers.get("Content-Length", 0))),
                )
            )
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[{"ok":true}],"private":"QA_SENTINEL"}')

        do_GET = do_POST = do_PATCH = do_PUT = do_DELETE = reply

    server = ThreadingHTTPServer(("127.0.0.1", 18991), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield calls
    server.shutdown()
    server.server_close()
    thread.join()


@pytest.mark.parametrize("method", ["GET", "POST", "PATCH", "PUT", "DELETE"])
def test_adapter(fixture, method):
    body = None if method == "GET" else {"test": 1}
    project = config | dict(method=method, body=body)
    pid = engine.post("/projects", json=project).raise_for_status().json()
    if body:
        assert engine.post(f"/run/{pid}?n=2", json={}).status_code == 422
    r = engine.post(f"/run/{pid}?n=1", json={}).raise_for_status()
    assert "QA_SENTINEL" not in r.text and r.json()["score"] == 45
    verb, path, header, raw = fixture[-1]
    assert (verb, path, header) == (method, "/fixture", "qa")
    assert (json.loads(raw) if raw else None) == body
    assert engine.put(
        f"/projects/{pid}",
        json=project | dict(expected=False, response_schema={"required": ["missing"]}),
    ).is_success
    bad = engine.post(f"/run/{pid}?n=1", json={}).json()
    assert set(bad["comparison"]["regressions"]) == {
        "Response schema",
        "JSON field",
        "Baseline under 500 ms at P95",
    }
    assert engine.delete(f"/projects/{pid}").is_success
    assert engine.post(f"/run/{pid}?n=1", json={}).status_code == 403
    assert engine.get(f"/report/{bad['at']}/json").json() == bad


@pytest.mark.parametrize(
    "invalid",
    [
        {"headers": {"Authorization": "secret"}},
        {"headers": {"X-Key": "a\nb"}},
        {"headers": {"Host": "example.com"}},
        {"path": "/not-registered"},
        {"body": {"password": "secret"}, "method": "POST"},
        {"response_schema": {"$ref": "file:///tmp/data"}},
        {"method": "TRACE"},
        {"headers": {"X-Forwarded-Host": "example.com"}},
    ],
)
def test_adapter_restrictions(invalid):
    assert engine.post("/projects", json=config | invalid).status_code in (403, 422)


def test_timeline():
    r = engine.post("/run/2?n=1", json={}).json()
    assert len(r["timeline"]) == 2 and all(x["ready"] for x in r["timeline"])
    assert r["timeline"][0]["ms"] < r["timeline"][1]["ms"] == r["recovery"]


def test_expired_session():
    import accounts, time
    from types import SimpleNamespace

    key = accounts.digest("expired")
    accounts.sessions[key] = dict(
        idle=time.monotonic() - 1, until=time.monotonic() + 30
    )
    assert (
        accounts.identify(SimpleNamespace(headers={"authorization": "Bearer expired"}))
        is None
    )
    assert key not in accounts.sessions


def test_failed_recovery():
    import api, asyncio
    from test_regression import project

    def handler(request):
        fault = request.url.params.get("fault")
        status = 503 if fault == "offline" or not fault else 200
        return httpx.Response(status, stream=httpx.ByteStream(b'{"ok":false}'))

    async def drive():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await api.execute(
                client, dict(api.Project(**project).model_dump(), id=2), 1
            )

    r = asyncio.run(drive())
    assert (
        r["recovery"] is None
        and len(r["timeline"]) == 5
        and r["rates"]["Recovery"] == 0
    )
