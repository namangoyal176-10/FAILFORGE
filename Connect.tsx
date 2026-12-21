import React, { useState } from "react";
const frameworks = [
  ["FastAPI", "fastapi", "mount(app, **options)", "example_service.py"],
  ["Node.js", "node", "const probe = createProbe(options)", "example-node.mjs"],
  ["Express", "express", "mountExpress(app, options)", "example-node.mjs"],
  [
    "Django",
    "django",
    "urlpatterns.append(django_route(**options))",
    "example_web.py",
  ],
  ["Flask", "flask", "mount_flask(app, **options)", "example_web.py"],
];
export function Connect({ next }: { next: (port?: number) => void }) {
  const [step, set] = useState(0),
    [index, select] = useState(0),
    [own, custom] = useState(false),
    [value, portInput] = useState("9000");
  const [label, slug, snippet, file] = frameworks[index];
  const port = own ? Number(value) : 18992 + index;
  const valid =
    Number.isInteger(port) &&
    port >= 1024 &&
    port <= 65535 &&
    ![5173, 8711, 8712].includes(port);
  const js = index === 1 || index === 2;
  return (
    <section>
      <small>LOCAL CONNECTION · STEP {step + 1} OF 3</small>
      <h2>Connect a local app</h2>
      <progress aria-label="Wizard progress" max="3" value={step + 1} />
      <article className="wizard">
        {step === 0 ? (
          <>
            <h3>Choose a framework</h3>
            <div>
              <label htmlFor="connect-framework">Framework</label>
              <select
                id="connect-framework"
                value={index}
                onChange={(e) => select(+e.target.value)}
              >
                {frameworks.map(([name], i) => (
                  <option key={name} value={i}>
                    {name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="connect-connection">Connection</label>
              <select
                id="connect-connection"
                value={Number(own)}
                onChange={(e) => custom(e.target.value === "1")}
              >
                <option value="0">Bundled example</option>
                <option value="1">My development app</option>
              </select>
            </div>
            {own && (
              <label>
                Loopback port
                <input
                  type="number"
                  min="1024"
                  max="65535"
                  value={value}
                  onChange={(e) => portInput(e.target.value)}
                />
              </label>
            )}
            {!valid && (
              <p role="alert">
                Choose an unused local port from 1024 to 65535 outside the
                workspace ports.
              </p>
            )}
            <p>
              Only use disposable local data. The adapter simulates errors
              inside isolated callbacks.
            </p>
            <button onClick={() => next()}>Open projects</button>
          </>
        ) : step === 1 ? (
          <>
            <h3>Authorize {label}</h3>
            {own ? (
              <>
                <p>
                  In the FAILFORGE directory, create a private pairing for this
                  port. Share the directory path with your development process
                  only.
                </p>
                <pre>
                  {'export FORGE_LINKS="$(mktemp -d)"\n.venv/bin/python forge_link.py ' +
                    port +
                    '\necho "$FORGE_LINKS"'}
                </pre>
                <p>
                  Copy {js ? "forge-link.mjs" : "forge_link.py"} into your
                  development app. Use {file} as the example for wiring the
                  sandbox, readiness callback and enabled scenarios. Set
                  FORGE_LINKS in the app terminal to the printed path.
                </p>
                <pre>{snippet}</pre>
                <p>
                  Bind the development service to 127.0.0.1:{port}. Stop the old
                  workspace before launching from the pairing terminal.
                </p>
                <pre>
                  {"FORGE_ROUTES='GET:" +
                    port +
                    ":/health,GET:" +
                    port +
                    ":/__failforge' ./start"}
                </pre>
              </>
            ) : (
              <>
                <p>
                  Stop the current launcher. In the FAILFORGE folder, run the
                  command below. It creates a temporary pairing and starts only
                  the selected example alongside the workspace.
                </p>
                {(index === 3 || index === 4) && (
                  <p>
                    Install the optional Python examples first with{" "}
                    <code>uv pip install -r requirements-examples.txt</code>.
                  </p>
                )}
                <pre>./try-adapter {slug}</pre>
              </>
            )}
            <p>
              After a restart, sign in and choose the same framework again. See
              CONNECT.md for the full integration guide.
            </p>
          </>
        ) : (
          <>
            <h3>Review the test contract</h3>
            <p>
              {label} · GET 127.0.0.1:{port}/health
            </p>
            <p>
              Expected HTTP 200 with JSON field ok set to true. Adjust the
              contract in Projects before saving.
            </p>
            <p>
              Dependency failure, timeout, recovery and duplicate replay are
              preselected. Disable any that the app does not authorize. Register
              the project and choose Run suite in Lab.
            </p>
            <button className="primary" onClick={() => next(port)}>
              Prepare configuration
            </button>
          </>
        )}
      </article>
      {step > 0 && <button onClick={() => set(step - 1)}>Back</button>}
      {step < 2 && (
        <button
          className="primary"
          disabled={!valid}
          onClick={() => set(step + 1)}
        >
          Continue
        </button>
      )}
    </section>
  );
}
