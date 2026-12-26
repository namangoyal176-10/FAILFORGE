import React, { useEffect, useState } from "react";

type Link = {
  connected: boolean;
  pairing: boolean;
  mine: boolean;
  required: boolean;
  state: string;
  age: number | null;
  outstanding: number;
  queued: number;
  blocked: number;
};
type Props = {
  api: (path: string, method?: string, body?: unknown) => Promise<any>;
  projects: any[];
  selected: number;
  initialCount: number;
  open: (section: string) => void;
  complete: (pid: number) => Promise<void>;
};

export function Agent({
  api,
  projects,
  selected,
  initialCount,
  open,
  complete,
}: Props) {
  const [link, update] = useState<Link>();
  const [code, show] = useState("");
  const [pid, select] = useState(selected);
  const [count, samples] = useState(initialCount);
  const [busy, working] = useState(false);
  const [offline, setOffline] = useState(false);
  const [message, notify] = useState("");
  const project = projects.find((p) => p.id === pid);
  const online = link?.mine && link.connected;

  useEffect(() => {
    let disposed = false;
    let timer: number;
    async function monitor() {
      try {
        const status = await api("/agent");
        if (disposed) return;
        update(status);
        setOffline(false);
        if (!status.pairing || !status.mine) show("");
      } catch {
        if (!disposed) {
          update(undefined);
          show("");
          setOffline(true);
        }
      }
      if (!disposed) timer = window.setTimeout(monitor, 2500);
    }
    monitor();
    return () => {
      disposed = true;
      clearTimeout(timer);
    };
  }, [api]);

  async function pair(remove = false) {
    notify("");
    try {
      const data = await api(
        "/agent",
        remove ? "DELETE" : "POST",
        remove ? undefined : {},
      );
      show(data.code || "");
      update(await api("/agent"));
    } catch (e) {
      notify(String(e));
    }
  }

  async function request() {
    const n = project.method === "GET" ? count : 1;
    if (!Number.isInteger(n) || n < 1 || n > 100) {
      notify("Choose 1 to 100 baseline requests.");
      return;
    }
    working(true);
    notify("");
    try {
      const result = await api("/agent/run/" + pid + "?n=" + n, "POST", {});
      await complete(result.pid);
    } catch (e) {
      notify(String(e));
    } finally {
      working(false);
    }
  }

  return (
    <section className="agent-panel">
      <small>Terminal approval · local only</small>
      <h2>Local agent</h2>
      <article>
        <h3 aria-live="polite">
          {offline
            ? "Service unavailable"
            : !link
              ? "Checking connection…"
              : link.connected
                ? online
                  ? (link.age ?? 0) >= 4 ? "Heartbeat delayed" : "Connected"
                  : "Connected to another session"
                : link.pairing
                  ? "Waiting for pairing"
                  : "Disconnected"}
        </h3>
        {link?.connected && (
          <p>
            Last heartbeat {link.age}s ago · {link.state} · {link.queued} queued · {link.blocked} blocked
          </p>
        )}
        <p>
          {link?.required
            ? "Direct execution is locked. Request each run here."
            : "Pairing locks direct runs until this server restarts. Start with ./start --agent to require approval from launch."}
        </p>
        {link && link.blocked > 0 && (
          <p role="alert">Some results could not be verified or are no longer authorized. Check History before repeating a write.</p>
        )}
        <h3>1. Pair a terminal</h3>
        <p>
          In the FAILFORGE folder, run <code>.venv/bin/python agent.py</code>.
          Paste the private code at its hidden prompt within two minutes.
          After a restart, pair again to deliver saved results automatically.
          Each new run still needs terminal approval.
        </p>
        {link && !link.connected && (!link.pairing || link.mine) && (
          <button onClick={() => pair()}>
            {code ? "Replace code" : "Generate pairing code"}
          </button>
        )}
        {code && (
          <p>
            One-time code <code className="ticket">{code}</code>
          </p>
        )}
        {link && !link.connected && link.outstanding > 0 && (
          <p role="status">{link.outstanding} open delivery authorization(s). Pair again to recover completed results, or revoke to close them.</p>
        )}
        {(link?.connected || link?.pairing || (link?.outstanding ?? 0) > 0) && (
          <button onClick={() => pair(true)}>Revoke access</button>
        )}
        <p>Completed results wait encrypted on this device for delivery. Reconnect within 24 hours. Revoking access invalidates all outstanding deliveries.</p>
      </article>
      <article>
        <h3>2. Choose a saved project</h3>
        <button onClick={() => open("Projects")}>Manage projects</button>
        <button onClick={() => open("Connect")}>Connect an app</button>
        <label>
          Agent project
          <select
            disabled={busy}
            value={pid}
            onChange={(e) => select(+e.target.value)}
          >
            {!project && (
              <option value={pid} disabled>
                Choose a project
              </option>
            )}
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} · {p.environment}
              </option>
            ))}
          </select>
        </label>
        {project && (
          <p>
            <code>
              {project.method} 127.0.0.1:{project.port}
              {project.path}
            </code>{" "}
            · {project.scenarios?.join(", ") || "Standard suite"}
          </p>
        )}
        <label>
          Baseline requests
          <input
            type="number"
            min="1"
            max="100"
            disabled={busy || project?.method !== "GET"}
            value={project?.method === "GET" ? count || "" : 1}
            onChange={(e) => samples(+e.target.value)}
          />
        </label>
        <h3>3. Review and approve once</h3>
        <p>
          Check the target and any writes in your terminal. Type the displayed
          approval phrase within 60 seconds. Any other answer denies the
          request.
        </p>
        <button
          className="primary"
          disabled={!online || !project || busy}
          onClick={request}
        >
          Request approval
        </button>
        {(busy || (link && link.state !== "idle")) && (
          <button
            onClick={() =>
              api("/active", "DELETE").catch((e) => notify(String(e)))
            }
          >
            Cancel request
          </button>
        )}
        <p role="status">
          {busy
            ? link?.state === "running"
              ? "Running locally…"
              : "Check the terminal for approval."
            : ""}
        </p>
        {message && <p role="alert">{message}</p>}
      </article>
      <article>
        <h3>4. Review local reports</h3>
        <p>
          Completed tests appear in History. Open a run for evidence and PDF,
          CSV or JSON exports. Nothing is uploaded.
        </p>
        <button onClick={() => open("History")}>View reports</button>
      </article>
    </section>
  );
}
