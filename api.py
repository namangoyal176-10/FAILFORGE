import engine, protocol, hmac
import asyncio, json, time, uuid, os, math, io, csv
from typing import Literal
import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import create_engine, text
from local_agent import Gate, DEVICE_PATH
import accounts, forge_link, hashlib, re
from pathlib import Path
from adapter import Project, authorize, demo, lookup, missing, Draft202012Validator
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from reportlab.pdfgen.canvas import Canvas

app = FastAPI(title="FAILFORGE", version="1.1.0-beta.1")
gate = Gate()
origin = "http://127.0.0.1:5173"


@app.middleware("http")
async def guard(request: Request, call_next):
    if (
        request.headers.get("origin", origin) != origin
        or request.headers.get("sec-fetch-site") == "cross-site"
    ):
        return Response(status_code=403)
    if request.method in ("POST", "PUT"):
        if (
            request.headers.get("content-type") != "application/json"
            or int(request.headers.get("content-length", "9999")) > 4096
            or "transfer-encoding" in request.headers
        ):
            return JSONResponse(
                {"detail": "Use JSON up to 4096 bytes"}, status_code=413
            )
    if request.url.path in (DEVICE_PATH, DEVICE_PATH + "/pair", DEVICE_PATH + "/result"):
        if (
            "origin" in request.headers
            or "sec-fetch-site" in request.headers
            or not request.client
            or request.client.host != "127.0.0.1"
        ):
            return Response(status_code=403)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    if request.method != "OPTIONS" and request.url.path not in (
        "/login",
        "/setup",
        "/setup/status",
        "/recover",
        "/docs",
        "/openapi.json",
        "/redoc",
        "/docs/oauth2-redirect",
    ):
        user = accounts.identify(request, renew=request.url.path != "/agent")
        if not user:
            return JSONResponse({"detail": "Please sign in"}, status_code=401)
        if (
            user["role"] != "owner"
            and request.method != "GET"
            and request.url.path not in ("/logout", "/password")
        ):
            return JSONResponse({"detail": "Owner access required"}, status_code=403)
        request.state.user = user
    response = await call_next(request)
    if hasattr(request.state, "user"):
        user = request.state.user
        response.headers["X-Session-Seconds"] = str(
            max(0, int(min(user["until"], user["idle"]) - time.monotonic()))
        )
    response.headers["Cache-Control"] = "no-store"
    return response


app.post("/login")(accounts.login)
app.get("/setup/status")(accounts.status)
app.post("/setup")(accounts.setup)
app.post("/recover")(accounts.recover)
app.post("/password")(accounts.change)


@app.get("/me")
def me(request: Request):
    return {k: request.state.user[k] for k in ("name", "role")}


@app.delete("/logout")
async def logout(request: Request):
    accounts.sessions.pop(request.state.key, None)
    return {"ok": True}


db = create_engine("sqlite:///forge.db")


def sql(query, **params):
    with db.begin() as conn:
        result = conn.execute(text(query), params)
        return result.scalars().all() if result.returns_rows else []


sql(
    "create table if not exists projects(id integer primary key autoincrement, data text)"
)
sql("create table if not exists runs(id integer primary key, data text)")


@app.put("/projects/{pid}")
async def edit(pid: int, p: Project):
    authorize(p)
    if pid > 2**63 - 1:
        raise HTTPException(422, "Invalid project ID")
    if pid <= 2:
        raise HTTPException(403, "Built-in demo")
    if not sql(
        "update projects set data=:d where id=:i returning id",
        i=pid,
        d=p.model_dump_json(),
    ):
        raise HTTPException(404)
    return pid


@app.delete("/projects/{pid}")
async def remove(pid: int):
    if pid > 2**63 - 1:
        raise HTTPException(422, "Invalid project ID")
    if pid <= 2:
        raise HTTPException(403, "Built-in demo")
    if not sql("delete from projects where id=:i returning id", i=pid):
        raise HTTPException(404)
    return pid


@app.post("/projects")
async def add(p: Project):
    authorize(p)
    return sql(
        "insert into projects(data) values(:d) returning id", d=p.model_dump_json()
    )[0]


@app.get("/projects")
def list_projects(request: Request):
    result = projects()
    if request.state.user["role"] == "viewer":
        for item in result:
            for field in ("headers", "body", "expected", "response_schema"):
                item.pop(field, None)
    return result


def projects():
    with db.connect() as c:
        return [
            dict(Project.model_validate_json(d).model_dump(), id=i)
            for i, d in c.execute(text("select id,data from projects"))
        ]


sql("create index if not exists by_project on runs(json_extract(data,'$.pid'),id)")
sql("create index if not exists by_time on runs(json_extract(data,'$.at'))")
if not projects():
    for path in demo:
        sql(
            "insert into projects(data) values(:d)",
            d=Project(
                name="Forge Store" + " " + path.split("/")[1],
                port=8711,
                path=path,
                expected=True,
            ).model_dump_json(),
        )


@app.get("/runs")
def history():
    return list(
        map(json.loads, sql("select data from runs order by id desc limit 100"))
    )


score = engine.score
lock = asyncio.Lock()
stop = asyncio.Event()


@app.delete("/active")
async def cancel():
    active = bool(gate.job) or lock.locked()
    if gate.job:
        gate.job = None
    stop.set()
    return {"active": active}


app.post("/device/pair")(gate.pair)
app.get("/device")(gate.poll)
app.post("/device")(gate.decide)
app.delete("/device")(gate.disconnect)


@app.post("/agent")
async def issue_pairing(request: Request):
    if lock.locked():
        raise HTTPException(409, "Wait for the current run")
    return gate.issue(request.state.key)


@app.get("/agent")
async def agent_status(request: Request):
    if request.state.user["role"] != "owner":
        raise HTTPException(403, "Owner only")
    return gate.status(request.state.key)


@app.delete("/agent")
async def revoke():
    gate.reset()
    return {"connected": False}


def checked_project(pid, n):
    if lock.locked():
        raise HTTPException(409, "Busy")
    if not 1 <= n <= 100:
        raise HTTPException(422, "Invalid sample count")
    if pid < 1 or pid > 2**63 - 1:
        raise HTTPException(422, "Invalid project ID")
    rows = sql("select data from projects where id=:pid", pid=pid)
    if not rows:
        raise HTTPException(403, "Register target first")
    config = Project.model_validate_json(rows[0])
    authorize(config)
    if config.method != "GET" and n != 1:
        raise HTTPException(422, "Use one sample for write methods")
    return config


@app.post("/run/{pid}")
async def run(pid: int, n: int = 5):
    if gate.required:
        raise HTTPException(
            409, "Terminal approval required. Open Agent to request a test."
        )
    return await run_checked(pid, n, checked_project(pid, n))


@app.post("/agent/run/{pid}")
async def request_run(request: Request, pid: int, n: int = 5):
    job = gate.queue(request.state.key, pid, checked_project(pid, n), n)
    try:
        while gate.valid(job) and job["state"] == "pending":
            if await request.is_disconnected():
                raise HTTPException(409, "Dashboard disconnected")
            await asyncio.sleep(0.2)
        if not gate.valid(job) or job["state"] != "approved":
            raise HTTPException(409, "Test denied, cancelled or approval expired")
        current = checked_project(pid, n)
        if current.model_dump_json() != Project(**job["config"]).model_dump_json():
            raise HTTPException(409, "Project changed. Request a new approval.")
        job["state"] = "running"
        job["expires"] = time.monotonic() + 30
        while gate.valid(job) and job["state"] == "running":
            if await request.is_disconnected():
                raise HTTPException(409, "Dashboard disconnected")
            await asyncio.sleep(0.1)
        if "saved" not in job:
            raise HTTPException(409, "Agent stopped, disconnected or expired")
        return job["saved"]
    finally:
        if gate.job is job:
            gate.job = None


@app.post("/device/result")
async def synchronize(request: Request, packet: protocol.Submission):
    gate.authenticate(request)
    body = packet.model_dump(exclude={"mac"})
    if not hmac.compare_digest(packet.mac, protocol.signature(body, gate.sync_key)):
        raise HTTPException(403, "Invalid signature")
    if gate.receipt and gate.receipt["mac"] == packet.mac:
        return gate.receipt
    job = gate.job
    if (not job or job["state"] != "running" or job["job"] != packet.job
            or protocol.binding(job) != packet.binding):
        raise HTTPException(409, "Inactive or mismatched job")
    if packet.result is None:
        job["state"] = "failed"
    else:
        config = checked_project(job["pid"], job["samples"])
        if config.model_dump() != job["config"]:
            raise HTTPException(409, "Project changed")
        try:
            result = protocol.rebuild(config, job, packet.result)
        except ValueError:
            raise HTTPException(422, "Inconsistent measurements")
        # Single worker. No await between validating the grant and recording its receipt.
        if not gate.valid(job):
            raise HTTPException(409, "Expired")
        job["saved"] = save_result(config, job["pid"], result)
        job["state"] = "synced"
    gate.receipt = dict(mac=packet.mac, state=job["state"])
    return gate.receipt


async def execute(client, p, n):
    async def checkpoint():
        if stop.is_set():
            raise HTTPException(409, "Cancelled")
    return await engine.execute(client, p, n, checkpoint=checkpoint)


async def run_checked(pid, n, config):
    p = dict(config.model_dump(), id=pid)
    async with lock:
        stop.clear()
        try:
            async with (
                asyncio.timeout(30),
                httpx.AsyncClient(trust_env=False, follow_redirects=False) as client,
            ):
                result = await execute(client, p, n)
        except TimeoutError:
            raise HTTPException(408, "Run exceeded 30 seconds")
        if stop.is_set():
            raise HTTPException(409, "Cancelled")
        return save_result(config, pid, result)


def save_result(config, pid, result):
    signature = hashlib.sha256(
        json.dumps(config.model_dump(exclude={"name"}), sort_keys=True).encode()
    ).hexdigest()
    result["configuration"] = signature
    old = sql(
        "select data from runs where json_extract(data,'$.pid')=:i order by id desc limit 1",
        i=pid,
    )
    if old:
        prev = json.loads(old[0])
        prior = {x["test"]: x["passed"] for x in prev["checks"]}
        result["comparison"] = dict(
            at=prev["at"],
            revision=prev.get("revision"),
            dirty=prev.get("dirty"),
            baseline_samples=len(prev["samples"]),
            same_config=prev.get("configuration") == signature
            if "configuration" in prev
            else None,
            added=[x["test"] for x in result["checks"] if x["test"] not in prior],
            removed=sorted(prior.keys() - {x["test"] for x in result["checks"]}),
            score_delta=round(result["score"] - prev["score"], 1),
            p95_delta=round(result["P95"] - prev["P95"], 2),
            regressions=[
                x["test"]
                for x in result["checks"]
                if prior.get(x["test"]) and not x["passed"]
            ],
            fixed=[
                x["test"]
                for x in result["checks"]
                if prior.get(x["test"]) is False and x["passed"]
            ],
        )
    sql("insert into runs(data) values(:d)", d=json.dumps(result))
    return result


@app.get("/report/{at}/{fmt}")
def report(at: float, fmt: Literal["json", "csv", "pdf"]):
    rows = sql(
        "select data from runs where json_extract(data,'$.at')=:at limit 1", at=at
    )
    r = json.loads(rows[0]) if rows else None
    if not r:
        raise HTTPException(404)
    buf = io.BytesIO()
    if fmt == "pdf":
        c = Canvas(buf)
        y = 800
        import textwrap

        for line in (
            [
                "FAILFORGE / " + r["project"],
                "Approval " + r.get("approval", "direct"),
                "Revision " + (r.get("revision") or "untracked"),
                "Working tree " + str(r.get("changes") or "unknown"),
                "Scenarios " + (", ".join(r.get("scenarios", [])) or "standard suite"),
                f"Environment {r.get('environment', 'local')}   Samples {len(r['samples'])}   Recovery {r.get('recovery')} ms",
                f"Score {r['score']} / 100   Coverage {r['coverage']}%   P95 {r['P95']} ms",
            ]
            + [f"Readiness {item}" for item in r.get("timeline", [])]
            + ([str(r["comparison"])] if "comparison" in r else [])
            + [" | ".join(map(str, x.values())) for x in r["checks"]]
        ):
            for part in textwrap.wrap(line, 82):
                c.drawString(35, y, part)
                y -= 16
                if y < 40:
                    c.showPage()
                    y = 800
        c.save()
        return Response(buf.getvalue(), media_type="application/pdf")
    if fmt == "csv":
        s = io.StringIO()
        meta = {
            "approval": r.get("approval", "direct"),
            "revision": r.get("revision") or "untracked",
            "dirty": r.get("dirty"),
            "previous_dirty": r.get("comparison", {}).get("dirty"),
            "previous_revision": r.get("comparison", {}).get("revision") or "untracked",
            "recovery_ms": r.get("recovery"),
            "scenarios": ",".join(r.get("scenarios", [])),
        }
        w = csv.DictWriter(s, fieldnames=[*r["checks"][0], *meta, "regression"])
        w.writeheader()
        for item in r["checks"]:
            w.writerow(
                {
                    **item,
                    **meta,
                    "regression": item["test"]
                    in r.get("comparison", {}).get("regressions", []),
                }
            )
        return Response(s.getvalue(), media_type="text/csv")
    return r


@app.get("/total")
def total():
    return sql("select count(*) from runs")[0]


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    # Never reflect invalid values or arbitrary field names.
    return JSONResponse(
        {"detail": "Invalid request. Check fields, types and allowed ranges."},
        status_code=422,
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin],
    allow_methods=["GET", "PUT", "POST", "DELETE"],
    allow_headers=["Content-Type", "Authorization"],
    expose_headers=["X-Session-Seconds"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
