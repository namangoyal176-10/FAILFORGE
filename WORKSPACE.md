# FAILFORGE workspace prototype • v1.3.0-beta.1

This is an isolated browser and service prototype on one trusted machine. Use synthetic data. The public portfolio and released v1.2 application remain separate. There is no public dashboard deployment.

## First run

1. In a development checkout with the v1.2 Python requirements installed, start `.venv/bin/python cloud.py`. Python 3.14 was selected for Actions. No cloud account or API key is needed.
2. Open **http://127.0.0.1:8720** in a modern browser. Use a non-sensitive username and a unique local passphrase of at least 14 characters. Select **Create account**. Use the same browser profile for future sign-ins. This identity is separate from the test engine account.
3. In **Projects**, create a synthetic project label, read the disclosure and enable summary sharing. Each workspace belongs to one identity. Only labels, consent and archive status are managed here. Target settings stay in the local application.
4. Keep running approved synthetic tests locally with `./start --agent`, the dashboard on port 5173 and `.venv/bin/python agent.py`. No workspace action can execute a test. Have at least one approved result recorded by v1.2 or later.
5. Choose **Pair agent**. From another private terminal in the same local checkout run `.venv/bin/python share.py`. Paste the single-use code at the hidden prompt within two minutes. Never share this code. Use `list` to see recent local row numbers. Type one number, check the destination and summary, then type the displayed phrase to approve exactly one upload. Press Enter to decline. Type `quit` to disconnect.
6. View **History** and **Overview**. Charts and means use the latest 100 reports across the workspace. The trend shows up to 12 in receipt order. Each project has a mean score and count. Refresh manually or wait ten seconds. The sharing companion is a separate process from the local execution agent. Health reflects the companion only.
7. In **Access**, revoke a device or another session. A heartbeat normally arrives every ten seconds. Waiting at the explicit confirmation prompt can delay it. Devices expire within an hour. Sign-out ends only the current session. Turn off sharing or archive a project to invalidate all its devices and outstanding codes. Reports remain visible to the owner.

## Trust boundaries

```mermaid
flowchart LR
  Browser[Browser signing key] -->|one-time proof| Service[Workspace API 8720]
  Service -->|owner scoped queries| Store[(Separate workspace SQLite)]
  Local[Local terminal approval] --> Runner[Local test engine]
  Runner --> LocalDB[(Local history)]
  LocalDB -->|read only| Sender[Sharing companion]
  Sender -->|approved signed summary or heartbeat| Service
```

- The browser generates a P-256 key. Its private component is encrypted in browser storage using AES-GCM and a passphrase-derived key with a random salt. The server stores the public key and verifies a fresh single-use challenge. It never receives the passphrase or private key. Session bearer values stay in page memory, with only digests on the service. Reloading requires signing in again. Idle timeout is 30 minutes and absolute lifetime is eight hours. Automatic monitoring does not extend sessions.
- Pairing codes are opaque, project-bound and stored as digests. A new code supersedes the last unused one. Each companion generates an ephemeral Ed25519 signing key. The API derives ownership and project from the enrolled public key, verifies sequence and freshness, and rejects unknown fields. A unique project-scoped reference prevents duplicate reports. Scores are agent-reported, without independent attestation.
- Sent fields are score, P95, sample count, error count, recovery duration or null, total checks and passed checks. Transport metadata includes an opaque project-scoped reference, device identifier, sequence, timestamp and signature. Local source, raw request data, headers, bodies, evidence, Git metadata, target names and test credentials are excluded. No unattended backfill. The service never sends commands or target instructions.
- Workspace data is in `.failforge/workspace.db` with OS permissions. Existing local application tables are not migrated. Browser profile loss, cleared storage or a forgotten passphrase can permanently prevent access. No cross-browser enrollment, account recovery, at-rest database encryption, retention automation or team sharing is provided.
- Loopback HTTP assumes a trusted host. Do not tunnel, change the bind address, or use production data. A public pilot would require separate approval for hosting, HTTPS, durable storage, secrets management, backup and deletion policies, abuse protection, identity recovery and independent security review.

## Verification

The existing Actions suite runs synthetic tenant, authentication, consent, report and revocation tests. Chrome and Firefox exercise the workspace against an isolated service using a disposable database. No deployed server, external credentials or live reports are needed.
