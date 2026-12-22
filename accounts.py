"""Local account administration and opaque, process-local sessions."""

import asyncio, getpass, hashlib, os, re, secrets, sqlite3, time
from collections import deque
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import HTTPException, Request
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
    db.execute(
        "create table if not exists tickets(purpose text, name text, ticket blob, expires integer, primary key(purpose,name))"
    )
    return db


def provision(name, password, role="viewer"):
    if (
        not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name)
        or role != "viewer"
        or not 12 <= len(password) <= 128
        or not password.strip()
    ):
        raise ValueError("Use a simple username and 12–128 character password.")
    with database() as db:
        db.execute("begin immediate")

        db.execute(
            "insert into accounts values(?,?,?)", (name, hasher.hash(password), role)
        )


class Login(BaseModel, extra="forbid"):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    password: SecretStr = Field(min_length=12, max_length=128)


def digest(token):
    return hashlib.sha256(token.encode()).digest()


def identify(request, renew=True):
    value = request.headers.get("authorization", "")
    key = digest(value[7:] if value.startswith("Bearer ") else "")
    item = sessions.get(key)
    now = time.monotonic()
    if not item or now >= min(item["until"], item["idle"]):
        sessions.pop(key, None)
        return None
    if renew:
        item["idle"] = now + 1800
    request.state.key = key
    return item


async def login(data: Login):
    async with auth_lock:
        now = time.monotonic()
        throttle(now)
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


def throttle(now):
    while attempts and attempts[0] < now - 60:
        attempts.popleft()
    if len(attempts) >= 8:
        raise HTTPException(429, "Too many attempts. Try again in one minute.")


def has_owner(db):
    return (
        db.execute("select 1 from accounts where role='owner' limit 1").fetchone()
        is not None
    )


def status():
    with database() as db:
        return {"setup": not has_owner(db)}


def issue(purpose, name=""):
    with database() as db:
        db.execute("begin immediate")
        if purpose == "setup":
            if has_owner(db):
                raise ValueError("Owner registration is closed.")
            name = ""
        elif (
            purpose != "recover"
            or not db.execute("select 1 from accounts where name=?", (name,)).fetchone()
        ):
            raise ValueError("No such local account.")
        token = secrets.token_urlsafe(32)
        db.execute(
            "insert or replace into tickets values(?,?,?,?)",
            (purpose, name, digest(token), int(time.time()) + 600),
        )
        return token


class Password(BaseModel, extra="forbid"):
    password: SecretStr = Field(max_length=128)
    confirm: SecretStr = Field(max_length=128)


class Redeem(Password):
    name: str = Field(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    token: SecretStr = Field(max_length=128)


class Change(Password):
    current: SecretStr = Field(max_length=128)


def validated(data, name):
    value = data.password.get_secret_value()
    if value != data.confirm.get_secret_value():
        raise HTTPException(422, "Passwords do not match.")
    normalized = value.strip().casefold()
    if (
        len(value.strip()) < 15
        or len(set(normalized)) < 6
        or normalized == name.casefold()
        or re.fullmatch(
            r"(password|qwerty|letmein|failforge|123456|abcdef)[0-9!@#$%&*._-]*",
            normalized,
        )
        or normalized in "0123456789" * 13
        or normalized in "abcdefghijklmnopqrstuvwxyz" * 5
    ):
        raise HTTPException(
            422,
            "Choose a less predictable passphrase of 15–128 characters with at least six distinct characters.",
        )
    return value


def revoke(name):
    for key, item in list(sessions.items()):
        if item["name"] == name:
            sessions.pop(key, None)


def check_ticket(db, purpose, data):
    if purpose == "setup" and has_owner(db):
        raise HTTPException(409, "Owner registration is closed. Sign in instead.")
    name = "" if purpose == "setup" else data.name
    row = db.execute(
        "select ticket,expires from tickets where purpose=? and name=?", (purpose, name)
    ).fetchone()
    if (
        not row
        or row[1] <= time.time()
        or not secrets.compare_digest(
            row[0], digest(data.token.get_secret_value().strip())
        )
    ):
        attempts.append(time.monotonic())
        raise HTTPException(
            403,
            "Invalid or expired token. Generate a new local token and check the username.",
        )


async def redeem(purpose, data):
    async with auth_lock:
        throttle(time.monotonic())
        with database() as db:
            check_ticket(db, purpose, data)
        value = validated(data, data.name)
        encoded = await asyncio.to_thread(hasher.hash, value)
        with database() as db:
            db.execute("begin immediate")
            check_ticket(db, purpose, data)
            if purpose == "setup":
                try:
                    db.execute(
                        "insert into accounts values(?,?,'owner')", (data.name, encoded)
                    )
                except sqlite3.IntegrityError:
                    raise HTTPException(409, "Username already in use.")
                db.execute("delete from tickets where purpose='setup'")
            else:
                db.execute(
                    "update accounts set digest=? where name=?", (encoded, data.name)
                )
                db.execute(
                    "delete from tickets where purpose='recover' and name=?",
                    (data.name,),
                )
        revoke(data.name)
        return {"ok": True}


async def setup(data: Redeem):
    return await redeem("setup", data)


async def recover(data: Redeem):
    return await redeem("recover", data)


async def change(request: Request, data: Change):
    async with auth_lock:
        throttle(time.monotonic())
        user = identify(request)
        if not user:
            raise HTTPException(401, "Sign in again.")
        name = user["name"]
        value = validated(data, name)
        with database() as db:
            previous = db.execute(
                "select digest from accounts where name=?", (name,)
            ).fetchone()[0]
        current = data.current.get_secret_value()
        try:
            await asyncio.to_thread(hasher.verify, previous, current)
        except VerificationError:
            attempts.append(time.monotonic())
            raise HTTPException(403, "Current password is incorrect.")
        if current == value:
            raise HTTPException(422, "Choose a different password.")
        encoded = await asyncio.to_thread(hasher.hash, value)
        if not identify(request):
            raise HTTPException(401, "Sign in again.")
        with database() as db:
            db.execute("update accounts set digest=? where name=?", (encoded, name))
            db.execute(
                "delete from tickets where purpose='recover' and name=?", (name,)
            )
        revoke(name)
        return {"ok": True}


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("name", nargs="?")
    parser.add_argument("--role", choices=["viewer"], default="viewer")
    parser.add_argument("--setup-token", action="store_true")
    parser.add_argument("--recover", metavar="USERNAME")
    args = parser.parse_args()
    try:
        if args.setup_token or args.recover:
            print(
                issue("setup") if args.setup_token else issue("recover", args.recover)
            )
        elif args.name:
            if status()["setup"]:
                raise ValueError("Create the owner on the website first.")
            password = getpass.getpass("New viewer password: ")
            confirm = getpass.getpass("Confirm password: ")
            provision(
                args.name,
                validated(Password(password=password, confirm=confirm), args.name),
                "viewer",
            )
        else:
            parser.print_help()
    except sqlite3.IntegrityError:
        raise SystemExit("Account already exists")
    except HTTPException as error:
        raise SystemExit(error.detail)
    except ValueError as exc:
        raise SystemExit(
            str(exc) if type(exc) is ValueError else "Check the password length."
        )
