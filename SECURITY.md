# Security boundaries

Use one worker on a trusted machine. Never expose these development servers to a network. The store is an unauthenticated synthetic fixture. Its ledger is separate from account storage. Do not use real payments or customer data.

The first owner must redeem a locally issued setup token. Recovery requires a separate account-bound token. Each token has 256 bits of randomness. Only its digest is stored. SQLite transactions prevent double redemption. Tokens expire after ten minutes. Anyone controlling the local OS account can reset a password, so keep the machine, terminal scrollback and clipboard private. Owners manage a shared workspace and execute approved tests. Viewers read shared run reports and project metadata. Argon2id hashes use 32 MiB, three iterations and parallelism one. Login attempts are throttled after eight failures per minute. Random bearer tokens are kept in browser session storage. Only digests remain in process memory. Sessions expire after 30 idle minutes or eight hours, on logout or on restart. Restart to revoke all sessions. A compromised local account or injected browser script can defeat these boundaries.

SQLite files use owner-only permissions with the launcher. They are not encrypted. Protect backups. Configurations are plaintext. Never enter credentials in paths, fields, bodies, schemas or names. Common credential keys are rejected and validation errors omit input. Evidence excludes request bodies, response content and headers. Pattern checks cannot detect every secret.

Only approve disposable local fixtures. Confirm ownership of the bound port before each run. Ordinary HTTP routes rely on port ownership. Signed adapter probes additionally require possession of the local pairing file. Baseline HTTP responses are unsigned. Only literal 127.0.0.1 is used. Redirects, environment proxies and external schema references are disabled. Prefer FORGE_ROUTES over the legacy port setting.

The API accepts up to 4096 bytes per JSON request. Responses above 64 KiB are rejected by the adapter. One suite runs at a time. Requests start at least 105 ms apart. The baseline limit is 100 GET samples or one write. The suite deadline is 30 seconds. Demo probes are additional. Cancellation prevents further calls but does not undo completed writes. Faults are request scoped.

Report issues privately to the repository owner with sanitized reproduction steps.

## Opt-in callbacks
The signed route requires exact allowlisting of both GET paths, a per-port private key and explicit application capabilities. The adapter rejects unsigned, stale and repeated challenges. Requests bind the port, operation, timestamp and nonce. Responses bind the result and challenge. Key material stays outside HTTP, the project database and reports. Never share a private pairing directory with untrusted processes. A process with the same OS permissions can impersonate either endpoint.

Mount the adapter only on a trusted, single-worker loopback development service. Disable proxy headers. Callback isolation depends on the application developer. Only pass disposable in-memory or transactionally isolated state. The SDK cannot sandbox application code, undo external writes or stop blocking work. The adapter uses the existing request pacing, response limit and overall deadline. No arbitrary Git arguments or checkout paths are accepted from web clients.

Session lifetime is determined by the API. The browser uses the returned remaining lifetime for a warning and clears its token on expiry or rejection. No automatic refresh request runs in the background. Only trusted local Git checkouts should be configured. Status snapshots expose counts and revision IDs without paths, branch names or file contents.
