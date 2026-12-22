import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import { chromium, firefox } from "playwright-core";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const browserName = process.env.QA_BROWSER || "chrome";
const browser =
  browserName === "firefox"
    ? await firefox.launch()
    : await chromium.launch({ channel: "chrome" });
const total = async (page) =>
  await (
    await page.request.get("http://127.0.0.1:8712/total", {
      headers: { Authorization: "Bearer " + process.env.FAILFORGE_TOKEN },
    })
  ).json();
try {
  for (const [width, height] of [
    [1440, 900],
    [768, 1024],
    [375, 812],
  ]) {
    const page = await browser.newPage({
      viewport: { width, height },
      reducedMotion: "reduce",
    });
    page.setDefaultTimeout(16000);
    const errors = [];
    page.on("pageerror", (e) => errors.push(e.message));
    page.on("console", (msg) => {
      if (
        msg.type() === "error" &&
        !/^Failed to load resource: the server responded with a status of (403|409)\b/.test(
          msg.text(),
        )
      )
        errors.push(msg.text());
    });
    const button = (name) =>
      page.getByRole("button", { name, exact: typeof name === "string" });
    const click = (name) => button(name).click();
    const fit = async () => {
      assert.equal(
        await page.evaluate(
          () => document.documentElement.scrollWidth <= innerWidth,
        ),
        true,
        "overflow " + width,
      );
      assert.deepEqual(
        await page.evaluate(() => {
          const items = [...document.querySelectorAll("button,input,select")];
          const rects = items.map((x) => x.getBoundingClientRect());
          return items
            .filter((el, i) => {
              const r = rects[i];
              return (
                !el.matches(":disabled") &&
                (!r.width ||
                  !r.height ||
                  r.left < 0 ||
                  r.right > innerWidth + 1 ||
                  rects.some(
                    (q, j) =>
                      j !== i &&
                      Math.min(r.right, q.right) - Math.max(r.left, q.left) >
                        1 &&
                      Math.min(r.bottom, q.bottom) - Math.max(r.top, q.top) > 1,
                  ))
              );
            })
            .map((x) => x.outerHTML);
        }),
        [],
      );
    };
    await page.goto("http://127.0.0.1:5173/");
    await page.getByLabel("Username").fill("qa");
    await page.getByLabel("Password").fill(process.env.QA_PASSWORD);
    await click("Sign in");
    await page.getByRole("button", { name: "Home", exact: true }).waitFor();
    await page.addScriptTag({ path: "node_modules/axe-core/axe.min.js" });
    const audit = async () => {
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
    };
    await audit();

    await fit();
    assert.equal(await page.locator("html").getAttribute("lang"), "en");
    await page.keyboard.press("Tab");
    assert.equal(await page.locator(":focus").innerText(), "Home");
    const bg = () =>
      page
        .locator(".min-h-screen")
        .evaluate((el) => getComputedStyle(el).backgroundColor);
    const dark = await bg();
    await click(/Light/);
    assert.notEqual(await bg(), dark);
    await click(/Dark/);
    assert.equal(await bg(), dark);
    await click("Plans");
    await page.getByText(/4,999/).waitFor();
    await fit();
    await click("Home");
    await click("Add project");
    await fit();
    await page.getByLabel("name", { exact: true }).fill("QA " + width);
    await click("Register");
    await page.getByRole("alert").filter({ hasText: "403" }).waitFor();
    await page.getByLabel("port", { exact: true }).fill("8711");
    await page.getByLabel("path", { exact: true }).fill("/fixed/health");
    await click("Register");
    await page.getByLabel("Target project").waitFor();
    assert.equal(
      await page.locator("option:checked").innerText(),
      "QA " + width,
    );
    await click("Projects");
    await page
      .getByText(new RegExp("QA " + width + " •"))
      .first()
      .waitFor();
    await page.getByLabel("Search projects").fill("QA " + width);
    await page.getByLabel("Filter environment").selectOption("local");
    await click("Edit");
    await page.getByLabel("environment", { exact: true }).fill("preview");
    await click("Save changes");
    await page.getByLabel("Target project").waitFor();
    await click("Projects");
    await page.getByLabel("Filter environment").selectOption("preview");
    await page.getByLabel("Search projects").fill("QA " + width);
    page.once("dialog", (dialog) => dialog.accept());
    await click("Delete");
    await page
      .getByText(new RegExp("QA " + width + " •"))
      .waitFor({ state: "detached" });
    await click("Lab");
    await page.getByLabel("Requests").fill("101");
    await click(/Run suite/);
    await page.getByRole("alert").filter({ hasText: "whole number" }).waitFor();
    await page.getByLabel("Requests").fill("5");
    await click("Home");
    const before = await total(page);
    await click(/Run demo comparison/);
    await button(/Cancel/).waitFor();
    await button(/Run suite/).waitFor();
    assert.equal(await total(page), before + 2);
    await page.locator(".recharts-surface").first().waitFor();
    await page.locator(".recharts-area-curve").first().waitFor();
    await fit();
    await audit();
    await page.getByText("Project trend", { exact: true }).waitFor();
    await page
      .getByText("Readiness after interruption", { exact: true })
      .waitFor();
    if (process.env.QA_CAPTURE === "1" && width !== 768) {
      const desktop = width === 1440;
      await page.setViewportSize({ width, height: desktop ? 1120 : 1080 });
      await page.evaluate(async () => {
        await document.fonts.ready;
        window.scrollTo(0, 0);
      });
      await page.mouse.move(0, 0);
      await page.screenshot({
        path: `captures/${desktop ? "desktop" : "mobile"}.png`,
        animations: "disabled",
      });
      await page.setViewportSize({ width, height });
    }
    await click(/broken · 80.7/);
    await page.getByRole("heading", { name: "Forge Store broken" }).waitFor();
    await click(/fixed · 100/);
    for (const [format, prefix] of [
      ["pdf", "%PDF"],
      ["csv", "category"],
      ["json", "{"],
    ]) {
      const pending = page.waitForEvent("download");
      await click("↓ " + format);
      const download = await pending;
      assert.equal(download.suggestedFilename(), "forge." + format);
      assert(
        (await readFile(await download.path())).toString().startsWith(prefix),
      );
    }
    await click("History");
    await fit();
    await page.locator("article button").first().click();
    await page.getByText("Evidence", { exact: true }).waitFor();
    await page.getByLabel("Requests").fill("100");
    const started = page.waitForRequest(
      (r) => r.method() === "POST" && r.url().includes("/run/"),
    );
    await click(/Run suite/);
    await started;
    await page.waitForTimeout(300);
    await click(/Cancel/);
    await page.getByRole("alert").filter({ hasText: "Cancelled" }).waitFor();
    await click("Compare demos");
    await button(/Cancel/).waitFor();
    await button(/Run suite/).waitFor();
    assert.equal(await total(page), before + 4);
    await click("Connect");
    await page.getByRole("heading", { name: "Connect a local app" }).waitFor();
    await fit();
    const choice = width === 1440 ? 2 : width === 768 ? 3 : 4;
    await page
      .getByLabel("Framework", { exact: true })
      .selectOption(String(choice));
    await click("Continue");
    await fit();
    await page
      .getByText(
        "./try-adapter " +
          ["fastapi", "node", "express", "django", "flask"][choice],
        { exact: true },
      )
      .waitFor();
    await click("Continue");
    await click("Prepare configuration");
    assert.equal(
      await page.getByLabel("port", { exact: true }).inputValue(),
      String(18992 + choice),
    );
    assert.equal(
      await page.locator('input[name="scenarios"]:checked').count(),
      4,
    );
    await click("Connect");
    await click("Open projects");
    await page
      .getByLabel("Start from a saved configuration")
      .selectOption("-1");
    await page.getByLabel("name", { exact: true }).fill("Linked " + width);
    assert.equal(
      await page.locator('input[name="scenarios"]:checked').count(),
      4,
    );
    await fit();
    await click("Register");
    await page.getByText("Paired scenarios", { exact: true }).waitFor();
    await page.getByLabel("Requests").fill("2");
    for (let run = 0; run < 2; run++) {
      await click(/Run suite/);
      await button(/Cancel/).waitFor();
      await button(/Run suite/).waitFor();
      await page.getByText(/Adapter startup/).waitFor();
      await page.getByText(/Adapter duplicate replay/).waitFor();
    }
    await page.getByText("Same test configuration.", { exact: true }).waitFor();
    await fit();
    await audit();
    await click("Agent");
    await page.getByText("Disconnected", { exact: true }).waitFor();
    await click("Generate pairing code");
    await page.locator(".ticket").waitFor();
    await fit();
    await audit();
    if (width === 375) {
      // Only the final viewport pairs. Direct runs stay locked after pairing.
      const terminal = spawn(
        ".venv/bin/python",
        [
          "-u",
          "-c",
          [
            "import agent,sys,httpx",
            "with httpx.Client(base_url=agent.BASE, trust_env=False) as client:",
            " agent.listen(client,sys.stdin.readline().strip(),sys.stdin)",
          ].join("\n"),
        ],
        { cwd: process.env.QA_WORKSPACE, stdio: ["pipe", "pipe", "ignore"] },
      );
      try {
        terminal.stdin.write(
          (await page.locator(".ticket").innerText()) + "\n",
        );
        createInterface({ input: terminal.stdout }).on("line", (line) => {
          const match = line.match(/^Type (approve [a-f0-9]{6}) to run once/);
          if (match) terminal.stdin.write(match[1] + "\n");
        });
        await page.getByText("Connected", { exact: true }).waitFor();
        await page.getByLabel("Agent project").selectOption("2");
        await page.getByLabel("Baseline requests").fill("2");
        await click("Request approval");
        await page
          .getByText("Approved in local terminal · Saved locally", {
            exact: true,
          })
          .waitFor();
        await click("Agent");
        await page.getByText("Connected", { exact: true }).waitFor();
        await click("Revoke access");
        await page.getByText("Disconnected", { exact: true }).waitFor();
        console.log("PASS local terminal approval and synchronization");
      } finally {
        terminal.kill();
      }
    } else {
      await click("Revoke access");
    }
    await page.locator(".ticket").waitFor({ state: "detached" });
    await page.reload();
    await page.getByRole("button", { name: "History" }).click();
    await page.locator("article button").first().waitFor();
    await click(/Sign out/);
    await page.getByLabel("Username").waitFor();
    assert.deepEqual(errors, []);
    console.log("PASS", width, height);
    await page.close();
  }
} finally {
  await browser.close();
}
