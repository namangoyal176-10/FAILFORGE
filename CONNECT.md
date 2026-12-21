# Connect a development application

Use disposable data and bind every process to 127.0.0.1. The ordinary HTTP runner works with any local HTTP service. Controlled faults require explicit application callbacks.

## 1. Try the connection wizard

From the FAILFORGE checkout, install the normal dependencies. Express is included with npm ci. For Django and Flask, also run `uv pip install -r requirements-examples.txt` with the project virtual environment, or use its pip equivalent.

Stop the normal launcher first. Run one example at a time. Each command starts the workspace, creates a temporary private pairing and approves exactly the example health and probe routes.

| Framework | Command | Port | Source |
|---|---|---:|---|
| FastAPI | `./try-adapter fastapi` | 18992 | [FastAPI service](example_service.py) |
| Node.js HTTP | `./try-adapter node` | 18993 | [Node example](example-node.mjs) |
| Express | `./try-adapter express` | 18994 | [Express example](example-node.mjs) |
| Django | `./try-adapter django` | 18995 | [Django service](example_web.py) |
| Flask | `./try-adapter flask` | 18996 | [Flask service](example_web.py) |

1. Sign in as owner at [FAILFORGE](http://127.0.0.1:5173). Open **Connect**.
2. Select the framework you started and **Bundled example**. Choose **Continue** to see the launch instructions. If the example is running, continue to review.
3. Choose **Prepare configuration**. Check the port, path and four scenarios. Give this project a distinct name and register it.
4. In Lab choose **Run suite**. Check status, schema, fault evidence, duplicate count and readiness timeline. The example checkout uses memory only.
5. Run again to compare revisions, score and latency. Download JSON for full evidence. Reuse the saved project when you restart the example.

Ctrl+C ends the example. Restart with `./start` for normal use. A saved project alone grants no access.

## 2. Start with an ordinary GET contract

Suppose you own a service listening only on 127.0.0.1 port 9000. Its safe GET /health returns HTTP 200 with `{"ok":true}`. Adjust the values for your own test fixture.

```sh
FORGE_ROUTES='GET:9000:/health' FORGE_REPO_9000=/absolute/path/to/checkout ./start
```

In **Projects**, register a blank configuration. Set name, environment, method, port and path. Use status 200, field `ok` and expected JSON `true`. Leave the body null and adapter options off. Run once in Lab. Reuse this project ID after code changes. The optional repository variable must point to a trusted local repository root.

## 3. Pair an existing development service

For controlled failure testing, stop the normal launcher first. In the FAILFORGE directory, generate one private pairing for this port. Use a private directory outside both repositories and any served files.

```sh
export FORGE_LINKS="$(mktemp -d)"
.venv/bin/python forge_link.py 9000
printf '%s\n' "$FORGE_LINKS"
```

The command prints a directory path. Never print or commit the key contents. Keep this terminal open. On a second terminal set FORGE_LINKS to that same absolute directory path.

In the second terminal set `export FORGE_LINKS='/absolute/path/printed/above'`. Use the same user account. Do not put the directory in either repository or a static file root.

### Python 3.11 or later

Copy [forge_link.py](forge_link.py) into the application. It imports the selected web framework only when mounted. Provide your own async callbacks using [example_checkout.py](example_checkout.py) as a pattern. Define these options in a **development-only** entry point.

```python
from pathlib import Path
from my_service.testing import sandbox, ready

options = dict(port=9000, enabled={"dependency", "timeout", "recovery", "business"},
               sandbox=sandbox, ready=ready, repo=Path(__file__).resolve().parent)
```

Use just one of the following integrations. Supply the existing app instance for FastAPI or Flask. In Django use a development URL configuration.

```python
# FastAPI
from forge_link import mount
mount(app, **options)

# Flask, before the first request
from forge_link import mount_flask
mount_flask(app, **options)

# Django, in the development URL configuration
from forge_link import django_route
urlpatterns.append(django_route(**options))
```

The factory `sandbox()` returns a fresh async `checkout(request_id, dependency)` callable. Await the dependency with a deadline below 250 ms, handle ConnectionError and TimeoutError, and return (HTTP status, actual persisted row count). Use a disposable transaction or in-memory repository. The readiness callback returns a boolean. For Django use async-safe database access or sync_to_async. The Flask bridge runs these callbacks in a request-local event loop.

### Node.js 22 or Express

Copy [forge-link.mjs](forge-link.mjs) to the project. The module uses Node built-ins. Use the [JavaScript checkout example](example-node.mjs) for the callback contract.

```js
import { createProbe, mountExpress, scenarios } from "./forge-link.mjs"
import { sandbox, ready } from "./my-test-fixture.mjs"
const options = { port: 9000, enabled: scenarios, sandbox, ready, repo: process.cwd() }

// Express, before catch-all routes
mountExpress(app, options)

// Alternatively, in a native Node HTTP server, create once at startup
const probe = createProbe(options)
// Inside your existing request listener
// if (req.url === "/__failforge") return probe(req, res)
```

Use one routing approach. The sandbox factory returns an async function receiving (requestId, dependency, signal). Return [status, rowCount]. Pass an AbortSignal with a deadline below 250 ms to dependency. Handle DEMO_UNAVAILABLE and cancellation separately. Honor the outer signal on all work. Implement ready(signal) to return a boolean. The adapter rejects additional requests while an outstanding callback is still running.

### Start both processes

Run only a trusted development entry point with a single worker. Bind the app to 127.0.0.1 port 9000 without a proxy. Keep all callbacks below 650 ms and clean up disposable state on cancellation. Never mount a fault handler in production. No app repository path is accepted from a browser.

Back in the first terminal approve both exact routes.

```sh
FORGE_ROUTES='GET:9000:/health,GET:9000:/__failforge' ./start
```

Open **Connect**, choose the framework and **My development app**, set port 9000 and review the contract. The wizard prepares fields and never runs shell commands. If your health path differs, change it both in the allowlist and in Projects.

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

Commit your change, restart the paired app and rerun the same saved project. The app reports the local Git HEAD from its startup. For ordinary HTTP projects the configured checkout is sampled at run time. Neither method proves a deployed binary matches source. A separate snapshot reports staged, unstaged and untracked Git entries. One file can have both staged and unstaged edits. Git may group an untracked directory as one entry. Filenames and diffs are excluded. Restart paired services to refresh the snapshot. A dirty checkout can produce different behavior under the same commit. Missing Git data appears as Untracked.

Compare the two revision IDs, tests that changed outcome, tests added or removed, configuration differences and sample counts. A changed result merits investigation. It does not establish causality. JSON contains full evidence, PDF includes a summary and CSV has one row per assertion.

To revoke access, stop both processes, remove the approved routes and unset FORGE_LINKS. Remove only the corresponding private port key if retiring the pairing. Restart without the opt-in. Existing reports remain available.

## Common connection errors

- **403** — verify exact method, port, both paths, private directory permissions (0700), key permissions (0600) and enabled scenario names. Legacy FORGE_PORT alone cannot authorize faults.
- **409** — verify the same pairing file on both sides, clocks, callback availability and port ownership. Check for an active suite.
- **Untracked** — verify the configured directory contains .git and at least one commit.
- **Untested** — ordinary baseline runs cover availability and performance only. Select paired scenarios to exercise other categories.
