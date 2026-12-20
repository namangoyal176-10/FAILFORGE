import asyncio, sqlite3
from typing import Literal
from fastapi import FastAPI, Response
from pydantic import BaseModel, Field

app = FastAPI(title="Forge Store • sandbox")
db = sqlite3.connect("store.db", check_same_thread=False)
db.execute("create table if not exists ledger(user,kind,ref)")


class Event(BaseModel):
    user: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    kind: Literal["user", "order", "payment", "subscription"]
    ref: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    abort: bool = False


@app.post("/{mode}/events")
async def record(mode: Literal["broken", "fixed"], event: Event):
    key = (event.user, event.kind, event.ref)

    def count():
        return db.execute(
            "select count(*) from ledger where user=? and kind=? and ref=?", key
        ).fetchone()[0]

    if mode == "broken" or not count():
        db.execute("insert into ledger values(?,?,?)", key)
    if event.abort and mode == "fixed":
        db.rollback()
    else:
        db.commit()
    return {"count": count(), "accepted": not event.abort}


@app.get("/{mode}/health")
async def health(
    mode: Literal["broken", "fixed"],
    fault: Literal[
        "none",
        "database",
        "dependency",
        "offline",
        "slow",
        "timeout",
        "malformed",
        "intermittent",
    ] = "none",
    step: int = 0,
):
    if fault == "database":
        try:
            db.execute("select * from simulated_missing_table")
        except sqlite3.OperationalError:
            return Response(status_code=503 if mode == "fixed" else 500)
    if fault == "dependency":
        return Response(status_code=503 if mode == "fixed" else 502)
    if fault == "offline" or fault == "intermittent" and step % 2 == 0:
        return Response(status_code=503)
    if fault == "malformed" and mode == "broken":
        return Response("{", media_type="application/json")
    await asyncio.sleep({"timeout": 1, "slow": 0.15}.get(fault, 0))
    return {"ok": db.execute("select 1").fetchone()[0] == 1}


from starlette.middleware.trustedhost import TrustedHostMiddleware
from fastapi import Request

app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])


@app.middleware("http")
async def guard(request: Request, call_next):
    if request.method == "POST" and (
        request.headers.get("content-type") != "application/json"
        or int(request.headers.get("content-length", "9999")) > 4096
        or "transfer-encoding" in request.headers
    ):
        return Response(status_code=413)
    return await call_next(request)
