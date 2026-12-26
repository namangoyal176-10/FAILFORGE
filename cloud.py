"""FAILFORGE workspace prototype. No runner imports or target access."""
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, utils
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field

import vault

ORIGIN = "http://127.0.0.1:8720"
app = FastAPI(title="FAILFORGE Workspace", version="1.3.0-beta.1", docs_url=None, redoc_url=None, openapi_url=None)
assets = Path(__file__).resolve().parent / "workspace"
challenges = {}
attempts = []
os.umask(0o077)


def check(ok, status=403, detail="Access denied"):
    if not ok:
        raise HTTPException(status, detail)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


@contextmanager
def database():
    path = vault.private_file("workspace.db")
    conn = sqlite3.connect(path, timeout=3)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            conn.execute("begin immediate")
            yield conn
    finally:
        conn.close()


def setup():
    with database() as db:
        db.executescript("""
        create table if not exists users(name text primary key, pub text unique);
        create table if not exists sessions(id text primary key, owner text, token text unique,
            created int, seen int, revoked int default 0);
        create table if not exists projects(id text primary key, owner text, name text,
            sharing int default 0, archived int default 0);
        create table if not exists tickets(hash text primary key, owner text, project text,
            expires int, consumed int default 0);
        create table if not exists devices(id text primary key, owner text, project text,
            pub text unique, seen int, expires int, seq int default 0, revoked int default 0);
        create table if not exists reports(owner text, project text, ref text, received int,
            summary text, primary key(owner,project,ref));
        create index if not exists reports_workspace on reports(owner,received);
        create index if not exists projects_workspace on projects(owner);
        """)


@app.middleware("http")
async def guard(request: Request, next_handler):
    h = request.headers
    if (h.get("host") != "127.0.0.1:8720" or h.get("origin", ORIGIN) != ORIGIN
            or h.get("sec-fetch-site") in ("same-site", "cross-site")
            or request.client is None or request.client.host != "127.0.0.1"):
        return Response(status_code=403)
    if request.method == "POST":
        size = h.get("content-length", "")
        if (not re.fullmatch("[0-9]{1,4}", size) or int(size) > 2048
                or h.get("content-type") != "application/json" or "transfer-encoding" in h):
            return Response(status_code=413)
    reply = await next_handler(request)
    reply.headers.update({
        "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'",
    })
    return reply


@app.exception_handler(RequestValidationError)
async def invalid(request, error):
    return JSONResponse({"detail": "Unexpected fields or invalid values"}, status_code=422)


@app.get("/")
def home():
    return FileResponse(assets / "index.html")


@app.get("/ui/{path}")
def asset(path: Literal["app.js", "app.css"]):
    return FileResponse(assets / path)


class Input(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)


class Identity(Input):
    name: str = Field(pattern="^[a-z][a-z0-9_-]{2,30}$")
    enrolling: bool = Field(alias="register")


class Login(Identity):
    nonce: str = Field(pattern="^[a-f0-9]{64}$")
    pub: str = Field(pattern="^04[a-f0-9]{128}$")
    proof: str = Field(pattern="^[a-f0-9]{128}$")


@app.post("/auth/begin")
async def begin(data: Identity):
    now = time.monotonic()
    attempts[:] = [t for t in attempts if t > now - 60]
    check(len(attempts) < 30, 429, "Wait one minute before signing in again")
    attempts.append(now)
    for code, item in list(challenges.items()):
        if item[2] <= now:
            challenges.pop(code)
    nonce = secrets.token_hex(32)
    challenges[nonce] = (data.name, data.enrolling, now + 60)
    return dict(nonce=nonce)


@app.post("/auth/finish")
async def finish(data: Login):
    item = challenges.pop(data.nonce, None)
    check(item and item[:2] == (data.name, data.enrolling) and time.monotonic() < item[2])
    message = f"FAILFORGE/workspace/v1:{data.name}:{int(data.enrolling)}:{data.nonce}"
    try:
        pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), bytes.fromhex(data.pub))
        sig = utils.encode_dss_signature(int(data.proof[:64], 16), int(data.proof[64:], 16))
        pub.verify(sig, message.encode(), ec.ECDSA(hashes.SHA256()))
    except (ValueError, InvalidSignature):
        raise HTTPException(403, "Invalid proof")
    with database() as db:
        if data.enrolling:
            made = db.execute("insert or ignore into users values(?,?)", (data.name, data.pub))
            check(made.rowcount, 409, "Account name or key already registered")
        check(db.execute("select 1 from users where name=? and pub=?", (data.name, data.pub)).fetchone())
        token = secrets.token_urlsafe(32)
        now = int(time.time())
        db.execute("insert into sessions(id,owner,token,created,seen) values(?,?,?,?,?)",
                   (secrets.token_hex(16), data.name, digest(token), now, now))
        return dict(token=token)


def session(db, request, touch=True):
    auth = request.headers.get("authorization", "")
    check(auth.startswith("Bearer "), 401, "Sign in to continue")
    now = int(time.time())
    row = db.execute("""select * from sessions where token=? and revoked=0
        and seen>? and created>?""", (digest(auth[7:]), now-1800, now-28800)).fetchone()
    check(row, 401, "Session expired or revoked. Sign in again.")
    if touch:
        db.execute("update sessions set seen=? where id=?", (now, row["id"]))
    return row


def project(db, owner, pid):
    row = db.execute("select * from projects where id=? and owner=?", (pid, owner)).fetchone()
    check(row, 404, "Project unavailable")
    return row


@app.get("/workspace")
def workspace(request: Request):
    with database() as db:
        s = session(db, request, False)
        now = int(time.time())
        def rows(query, *args):
            return [dict(r) for r in db.execute(query, (s["owner"], *args))]
        return dict(owner=s["owner"], current=s["id"], now=now,
            projects=rows("select id,name,sharing,archived from projects where owner=? order by rowid desc"),
            devices=rows("""select id,project,seen,expires from devices where owner=?
                         and revoked=0 and expires>?""", now),
            sessions=rows("""select id,created from sessions where owner=? and revoked=0
                          and seen>? and created>?""", now-1800, now-28800),
            reports=[dict(r, summary=json.loads(r["summary"])) for r in rows(
                """select project,ref,received,summary from reports where owner=?
                order by received desc,rowid desc limit 100""")])


class Name(Input):
    name: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9 _-]{0,47}$")


@app.post("/projects")
def create(data: Name, request: Request):
    with database() as db:
        owner = session(db, request)["owner"]
        pid = secrets.token_hex(16)
        db.execute("insert into projects(id,owner,name) values(?,?,?)", (pid,owner,data.name))
        return dict(id=pid)


class Edit(Name):
    sharing: bool
    archived: bool


def close(db, owner, pid):
    db.execute("update devices set revoked=1 where owner=? and project=?", (owner,pid))
    db.execute("update tickets set consumed=1 where owner=? and project=?", (owner,pid))


@app.post("/projects/{pid}")
def edit(pid: str, data: Edit, request: Request):
    with database() as db:
        owner = session(db, request)["owner"]
        project(db, owner, pid)
        sharing = data.sharing and not data.archived
        if not sharing:
            close(db,owner,pid)
        db.execute("update projects set name=?,sharing=?,archived=? where id=? and owner=?",
                   (data.name,sharing,data.archived,pid,owner))
        return {"ok": True}


@app.post("/tickets/{pid}")
def issue(pid: str, request: Request):
    with database() as db:
        owner = session(db, request)["owner"]
        check(project(db,owner,pid)["sharing"], 403, "Enable sharing for this project first")
        db.execute("update tickets set consumed=1 where owner=? and project=?", (owner,pid))
        code = secrets.token_urlsafe(32)
        db.execute("insert into tickets(hash,owner,project,expires) values(?,?,?,?)",
                   (digest(code),owner,pid,int(time.time())+120))
        return dict(code=code)


@app.post("/revoke/{kind}/{rid}")
def revoke(kind: Literal["devices","sessions"], rid: str, request: Request):
    with database() as db:
        owner = session(db, request)["owner"]
        query = ("update devices set revoked=1 where owner=? and id=?" if kind == "devices"
                 else "update sessions set revoked=1 where owner=? and id=?")
        check(db.execute(query,(owner,rid)).rowcount,404,"Unavailable")
        return {"ok": True}


class Pair(Input):
    code: str = Field(pattern="^[a-zA-Z0-9_-]{43}$")
    pub: str = Field(pattern="^[a-f0-9]{64}$")


@app.post("/pair")
def pair(data: Pair, request: Request):
    check("origin" not in request.headers)
    with database() as db:
        now = int(time.time())
        row = db.execute("select * from tickets where hash=? and consumed=0 and expires>?",
                         (digest(data.code),now)).fetchone()
        check(row)
        p = project(db,row["owner"],row["project"])
        check(p["sharing"])
        db.execute("update tickets set consumed=1 where hash=?", (row["hash"],))
        device = secrets.token_hex(16)
        check(db.execute("""insert or ignore into devices(id,owner,project,pub,seen,expires)
                         values(?,?,?,?,?,?)""", (device,row["owner"],p["id"],data.pub,now,now+3600)).rowcount)
        return dict(device=device, workspace=row["owner"], project=p["name"], pid=p["id"])


class Summary(Input):
    score: float = Field(ge=0, le=100)
    p95: float = Field(ge=0, le=30000)
    samples: int = Field(ge=1, le=100)
    errors: int = Field(ge=0, le=100)
    recovery: float | None = Field(ge=0, le=30000)
    checks: int = Field(ge=1, le=18)
    passed: int = Field(ge=0, le=18)


class Upload(Input):
    device: str = Field(pattern="^[a-f0-9]{32}$")
    seq: int = Field(ge=1, le=2**53)
    stamp: int
    ref: str | None = Field(pattern="^[a-f0-9]{64}$")
    summary: Summary | None
    signature: str = Field(pattern="^[a-f0-9]{128}$")


@app.post("/ingest")
def ingest(data: Upload, request: Request):
    check("origin" not in request.headers)
    with database() as db:
        now = int(time.time())
        row = db.execute("""select * from devices where id=? and revoked=0
                         and expires>? and seq<?""", (data.device,now,data.seq)).fetchone()
        check(row and abs(now-data.stamp) <= 60)
        p = project(db,row["owner"],row["project"])
        check(p["sharing"])
        payload = json.dumps(data.model_dump(exclude={"signature"}),sort_keys=True,separators=(",",":"))
        try:
            ed25519.Ed25519PublicKey.from_public_bytes(bytes.fromhex(row["pub"])).verify(
                bytes.fromhex(data.signature), b"FAILFORGE/share/v1:" + payload.encode())
        except (InvalidSignature,ValueError):
            raise HTTPException(403,"Invalid signature")
        db.execute("update devices set seen=?,seq=? where id=?", (now,data.seq,data.device))
        check((data.ref is None) == (data.summary is None),422)
        if data.summary:
            s = data.summary
            check(s.passed <= s.checks and s.errors <= s.samples,422)
            summary = s.model_dump_json()
            key = (row["owner"],row["project"],data.ref)
            db.execute("insert or ignore into reports values(?,?,?,?,?)", (*key,now,summary))
            saved = db.execute("select summary from reports where owner=? and project=? and ref=?",key).fetchone()
            check(saved["summary"] == summary,409,"Conflicting result")
        return {"accepted": True}


if __name__ == "__main__":
    import uvicorn
    setup()
    uvicorn.run(app, host="127.0.0.1", port=8720, proxy_headers=False, access_log=False)
