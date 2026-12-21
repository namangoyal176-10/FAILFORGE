import asyncio, json, time, uuid, os, math, io, csv
from typing import Literal
import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import create_engine, text
import accounts
from adapter import Project, authorize, demo, lookup, missing, Draft202012Validator
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from reportlab.pdfgen.canvas import Canvas

app = FastAPI(title="FAILFORGE")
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
        user = accounts.identify(request)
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


weights = dict(Availability=25, Recovery=25, Performance=20, Business=20, Handling=10)


def score(checks):
    rates = {
        k: sum(group) / len(group)
        if (group := [x["passed"] for x in checks if x["category"] == k])
        else None
        for k in weights
    }
    coverage = sum(weights[k] for k, v in rates.items() if v is not None)
    return (
        rates,
        coverage,
        round(sum(weights[k] * (v or 0) for k, v in rates.items()), 1),
    )


lock = asyncio.Lock()
stop = asyncio.Event()
last = 0


@app.delete("/active")
async def cancel():
    stop.set()
    return {"active": lock.locked()}


@app.post("/run/{pid}")
async def run(pid: int, n: int = 5):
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
        old = sql(
            "select data from runs where json_extract(data,'$.pid')=:i order by id desc limit 1",
            i=pid,
        )
        if old:
            prev = json.loads(old[0])
            prior = {x["test"]: x["passed"] for x in prev["checks"]}
            result["comparison"] = dict(
                at=prev["at"],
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


async def execute(client, p, n):
    checks = []
    timeline = []
    validator = (
        Draft202012Validator(p["response_schema"]) if p.get("response_schema") else None
    )
    schema_hits = 0
    samples = []
    recovery = None
    path = p["path"]

    async def call(query="", event=None):
        global last
        await asyncio.sleep(max(0, last + 0.105 - time.monotonic()))
        if stop.is_set():
            raise HTTPException(409, "Cancelled")
        last = time.monotonic()
        route = path.replace("/health", "/events") if event else path + query
        try:
            async with asyncio.timeout(0.8):
                async with client.stream(
                    "POST" if event else p.get("method", "GET"),
                    f"http://127.0.0.1:{p['port']}" + route,
                    json=event if event else p.get("body"),
                    headers={**p.get("headers", {}), "Accept-Encoding": "identity"},
                ) as r:
                    body = bytearray()
                    async for chunk in r.aiter_raw():
                        if len(body) + len(chunk) > 65536:
                            return "oversize", missing
                        body.extend(chunk)
                    try:
                        data = json.loads(body)
                    except (ValueError, RecursionError):
                        data = missing
                    return r.status_code, data
        except TimeoutError:
            return "timeout", missing
        except httpx.HTTPError:
            return "network", missing

    def check(category, test, passed, evidence, advice):
        checks.append(
            dict(
                category=category,
                test=test,
                passed=bool(passed),
                evidence=evidence,
                severity="Clear"
                if passed
                else "High"
                if category in ("Business", "Recovery", "Availability")
                else "Medium",
                advice="" if passed else advice,
            )
        )

    def matches(code, data):
        return code == p["status"] and (
            not p["field"]
            or (
                lookup(data, p["field"]) is not missing
                and lookup(data, p["field"]) == p["expected"]
                and type(lookup(data, p["field"])) is type(p["expected"])
            )
        )

    good = status_hits = field_hits = 0
    for i in range(n):
        code, data = await call()
        samples.append(round((time.monotonic() - last) * 1000, 2))
        try:
            schema_ok = validator is None or (
                data is not missing and validator.is_valid(data)
            )
        except (RecursionError, ValueError):
            schema_ok = False
        schema_hits += int(schema_ok)
        good += int(matches(code, data) and schema_ok)
        status_hits += int(code == p["status"])
        field_hits += int(matches(p["status"], data))
    check(
        "Availability",
        "HTTP status",
        status_hits == n,
        f"{status_hits}/{n} matched {p['status']}; last {code}",
        "Possible route mismatch. Check listener and status contract.",
    )
    if p["field"]:
        check(
            "Availability",
            "JSON field",
            field_hits == n,
            f"{field_hits}/{n} matched the configured value",
            "Possible schema change. Verify field type and value.",
        )
    if validator:
        check(
            "Availability",
            "Response schema",
            schema_hits == n,
            f"{schema_hits}/{n} valid",
            "Possible contract drift. Compare required fields and types.",
        )
    ordered = sorted(samples)
    stats = {f"P{k}": ordered[math.ceil(n * k / 100) - 1] for k in (50, 95, 99)}
    check(
        "Performance",
        "Baseline under 500 ms at P95",
        good == n and stats["P95"] < 500,
        f"{good}/{n} matched, P95 {stats['P95']} ms",
        "Possible slow handler or invalid response. Trace slow calls and verify schema.",
    )
    if p["port"] == 8711:
        for fault, target in [
            ("database", 503),
            ("dependency", 503),
            ("slow", 200),
            ("timeout", "timeout"),
            ("malformed", 200),
            ("intermittent", 503),
            ("offline", 503),
        ]:
            code, data = await call("?fault=" + fault)
            elapsed = round((time.monotonic() - last) * 1000, 2)
            passed = code == target
            if fault == "slow":
                passed &= (
                    140 <= elapsed < 500
                    and isinstance(data, dict)
                    and data.get("ok") is True
                )
            if fault == "malformed":
                passed &= isinstance(data, dict) and data.get("ok") is True
            if fault == "intermittent":
                next_status, next_data = await call("?fault=intermittent&step=1")
                passed &= (
                    next_status == 200
                    and isinstance(next_data, dict)
                    and next_data.get("ok") is True
                )
            check(
                "Handling",
                "Simulated " + fault,
                passed,
                f"{code} in {elapsed} ms, expected {target}"
                + (" with valid JSON" if target == 200 else ""),
                "Possible missing fault handler. Validate JSON and map unavailable dependencies to 503.",
            )
        start = time.monotonic()
        consecutive = 0
        for attempt in range(5):
            healthy_code, healthy_data = await call()
            ready = (
                healthy_code == 200
                and isinstance(healthy_data, dict)
                and healthy_data.get("ok") is True
            )
            elapsed = round((time.monotonic() - start) * 1000, 2)
            timeline.append(dict(ms=elapsed, status=healthy_code, ready=ready))
            consecutive = consecutive + 1 if ready else 0
            if consecutive == 2:
                if code == 503:
                    recovery = elapsed
                break
        check(
            "Recovery",
            "Healthy after outage",
            recovery is not None,
            f"Probe including pacing: {recovery} ms",
            "Possible stale failure state. Check reset and readiness.",
        )
        user = uuid.uuid4().hex
        for kind in ["user", "payment", "subscription", "order"]:
            event = dict(user=user, kind=kind, ref="checkout", abort=kind == "order")
            expected = int(kind != "order")
            valid = True
            for _ in range(2 if kind in ("payment", "subscription") else 1):
                code, data = await call(event=event)
                if not isinstance(data, dict):
                    data = {}
                valid &= (
                    code == 200
                    and type(data.get("count")) is int
                    and data["count"] == expected
                    and data.get("accepted") is bool(expected)
                )
            check(
                "Business",
                {"order": "Rollback", "user": "Create user"}.get(
                    kind, "Replay " + kind
                ),
                valid,
                f"HTTP {code}, rows {data.get('count') if type(data.get('count')) is int else 'unknown'} / expected {expected}",
                "Possible missing atomicity. Roll back aborted writes and enforce unique request keys.",
            )
    rates, coverage, total = score(checks)
    return dict(
        project=p["name"],
        environment=p.get("environment", "local"),
        method=p.get("method", "GET"),
        timeline=timeline,
        pid=p["id"],
        at=time.time(),
        score=total,
        coverage=coverage,
        rates=rates,
        checks=checks,
        samples=samples,
        errors=n - good,
        average=round(sum(samples) / n, 2),
        recovery=recovery,
        **stats,
    )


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
        w = csv.DictWriter(s, fieldnames=r["checks"][0])
        w.writeheader()
        w.writerows(r["checks"])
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
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
