"""Opt-in development adapter. Copy this file into a local FastAPI app."""

import asyncio
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import time

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

PATH = "/__failforge"
SCENARIOS = ("dependency", "timeout", "recovery", "business")


def keyfile(port):
    folder = Path(os.environ["FORGE_LINKS"])
    if (
        not folder.is_absolute()
        or folder.is_symlink()
        or not 1024 <= port <= 65535
        or port in (8711, 8712, 5173)
    ):
        raise ValueError("Use an absolute private directory and a development port")
    st = folder.stat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError("Use an owner-only directory (0700)")
    return folder / f"{port}.key"


def pair(port):
    path = keyfile(port)
    with os.fdopen(
        os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
    ) as f:
        f.write(secrets.token_bytes(32))


def key(port):
    with os.fdopen(
        os.open(keyfile(port), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        st = os.fstat(f.fileno())
        if (
            not stat.S_ISREG(st.st_mode)
            or st.st_uid != os.getuid()
            or st.st_mode & 0o077
            or st.st_size != 32
        ):
            raise ValueError("Invalid pairing file")
        return f.read(32)


def revision(folder):
    """Read HEAD only from an explicitly configured checkout, never user HTTP input."""
    if not folder or not (Path(folder) / ".git").exists():
        return None
    try:
        ref = subprocess.run(
            ["git", "rev-parse", "--verify", "HEAD"],
            cwd=folder,
            env={
                "PATH": os.environ.get("PATH", os.defpath),
                "GIT_OPTIONAL_LOCKS": "0",
                "GIT_NO_LAZY_FETCH": "1",
            },
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=1,
            check=True,
            text=True,
        ).stdout.strip()
        if re.fullmatch(r"[0-9a-f]{40}([0-9a-f]{24})?", ref):
            return ref
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def sign(secret, *parts):
    return hmac.new(
        secret,
        json.dumps(parts, sort_keys=True, separators=(",", ":")).encode(),
        hashlib.sha256,
    ).hexdigest()


def challenge(secret, port, action):
    nonce = secrets.token_hex(16)
    stamp = str(int(time.time()))
    return {
        "X-Forge-Action": action,
        "X-Forge-Nonce": nonce,
        "X-Forge-Time": stamp,
        "X-Forge-Mac": sign(secret, "request", port, action, nonce, stamp),
    }


def verified(secret, port, headers, data):
    if not isinstance(data, dict) or not isinstance(data.get("result"), dict):
        return False
    mac = data.get("mac")
    return (
        isinstance(mac, str)
        and mac.isascii()
        and hmac.compare_digest(
            mac,
            sign(
                secret,
                "response",
                port,
                headers["X-Forge-Action"],
                headers["X-Forge-Nonce"],
                data["result"],
            ),
        )
    )


def mount(app, *, port, enabled, sandbox, ready, repo=None):
    """sandbox() creates fresh async checkout(key, dependency) -> (HTTP status, row count)."""
    secret = key(port)
    enabled = set(enabled)
    if not enabled or not enabled.issubset(SCENARIOS):
        raise ValueError("Select known scenarios")
    commit = revision(repo)
    used = {}
    gate = asyncio.Lock()

    @app.get(PATH, include_in_schema=False)
    async def probe(request: Request):
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or request.headers.get("host") != f"127.0.0.1:{port}"
            or "origin" in request.headers
        ):
            raise HTTPException(403)
        action, nonce, stamp, mac = [
            request.headers.get("x-forge-" + k, "")
            for k in ("action", "nonce", "time", "mac")
        ]
        now = time.time()
        if (
            not re.fullmatch("[0-9a-f]{32}", nonce)
            or not re.fullmatch("[0-9]{10}", stamp)
            or abs(now - int(stamp)) > 10
            or not mac.isascii()
            or not hmac.compare_digest(
                mac, sign(secret, "request", port, action, nonce, stamp)
            )
        ):
            raise HTTPException(403)
        for ident, expires in list(used.items()):
            if expires < now:
                del used[ident]
        if nonce in used or len(used) >= 256 or gate.locked():
            raise HTTPException(409)
        used[nonce] = now + 22
        if action != "hello" and action not in enabled:
            raise HTTPException(403)
        async with gate:
            try:
                async with asyncio.timeout(0.65):
                    result = await exercise(action)
            except Exception:
                result = {"error": "callback failed"}
        return JSONResponse(
            {
                "result": result,
                "mac": sign(secret, "response", port, action, nonce, result),
            },
            headers={"Cache-Control": "no-store"},
        )

    async def exercise(action):
        if action == "hello":
            return {"enabled": sorted(enabled), "revision": commit}
        if action == "recovery":
            return {"ready": await ready() is True}
        checkout = sandbox()
        request_id = secrets.token_hex(16)
        invoked = False
        cancelled = False

        async def dependency():
            nonlocal invoked, cancelled
            invoked = True
            if action == "dependency":
                raise ConnectionError("synthetic dependency failure")
            if action == "timeout":
                try:
                    await asyncio.sleep(0.25)
                except asyncio.CancelledError:
                    cancelled = True
                    raise
            return True

        status, count = await checkout(request_id, dependency)
        if type(status) != int or type(count) != int:
            raise ValueError()
        if action == "business":
            second, after = await checkout(request_id, dependency)
            if type(second) != int or type(after) != int:
                raise ValueError()
            return dict(
                status=status, count=count, second=second, after=after, invoked=invoked
            )
        return dict(status=status, count=count, invoked=invoked, cancelled=cancelled)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Pair one loopback development port")
    parser.add_argument("port", type=int)
    try:
        pair(parser.parse_args().port)
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f"Pairing failed: {error}")
    print("Local pairing created. Keep the key private.")
