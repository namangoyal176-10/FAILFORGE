# FAILFORGE

A checkout times out and the client retries. Was the customer charged twice? FAILFORGE is a local resilience lab for comparing a defective store with a corrected implementation. It records responses, checks for duplicate writes and tracks recovery after simulated failures.

[Try the browser simulation](https://namangoyal176-10.github.io/FAILFORGE/) · [Run locally](#start-on-macos) · [Inspect the measurements](case_study/measurements.txt) · [Release notes](CHANGELOG.md)

**Local beta v1.2.0-beta.1** · Python, FastAPI, SQLite, React, TypeScript and Vite

## What to look for

Select **Replay** in the browser simulation. Compare the charge counts when a request key is reused. The page illustrates the expected behavior. For measured results, run the bundled Forge Store locally and inspect the assertions in History. Use synthetic data and only development services you own or have explicit permission to test.

## Explore the beta

[Interactive portfolio](https://namangoyal176-10.github.io/FAILFORGE/) · [Download the beta](https://github.com/namangoyal176-10/FAILFORGE/releases/tag/v1.2.0-beta.1) · [Developer feedback](https://github.com/namangoyal176-10/FAILFORGE/issues/new)

[![Watch the 75-second FAILFORGE walkthrough covering a replayed payment and a verified fix](docs/film.png)](https://namangoyal176-10.github.io/FAILFORGE/#watch)

[Watch the walkthrough with transcript](https://namangoyal176-10.github.io/FAILFORGE/#watch) · [Open the MP4](https://namangoyal176-10.github.io/FAILFORGE/failforge-demo.mp4)

The video shows measured results from a synthetic checkout, including duplicate detection, recovery, Git revisions and report downloads. It also covers the beta CI checks and QUANTENGINE study.

The public demo uses illustrative values in the browser. These Chrome captures show the local test lab running synthetic Forge Store comparisons in a disposable workspace.

<a href="docs/desktop.png"><img src="docs/desktop.png" width="76%" alt="Desktop comparison showing resilience scores and baseline latency"></a>
<a href="docs/mobile.png"><img src="docs/mobile.png" width="20%" alt="Mobile test lab showing comparison controls and results"></a>

## QUANTENGINE case study

The adapter suite gave a full score even though denying a SQLite query caused the health endpoint to return a plain HTTP 500. A [candidate patch](case_study/health.patch) in an isolated copy returned structured HTTP 503 JSON instead. The [recorded runs](case_study/measurements.txt) show 60 healthy responses meeting the contract in each phase. This result applies to the study revision and fixture only.

[Review the evidence and reproduce the demonstration](case_study/README.md) using synthetic market data, disposable storage and no provider keys.

## Start on macOS
Use Python 3.13 or 3.14 and Node 22. From the repository directory run the following for a fresh install.

```sh
./install-local
./start
```

The installer creates a local virtual environment, installs the Python dependencies including the framework examples and runs `npm ci`. Both launcher modes require terminal approval. Keep the dashboard on loopback.

## First owner and local recovery

1. Open [FAILFORGE](http://127.0.0.1:5173). An unclaimed workspace displays **Set up your workspace**.
2. In a second terminal in the project directory, run `.venv/bin/python accounts.py --setup-token`. Keep the printed value private.
3. Paste the token into the website. Choose a username and confirm a unique passphrase of 15–128 characters with at least six distinct characters. Create the account and sign in. Owner registration closes immediately.

Use **Change password** in the sidebar to change your own password. If locked out, choose **Forgot password?**, enter your exact username and run `.venv/bin/python accounts.py --recover=USERNAME` from the same directory, replacing USERNAME. Enter that token and a new passphrase on the website. Changing or resetting your password revokes all of your sessions.

Tokens expire in ten minutes. Generating a new token replaces the previous one for that purpose and account. There is no default password. Keep terminal access restricted. To add a read-only viewer, use `.venv/bin/python accounts.py teammate --role viewer`.

Restart with `./start`. Stop with Ctrl+C. Use [the dashboard](http://127.0.0.1:5173) on literal loopback. Sign in, open **Agent**, run `.venv/bin/python agent.py` in the second terminal and enter the pairing code there. Click **Run demo comparison** and approve the broken and fixed suites individually. Lab shows the two latest demo scores. Select one to view evidence, baseline samples and readiness. History lists the latest 100 runs. PDF includes the timeline and comparison, CSV exports assertions and JSON contains the full result. No real transactions occur.

An active tab warns before the session expires. **Stay signed in** explicitly checks the session and renews its idle window within the eight-hour limit. Expired or revoked sessions return to sign-in. Save unsent form edits before expiry.

## Independent local agent · v1.2.0-beta.1

Open **Agent** after signing in and pair a terminal with `.venv/bin/python agent.py`. Approve a saved project once per run and review synchronized reports in **History**. The terminal executes approved tests, checks for cancellation before each request and retries signed result delivery after brief interruptions. Completed measurements are queued locally with AES-GCM encryption. Pair again after a restart to resume delivery within 24 hours of approval. The dashboard verifies results, deduplicates jobs and computes scores locally.

[Setup, permissions and integration](AGENT.md) · [Developer feedback](https://github.com/namangoyal176-10/FAILFORGE/issues/new)

## Architecture
```mermaid
flowchart LR
 UI[React + Vite] --> Gate
 CLI[Python CLI] --> Gate
 Gate[FastAPI 8712 / session and role] --> Store[(SQLite projects, accounts, results)]
 Gate --> Approval[One terminal approval per job]
 Approval --> Limits[Agent / deadline and pacing]
 Limits --> Queue[(Encrypted measurements)]
 Queue --> Receipt[Verify signed delivery]
 Receipt --> Store
 Limits --> Adapter[HTTPX loopback adapter]
 Adapter --> Demo[Demo 8711]
 Adapter --> Local[Approved development route]
 Adapter --> Signed[Signed scenario probes]
 Signed --> Callbacks[Python or Node sandbox and readiness callbacks]
 Demo --> Ledger[(SQLite ledger by mode)]
```

## Connect an application
Read the [step-by-step connection guide](CONNECT.md) or choose **Connect** in the dashboard. Choose FastAPI, Node.js, Express, Django or Flask in the connection wizard. For example, stop the normal launcher, run `./try-adapter express` and choose Express in **Connect**. Django and Flask examples use `requirements-examples.txt`. No external credentials are needed. The fixture is deliberately separate from normal startup.

## Test your own service
Stop the server before changing permitted routes. Only use an isolated development fixture you own. For example, if an existing fixture on port 9000 implements these exact routes, launch with

```sh
FORGE_ROUTES='GET:9000:/health,POST:9000:/test/echo' ./start
```

Under Projects, register the method, port and path. Search by name, method, port or path and filter by environment. The environment is a label. Create separate projects for separate environments. Edit a configuration to reuse it. Deleting a project retains history. The two built-in targets are protected.

An example POST configuration follows. Only the body, headers, schema and expected value inputs take JSON in the form.

```json
{
  "name":"Checkout fixture","environment":"sandbox","method":"POST",
  "port":9000,"path":"/test/echo","status":200,
  "headers":{"X-Test":"checkout"},"body":{"quantity":1},
  "field":"data.0.accepted","expected":true,
  "response_schema":{"type":"object","required":["data"],"properties":{"data":{"type":"array"}}}
}
```

GET, POST, PUT, PATCH and DELETE are supported. Writes require one sample and a matching route. The UI asks before sending. Any write can change fixture data. GET cannot carry a body. Legacy FORGE_PORT allows any validated GET path on one port. Prefer exact routes. The adapter never follows redirects. Headers support Accept, Accept-Language and restricted X- names. Use synthetic data only.

Dot paths traverse objects and zero-based arrays. Leave field empty to disable value checking. Values are JSON scalars with strict type checks. Supported schema keywords are type, properties, required, items, enum and boolean additionalProperties. No references or remote schema loading.

## API and CLI
See [API schemas](http://127.0.0.1:8712/docs) and [store schemas](http://127.0.0.1:8711/docs). POST /login accepts name and password. Send the returned opaque token in Authorization as Bearer on subsequent requests. GET /me reads the session, DELETE /logout revokes it. Use JSON for POST and PUT.

| Operation | Endpoint |
|---|---|
| Read or create configurations | GET or POST /projects |
| Replace or delete a custom configuration | PUT or DELETE /projects/{id} |
| Run a suite with an empty JSON object | POST /agent/run/{id}?n=5 with a paired owner session |
| Cancel between calls | DELETE /active |
| View recent runs and count | GET /runs and /total |
| Export a stored result | GET /report/{at}/{json,csv,pdf} using lowercase format |

Run `.venv/bin/python cli.py 2 10` for ten baseline samples against the corrected store. Use project 1 for defects. The CLI prompts for credentials or accepts FAILFORGE_TOKEN. If your session is unpaired, start the agent in a second terminal and use the private code displayed by the CLI. Approve each request there. Exit 0 means all assertions passed, 1 means a failed assertion and 2 means usage or transport failure.

## What the numbers mean
Weights are availability 25, recovery 25, performance 20, business logic 20 and handling 10. Multiply each by its passing fraction and sum. Untested categories contribute zero. Coverage sums tested weights. Ordinary HTTP checks cover up to 45 points. Selecting all four paired scenarios can cover 100. No score guarantees production safety.

Percentiles use nearest ranks over all baseline calls. Performance requires all baseline contracts to pass and P95 below 500 ms. After a simulated 503, two consecutive healthy probes must succeed within five attempts. Time includes request pacing. Legacy runs used one probe. The store and explicitly paired development adapters simulate faults. The defective version exercises payment and subscription replay, rollback, malformed JSON, database and dependency errors.

Comparisons use the previous completed run of the same project ID. Changed assertions, configuration and machine load can affect results. The trend displays up to ten runs from recent history. Runs include Git HEAD and staged, unstaged and untracked entry counts when available and highlight changes in the contract and sample count. Older runs remain readable.

## v1.3.0-beta.1 · Workspace prototype on main

Run `.venv/bin/python cloud.py` separately and open [the loopback workspace](http://127.0.0.1:8720). Register using a disposable browser profile and synthetic data. Workspace identity is separate from local owner login. The opt-in `share.py` tool sends only individually approved numeric summaries. No remote execution or external hosting is enabled.

[Setup, privacy, architecture and verification](WORKSPACE.md) · The public portfolio still links to the v1.2.0-beta.1 release.

## Development
See [testing instructions](CONTRIBUTING.md) and [security boundaries](SECURITY.md). Future work includes tenant isolation, secure secret injection, independent security review and browser testing on physical devices.
