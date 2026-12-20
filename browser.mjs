import { chromium } from "playwright-core";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const browser = await chromium.launch({ channel: "chrome" });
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
    await page.locator("h1").waitFor();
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
    await page.getByRole("combobox").waitFor();
    assert.equal(
      await page.locator("option:checked").innerText(),
      "QA " + width,
    );
    await click("Projects");
    await page
      .getByText(new RegExp("QA " + width + " •"))
      .first()
      .waitFor();
    await click("Lab");
    await page.getByLabel("Requests").fill("101");
    await click(/Run suite/);
    await page.getByRole("alert").filter({ hasText: "whole number" }).waitFor();
    await page.getByLabel("Requests").fill("5");
    await click("Home");
    const before = await (
      await page.request.get("http://127.0.0.1:8712/total")
    ).json();
    await click(/Run demo comparison/);
    await button(/Cancel/).waitFor();
    await button(/Run suite/).waitFor();
    assert.equal(
      await (await page.request.get("http://127.0.0.1:8712/total")).json(),
      before + 2,
    );
    await page.locator(".recharts-surface").first().waitFor();
    await page.locator(".recharts-area-curve").first().waitFor();
    await fit();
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
    assert.equal(
      await (await page.request.get("http://127.0.0.1:8712/total")).json(),
      before + 4,
    );
    await page.reload();
    await page.getByRole("button", { name: "History" }).click();
    await page.locator("article button").first().waitFor();
    assert.deepEqual(errors, []);
    console.log("PASS", width, height);
    await page.close();
  }
} finally {
  await browser.close();
}
