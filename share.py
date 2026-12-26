"""Outbound sharing companion. No execution, polling for work, or report backfill."""
import getpass
import hashlib
import json
import re
import select
import sqlite3
import sys
import time
from contextlib import closing

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

BASE = "http://127.0.0.1:8720"


def preview(row_id, pid):
    if type(row_id) is not int or not 1 <= row_id < 2**63:
        raise ValueError
    with closing(sqlite3.connect("file:forge.db?mode=ro", uri=True)) as db:
        db.execute("pragma trusted_schema=off")
        row = db.execute("""select r.data from runs r join deliveries d
            on d.job=json_extract(r.data,'$.job_id') where r.id=? and d.state='synced'
            and d.mac is not null""", (row_id,)).fetchone()
    if not row:
        raise ValueError
    report = json.loads(row[0])
    if (report.get("approval") != "local terminal" or report.get("execution") != "agent"
            or not re.fullmatch("[0-9a-f]{32}",report["job_id"])):
        raise ValueError
    ref = hashlib.sha256((pid + ":" + report["job_id"]).encode()).hexdigest()
    def number(value, high):
        if type(value) not in (int,float) or not 0 <= value <= high:
            raise ValueError
        return round(float(value),2)
    summary = dict(score=number(report["score"],100), p95=number(report["P95"],30000),
        samples=len(report["samples"]), errors=report["errors"],
        checks=len(report["checks"]), passed=sum(c["passed"] is True for c in report["checks"]),
        recovery=None if report["recovery"] is None else number(report["recovery"],30000))
    if (type(summary["errors"]) is not int or not 0 <= summary["errors"] <= summary["samples"]
            or not 1 <= summary["samples"] <= 100 or not 1 <= summary["checks"] <= 18):
        raise ValueError
    return ref, summary


class Sender:
    def __init__(self, client, code):
        self.client = client
        self.key = Ed25519PrivateKey.generate()
        self.seq = 0
        self.destination = client.post("/pair", json={
            "code": code, "pub": self.key.public_key().public_bytes_raw().hex()
        }).raise_for_status().json()

    def envelope(self, ref=None, summary=None):
        self.seq += 1
        payload = dict(device=self.destination["device"], seq=self.seq,
                       stamp=int(time.time()), ref=ref, summary=summary)
        raw = json.dumps(payload, sort_keys=True, separators=(",",":"), allow_nan=False)
        return dict(payload, signature=self.key.sign(b"FAILFORGE/share/v1:" + raw.encode()).hex())

    def send(self, ref=None, summary=None):
        self.client.post("/ingest",json=self.envelope(ref,summary)).raise_for_status()


def offer(sender, row_id, prompt=input):
    target = sender.destination
    ref, summary = preview(row_id,target["pid"])
    print("Destination:", json.dumps([target["workspace"],target["project"],target["pid"]]))
    print("Summary:", json.dumps(summary), "Private project-scoped reference:", ref)
    phrase = "share " + ref[:8]
    if prompt("Type " + phrase + " to send once, or Enter to decline: ").strip() != phrase:
        return False
    sender.send(ref, summary)
    return True


def listen(sender):
    print("Paired for up to one hour. Heartbeat every 10s. No automatic report sharing.")
    print("Type list to see local row IDs, an ID to preview, or quit.",flush=True)
    while True:
        sender.send()
        if not select.select([sys.stdin], [], [], 10)[0]:
            continue
        line = sys.stdin.readline().strip()
        if not line or line == "quit":
            return
        try:
            if line == "list":
                with closing(sqlite3.connect("file:forge.db?mode=ro",uri=True)) as db:
                    rows = db.execute("""select r.id, json_extract(r.data,'$.at'), json_extract(r.data,'$.pid')
                        from runs r join deliveries d on d.job=json_extract(r.data,'$.job_id')
                        where d.state='synced' and d.mac is not null order by r.id desc limit 10""").fetchall()
                    for rid, at, pid in rows:
                        print("Local row",rid,"· project",int(pid),"·",time.ctime(float(at)))
                    if not rows:
                        print("No approved results yet. Run a local test first.")
                continue
            print("Shared." if offer(sender,int(line)) else "Declined.")
        except (ValueError,KeyError,TypeError,sqlite3.Error):
            print("Choose an approved, synchronized local agent result from this checkout.")


if __name__ == "__main__":
    if not sys.stdin.isatty():
        raise SystemExit("Use a private terminal.")
    try:
        with httpx.Client(base_url=BASE,trust_env=False,follow_redirects=False,timeout=4) as client:
            listen(Sender(client,getpass.getpass("Workspace pairing code: ").strip()))
    except (KeyboardInterrupt,EOFError,httpx.HTTPError,ValueError,KeyError,OSError):
        raise SystemExit("Sharing stopped. Check access and pair again if needed.")
