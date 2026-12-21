import { chromium, firefox } from "playwright-core";
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { randomBytes } from "node:crypto";
const workspace = process.env.QA_WORKSPACE;
assert(workspace && process.env.QA_PASSWORD);
const token = (arg) =>
  execFileSync(".venv/bin/python", ["accounts.py", arg], {
    cwd: workspace,
    encoding: "utf8",
  }).trim();
const browser =
  process.env.QA_BROWSER === "firefox"
    ? await firefox.launch()
    : await chromium.launch({ channel: "chrome" });
try {
  const page = await browser.newPage({ reducedMotion: "reduce" });
  page.setDefaultTimeout(12000);
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const fill = (label, text) =>
    page.getByLabel(label, { exact: true }).fill(text);
  const click = (name) =>
    page.getByRole("button", { name, exact: true }).click();
  const screen = (name) =>
    page.getByRole("heading", { name, exact: true }).waitFor();
  const check = async (mode) => {
    for (const [width, height] of [
      [1440, 900],
      [375, 812],
    ]) {
      await page.setViewportSize({ width, height });
      assert(
        await page.evaluate(
          () =>
            document.documentElement.scrollWidth <= innerWidth &&
            [...document.querySelectorAll("button,input")].every((e) => {
              const r = e.getBoundingClientRect();
              return r.left >= 0 && r.right <= innerWidth + 1 && r.height >= 32;
            }),
        ),
      );
      const violations = await page.evaluate(async () =>
        (
          await window.axe.run(document, {
            runOnly: {
              type: "tag",
              values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"],
            },
          })
        ).violations.map((v) => [v.id, v.nodes.map((n) => n.target)]),
      );
      assert.deepEqual(violations, []);
      console.log("Layout and accessibility", mode, width);
    }
  };
  const password = () => randomBytes(24).toString("hex");
  const first = password(),
    second = password();
  const replace = async (value) => {
    await fill("New password", value);
    await fill("Confirm password", value);
  };
  await page.clock.install();
  await page.goto("http://127.0.0.1:5173/");
  await screen("Set up your workspace");
  await page.addScriptTag({ path: "node_modules/axe-core/axe.min.js" });
  await check("setup");
  await fill("Username", "qa");
  await fill("Setup token", token("--setup-token"));
  await replace("too-short");
  await click("Create owner account");
  await page.getByRole("alert").filter({ hasText: "passphrase" }).waitFor();
  await replace(first);
  await fill("Confirm password", "mismatch");
  await click("Create owner account");
  await page.getByRole("alert").filter({ hasText: "do not match" }).waitFor();
  await replace(first);
  await click("Create owner account");
  await screen("Sign in");
  await check("login");
  await fill("Password", first);
  await click("Sign in");
  await click("Change password");
  await screen("Change password");
  await check("change");
  await fill("Current password", first);
  await replace(second);
  await click("Change password");
  await screen("Sign in");
  await fill("Password", second);
  await click("Sign in");
  await click("Sign out · qa");
  await click("Forgot password?");
  await screen("Reset password");
  await check("recover");
  await fill("Username", "qa");
  await fill("Recovery token", token("--recover=qa"));
  await replace(process.env.QA_PASSWORD);
  await click("Reset password");
  await screen("Sign in");
  await fill("Password", process.env.QA_PASSWORD);
  await click("Sign in");
  await click("Sign out · qa");
  await screen("Sign in");
  await fill("Username", "qa");
  await fill("Password", process.env.QA_PASSWORD);
  const loaded = ["projects", "runs", "total"].map((path) =>
    page.waitForResponse(
      (r) =>
        r.request().method() === "GET" &&
        r.url().endsWith("/" + path) &&
        r.ok(),
    ),
  );
  await click("Sign in");
  await Promise.all(loaded);
  await page.getByRole("button", { name: "Home", exact: true }).waitFor();
  await page.clock.fastForward(1755000);
  await click("Stay signed in");
  await page.getByText(/Your session ends/).waitFor({ state: "detached" });
  console.log("PASS simulated idle warning and explicit renewal");
  // Revoke the active QA session outside the UI, then exercise session restoration.
  assert.equal(
    await page.evaluate(
      async () =>
        (
          await fetch("http://127.0.0.1:8712/logout", {
            method: "DELETE",
            headers: {
              Authorization: "Bearer " + sessionStorage.getItem("session"),
            },
          })
        ).status,
    ),
    200,
  );
  await page.reload();
  await page.getByText(/Session expired or revoked/).waitFor();
  assert(await page.evaluate(() => !sessionStorage.getItem("session")));
  assert.deepEqual(errors, []);
  console.log("PASS account lifecycle");
} finally {
  await browser.close();
}
