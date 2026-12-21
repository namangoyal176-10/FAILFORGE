import React, { useState } from "react";
type Project = {
  id?: number;
  name: string;
  port: number;
  path: string;
  method: string;
  scenarios: string[];
  environment: string;
  status: number;
  field: string;
  expected: unknown;
  body: unknown;
  headers: object;
  response_schema: object;
};
const empty: Project = {
  name: "My service",
  port: 9000,
  path: "/health",
  status: 200,
  field: "ok",
  expected: true,
  method: "GET",
  scenarios: [],
  environment: "local",
  body: null,
  headers: {},
  response_schema: {},
};
export function Projects({
  projects,
  owner,
  save,
  remove,
}: {
  projects: Project[];
  owner: boolean;
  save: (p: any, id?: number) => Promise<void>;
  remove: (id: number) => Promise<void>;
}) {
  const [editing, edit] = useState<Project>(empty),
    [search, query] = useState(""),
    [env, filter] = useState(""),
    [error, message] = useState(""),
    [working, set] = useState(false);
  const [template, copy] = useState(0);
  const list = projects.filter(
    (p) =>
      (!env || p.environment === env) &&
      [p.name, p.path, p.method, p.port]
        .join(" ")
        .toLowerCase()
        .includes(search.toLowerCase()),
  );
  return (
    <>
      <h2>Projects</h2>
      <div className="flex gap-3 flex-wrap">
        <input
          aria-label="Search projects"
          placeholder="Search name, path or method"
          value={search}
          onChange={(e) => query(e.target.value)}
        />
        <select
          aria-label="Filter environment"
          value={env}
          onChange={(e) => filter(e.target.value)}
        >
          <option value="">All environments</option>
          {[...new Set(projects.map((p) => p.environment))].map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
      </div>
      {!list.length && <p>No matching projects.</p>}
      {list.map((p) => (
        <article key={p.id}>
          <div>
            {p.name} • {p.method} 127.0.0.1:{p.port}
            {p.path} · {p.environment}
            {p.scenarios?.length > 0 && (
              <div className="scenario-note">
                Opt-in · {p.scenarios.join(" · ")}
              </div>
            )}
          </div>
          {owner && p.id! > 2 && (
            <>
              <button
                onClick={() => {
                  copy(0);
                  edit(p);
                  message("");
                  document.querySelector("form")?.scrollIntoView();
                }}
              >
                Edit
              </button>
              <button
                disabled={working}
                onClick={async () => {
                  if (
                    !confirm("Delete " + p.name + "? Saved runs will remain.")
                  )
                    return;
                  set(true);
                  try {
                    await remove(p.id!);
                    copy(0);
                    filter("");
                    query("");
                    edit(empty);
                  } catch (e) {
                    message(String(e));
                  } finally {
                    set(false);
                  }
                }}
              >
                Delete
              </button>
            </>
          )}
        </article>
      ))}
      {owner && (
        <>
          <label>
            Start from a saved configuration
            <select
              value={template}
              onChange={(e) => {
                const choice = Number(e.target.value);
                copy(choice);
                message("");
                const model = projects.find((x) => x.id === choice);
                edit(
                  model
                    ? {
                        ...model,
                        id: undefined,
                        name: model.name.slice(0, 26) + " copy",
                      }
                    : choice === -1
                      ? {
                          ...empty,
                          name: "Checkout sandbox",
                          port: 18992,
                          scenarios: [
                            "dependency",
                            "timeout",
                            "recovery",
                            "business",
                          ],
                        }
                      : empty,
                );
              }}
            >
              <option value="0">Blank configuration</option>
              <option value="-1">Paired checkout example</option>
              {projects
                .filter((x) => x.id! > 2)
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    Copy {x.name}
                  </option>
                ))}
            </select>
          </label>
          <form
            key={editing.id ? "edit" + editing.id : "template" + template}
            onSubmit={async (e) => {
              e.preventDefault();
              set(true);
              message("");
              try {
                const data = Object.fromEntries(new FormData(e.currentTarget));
                for (const key of [
                  "headers",
                  "body",
                  "response_schema",
                  "expected",
                ]) {
                  if (key === "expected" && !data.field) {
                    data.expected = JSON.parse("true");
                    continue;
                  }
                  data[key] = JSON.parse(
                    String(data[key]) || (key === "body" ? "null" : "{}"),
                  );
                }
                const scenarios = new FormData(e.currentTarget).getAll(
                  "scenarios",
                );
                if (scenarios.length && data.method !== "GET")
                  throw Error("Select GET for adapter scenarios.");
                if (
                  scenarios.includes("recovery") &&
                  !scenarios.includes("dependency")
                )
                  throw Error("Select dependency failure to measure recovery.");
                await save({ ...data, scenarios }, editing.id);
              } catch (e) {
                message(
                  e instanceof SyntaxError
                    ? "Check the JSON fields. Wrap strings in double quotes."
                    : String(e),
                );
              } finally {
                set(false);
              }
            }}
          >
            <h2>{editing.id ? "Edit project" : "Register local endpoint"}</h2>
            <p>
              Only approved loopback routes can run. Environment names are
              labels. Use synthetic data. Configurations are stored locally in
              plain text.
            </p>
            <div className="grid sm:grid-cols-2 gap-x-4">
              {(
                [
                  "name",
                  "environment",
                  "port",
                  "path",
                  "status",
                  "field",
                ] as const
              ).map((k) => (
                <label key={k}>
                  {k}
                  <input
                    name={k}
                    defaultValue={editing[k]}
                    required={k !== "field"}
                  />
                </label>
              ))}
              <label>
                Method
                <select name="method" defaultValue={editing.method}>
                  {["GET", "POST", "PUT", "PATCH", "DELETE"].map((m) => (
                    <option key={m}>{m}</option>
                  ))}
                </select>
              </label>
              <label>
                Expected JSON
                <input
                  name="expected"
                  defaultValue={JSON.stringify(editing.expected)}
                />
              </label>
            </div>
            <p>
              Use a path such as data.0.ok for nested fields. Leave field blank
              to skip the value check. Writes use one request.
            </p>
            {(["headers", "body", "response_schema"] as const).map((key, i) => (
              <label key={key}>
                {["Custom headers", "JSON body", "Response schema"][i]}
                <textarea
                  name={key}
                  rows={2}
                  defaultValue={JSON.stringify(editing[key])}
                />
              </label>
            ))}
            <fieldset className="optin">
              <legend>Opt-in application scenarios</legend>
              <p>
                Leave these unchecked for a standard HTTP test. Paired scenarios
                require an approved GET endpoint and a separate sandbox in your
                app.
              </p>
              {[
                [
                  "dependency",
                  "Dependency failure",
                  "Expect 503 and no writes",
                ],
                ["timeout", "Dependency timeout", "Expect 504 and no writes"],
                [
                  "recovery",
                  "Readiness after failure",
                  "Require two healthy probes after dependency failure",
                ],
                [
                  "business",
                  "Duplicate request",
                  "Replay one checkout key and expect one row",
                ],
              ].map(([key, label, hint]) => (
                <label key={key}>
                  <input
                    type="checkbox"
                    name="scenarios"
                    value={key}
                    defaultChecked={editing.scenarios?.includes(key)}
                  />
                  <span>
                    {label}
                    <span className="block">{hint}</span>
                  </span>
                </label>
              ))}
            </fieldset>
            {error && <p role="alert">{error}</p>}
            <button className="primary" disabled={working}>
              {editing.id ? "Save changes" : "Register"}
            </button>
            {editing.id && (
              <button type="button" onClick={() => edit(empty)}>
                Cancel edit
              </button>
            )}
          </form>
        </>
      )}
    </>
  );
}

export function Insights({ r, runs }: { r: any; runs: any[] }) {
  const history = runs
    .filter((x) => x.pid === r.pid && x.at <= r.at)
    .slice(0, 10)
    .reverse();
  const change = r.comparison;
  return (
    <article>
      <small>
        {r.environment || "local"} / {r.method || "GET"}
      </small>
      <h3>Revision</h3>
      <code>{r.revision || "Untracked"}</code>
      <div>
        {r.revision_source || "No checkout linked"} ·{" "}
        {r.scenarios?.length ? r.scenarios.join(" · ") : "Standard suite"}
      </div>
      <h3>Project trend</h3>
      <div
        className="flex items-end gap-2 h-24"
        role="img"
        aria-label={
          "Scores from oldest to newest: " +
          history.map((x) => x.score).join(", ")
        }
      >
        {history.map((x) => (
          <div
            key={x.at}
            className="bar"
            style={{ height: Math.max(2, x.score) + "%" }}
            title={
              new Date(x.at * 1000).toLocaleString() +
              " · " +
              x.score +
              " points"
            }
          />
        ))}
      </div>
      <p>
        {history.length} recent runs · Mean score{" "}
        {(history.reduce((s, x) => s + x.score, 0) / history.length).toFixed(1)}{" "}
        / 100
      </p>
      {change && (
        <>
          <h3>Since {new Date(change.at * 1000).toLocaleString()}</h3>
          <div>
            Baseline revision · <code>{change.revision || "Untracked"}</code>
          </div>
          <p>
            {change.same_config === false
              ? "Configuration changed. Review test differences before attributing failures to code."
              : change.same_config
                ? "Same test configuration."
                : "Earlier configuration unknown."}
          </p>
          {change.added?.length > 0 && (
            <div>Added tests · {change.added.join(", ")}</div>
          )}
          {change.removed?.length > 0 && (
            <div>Removed tests · {change.removed.join(", ")}</div>
          )}
          <div>
            Score change {change.score_delta} points · P95 change{" "}
            {change.p95_delta} ms
          </div>
          {change.baseline_samples &&
            change.baseline_samples !== r.samples.length && (
              <p>
                Sample count changed from {change.baseline_samples} to{" "}
                {r.samples.length}. Interpret latency differences with care.
              </p>
            )}
          <div>New failures · {change.regressions.join(", ") || "None"}</div>
          <div>Now passing · {change.fixed.join(", ") || "None"}</div>
          <p>
            Differences can also reflect configuration changes or local load.
          </p>
        </>
      )}
      {r.timeline?.length > 0 && (
        <>
          <h3>Readiness after interruption</h3>
          <ol>
            {r.timeline.map((step, i) => (
              <li key={i}>
                +{step.ms} ms · {step.status} ·{" "}
                {step.ready ? "Ready" : "Unavailable"}
              </li>
            ))}
          </ol>
        </>
      )}
    </article>
  );
}

export function Connect({ next }: { next: () => void }) {
  return (
    <section>
      <small>DEVELOPER GUIDE</small>
      <h2>Connect a local app</h2>
      <p>
        Start with a safe health check. Enable simulated failures only in a
        disposable development environment.
      </p>
      <article>
        <h3>1. Choose a connection</h3>
        <p>
          For the bundled example, stop the running workspace and run{" "}
          <code>./try-adapter</code> from FAILFORGE. Reopen this page and select
          the paired checkout example in Projects.
        </p>
        <p>
          For an HTTP check against your own app, approve an exact route at
          startup. Replace the port and path with your local values.
        </p>
        <code>FORGE_ROUTES='GET:9000:/health' ./start</code>
      </article>
      <article>
        <h3>2. Pair a FastAPI sandbox</h3>
        <p>
          Optional for standard HTTP checks. Copy forge_link.py into the
          development service and follow example_service.py to wire a disposable
          checkout and readiness callback. See CONNECT.md for both launch
          commands. Keep pairing files outside source control.
        </p>
      </article>
      <article>
        <h3>3. Save the contract</h3>
        <p>
          In Projects, set the environment, port, path, expected status and JSON
          field. Select only the scenarios the app allows. Use a saved
          configuration as a template for another contract.
        </p>
        <button className="primary" onClick={next}>
          Open projects
        </button>
      </article>
      <article>
        <h3>4. Run and compare</h3>
        <p>
          Run the suite in Lab. Restart the app after changing Git revisions,
          then rerun the same project. Compare new failures, fixed tests and
          latency against the previous run. Download JSON for full evidence.
        </p>
      </article>
    </section>
  );
}
