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

Both `./start` and `./start --agent` require approval. The isolated `./verify` harness exercises the legacy direct engine against disposable fixtures and separately tests the approval path. Never run production targets through this tool.

This design assumes a trusted local OS account and loopback service. It does not defend against another process with the same user's filesystem access. There is no remote transport, tenant isolation, remote execution or cloud synchronization. The dashboard waits for completion. Refresh History if you leave the page during a run.

[Send developer feedback](https://github.com/namangoyal176-10/FAILFORGE/issues/new) with synthetic reproduction steps only. Omit keys, reports, account data and private project details.


## Offline recovery

The terminal polls once per second while idle. A four-second delay flags a stale heartbeat. Brief network errors and server errors trigger up to three retries with increasing delays. Only polls and identical result packets retry. A lost approval response requires a fresh approval. A 403 ends the session.

Before each target request the agent confirms the active job. Cancel or revoke stops subsequent requests. An already dispatched write cannot be undone. A failed run saves no report. If the last acknowledgement is lost, check History before requesting another run.

The terminal saves a completed result before its first delivery attempt. Leave the agent running during a brief network interruption. On disconnect or restart, sign in as the same owner, generate a new code and pair again in the original checkout. Delivery resumes automatically. Open History to confirm a single report per job. Recovered reports use receipt time for the history timeline and include approval time in JSON.

A delivery authorization lasts 24 hours from approval. It can only deliver measurements for the original project configuration. It cannot start or repeat a test. Project changes, explicit cancellation, revocation or expiry can block delivery. Revoke access closes every open authorization, including when the agent is offline. A heartbeat timeout ends the connection but leaves valid deliveries recoverable. If a result is blocked, check the terminal, History, clock and project settings before considering a fresh test. Avoid repeating a write whose outcome is uncertain.

### Data and key handling

- The agent encrypts each packet with AES-256-GCM, a random 96-bit nonce and the job ID as associated data. The local SQLite queue holds at most 64 pending results. Acknowledged payloads are cleared, while status metadata and blocked ciphertext remain. There is no background purge.
- The dashboard derives per-pair HMAC keys from its workspace secret and a random salt. It validates the original signature and job binding under a fresh authenticated session. The same SQLite transaction commits a unique report and receipt. A duplicate with the same signature receives its previous acknowledgement.
- Keep the owner-only `.failforge/` directory private. Never upload it, the database, or backups. Keys are separate 0600 files. Bearer tokens, owner passwords, request configurations and response bodies are excluded from the outbox. Installed reports in forge.db remain local SQLite data without application-level encryption. Use disk encryption and protect the OS account. A process that can read both keys and data is inside the trust boundary.
- A crash before local commit, lost keys, full disk or a broken filesystem can prevent recovery. Only completed measurements can be retried. Old packets never restore execution privileges.

### Future dashboard boundary

The versioned result envelope and delivery receipt separate the local runner from the report store. A future remote service would need authenticated encrypted transport, tenant isolation, independent device identity and explicit data-sharing consent. There is no remote endpoint, cloud upload or background daemon here. The API trusts the paired agent to measure honestly.
