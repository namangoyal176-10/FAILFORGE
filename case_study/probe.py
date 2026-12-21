"""Run only via demo. No listening sockets, live workspace or provider credentials."""

import asyncio
import json
import os
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch
from uuid import UUID


def offline(event, args):
    if event in {"socket.connect", "socket.getaddrinfo"}:
        raise RuntimeError("Network disabled during case study")


async def run(source, phase):
    sys.addaudithook(offline)
    sys.path[:0] = [
        str(Path(__file__).resolve().parents[1]),
        str(source),
        str(source / "apps/api"),
    ]
    assert phase in ("before", "after") and not any((source / phase).iterdir())
    os.chdir(source / phase)
    port = 18999
    os.environ.update(
        QUANTENGINE_DATABASE_URL="sqlite:///paper.db",
        FORGE_LINKS=str(Path.cwd()),
        FORGE_ROUTES=f"GET:{port}:/health,GET:{port}:/__failforge",
    )
    import api
    import forge_link
    import httpx
    from engines import upstox
    from sqlalchemy import event, select, func
    from quantengine.db import engine, Base, Fill
    from quantengine.main import create_app

    Base.metadata.create_all(engine)
    app = create_app(engine)
    forge_link.pair(port)
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(
        transport=transport, base_url=f"http://127.0.0.1:{port}"
    ) as client:

        async def ready():
            res = await client.get("/health")
            return res.status_code == 200 and res.json() == dict(
                status="ok", database="sqlite", paper="synthetic"
            )

        assert await ready()
        assert (await client.get("/auth/me")).status_code == 401
        header = {"X-Quantengine-Request": "1"}
        assert (await client.post("/auth/demo", headers=header)).status_code == 201
        assert (await client.get("/auth/me")).status_code == 200

        denied = []

        def policy(op, *_):
            if op == sqlite3.SQLITE_SELECT:
                denied.append(op)
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        def deny_select(conn, *_):
            conn.set_authorizer(policy)

        engine.dispose()
        event.listen(engine.pool, "checkout", deny_select)
        fault = await client.get("/health")
        event.remove(engine.pool, "checkout", deny_select)
        engine.dispose()
        assert denied == [sqlite3.SQLITE_SELECT]
        print(phase, "database fault", fault.status_code, fault.text[:100], flush=True)
        assert fault.status_code == (500 if phase == "before" else 503)
        if phase == "after":
            assert fault.json() == dict(
                status="unavailable", database="unavailable", paper="synthetic"
            )
        else:
            assert fault.text == "Internal Server Error"
        assert await ready() and await ready()

        for failure in (httpx.ConnectError, httpx.ReadTimeout):
            with patch.object(httpx, "get", side_effect=failure("simulated")) as get:
                try:
                    upstox._data("fixture", "fixture")
                except LookupError as exc:
                    assert "unavailable" in str(exc) and get.call_count == 2
                else:
                    raise AssertionError("Missing provider error")

        def rows(key):
            with engine.connect() as conn:
                return conn.scalar(
                    select(func.count())
                    .select_from(Fill)
                    .where(Fill.key == str(UUID(key)))
                )

        replies = {}

        async def checkout(key, dependency):
            try:
                await asyncio.wait_for(dependency(), 0.08)
            except ConnectionError:
                return 503, rows(key)
            except TimeoutError:
                return 504, rows(key)
            order = dict(key=key, symbol="RELIANCE", side="buy", shares=1)
            response = await client.post("/paper/orders", headers=header, json=order)
            assert response.status_code == 200
            assert replies.setdefault(key, response.json()) == response.json()
            return response.status_code, rows(key)

        forge_link.mount(
            app,
            port=port,
            enabled=forge_link.SCENARIOS,
            sandbox=lambda: checkout,
            ready=ready,
        )
        project = api.Project(
            name="QuantEngine",
            port=port,
            path="/health",
            field="status",
            expected="ok",
            response_schema={
                "type": "object",
                "required": ["database", "paper"],
                "properties": {
                    "database": {"enum": ["sqlite"]},
                    "paper": {"enum": ["synthetic"]},
                },
            },
            scenarios=list(forge_link.SCENARIOS),
        )
        pid = await api.add(project)
        for i in range(3):
            result = await api.execute(client, dict(project.model_dump(), id=pid), 20)
            print(
                json.dumps(
                    {
                        k: result[k]
                        for k in (
                            "score",
                            "errors",
                            "average",
                            "P95",
                            "recovery",
                            "samples",
                        )
                    }
                )
            )
            if i == 0:
                print(json.dumps([c["evidence"] for c in result["checks"]]))
            assert (
                all(c["passed"] for c in result["checks"])
                and result["P95"] < 500
                and not result["errors"]
            )
        assert len(replies) == 3
    engine.dispose()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    asyncio.run(run(Path(sys.argv[1]).resolve(), sys.argv[2]))
