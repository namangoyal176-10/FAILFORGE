# Connect a development application

Use a disposable checkout with synthetic data. The standard HTTP runner works with any local HTTP service. The optional Python adapter adds controlled failures through callbacks in a FastAPI development process. It never stops a real service.

## 1. Try a working example

Stop the existing launcher with Ctrl+C in its terminal. From the FAILFORGE directory run:

```sh
./try-adapter
```

This starts the existing workspace and an isolated checkout fixture on port 18992. Its pairing file is temporary. Open [FAILFORGE](http://127.0.0.1:5173) and sign in as the owner.

1. Choose **Connect**, then **Open projects**.
2. Under **Start from a saved configuration**, choose **Paired checkout example**.
3. Verify that all four scenarios are selected. Click **Register**.
4. Choose **Run suite** in Lab. The fixture uses an in-memory set, no payments and no external services.
5. Repeat the run to see revision, score and P95 differences. Download the report under Evidence. Reuse the saved project on later launches of the example.

Ctrl+C ends the example. Restart with `./start` for normal use. A saved configuration grants no permission after the pairing or allowed routes are removed.

## 2. Start with an ordinary GET contract

Suppose you own a service listening only on 127.0.0.1 port 9000. Its safe GET /health returns HTTP 200 with `{"ok":true}`. Adjust the values for your own test fixture.

```sh
FORGE_ROUTES='GET:9000:/health' FORGE_REPO_9000=/absolute/path/to/checkout ./start
```

In **Projects**, register a blank configuration. Set name, environment, method, port and path. Use status 200, field `ok` and expected JSON `true`. Leave the body null and adapter options off. Run once in Lab. Reuse this project ID after code changes. The optional repository variable must point to a trusted local repository root.

## 3. Pair a FastAPI service

For controlled failure testing, stop the normal launcher first. In the FAILFORGE directory, generate one private pairing for this port. Use a private directory outside both repositories and any served files.

```sh
export FORGE_LINKS="$(mktemp -d)"
.venv/bin/python forge_link.py 9000
printf '%s\n' "$FORGE_LINKS"
```

The command prints a directory path. Never print or commit the key contents. Keep this terminal open. On a second terminal set FORGE_LINKS to that same absolute directory path.

Copy [forge_link.py](forge_link.py) to the development service. See [example_service.py](example_service.py) for executable callbacks. In a **development-only entry point** for the app, use:

```python
import os
from pathlib import Path
from forge_link import mount

# Import your FastAPI app, sandbox factory and async readiness function.
from my_service.testing import app, sandbox, ready

if os.environ.get("FORGE_LINKS"):
    mount(app, port=9000, enabled={"dependency","timeout","recovery","business"},
          sandbox=sandbox, ready=ready, repo=Path(__file__).resolve().parent)
```

Use the repository root for repo. Omit it to leave Git untracked. The service needs Python 3.11+ and FastAPI. Do not mount this route in production.

- `sandbox()` must return a fresh async `checkout(request_id, dependency)` function with isolated state. Invoke **your actual application logic** with a temporary repository and the supplied async dependency in place of the normal client. Return a tuple containing the resulting HTTP status and the actual row count. Never point it at live storage. Clean up resources in a finally block.
- `ready()` must asynchronously return a boolean from your readiness check. Keep it read-only.
- Callbacks must cooperate with cancellation and return within 650 ms. Avoid blocking calls. Each probe gets its own request scope. The duplicate replay intentionally uses the same scope twice.

Launch the service in terminal two from its checkout. Replace the path and module name below.

```sh
export FORGE_LINKS='/absolute/private/directory/printed/above'
python -m uvicorn development:app --host 127.0.0.1 --port 9000 --no-proxy-headers
```

In the first terminal launch FAILFORGE with both routes explicitly authorized.

```sh
FORGE_ROUTES='GET:9000:/health,GET:9000:/__failforge' ./start
```

## 4. Select scenarios and inspect evidence

Edit your GET configuration. Select only capabilities enabled by the app. Save, then run in Lab. The adapter checks the app signature and capabilities before sending the baseline requests.

| Scenario | Controlled input | Assertion |
|---|---|---|
| Dependency failure | Injected client raises ConnectionError | 503 and zero persisted rows |
| Dependency timeout | Injected client waits 250 ms | Application cancels the delayed coroutine before completion, returns 504 and writes zero rows |
| Recovery | After the dependency failure, poll ready up to five times | Two consecutive true results after a verified failure |
| Duplicate request | Replay the same synthetic ID twice | Both calls return 200 or 201 and row count remains one |

Use an application deadline below 250 ms for the timeout scenario. A missing signature, invalid pairing or unsupported scenario aborts the run. A callback exception produces failed evidence. Recovery measures time until the second healthy probe, including request pacing. It does not measure a real infrastructure restart.

## 5. Compare revisions and revoke access

Commit your change, restart the paired app and rerun the same saved project. The app reports the local Git HEAD from its startup. For ordinary HTTP projects the configured checkout is sampled at run time. Neither method proves a deployed binary matches source. Uncommitted edits are not represented by HEAD. Missing Git data appears as Untracked.

Compare the two revision IDs, tests that changed outcome, tests added or removed, configuration differences and sample counts. A changed result merits investigation. It does not establish causality. JSON contains full evidence, PDF includes a summary and CSV has one row per assertion.

To revoke access, stop both processes, remove the approved routes and unset FORGE_LINKS. Remove only the corresponding private port key if retiring the pairing. Restart without the opt-in. Existing reports remain available.

## Common connection errors

- **403** — verify exact method, port, both paths, private directory permissions (0700), key permissions (0600) and enabled scenario names. Legacy FORGE_PORT alone cannot authorize faults.
- **409** — verify the same pairing file on both sides, clocks, callback availability and port ownership. Check for an active suite.
- **Untracked** — verify the configured directory contains .git and at least one commit.
- **Untested** — ordinary baseline runs cover availability and performance only. Select paired scenarios to exercise other categories.
