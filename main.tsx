import React, { useState as state, useEffect } from "react";
import { createRoot } from "react-dom/client";
const Latency = React.lazy(() => import("./Latency"));
import "./style.css";
import { Account, type Mode } from "./Account";
import { Projects, Insights } from "./Workspace";
import { Agent } from "./Agent";
import { Connect } from "./Connect";
const auth = () => ({
  Authorization: "Bearer " + (sessionStorage.getItem("session") || ""),
});
const base = "http://127.0.0.1:8712";
let deadline = 0;
function track(response: Response, session: string | null) {
  if (!session || session !== sessionStorage.getItem("session")) return;
  if (response.status === 401) {
    sessionStorage.removeItem("session");
    window.dispatchEvent(new Event("expired"));
    return;
  }
  const seconds = response.headers.get("X-Session-Seconds");
  if (seconds !== null && Number.isFinite(Number(seconds))) {
    deadline = Date.now() + Number(seconds) * 1000;
    window.dispatchEvent(new Event("session-updated"));
  }
}
async function api(path: string, method = "GET", body?: unknown) {
  const session = sessionStorage.getItem("session");
  const res = await fetch(base + path, {
    method,
    headers: { "Content-Type": "application/json", ...auth() },
    redirect: "error",
    body: JSON.stringify(body),
  });
  if (path !== "/login") track(res, session);
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    if (["/login", "/setup", "/recover", "/password"].includes(path)) {
      if (path === "/login" && res.status === 422)
        throw Error("Check your username and password.");
      throw Error(detail || "Request denied. Please try again.");
    }
    throw Error("HTTP " + res.status + " • " + (detail || "Request failed"));
  }
  return res.json();
}
function App() {
  const [user, set] = state<any>(null),
    [mode, move] = state<Mode>("login"),
    [notice, notify] = state(""),
    [name, setName] = state(""),
    [loading, load] = state(true);
  function clear() {
    deadline = 0;
    sessionStorage.removeItem("session");
    set(null);
    move("login");
  }
  useEffect(() => {
    const expired = () => {
      clear();
      notify(
        "Session expired or revoked. Sign in again to continue. Saved projects and runs are unchanged.",
      );
    };
    window.addEventListener("expired", expired);
    async function boot() {
      try {
        if (sessionStorage.getItem("session")) {
          try {
            set(await api("/me"));
          } catch (err) {
            if (sessionStorage.getItem("session")) throw err;
          }
        } else if ((await api("/setup/status")).setup) move("setup");
      } catch {
        notify(
          "Unable to restore access. Check that the local API is running and refresh.",
        );
      } finally {
        load(false);
      }
    }
    boot();
    return () => window.removeEventListener("expired", expired);
  }, []);
  const [warning, showWarning] = state(false);
  useEffect(() => {
    if (!user) {
      showWarning(false);
      return;
    }
    const session = sessionStorage.getItem("session");
    let timer: number;
    function check() {
      clearTimeout(timer);
      if (
        !deadline ||
        !session ||
        sessionStorage.getItem("session") !== session
      )
        return;
      const left = deadline - Date.now();
      if (left <= 0) {
        window.dispatchEvent(new Event("expired"));
        return;
      }
      showWarning(left <= 60000);
      timer = window.setTimeout(check, left > 60000 ? left - 60000 : left);
    }
    check();
    document.addEventListener("visibilitychange", check);
    window.addEventListener("session-updated", check);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", check);
      window.removeEventListener("session-updated", check);
    };
  }, [user]);
  if (loading)
    return (
      <main className="min-h-screen account" role="status">
        Opening workspace…
      </main>
    );
  if (user && mode !== "password")
    return (
      <>
        {warning && (
          <div className="session-notice" role="alert">
            Your session ends in less than a minute. Save any edits.{" "}
            <button
              onClick={() =>
                api("/me").catch(() => {
                  if (sessionStorage.getItem("session"))
                    window.alert(
                      "Unable to contact the local API. Save your changes before expiry.",
                    );
                })
              }
            >
              Stay signed in
            </button>
          </div>
        )}
        <Dashboard
          user={user}
          change={() => {
            notify("");
            move("password");
          }}
          logout={async () => {
            try {
              await api("/logout", "DELETE");
              notify("Signed out.");
            } catch {
              notify(
                "Local session cleared. Server sign-out could not be verified.",
              );
            } finally {
              clear();
              setName("");
            }
          }}
        />
      </>
    );
  return (
    <Account
      key={mode}
      mode={mode}
      name={user?.name || name}
      notice={notice}
      move={(m) => {
        notify("");
        move(m);
      }}
      submit={async (data) => {
        const result = await api("/" + mode, "POST", data);
        if (mode === "login") {
          sessionStorage.setItem("session", result.token);
          set(result);
          notify("");
          return;
        }
        setName(data.name || user?.name || "");
        clear();
        notify(
          mode === "setup"
            ? "Owner account created. Sign in to continue."
            : "Password updated. Sign in with your new password.",
        );
      }}
    />
  );
}
function Dashboard({
  user,
  change,
  logout,
}: {
  user: any;
  change: () => void;
  logout: () => Promise<void>;
}) {
  const owner = user.role === "owner";

  const [total, setTotal] = state(0);
  const [page, go] = state("Home"),
    [light, toggle] = state(false),
    [projects, P] = state<any[]>([]),
    [runs, R] = state<any[]>([]),
    [id, I] = state(1),
    [index, S] = state(0),
    [busy, B] = state(false),
    [error, E] = state(""),
    [n, N] = state(5);
  const [prefill, setPrefill] = state<number>();
  const target = projects.find((x) => x.id === id);
  const write = !!target && target.method !== "GET";
  async function load() {
    const [projects, runs, count] = await Promise.all([
      api("/projects"),
      api("/runs"),
      api("/total"),
    ]);
    P(projects);
    R(runs);
    setTotal(count);
    return runs;
  }
  useEffect(() => {
    load()
      .then((items) => {
        if (items.length) I(items[0].pid);
      })
      .catch((e) => E(String(e)));
  }, []);
  useEffect(() => {
    if (page === "History") load().catch((e) => E(String(e)));
  }, [page]);
  async function run(compare = false) {
    try {
      if ((await api("/agent")).required) {
        if (compare) I(1);
        go("Agent");
        E(
          compare
            ? "Request each demo separately, starting with Forge Store broken."
            : "",
        );
        return;
      }
    } catch (e) {
      E(String(e));
      return;
    }
    if (
      !compare &&
      write &&
      !confirm(
        "Send one " +
          target.method +
          " to 127.0.0.1:" +
          target.port +
          target.path +
          "?",
      )
    )
      return;
    if (!compare && !write && (!Number.isInteger(n) || n < 1 || n > 100)) {
      E("Enter a whole number from 1 to 100.");
      return;
    }
    B(true);
    E("");
    go("Lab");
    try {
      for (const i of compare ? [1, 2] : [id])
        await api(
          "/run/" + i + "?n=" + (compare ? 5 : write ? 1 : n),
          "POST",
          {},
        );
      if (compare) I(2);
      S(0);
    } catch (e) {
      E(String(e));
    } finally {
      await load().catch((e) => E(String(e)));
      B(false);
    }
  }
  const r =
      runs[index]?.pid === id ? runs[index] : runs.find((x) => x.pid === id),
    passed = r?.checks.filter((c: any) => c.passed).length;
  return (
    <div className={light ? "light" : ""}>
      <div className="min-h-screen md:flex">
        <aside>
          <strong>
            <svg width="32" height="32" viewBox="0 0 32 32">
              <path
                fill="#ff673d"
                d="M1 29 10 3H31L25 10H15L13 14H24L18 21H11L8 29Z"
              />
            </svg>
            FAILFORGE
          </strong>
          {[
            "Home",
            "Lab",
            "History",
            "Projects",
            "Connect",
            ...(owner ? ["Agent"] : []),
            "Plans",
          ].map((x) => (
            <button
              key={x}
              aria-current={page === x ? "page" : undefined}
              className={page === x ? "active" : ""}
              onClick={() => {
                E("");
                setPrefill(undefined);
                go(x);
              }}
            >
              {x}
            </button>
          ))}
          <button onClick={() => toggle(!light)}>
            {light ? "☾ Dark" : "☼ Light"}
          </button>
          <button onClick={change} disabled={busy}>
            Change password
          </button>
          <a
            className="feedback"
            href="https://github.com/namangoyal176-10/FAILFORGE/issues/new"
            target="_blank"
            rel="noopener noreferrer"
            aria-label="Developer feedback on GitHub, opens in a new tab"
          >
            Feedback ↗
          </a>
          <button onClick={logout}>Sign out · {user.name}</button>
        </aside>
        <main className="p-5 md:p-10 w-full min-w-0 max-w-6xl mx-auto">
          <header className="flex justify-between mb-10">
            <b>Workspace / {page}</b>
            <small>● LOCAL SANDBOX</small>
          </header>
          {error && <article role="alert">{error}</article>}
          {page === "Agent" && owner ? (
            <Agent
              api={api}
              projects={projects}
              selected={id}
              initialCount={n}
              open={go}
              complete={async (pid) => {
                const items = await load();
                E("");
                I(pid);
                S(items.findIndex((x) => x.pid === pid));
                go("Lab");
              }}
            />
          ) : page === "Home" ? (
            <section className="hero">
              <small>01 / RESILIENCE TESTING</small>
              <h1>
                Break your software
                <br />
                before your
                <br />
                <em>customers do.</em>
              </h1>
              <p>
                Replay a checkout, interrupt a service and measure recovery.
                <br />
                Compare two versions of the same local store.
              </p>
              <button
                className="primary"
                onClick={() => run(true)}
                disabled={busy || !owner}
              >
                Run demo comparison ↗
              </button>{" "}
              <button onClick={() => go("Projects")}>Add project</button>
              <button onClick={() => go("Connect")}>Connection guide</button>
            </section>
          ) : page === "Connect" ? (
            <Connect
              next={(port) => {
                setPrefill(port);
                go("Projects");
              }}
            />
          ) : page === "Plans" ? (
            <>
              <h2>Proposed future plans</h2>
              <p>All local features are free today.</p>
              {["Free · ₹0", "Pro · ₹999/month", "Business · ₹4,999/month"].map(
                (x) => (
                  <article key={x}>{x}</article>
                ),
              )}
            </>
          ) : page === "Projects" ? (
            <Projects
              initialPort={prefill}
              projects={projects}
              owner={owner}
              save={async (data, pid) => {
                const saved = await api(
                  pid ? "/projects/" + pid : "/projects",
                  pid ? "PUT" : "POST",
                  data,
                );
                I(saved);
                const recent = await load();
                S(recent.findIndex((x) => x.pid === saved));
                E("");
                go("Lab");
              }}
              remove={async (pid) => {
                await api("/projects/" + pid, "DELETE");
                const recent = await load();
                if (pid === id) {
                  I(1);
                  S(recent.findIndex((x) => x.pid === 1));
                }
              }}
            />
          ) : page === "History" ? (
            <>
              <h2>Latest runs · {runs.length}</h2>
              {runs.map((x, i) => (
                <article key={x.at}>
                  <button
                    onClick={() => {
                      I(x.pid);
                      S(i);
                      go("Lab");
                    }}
                  >
                    {x.project} / {new Date(x.at * 1000).toLocaleString()} →{" "}
                    {x.recovered && "Recovered from queue · "}
                    {x.approval && "Terminal approved · "}
                    {x.score} pts · {x.revision?.slice(0, 10) || "Untracked"}
                    {x.dirty ? " · Dirty" : x.dirty === false ? " · Clean" : ""}
                    {x.comparison?.regressions?.length > 0
                      ? " · " +
                        x.comparison.regressions.length +
                        " new failures"
                      : ""}
                  </button>
                </article>
              ))}
            </>
          ) : (
            <>
              <div className="flex gap-2 flex-wrap items-center">
                <select
                  aria-label="Target project"
                  disabled={busy}
                  value={id}
                  onChange={(e) => {
                    I(+e.target.value);
                    S(runs.findIndex((x) => x.pid === +e.target.value));
                  }}
                >
                  {!target && (
                    <option disabled value={id}>
                      Archived project
                    </option>
                  )}
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                Requests
                <input
                  aria-label="Requests"
                  disabled={busy || write}
                  type="number"
                  min="1"
                  max="100"
                  value={write ? 1 : n || ""}
                  onChange={(e) => N(+e.target.value)}
                />
                {!owner ? (
                  <span>Read-only workspace</span>
                ) : busy ? (
                  <button
                    onClick={() =>
                      api("/active", "DELETE").catch((e) => E(String(e)))
                    }
                  >
                    Testing… Cancel
                  </button>
                ) : (
                  <>
                    <button
                      disabled={!target}
                      className="primary"
                      onClick={() => run()}
                    >
                      Run suite ↗
                    </button>
                    <button onClick={() => run(true)}>Compare demos</button>
                  </>
                )}
              </div>
              <div className="flex flex-wrap">
                {[1, 2].map((i) => {
                  const j = runs.findIndex((x) => x.pid === i);
                  return (
                    j >= 0 && (
                      <button
                        key={i}
                        onClick={() => {
                          I(i);
                          S(j);
                        }}
                      >
                        {runs[j].project} · {runs[j].score} pts
                      </button>
                    )
                  );
                })}
              </div>
              {target?.scenarios?.length > 0 && (
                <article>
                  <b>Paired scenarios</b> · {target.scenarios.join(" · ")}
                  <div>
                    Each run verifies the app signature and its approved
                    scenarios.
                  </div>
                </article>
              )}
              {r ? (
                <section key={r.at}>
                  <h2>{r.project}</h2>
                  {r.approval && (
                    <p className="pass">
                      Approved in local terminal · Saved locally
                    </p>
                  )}
                  {r.comparison && (
                    <div className="revision-strip">
                      <code>
                        {r.comparison.revision?.slice(0, 10) || "Untracked"} →{" "}
                        {r.revision?.slice(0, 10) || "Untracked"}
                      </code>
                      <b
                        className={
                          r.comparison.regressions.length ? "fail" : "pass"
                        }
                      >
                        {r.comparison.regressions.length} new failures
                      </b>
                      <span>{r.comparison.fixed.length} fixed</span>
                    </div>
                  )}
                  {new Date(r.at * 1000).toLocaleString()}
                  <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
                    {Object.entries({
                      Score: r.score + "/100",
                      Coverage: r.coverage + "%",
                      Passed: passed,
                      Failed: r.checks.length - passed,
                      "Baseline errors":
                        ((100 * r.errors) / r.samples.length).toFixed(1) + "%",
                      Average: r.average + " ms",
                      Recovery:
                        r.recovery == null ? "Unverified" : r.recovery + " ms",
                      "Total runs": total,
                    }).map(([k, v]) => (
                      <article key={k}>
                        {k}
                        <h3>{String(v)}</h3>
                      </article>
                    ))}
                  </div>
                  <article>
                    Baseline latency • ms / P50 {r.P50} · P95 {r.P95} · P99{" "}
                    {r.P99}
                    <React.Suspense
                      fallback={<p role="status">Loading chart…</p>}
                    >
                      <Latency samples={r.samples} />
                    </React.Suspense>
                  </article>
                  <p>
                    Points = weight × pass fraction, summed. Coverage = tested
                    weight. No production guarantee.
                  </p>
                  {Object.keys(r.rates).map((k, i) => (
                    <span className="block" key={k}>
                      {k} {[25, 25, 20, 20, 10][i]}% ·{" "}
                      {r.rates[k] == null
                        ? "Untested"
                        : Math.round(r.rates[k] * 100) + "% passed"}
                    </span>
                  ))}
                  <Insights r={r} runs={runs} />
                  <h2>Evidence</h2>
                  {["pdf", "csv", "json"].map((f) => (
                    <button
                      key={f}
                      onClick={async () => {
                        try {
                          const session = sessionStorage.getItem("session");
                          const response = await fetch(
                            base + "/report/" + r.at + "/" + f,
                            { headers: auth(), redirect: "error" },
                          );
                          track(response, session);
                          if (!response.ok)
                            throw Error(
                              "Download failed (" + response.status + ")",
                            );
                          const a = document.createElement("a");
                          const url = URL.createObjectURL(
                            await response.blob(),
                          );
                          a.href = url;
                          a.download = "forge." + f;
                          a.click();
                          setTimeout(() => URL.revokeObjectURL(url), 1000);
                        } catch (err) {
                          E(String(err));
                        }
                      }}
                    >
                      ↓ {f}
                    </button>
                  ))}
                  {r.checks.map((c: any) => (
                    <article key={c.test}>
                      <b className={c.passed ? "pass" : "fail"}>
                        {c.passed ? "PASS" : c.severity}
                      </b>
                      　{c.test} · {c.evidence}
                      <div>{c.advice}</div>
                    </article>
                  ))}
                </section>
              ) : (
                <p>Run a suite to collect evidence.</p>
              )}
            </>
          )}
        </main>
      </div>
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
