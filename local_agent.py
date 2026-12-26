import vault
"""Single-worker approval gate. No sockets, subprocesses or persistent secrets."""

import hashlib
from pathlib import Path
import secrets
import time
import os
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field

import accounts

DEVICE_PATH = "/device"
clock = time.monotonic


def digest(value):
    return hashlib.sha256(value.encode()).digest()


class Decision(BaseModel, extra="forbid"):
    job: str = Field(pattern="^[0-9a-f]{32}$")
    action: Literal["approve", "deny"]


class Gate:
    def __init__(self):
        self.required = not (os.getenv("FORGE_QA_DIRECT") == "1" and os.getenv("QA_PASSWORD")) or os.getenv("FORGE_REQUIRE_AGENT") == "1"
        self.reset()

    def reset(self):
        self.owner = self.ticket = self.device = self.job = None
        self.deadline = self.seen = 0
        self.sync_key = self.salt = None
        self.pending = self.blocked = 0

    def refresh(self):
        now = clock()
        user = accounts.sessions.get(self.owner)
        if (
            not user
            or user["role"] != "owner"
            or now >= min(self.deadline, user["idle"], user["until"])
            or (self.device and now - self.seen >= 12)
        ):
            self.reset()
        elif self.job and now >= self.job["expires"]:
            self.job = None

    def issue(self, key):
        self.refresh()
        if self.device or (self.ticket and self.owner != key):
            raise HTTPException(409, "Revoke the existing connection first")
        self.reset()
        self.owner = key
        code = secrets.token_urlsafe(24)
        self.ticket = digest(code)
        self.deadline = clock() + 120
        return {"code": code}

    def status(self, key):
        self.refresh()
        return dict(
            connected=bool(self.device),
            queued=self.pending, blocked=self.blocked,
            pairing=bool(self.ticket),
            mine=self.owner == key,
            required=self.required,
            age=int(clock() - self.seen) if self.device else None,
            state=self.job["state"] if self.job else "idle",
        )

    def queue(self, key, pid, config, n):
        self.refresh()
        if not self.device or self.owner != key:
            raise HTTPException(403, "Pair this owner session first")
        if self.job:
            raise HTTPException(409, "An approval or run is already active")
        self.job = dict(
            job=secrets.token_hex(16),
            pid=pid,
            samples=n,
            config=config.model_dump(),
            expires=clock() + 60,
            state="pending",
        )
        return self.job

    def valid(self, job):
        self.refresh()
        return self.job is job and job["state"] != "denied"

    def authenticate(self, request, pairing=False):
        self.refresh()
        expected = self.ticket if pairing else self.device
        header = request.headers.get("authorization", "")
        if (
            not expected
            or not header.startswith("Bearer ")
            or not secrets.compare_digest(expected, digest(header[7:]))
        ):
            raise HTTPException(403, "Pairing expired or disconnected")

    async def pair(self, request: Request):
        self.authenticate(request, True)
        # A dashboard credential alone cannot prove access to the local workspace.
        marker = Path(".approval-" + self.ticket.hex() + ".key")
        try:
            info = marker.lstat()
            if (
                not marker.is_file()
                or marker.is_symlink()
                or info.st_uid != os.getuid()
                or info.st_mode & 0o077
                or info.st_size
            ):
                raise OSError
        except OSError:
            raise HTTPException(403, "Start the agent from the local workspace")
        token = secrets.token_urlsafe(32)
        self.ticket = None
        self.device = digest(token)
        self.required = True
        self.seen = clock()
        self.deadline = self.seen + 3600
        self.salt = secrets.token_bytes(32)
        self.sync_key = vault.signing_key(self.salt)
        return {"token": token, "sync_key": self.sync_key.hex()}

    async def poll(self, request: Request):
        self.authenticate(request)
        self.seen = clock()
        for name in ("pending", "blocked"):
            value = request.headers.get("x-forge-" + name, "0")
            if value.isascii() and value.isdigit() and len(value) <= 9:
                setattr(self, name, int(value))
        if not self.job or self.job["state"] != "pending":
            active = self.job and self.job["state"] == "running"
            return {"pending": None, "active": self.job["job"] if active else None}
        return {
            "pending": {k: self.job[k] for k in ("job", "pid", "samples", "config")}
        }

    async def decide(self, request: Request, decision: Decision):
        self.authenticate(request)
        if (
            not self.job
            or self.job["state"] != "pending"
            or self.job["job"] != decision.job
        ):
            raise HTTPException(409, "Approval no longer pending")
        self.job["state"] = "approved" if decision.action == "approve" else "denied"
        return {"state": self.job["state"]}

    async def disconnect(self, request: Request):
        self.authenticate(request)
        self.reset()
        return {"connected": False}
