import subprocess
import httpx, pytest
import forge_link
from test_regression import engine

ports = {
    "fastapi": 18992,
    "node": 18993,
    "express": 18994,
    "django": 18995,
    "flask": 18996,
}


@pytest.mark.parametrize("framework", ports)
def test_real_service(framework):
    port = ports[framework]
    pid = (
        engine.post(
            "/projects",
            json=dict(
                name=framework,
                port=port,
                path="/health",
                scenarios=list(forge_link.SCENARIOS),
            ),
        )
        .raise_for_status()
        .json()
    )
    try:
        response = engine.post(f"/run/{pid}?n=3", json={})
        assert response.is_success, response.text
        r = response.json()
        assert r["score"] == 100 and len(r["checks"]) == 7 and r["errors"] == 0, r[
            "checks"
        ]
        assert r["revision"] == forge_link.revision(".") and r["dirty"] is False, r[
            "changes"
        ]
        assert len(r["timeline"]) == 2 and r["recovery"] >= 190
        assert any("dependency cancelled: True" in x["evidence"] for x in r["checks"])
        assert all(x["passed"] for x in r["checks"])
        print(framework, r["score"], r["P95"], r["recovery"])
    finally:
        engine.delete(f"/projects/{pid}").raise_for_status()


@pytest.mark.parametrize("port", ports.values())
def test_policy(port):
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", trust_env=False) as c:
        h = forge_link.challenge(forge_link.key(port), port, "hello")
        assert c.get(forge_link.PATH).status_code == 403
        assert (
            c.get(
                forge_link.PATH, headers=h | {"Origin": "http://127.0.0.1"}
            ).status_code
            == 403
        )
        assert (
            c.get(
                forge_link.PATH, headers=h | {"X-Forge-Action": "timeout"}
            ).status_code
            == 403
        )
        r = c.get(forge_link.PATH, headers=h).raise_for_status().json()
        assert forge_link.verified(forge_link.key(port), port, h, r)
        assert c.get(forge_link.PATH, headers=h).status_code == 409
        assert c.get("/health").json() == {"ok": True}


def test_git_tree(tmp_path):
    def git(*args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=QA",
                "-c",
                "user.email=x@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=tmp_path,
            check=True,
        )

    assert forge_link.git_state(tmp_path)["changes"] is None
    git("init", "-q")
    f = tmp_path / "file"
    f.write_text("initial")
    assert forge_link.git_state(tmp_path)["changes"]["untracked"] == 1
    git("add", "file")
    git("commit", "-qm", "init")
    assert not any(forge_link.git_state(tmp_path)["changes"].values())
    f.write_text("staged")
    assert forge_link.git_state(tmp_path)["changes"] == dict(
        staged=0, unstaged=1, untracked=0
    )
    git("add", "file")
    f.write_text("modified")
    (tmp_path / "private_name").write_text("private content")
    state = forge_link.git_state(tmp_path)
    assert state["changes"] == dict(staged=1, unstaged=1, untracked=1)
    assert "private" not in str(state)


def test_session_deadline():
    r = engine.get("/me", headers={"Origin": "http://127.0.0.1:5173"})
    assert 0 < int(r.headers["X-Session-Seconds"]) <= 1800
    assert "x-session-seconds" in r.headers["access-control-expose-headers"].lower()


def test_js_dirty_snapshot(tmp_path):
    import json

    def git(*args):
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=QA",
                "-c",
                "user.email=x@example.invalid",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            cwd=tmp_path,
            check=True,
        )

    git("init", "-q")
    f = tmp_path / "fixture"
    f.write_text("initial")
    git("add", "fixture")
    git("commit", "-qm", "fixture")
    f.write_text("changed")
    git("add", "fixture")
    (tmp_path / "second").write_text("new")
    headers = forge_link.challenge(forge_link.key(18993), 18993, "hello")
    script = """
import {createProbe} from "./forge-link.mjs"
const probe=createProbe({port:18993,repo:process.argv[1],enabled:["business"]})
await probe({socket:{remoteAddress:"127.0.0.1"},url:"/__failforge",method:"GET",headers:{host:"127.0.0.1:18993",...JSON.parse(process.argv[2])}},{writeHead:()=>{},end:console.log})
"""
    data = json.loads(
        subprocess.check_output(
            [
                "node",
                "--input-type=module",
                "-e",
                script,
                str(tmp_path),
                json.dumps({k.lower(): v for k, v in headers.items()}),
            ]
        )
    )
    assert forge_link.verified(forge_link.key(18993), 18993, headers, data)
    assert data["result"]["changes"] == dict(staged=1, unstaged=0, untracked=1)
