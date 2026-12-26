# Release notes

## v1.2.0-beta.1 · Recoverable local delivery

- Require terminal approval on normal launches and separate execution from delivery.
- Save completed measurements in an encrypted local queue before submission.
- Verify the original signed job after reconnection. Record the report and receipt atomically.
- Show queue health, outstanding permissions and recovered reports. Revoke outstanding deliveries even after disconnect.
- Adds a delivery ledger and a unique job index to the workspace database. Install the updated Python requirements before upgrading. Keep the private .failforge directory with its workspace.

See [recovery and security limits](AGENT.md#offline-recovery).

## v1.1.0-beta.1 · Independent local agent

- Run approved tests in a separate terminal process with the same local target policy. Each target request requires a live job.
- Sign measurements with a temporary pairing key. The dashboard verifies the job and computes scores before saving results.
- Recover from short connection interruptions and acknowledge duplicate deliveries without repeating a test.
- Monitor heartbeats, cancel work and revoke access. Already dispatched writes cannot be reversed.
- Use [the agent guide](AGENT.md) to pair a terminal. One trusted local workspace and a single API worker are supported. There is no cloud execution or persistent offline queue.

No database migration is required. The original comparison video documents the earlier beta.

## v1.0.0 · Local developer beta

For a single owner on a trusted development machine. Follow the [installation and account setup guide](README.md#start-on-macos). Existing workspaces can keep their databases and sign in normally. The version update requires no schema migration.

- Run bounded local HTTP contracts and signed adapter scenarios for FastAPI, Flask, Django and Express.
- Compare runs and Git state, inspect recovery evidence and export PDF, CSV or JSON.
- Reproduce the [QUANTENGINE case study](case_study/README.md) offline after installing its optional dependencies and obtaining the pinned checkout.

For a short walkthrough, sign in and run the built-in demo comparison. Inspect the replay and rollback evidence, then export a report. Run the separate case study from the terminal to see why an application-specific readiness contract matters. Its disposable results stay out of your dashboard.

Keep the service on loopback. This beta has no multi-tenant isolation or production load certification. Automated accessibility checks cover selected screens. Review each adapter's sandbox and use synthetic fixtures before authorizing it.
