import asyncio, json, time, uuid, os, math, io, csv
from typing import Literal
import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from sqlalchemy import create_engine, text
from pydantic import BaseModel, Field
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from reportlab.pdfgen.canvas import Canvas

app = FastAPI(title="FAILFORGE")
origin = "http://127.0.0.1:5173"
app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])


@app.middleware("http")
async def guard(request: Request, call_next):
    if (
        request.headers.get("origin", origin) != origin
        or request.headers.get("sec-fetch-site") == "cross-site"
    ):
        return Response(status_code=403)
    if request.method == "POST":
        if (
            request.headers.get("content-type") != "application/json"
            or int(request.headers.get("content-length", "9999")) > 4096
            or "transfer-encoding" in request.headers
        ):
            return Response(status_code=413)
    return await call_next(request)


db = create_engine("sqlite:///forge.db")


def sql(query, **params):
    with db.begin() as conn:
        result = conn.execute(text(query), params)
        return result.scalars().all() if result.returns_rows else []


sql(
    "create table if not exists projects(id integer primary key autoincrement, data text)"
)
sql("create table if not exists runs(id integer primary key, data text)")
ports = {8711}
if os.getenv("FORGE_PORT"):
    ports.add(int(os.environ["FORGE_PORT"]))


class Project(BaseModel, extra="forbid", str_strip_whitespace=True):
    name: str = Field(pattern=r"^[A-Za-z0-9 _-]{1,32}$")
    port: int = Field(ge=1024, le=65535)
    path: str = Field(pattern=r"^/[a-zA-Z0-9_/-]{0,90}$")
    status: int = Field(default=200, ge=100, le=599)
    field: str = Field(default="ok", pattern=r"^[a-zA-Z0-9_]{0,32}$")
    expected: bool | int = Field(default=True, union_mode="smart")


demo = ["/broken/health", "/fixed/health"]


@app.post("/projects")
async def add(p: Project):
    if (
        p.port not in ports
        or p.path.startswith("//")
        or p.port == 8711
        and p.path not in demo
    ):
        raise HTTPException(403, "Target outside allowlist")
    return sql(
        "insert into projects(data) values(:d) returning id", d=p.model_dump_json()
    )[0]


@app.get("/projects")
def projects():
    with db.connect() as c:
        return [
            dict(json.loads(d), id=i)
            for i, d in c.execute(text("select id,data from projects"))
        ]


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
    rows = sql("select data from projects where id=:pid", pid=pid)
    p = dict(json.loads(rows[0]), id=pid) if rows else None
    if not p or p["port"] not in ports:
        raise HTTPException(403, "Register target first")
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
        sql("insert into runs(data) values(:d)", d=json.dumps(result))
        return result


async def execute(client, p, n):
    checks = []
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
                    "POST" if event else "GET",
                    f"http://127.0.0.1:{p['port']}" + route,
                    json=event,
                    headers={"Accept-Encoding": "identity"},
                ) as r:
                    body = bytearray()
                    async for chunk in r.aiter_raw():
                        if len(body) + len(chunk) > 65536:
                            return "oversize", {}
                        body.extend(chunk)
                    try:
                        data = json.loads(body)
                    except (ValueError, RecursionError):
                        data = None
                    return r.status_code, data if isinstance(data, dict) else {}
        except TimeoutError:
            return "timeout", {}
        except httpx.HTTPError:
            return "network", {}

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
            or json.dumps(data.get(p["field"])) == json.dumps(p["expected"])
        )

    good = status_hits = field_hits = 0
    for i in range(n):
        code, data = await call()
        samples.append(round((time.monotonic() - last) * 1000, 2))
        good += int(matches(code, data))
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
                passed &= 140 <= elapsed < 500 and data.get("ok") is True
            if fault == "malformed":
                passed &= data.get("ok") is True
            if fault == "intermittent":
                passed &= (await call("?fault=intermittent&step=1")) == (
                    200,
                    {"ok": True},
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
        healthy_code, healthy_data = await call()
        restored = healthy_code == 200 and healthy_data.get("ok") is True
        if restored and code == 503:
            recovery = round((time.monotonic() - start) * 1000, 2)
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
    r = next((x for x in history() if x["at"] == at), None)
    if not r:
        raise HTTPException(404)
    buf = io.BytesIO()
    if fmt == "pdf":
        c = Canvas(buf)
        y = 800
        import textwrap

        for line in [
            "FAILFORGE / " + r["project"],
            f"Score {r['score']} / 100   Coverage {r['coverage']}%   P95 {r['P95']} ms",
        ] + [" | ".join(map(str, x.values())) for x in r["checks"]]:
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
