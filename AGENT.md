# Terminal approval for a local workspace

The dashboard and agent are designed for one trusted developer on one Mac. The static portfolio has no pairing or execution capability. Do not publish the local ports, use a remote dashboard, or connect a production service.

## First run

1. Install Python 3.13 or 3.14, Git and Node 22. From the repository root run `./install-local` for a fresh checkout. It creates a virtual environment if needed and installs the locked app packages and optional Flask and Django examples. It replaces the contents of node_modules. Stop the launcher before installing dependencies.
2. Run `./start --agent`. This requires terminal approval from startup. Use one API worker. Open [the loopback dashboard](http://127.0.0.1:5173).
3. Existing owners sign in normally. In a new workspace only, run `.venv/bin/python accounts.py --setup-token` in another terminal and complete registration on the website. The registration token and agent pairing code have separate purposes.
4. Select **Agent**. Start `.venv/bin/python agent.py` in a second terminal from the same directory. Select **Generate pairing code** and paste it at the hidden terminal prompt within two minutes. Never paste a code in a shell command, issue, screenshot or chat. The connection should show **Connected**.
5. Choose **Forge Store fixed**, set two baseline requests and select **Request approval**. Read the terminal summary. Enter the exact approval phrase within 60 seconds. Any other line denies that job. Synthetic store suites also send failure probes and virtual checkout writes. Run **Forge Store broken** separately to compare the evidence.
6. The dashboard opens the saved result. **History** lists approved runs. Open an entry to inspect its Git state, checks and readiness timeline. Use PDF, CSV or JSON under **Evidence** to save a report locally.
7. Use **Cancel request** to stop a pending or active job. **Revoke access**, terminal Ctrl+C, session expiry, sign-out or password reset invalidate pairing. An already dispatched request can finish. Cancellation cannot undo an external write.

## Connect a development application

Use **Projects** to create, edit or remove saved scenarios. **Connect** explains each framework's callback contract. Follow the [integration guide](CONNECT.md) for route authorization and the signed adapter. For a simple read-only check of an isolated app you own, stop the launcher, then run the following.

```sh
# Dashboard terminal
FORGE_ROUTES='GET:9000:/health' ./start --agent
# Agent terminal in the same checkout
FORGE_ROUTES='GET:9000:/health' .venv/bin/python agent.py
```

Register a project for GET on port 9000 at `/health` with the expected field from your app. Do not enable fault scenarios without a separately paired adapter. Agent approval cannot add a route to the allowlist. Review custom headers and bodies privately in the terminal. Use synthetic values only. Test one write at a time.

## Trust boundaries

```mermaid
sequenceDiagram
    participant UI as Local owner dashboard
    participant API as Local FastAPI service
    participant Agent as Terminal approval agent
    participant App as Authorized loopback fixture
    UI->>API: Create single-use ticket
    Agent->>API: Redeem ticket with same-workspace proof
    UI->>API: Request saved project and sample count
    Agent->>API: Poll for pending request
    API-->>Agent: Immutable request snapshot
    Agent->>API: Approve or deny that job once
    API->>API: Recheck configuration, session and allowlist
    API-->>Agent: Confirm active grant on each poll
    Agent->>App: Execute bounded suite under local policy
    Agent->>API: Submit signed measurements
    API->>API: Validate grant and compute score
    API->>API: Store result and comparison in SQLite
    API-->>Agent: Acknowledge identical submissions once stored
    API-->>UI: Return saved result
```

The terminal opens no port and polls the fixed loopback API. Pairing uses a random ticket and a short-lived empty owner-only marker in the checkout. The API keeps digests in memory and rejects browser-originated device calls. The device has no dashboard privileges, command interface or report upload route. One device and one request can be active at a time. The terminal runs the shared Python engine in its own process. It uses a separate loopback HTTP client for targets, without dashboard credentials. The dashboard alone saves history. Set the same local allowlist (FORGE_ROUTES or FORGE_PORT), adapter key locations and optional FORGE_REPO_<port> in both terminals. A route missing from the agent's policy is denied. No third-party service receives data.

Device access ends after one hour, twelve seconds without a heartbeat or loss of the originating session, whichever comes first. Monitoring does not renew the dashboard idle timer. Generate a fresh code after disconnection. A changed project requires a new approval. Existing limits include 1–100 baseline samples, a single sample for writes, request pacing and a 30-second execution deadline after approval.

Plain `./start` retains the existing direct owner workflow until the first successful pairing. Pairing locks direct runs including the legacy CLI until the API restarts. Revocation keeps this lock in place. Use `./start --agent` on every launch to require approval even before pairing.

This design assumes a trusted local OS account and loopback service. It does not defend against another process with the same user's filesystem access. There is no remote transport, tenant isolation, background offline queue or cloud synchronization. The dashboard waits for completion. Refresh History if you leave the page during a run.

[Send developer feedback](https://github.com/namangoyal176-10/FAILFORGE/issues/new) with synthetic reproduction steps only. Omit keys, reports, account data and private project details.


## v1.1.0-beta.1 protocol

The terminal polls once per second while idle. A four-second delay flags a stale heartbeat. Brief network errors and server errors trigger up to three retries with increasing delays. Only polls and identical result packets retry. A lost approval response requires a fresh approval. A 403 ends the session.

Before each target request the agent confirms the active job. Cancel or revoke stops subsequent requests. An already dispatched write cannot be undone. A failed run saves no report. If the last acknowledgement is lost, check History before requesting another run.

The v1 envelope binds measurements to the random job, project snapshot and sample count with HMAC-SHA256 under a per-pair memory-only key. The API validates measurement ranges and expected checks, derives percentiles and scores, and acknowledges the last identical packet without a second insert. Expired grants cannot be resumed. Restart requires pairing again. No database migration or offline spool is required. The protocol trusts the paired agent to measure honestly. Loopback traffic is unencrypted and unsuitable for remote use.
