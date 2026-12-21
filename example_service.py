"""Standalone loopback example. No external I/O or real orders."""

import os
from example_checkout import sandbox
from pathlib import Path
from fastapi import FastAPI
from forge_link import mount, SCENARIOS

app = FastAPI()


@app.get("/health")
async def health():
    return {"ok": True}


async def ready():
    return (await health())["ok"]


if os.getenv("FORGE_LINKS"):
    mount(
        app,
        port=18992,
        enabled=SCENARIOS,
        sandbox=sandbox,
        ready=ready,
        repo=Path(__file__).parent,
    )
