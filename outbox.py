"""Bounded, encrypted, restart-safe outbox. This module cannot execute tests."""
import os
import sqlite3
import time
from contextlib import closing, contextmanager

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import protocol
import vault

LIMIT = 64


@contextmanager
def connect():
    path = vault.private_file("outbox.db")
    os.close(os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600))
    with closing(sqlite3.connect(path, timeout=2)) as db:
        db.execute("pragma trusted_schema=off")
        db.execute("pragma synchronous=full")
        db.execute("create table if not exists packets(job text primary key, sealed blob, state text, created real)")
        with db:
            yield db


def aad(job):
    return b"FAILFORGE/outbox/v1:" + job.encode("ascii")


def put(packet):
    job = packet["job"]
    nonce = os.urandom(12)
    sealed = nonce + AESGCM(vault.key("agent.key")).encrypt(
        nonce, protocol.canonical(packet), aad(job))
    with connect() as db:
        db.execute("begin immediate")
        if db.execute("select count(*) from packets where state='pending'").fetchone()[0] >= LIMIT:
            raise ValueError("Queue full")
        db.execute("insert into packets values(?,?,'pending',?)", (job, sealed, time.time()))


def status():
    with connect() as db:
        return dict(db.execute("select state,count(*) from packets group by state"))


def mark(job, state):
    with connect() as db:
        db.execute("""update packets set state=?, sealed=case when ?='synced' then null else sealed end
                      where job=? and state='pending'""", (state, state, job))


def pending():
    with connect() as db:
        rows = db.execute("""select job,sealed from packets where state='pending'
                             order by created limit ?""", (LIMIT,)).fetchall()
    if not rows:
        return
    cipher = AESGCM(vault.key("agent.key"))
    for job, blob in rows:
        try:
            raw = cipher.decrypt(blob[:12], blob[12:], aad(job))
            packet = protocol.Submission.model_validate_json(raw)
            if packet.job != job or packet.result is None:
                raise ValueError("Wrong result")
        except (InvalidTag, ValueError, TypeError):
            mark(job, "blocked")
            continue
        yield packet.model_dump()
