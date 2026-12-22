"""Interactive local approval agent. Fixed loopback destination, no command interface."""

import getpass
import hashlib
from pathlib import Path
import json
import select
import sys
import time
import httpx

from adapter import Project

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


def listen(client, code, terminal):
    reply = pair(client, code)
    client.headers["Authorization"] = (
        "Bearer " + reply.raise_for_status().json()["token"]
    )
    print(
        "Connected. Ctrl+C to disconnect. Review each request before approving.",
        flush=True,
    )
    current = None
    try:
        while True:
            pending = client.get("/device").raise_for_status().json()["pending"]
            if not pending:
                if current:
                    print("Request closed.", flush=True)
                current = None
                time.sleep(1)
                continue
            project = Project.model_validate(pending["config"])
            job = pending["job"]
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
                print(result.raise_for_status().json()["state"], flush=True)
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
        httpx.HTTPError,
        ValueError,
        KeyError,
    ):
        raise SystemExit(
            "Disconnected. Check the service and pair with a fresh code if needed."
        )


if __name__ == "__main__":
    main()
