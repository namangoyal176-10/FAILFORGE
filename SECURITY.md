# Security boundaries

Use one worker on a trusted machine. Never expose these development servers to a network. The store is an unauthenticated synthetic fixture. Its ledger is separate from account storage. Do not use real payments or customer data.

The first owner must redeem a locally issued setup token. Recovery requires a separate account-bound token. Each token has 256 bits of randomness. Only its digest is stored. SQLite transactions prevent double redemption. Tokens expire after ten minutes. Anyone controlling the local OS account can reset a password, so keep the machine, terminal scrollback and clipboard private. Owners manage a shared workspace and execute approved tests. Viewers read shared run reports and project metadata. Argon2id hashes use 32 MiB, three iterations and parallelism one. Login attempts are throttled after eight failures per minute. Random bearer tokens are kept in browser session storage. Only digests remain in process memory. Sessions expire after 30 idle minutes or eight hours, on logout or on restart. Restart to revoke all sessions. A compromised local account or injected browser script can defeat these boundaries.

SQLite files use owner-only permissions with the launcher. They are not encrypted. Protect backups. Configurations are plaintext. Never enter credentials in paths, fields, bodies, schemas or names. Common credential keys are rejected and validation errors omit input. Evidence excludes request bodies, response content and headers. Pattern checks cannot detect every secret.

Only approve disposable local fixtures. Confirm ownership of the bound port before each run. A process replacing a fixture on the same port cannot be distinguished by the adapter. Only literal 127.0.0.1 is used. Redirects, environment proxies and external schema references are disabled. Prefer FORGE_ROUTES over the legacy port setting.

The API accepts up to 4096 bytes per JSON request. Responses above 64 KiB are rejected by the adapter. One suite runs at a time. Requests start at least 105 ms apart. The baseline limit is 100 GET samples or one write. The suite deadline is 30 seconds. Demo probes are additional. Cancellation prevents further calls but does not undo completed writes. Faults are request scoped.

Report issues privately to the repository owner with sanitized reproduction steps.
