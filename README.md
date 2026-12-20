# FAILFORGE

Break your software before your customers do.

Naman Goyal • Local resilience lab for HTTP services

## Install and run
Use Node 22 and Python 3.14. From the checkout run the following once.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci
./start
```

Restart with `./start`. Stop with Ctrl+C. Reserve ports 5173, 8712 and 8711.
Open [Home](http://127.0.0.1:5173) and choose Run demo comparison. In Lab select either score to inspect evidence. History reopens the latest 100 runs. Export checks as PDF or CSV and full measurements as JSON.

## Architecture
```mermaid
flowchart LR
 UI[React + Recharts] --> API[FastAPI 8712]
 CLI --> API
 API --> SQLAlchemy --> SQLite
 API --> HTTPX --> Store[Demo 8711]
 HTTPX --> Local[Registered GET]
 Store --> Ledger[(store.db)]
```

## API and examples
See [engine schemas](http://127.0.0.1:8712/docs) and [store schemas](http://127.0.0.1:8711/docs).
Run `.venv/bin/python cli.py 2 10` for ten baseline requests against the corrected store. Exit 1 indicates failed checks. Exit 2 indicates usage or transport errors. Project 1 demonstrates defects.

Start with `FORGE_PORT=9000 ./start` to allow a service you own. Register in Projects or POST /projects with this JSON.

```json
{"name":"Inventory","port":9000,"path":"/health","status":200,"field":"ok","expected":true}
```

POST /run/3?n=5 with JSON {} using the returned ID. DELETE /active requests cancellation between calls. GET /runs returns newest first. GET /report/{at}/json accepts the run timestamp and also supports pdf and csv.

## Interpretation
Availability 25, recovery 25, performance 20, business logic 20 and handling 10. Multiply each weight by its passing fraction and sum. Untested categories contribute zero. Coverage sums tested weights. No score guarantees production safety.

Latency uses nearest ranks across baseline calls including errors. Performance requires every baseline assertion and P95 below 500 ms. Recovery measures the first healthy probe after simulated interruption including pacing. Timeout checks verify harness behavior. Only the store supports faults. The fixed path avoids malformed output. The demo uses a simple ledger for simulated users, orders, payments and subscriptions. Modes partition the ledger by mode and tests generate unique user IDs. Older ledger rows retain a legacy marker.

## Roadmap
Add project editing, nested assertions, repeated recovery probes and browser regression tests. Before commercial hosting, separate a local runner from an authenticated dashboard, isolate tenants, enforce quotas, encrypt stored reports and review retention. Pilot with opt-in teams before introducing billing.
