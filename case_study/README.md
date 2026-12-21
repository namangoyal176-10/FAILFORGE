# QUANTENGINE reliability study

**FAILFORGE v1.0.0 · Local developer beta**
Target [QUANTENGINE at d3bffd1](https://github.com/namangoyal176-10/QUANTENGINE/tree/d3bffd1727d6ce98c7a5208dc71127f4f176a4dc) · Python 3.13 · SQLite · in-process HTTP via ASGI

## What the score missed

The signed adapter reported **100/100** while a separate database check exposed a readiness problem. When SQLite denied the health query, the service returned a plain 500. A monitor expecting JSON could no longer read its status. Both 500 and 503 correctly signal failure. The improvement is a predictable response that identifies database unavailability.

The [candidate change](health.patch) catches SQLAlchemy errors inside the health handler only. It leaves the normal query in place and returns HTTP 503 with a structured status and no exception text. This is a proposed reliability contract for the study. It has not been applied to the upstream project.

## Measured results

| Check | Original | Isolated patch |
| --- | --- | --- |
| SQLite denied one SELECT | 500 plain text | 503 JSON |
| Healthy responses matching status, field and schema | 60/60 | 60/60 |
| Batch P95 in ms, 20 samples each | 4.62 / 5.36 / 5.37 | 4.69 / 4.58 / 6.18 |
| Two ready probes after adapter fault, ms | 209.36 / 214.98 / 215.93 | 211.26 / 212.76 / 212.01 |
| Anonymous profile → guest creation → profile | 401 → 201 → 200 | 401 → 201 → 200 |
| Same-key paper replay | 3 pairs, 3 fills | 3 pairs, 3 fills |
| Signed checks | 24/24 | 24/24 |

[Recorded output and raw latency samples](measurements.txt) include the first batch’s detailed evidence in each phase. Median batch P95 moved from 5.36 to 4.69 ms. The slowest batch rose to 6.18 ms. All six met the 500 ms budget. Three sequential batches per phase cannot establish a speedup or rule out small regressions. Measurements exclude network transport and concurrent traffic.

**Application behavior.** The guest submitted one-share virtual orders on synthetic candles. Each repeated UUID returned identical JSON and left exactly one matching SQLite fill. Both phases returned healthy responses twice immediately after the database restriction was lifted. Separately, QUANTENGINE’s provider client retried once on each simulated connection failure and read timeout, then raised its controlled unavailability error. The HTTP transport was mocked at the provider boundary. Live provider behavior remains unverified.

**Adapter behavior.** The study bridge maps a dependency exception to 503 and cancels a delayed dependency at an 80 ms deadline with 504. Both paths recorded zero matching fills. This tests a pre-write guard. It does not demonstrate a mid-transaction rollback or native timeout handling by the order endpoint. Recovery timing includes FAILFORGE pacing between probes and measures confirmation of readiness after the injected fault. It cannot predict outage duration in production.

## Reproduce the demonstration

Run from the FAILFORGE root on macOS with Python 3.13, Git and patch. Use a trusted local clone containing the pinned revision. The optional environment keeps scientific libraries out of the normal installation.

```sh
python3.13 -m venv .venv-study
.venv-study/bin/python -m pip install -r case_study/requirements.txt
PYTHON=.venv-study/bin/python ./case_study/demo /absolute/path/to/QUANTENGINE
```

1. The [runner](demo) extracts the pinned Git tree into a private temporary directory. Local edits, credentials and workspace databases are excluded. No service needs to be running.
2. Watch for the baseline database response. The [probe](probe.py) uses SQLite's authorizer to deny SELECT, removes that restriction, discards the affected pool and checks readiness twice. Each phase uses new databases and a fresh pairing key.
3. Inspect the signed FastAPI adapter evidence for dependency failure, cancellation, recovery and duplicate handling. Compare the three latency batches with the results after the temporary patch.
4. Check the exit status. Unexpected responses, failed engine checks or a batch P95 of 500 ms or more stop the demonstration. Temporary files are removed on exit. Save stdout outside the repository to retain your own measurements.

The harness clears inherited application settings, blocks Python socket connections and DNS lookups during testing, and sends requests directly to the ASGI app. It runs trusted code and is not an OS sandbox. No real market feed, broker, payment or public listener participates.
