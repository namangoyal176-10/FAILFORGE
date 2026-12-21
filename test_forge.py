import os
import httpx, sys, subprocess, time, concurrent.futures
import api

c = httpx.Client(
    base_url="http://127.0.0.1:8712",
    trust_env=False,
    timeout=35,
    headers={"Authorization": "Bearer " + os.environ["FAILFORGE_TOKEN"]},
)


def test_score():
    assert api.score([dict(category="Recovery", passed=True)])[1:] == (25, 25)


def test_security():
    for port, path in [
        (9001, "/"),
        (8711, "//example"),
        (8711, "http://169.254.169.254"),
    ]:
        assert c.post(
            "/projects", json=dict(name="test", port=port, path=path)
        ).status_code in (403, 422)
    assert c.get("/runs", headers={"Origin": "https://example.com"}).status_code == 403
    assert c.post("/projects", json={"x": "a" * 5000}).status_code == 413


def test_limits():
    for n in [0, 101]:
        assert c.post(f"/run/1?n={n}", json={}).status_code == 422
    with concurrent.futures.ThreadPoolExecutor() as pool:
        f = pool.submit(c.post, "/run/1?n=100", json={})
        time.sleep(0.5)
        assert c.post("/run/2", json={}).status_code == 409
        assert c.delete("/active").json()["active"]
        assert f.result().status_code == 409


def test_cli_database_recovery():
    for i in (1, 2):
        p = subprocess.run([sys.executable, "cli.py", str(i)], capture_output=True)
        assert p.returncode == 2 - i, p.stderr
        r = c.get("/runs").json()[0]
        assert r["pid"] == i and r["recovery"] > 0
        failures = {x["test"] for x in r["checks"] if not x["passed"]}
        if i == 1:
            assert {"Replay subscription", "Replay payment", "Rollback"} <= failures
        else:
            assert not failures
        for fmt, prefix in [("pdf", b"%PDF"), ("csv", b"category"), ("json", b"{")]:
            assert c.get(f"/report/{r['at']}/{fmt}").content.startswith(prefix)
