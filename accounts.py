"""Local account administration and opaque, process-local sessions."""

import asyncio, getpass, hashlib, os, re, secrets, sqlite3, time
from collections import deque
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException
from pydantic import BaseModel, Field, SecretStr

os.umask(0o077)
hasher = PasswordHasher(memory_cost=32768, time_cost=3, parallelism=1)
dummy = hasher.hash(secrets.token_urlsafe())
sessions = {}
attempts = deque()
auth_lock = asyncio.Lock()


def database():
    db = sqlite3.connect("forge.db")
    db.execute(
        "create table if not exists accounts(name text primary key, digest text, role text)"
    )
    return db


def provision(name, password, role="owner"):
    if (
        not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name)
        or role not in ("owner", "viewer")
        or not 12 <= len(password) <= 128
        or not password.strip()
    ):
        raise ValueError("Use a simple username and 12–128 character password.")
    with database() as db:
        db.execute(
            "insert into accounts values(?,?,?)", (name, hasher.hash(password), role)
        )


class Login(BaseModel, extra="forbid"):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    password: SecretStr = Field(min_length=12, max_length=128)


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def identify(request):
    value = request.headers.get("authorization", "")
    key = digest(value[7:] if value.startswith("Bearer ") else "")
    item = sessions.get(key)
    now = time.monotonic()
    if not item or now >= min(item["until"], item["idle"]):
        sessions.pop(key, None)
        return None
    item["idle"] = now + 1800
    request.state.key = key
    return item


async def login(data: Login):
    async with auth_lock:
        now = time.monotonic()
        while attempts and attempts[0] < now - 60:
            attempts.popleft()
        if len(attempts) >= 8:
            raise HTTPException(429, "Too many attempts. Try again in one minute.")
        with database() as db:
            row = db.execute(
                "select digest,role from accounts where name=?", (data.name,)
            ).fetchone()
        try:
            await asyncio.to_thread(
                hasher.verify,
                row[0] if row else dummy,
                data.password.get_secret_value(),
            )
        except VerificationError:
            attempts.append(now)
            raise HTTPException(401, "Invalid credentials")
        if not row:
            raise HTTPException(401)
        token = secrets.token_urlsafe(32)
        for key, item in list(sessions.items()):
            if min(item["until"], item["idle"]) <= now:
                sessions.pop(key, None)
        if len(sessions) >= 64:
            sessions.pop(next(iter(sessions)))
        sessions[digest(token)] = dict(
            name=data.name, role=row[1], until=now + 28800, idle=now + 1800
        )
        return dict(token=token, name=data.name, role=row[1])


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--role", choices=["owner", "viewer"], default="owner")
    args = parser.parse_args()
    password = getpass.getpass("New password (12–128 characters): ")
    if password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords differ")
    try:
        provision(args.name, password, args.role)
    except sqlite3.IntegrityError:
        raise SystemExit("Account already exists")
    except ValueError as error:
        raise SystemExit(str(error))
