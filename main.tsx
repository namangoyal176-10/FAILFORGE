import React, { useState as state, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  AreaChart,
  Area,
  Tooltip,
  XAxis,
  YAxis,
  ResponsiveContainer,
} from "recharts";
import "./style.css";
const base = "http://127.0.0.1:8712";
async function api(path: string, method = "GET", body?: unknown) {
  const res = await fetch(base + path, {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok)
    throw Error(
      "HTTP " + res.status + " • " + JSON.stringify((await res.json()).detail),
    );
  return res.json();
}
function App() {
  const [total,setTotal]=state(0);
  const [page, go] = state("Home"),
    [light, toggle] = state(false),
    [projects, P] = state<any[]>([]),
    [runs, R] = state<any[]>([]),
    [id, I] = state(1),
    [index, S] = state(0),
    [busy, B] = state(false),
    [error, E] = state(""),
    [n, N] = state(5);
  async function load() {
    P(await api("/projects"));
    R(await api("/runs"));
    setTotal(await api("/total"));
  }
  useEffect(() => {
    load().catch((e) => E(String(e)));
  }, []);
  async function run(compare = false) {
    B(true);
    E("");
    go("Lab");
    try {
      for (const i of compare ? [1, 2] : [id])
        await api("/run/" + i + "?n=" + n, "POST", {});
      S(0);
    } catch (e) {
      E(String(e));
    } finally {
      B(false);
      load().catch((e) => E(String(e)));
    }
  }
  const r = runs[index],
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
          {["Home", "Lab", "History", "Projects", "Plans"].map((x) => (
            <button
              key={x}
              className={page === x ? "active" : ""}
              onClick={() => go(x)}
            >
              {x}
            </button>
          ))}
          <button onClick={() => toggle(!light)}>
            {light ? "☾ Dark" : "☼ Light"}
          </button>
        </aside>
        <main className="p-5 md:p-10 w-full min-w-0 max-w-6xl mx-auto">
          <header className="flex justify-between mb-10">
            <b>Workspace / {page}</b>
            <small>● LOCAL SANDBOX</small>
          </header>
          {error && <article role="alert">{error}</article>}
          {page === "Home" ? (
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
                disabled={busy}
              >
                Run demo comparison ↗
              </button>{" "}
              <button onClick={() => go("Projects")}>Add project</button>
            </section>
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
            <>
              {projects.map((p) => (
                <article key={p.id}>
                  {p.name} • 127.0.0.1:{p.port}
                  {p.path}
                </article>
              ))}
              <form
                onSubmit={async (e) => {
                  e.preventDefault();
                  const data = Object.fromEntries(
                    new FormData(e.currentTarget),
                  );
                  try {
                    I(
                      await api("/projects", "POST", {
                        ...data,
                        expected: JSON.parse(String(data.expected)),
                      }),
                    );
                    await load();
                    E("");
                    go("Lab");
                  } catch (e) {
                    E(String(e));
                  }
                }}
              >
                <h2>Register local GET endpoint</h2>
                <p>
                  Set FORGE_PORT before startup. Use a boolean or integer
                  expectation, or clear field to skip JSON.
                </p>
                {Object.entries({
                  name: "My service",
                  port: "9000",
                  path: "/health",
                  status: "200",
                  field: "ok",
                  expected: "true",
                }).map(([k, v]) => (
                  <label key={k}>
                    {k}
                    <input name={k} defaultValue={v} />
                  </label>
                ))}
                <button className="primary">Register</button>
              </form>
            </>
          ) : page === "History" ? (
            <>
              <h2>Latest runs · {runs.length}</h2>
              {runs.map((x, i) => (
                <article key={x.at}>
                  <button
                    onClick={() => {
                      S(i);
                      go("Lab");
                    }}
                  >
                    {x.project} / {new Date(x.at * 1000).toLocaleString()} →{" "}
                    {x.score} pts
                  </button>
                </article>
              ))}
            </>
          ) : (
            <>
              <div className="flex gap-2 flex-wrap items-center">
                <select value={id} onChange={(e) => I(+e.target.value)}>
                  {projects.map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
                Requests
                <input
                  type="number"
                  min="1"
                  max="100"
                  value={n}
                  onChange={(e) => N(+e.target.value)}
                />
                {busy ? (
                  <button
                    onClick={() =>
                      api("/active", "DELETE").catch((e) => E(String(e)))
                    }
                  >
                    Testing… Cancel
                  </button>
                ) : (
                  <>
                    <button className="primary" onClick={() => run()}>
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
                      <button key={i} onClick={() => S(j)}>
                        {runs[j].project} · {runs[j].score} pts
                      </button>
                    )
                  );
                })}
              </div>
              {r ? (
                <section key={r.at}>
                  <h2>{r.project}</h2>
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
                    <ResponsiveContainer width="100%" height={210}>
                      <AreaChart
                        data={r.samples.map((ms: number, i: number) => ({
                          ms,
                          i: i + 1,
                        }))}
                      >
                        <XAxis dataKey="i" />
                        <YAxis />
                        <Tooltip />
                        <Area
                          dataKey="ms"
                          stroke="#ff673d"
                          fill="#ff673d44"
                          dot
                        />
                      </AreaChart>
                    </ResponsiveContainer>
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
                  <h2>Evidence</h2>
                  {["pdf", "csv", "json"].map((f) => (
                    <button
                      key={f}
                      onClick={async () => {
                        const a = document.createElement("a");
                        a.href = URL.createObjectURL(
                          await (
                            await fetch(base + "/report/" + r.at + "/" + f)
                          ).blob(),
                        );
                        a.download = "forge." + f;
                        a.click();
                      }}
                    >
                      ↓ {f}
                    </button>
                  ))}
                  {r.checks.map((c: any) => (
                    <article key={c.test}>
                      <b style={{ color: c.passed ? "#159d80" : "#f56440" }}>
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
