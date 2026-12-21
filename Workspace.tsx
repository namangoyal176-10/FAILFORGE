import React, { useState } from "react";
type Project = {
  id?: number;
  name: string;
  port: number;
  path: string;
  method: string;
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
          </div>
          {owner && p.id! > 2 && (
            <>
              <button
                onClick={() => {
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
        <form
          key={editing.id || 0}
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
              await save(data, editing.id);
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
            Only approved loopback routes can run. Environment names are labels.
            Use synthetic data. Configurations are stored locally in plain text.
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
            Use a path such as data.0.ok for nested fields. Leave field blank to
            skip the value check. Writes use one request.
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
            Score change {change.score_delta} points · P95 change{" "}
            {change.p95_delta} ms
          </div>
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
