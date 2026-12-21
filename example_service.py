"""Standalone loopback example. No external I/O or real orders."""

import asyncio, os
from pathlib import Path
from fastapi import FastAPI
from forge_link import mount, SCENARIOS

app = FastAPI()


@app.get("/health")
async def health():
    return {"ok": True}


async def ready():
    return (await health())["ok"]


def sandbox():
    orders = set()

    async def checkout(request_id, dependency):
        try:
            await asyncio.wait_for(dependency(), timeout=0.08)
        except TimeoutError:
            return 504, len(orders)
        except ConnectionError:
            return 503, len(orders)
        orders.add(request_id)
        return 200, len(orders)

    return checkout


if os.getenv("FORGE_LINKS"):
    mount(
        app,
        port=18992,
        enabled=SCENARIOS,
        sandbox=sandbox,
        ready=ready,
        repo=Path(__file__).parent,
    )
