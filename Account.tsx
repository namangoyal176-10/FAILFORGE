import React, { useState } from "react";
export type Mode = "setup" | "login" | "recover" | "password";
type Props = {
  mode: Mode;
  name: string;
  notice: string;
  move: (mode: Mode) => void;
  submit: (data: Record<string, string>) => Promise<void>;
};
export function Account({ mode, name, notice, move, submit }: Props) {
  const [busy, setBusy] = useState(false),
    [error, warn] = useState(""),
    [username, setName] = useState(name),
    [password, setPassword] = useState(""),
    [confirm, repeat] = useState(""),
    [copied, mark] = useState(false);
  const setup = mode === "setup",
    login = mode === "login",
    change = mode === "password";
  const action = {
    setup: "Create owner account",
    login: "Sign in",
    password: "Change password",
    recover: "Reset password",
  }[mode];
  const validName = /^[A-Za-z0-9_-]{1,32}$/.test(username);
  const normalized = password.trim().toLowerCase();
  const long = Array.from(normalized).length >= 15;
  const varied = new Set(normalized).size >= 6;
  const predictable =
    normalized === username.toLowerCase() ||
    /^(password|qwerty|letmein|failforge|123456|abcdef)[0-9!@#$%&*._-]*$/.test(
      normalized,
    ) ||
    "0123456789".repeat(13).includes(normalized) ||
    "abcdefghijklmnopqrstuvwxyz".repeat(5).includes(normalized);
  const strong = long && varied && !predictable;
  const command =
    ".venv/bin/python accounts.py " +
    (setup
      ? "--setup-token"
      : "--recover=" + (validName ? username : "USERNAME"));
  return (
    <main className="min-h-screen account">
      <section className="access-panel">
        <div className="access-brand">
          <strong>
            <svg aria-hidden="true" width="32" height="32" viewBox="0 0 32 32">
              <path
                fill="#ff673d"
                d="M1 29 10 3H31L25 10H15L13 14H24L18 21H11L8 29Z"
              />
            </svg>
            FAILFORGE
          </strong>
          <small>LOCAL WORKSPACE</small>
        </div>
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            if (busy) return;
            if (!validName)
              return warn(
                "Use 1–32 letters A–Z, numbers, underscores or hyphens.",
              );
            if (!login && !strong)
              return warn(
                "Choose a longer, less predictable passphrase with at least six distinct characters.",
              );
            if (!login && password !== confirm)
              return warn("Passwords do not match.");
            const data = Object.fromEntries(
              new FormData(e.currentTarget),
            ) as Record<string, string>;
            warn("");
            setBusy(true);
            try {
              await submit(data);
            } catch (e) {
              warn(
                e instanceof Error
                  ? e.message
                  : "Could not contact the workspace.",
              );
            } finally {
              setBusy(false);
            }
          }}
        >
          <h1>{setup ? "Set up your workspace" : action}</h1>
          <p>
            {setup
              ? "Create the first owner to manage projects and run tests on this Mac."
              : login
                ? "Access your local projects and test history."
                : change
                  ? "Changing your password signs you out of all sessions."
                  : "Verify local access to choose a new password and sign out all sessions."}
          </p>
          {notice && <p role="status">{notice}</p>}
          {!change && (
            <label>
              Username
              <input
                name="name"
                autoComplete="username"
                spellCheck={false}
                autoCapitalize="none"
                maxLength={32}
                required
                value={username}
                onChange={(e) => {
                  setName(e.target.value);
                  mark(false);
                }}
              />
            </label>
          )}
          {change && (
            <label>
              Current password
              <input
                type="password"
                name="current"
                autoComplete="current-password"
                required
                maxLength={128}
              />
            </label>
          )}
          {(setup || mode === "recover") && (
            <div className="token-box">
              <b>Verify local access</b>
              <p>
                Run this in Terminal from your FAILFORGE folder
                {!setup && !validName ? " after entering your username" : ""}.
                Paste the result below. It expires in 10 minutes.
              </p>
              <code>{command}</code>
              <button
                type="button"
                disabled={!setup && !validName}
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(command);
                    mark(true);
                  } catch {
                    warn("Select and copy the command manually.");
                  }
                }}
              >
                {copied ? "Command copied" : "Copy command"}
              </button>
              <label>
                {setup ? "Setup token" : "Recovery token"}
                <input
                  type="password"
                  name="token"
                  autoComplete="off"
                  spellCheck={false}
                  required
                  maxLength={128}
                />
              </label>
            </div>
          )}
          <label>
            {login ? "Password" : "New password"}
            <input
              type="password"
              name="password"
              required
              autoComplete={login ? "current-password" : "new-password"}
              maxLength={128}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          {!login && (
            <>
              <div className="strength" aria-live="polite">
                <div aria-hidden="true">
                  <i
                    style={{
                      width: !password
                        ? 0
                        : strong
                          ? "100%"
                          : long || varied
                            ? "55%"
                            : "22%",
                      background: strong ? "#48d5af" : "#ff784d",
                    }}
                  />
                </div>
                {password &&
                  (strong ? "Meets requirements. " : "Needs improvement. ")}
                Use 15–128 characters, at least six distinct characters and
                avoid common sequences.
              </div>
              <label>
                Confirm password
                <input
                  type="password"
                  name="confirm"
                  autoComplete="new-password"
                  required
                  maxLength={128}
                  value={confirm}
                  onChange={(e) => repeat(e.target.value)}
                />
              </label>
              {confirm && (
                <div aria-live="polite">
                  {password === confirm
                    ? "Passwords match."
                    : "Passwords do not match."}
                </div>
              )}
            </>
          )}
          {error && <p role="alert">{error}</p>}
          <button type="submit" className="primary" disabled={busy}>
            {busy ? "Please wait…" : action}
          </button>
          {!setup && (
            <button
              type="button"
              disabled={busy}
              onClick={() => move(login ? "recover" : "login")}
            >
              {login
                ? "Forgot password?"
                : change
                  ? "Cancel"
                  : "Back to sign in"}
            </button>
          )}
        </form>
      </section>
    </main>
  );
}
