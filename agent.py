"""Interactive local approval agent. Fixed loopback destination, no command interface."""

import getpass
import hashlib
from pathlib import Path
import json
import select
import sys
import time
import httpx

import asyncio
from fastapi import HTTPException
from adapter import Project, authorize
import engine
import protocol
import outbox
import sqlite3

BASE = "http://127.0.0.1:8712"


def pair(client, code):
    marker = Path(".approval-" + hashlib.sha256(code.encode()).hexdigest() + ".key")
    marker.touch(mode=0o600, exist_ok=False)
    try:
        return client.post(
            "/device/pair", json={}, headers={"Authorization": "Bearer " + code}
        )
    finally:
        marker.unlink(missing_ok=True)


def exchange(client, path="/device", payload=None):
    # Only polling and resubmitting the identical signed envelope are safe to retry.
    for attempt in range(4):
        try:
            response = (client.get(path, timeout=1.5) if payload is None else
                        client.post(path, json=payload, timeout=1.5))
            if response.status_code < 500 or attempt == 3:
                return response.raise_for_status().json()
        except httpx.TransportError:
            if attempt == 3:
                raise
        print("Connection interrupted. Reconnecting…", flush=True)
        time.sleep(0.25 * 2**attempt)


def deliver(client, packet):
    try:
        receipt = exchange(client, "/device/result", packet)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code not in (409, 422):
            raise
        outbox.mark(packet["job"], "blocked")
        return "blocked"
    if receipt != {"mac": packet["mac"], "state": "synced"}:
        raise ValueError("Invalid delivery receipt")
    outbox.mark(packet["job"], "synced")
    return "synced"


def flush(client):
    for packet in outbox.pending():
        print("Recovered delivery:", deliver(client, packet), flush=True)


def heartbeat(client):
    stats = outbox.status()
    for name in ("pending", "blocked"):
        client.headers["X-Forge-" + name] = str(stats.get(name, 0))
    return exchange(client)


class Cancelled(Exception):
    pass


async def run_job(client, job, project, key):
    async def checkpoint():
        status = await asyncio.to_thread(exchange, client)
        if status.get("active") != job["job"]:
            raise Cancelled

    try:
        # Wait for dashboard revalidation following the one-shot decision.
        for _ in range(20):
            try:
                await checkpoint()
                break
            except Cancelled:
                await asyncio.sleep(0.05)
        else:
            return "grant closed"
        try:
            authorize(project)
            async with (
                asyncio.timeout(30),
                httpx.AsyncClient(trust_env=False, follow_redirects=False) as target,
            ):
                measured = await engine.execute(
                    target, dict(project.model_dump(), id=job["pid"]),
                    job["samples"], checkpoint=checkpoint,
                )
            payload = protocol.packet(job, measured, key)
        except (TimeoutError, HTTPException, ValueError, OSError):
            payload = protocol.packet(job, None, key)
        if payload["result"] is not None:
            outbox.put(payload)
            try:
                return await asyncio.to_thread(deliver, client, payload)
            except httpx.TransportError:
                return "queued for delivery"
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code < 500:
                    raise
                return "queued for delivery"
        receipt = await asyncio.to_thread(exchange, client, "/device/result", payload)
        if receipt["mac"] != payload["mac"]:
            raise ValueError("Mismatched receipt")
        return receipt["state"]
    except Cancelled:
        return "cancelled"
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 409:
            return "grant closed"
        raise


def listen(client, code, terminal):
    reply = pair(client, code)
    client.headers["Authorization"] = (
        "Bearer " + reply.raise_for_status().json()["token"]
    )
    key = bytes.fromhex(reply.json()["sync_key"])
    print(
        "Connected. Ctrl+C to disconnect. Review each request before approving.",
        flush=True,
    )
    current = None
    try:
        while True:
            try:
                flush(client)
                pending = heartbeat(client)["pending"]
            except (httpx.TransportError, httpx.HTTPStatusError) as exc:
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code < 500:
                    raise
                print("Offline. Waiting for dashboard. No test will restart.", flush=True)
                time.sleep(2)
                continue
            if not pending:
                if current:
                    print("Request closed.", flush=True)
                current = None
                time.sleep(1)
                continue
            if outbox.status().get("pending", 0) >= outbox.LIMIT:
                raise ValueError("Delivery queue full")
            pending = protocol.Grant.model_validate(pending).model_dump()
            project = Project.model_validate(pending["config"])
            job = pending["job"]
            count = pending["samples"]
            try:
                authorize(project)
                if project.method != "GET" and count != 1:
                    raise ValueError
            except (HTTPException, ValueError):
                client.post("/device", json={"action": "deny", "job": job}).raise_for_status()
                print("Denied by local policy. Check the agent environment.", flush=True)
                continue
            command = "approve " + job[:6]
            if job != current:
                current = job
                print(
                    f"\n{project.name} [{project.environment}] • {project.method} 127.0.0.1:{project.port}{project.path}"
                )
                print("Baseline requests:", int(pending["samples"]))
                if project.port == 8711:
                    print(
                        "Includes simulated faults, recovery and synthetic checkout writes."
                    )
                print("Scenarios:", ", ".join(project.scenarios) or "standard")
                if project.headers or project.body is not None:
                    print(
                        "Review locally:",
                        json.dumps([project.headers, project.body], ensure_ascii=True),
                    )
                print(f"Type {command} to run once. Anything else denies.", flush=True)
            if not select.select([terminal], [], [], 1)[0]:
                continue
            answer = terminal.readline()
            if not answer:
                return
            action = "approve" if answer.strip() == command else "deny"
            result = client.post("/device", json={"action": action, "job": job})
            if result.status_code == 409:
                print("Request expired.", flush=True)
            else:
                state = result.raise_for_status().json()["state"]
                print(state, flush=True)
                if action == "approve" and state == "approved":
                    print(asyncio.run(run_job(client, pending, project, key)), flush=True)
            current = None
    finally:
        client.delete("/device")


def main():
    if not sys.stdin.isatty():
        raise SystemExit("Use an interactive terminal.")
    try:
        with httpx.Client(
            base_url=BASE, trust_env=False, follow_redirects=False, timeout=4
        ) as client:
            listen(
                client,
                getpass.getpass("Paste the one-time dashboard code: ").strip(),
                sys.stdin,
            )
    except (
        KeyboardInterrupt,
        EOFError,
        OSError,
        sqlite3.Error,
        httpx.HTTPError,
        ValueError,
        KeyError,
    ):
        raise SystemExit(
            "Disconnected. Check the service and pair with a fresh code if needed."
        )


if __name__ == "__main__":
    main()
