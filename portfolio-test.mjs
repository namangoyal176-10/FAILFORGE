import { readFile } from "node:fs/promises";
import { chromium, firefox } from "playwright-core";
import assert from "node:assert/strict";

const browser = process.env.QA_BROWSER === "firefox"
  ? await firefox.launch()
  : await chromium.launch({channel: "chrome"});
try {
  for (const width of [320, 375, 768, 1024, 1440]) {
    const page = await browser.newPage({viewport:{width,height:900}});
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    page.on("request", request => {
      if (!request.url().startsWith("file:")) errors.push(request.url());
    });
    await page.goto(new URL("./docs/index.html", import.meta.url).href);
    const tag = "v" + JSON.parse(await readFile(
      new URL("./package.json", import.meta.url), "utf8")).version;
    const repo = "https://github.com/namangoyal176-10/FAILFORGE";
    for (const suffix of ["/archive/refs/tags/" + tag + ".zip", "/releases/tag/" + tag]) {
      assert.equal(await page.locator('a[href="' + repo + suffix + '"]').count(), 1);
    }
    assert((await page.locator("#install pre").innerText()).includes("--branch " + tag + " "));
    assert.equal(await page.locator("img").evaluateAll(images =>
      images.length === 2 && images.every(image => image.naturalWidth > 0)), true);
    const media = await page.locator("video, .gallery img").evaluateAll(nodes =>
      nodes.map(el => [el.clientWidth, el.clientHeight, Number(el.getAttribute("width")) / Number(el.getAttribute("height"))]));
    for (const [w,h,ratio] of media) {
      assert(w > 0 && w <= width && h > 0);
      assert(Math.abs(w / h - ratio) < 0.05);
    }
    assert(await page.locator("pre").evaluate(el => el.scrollWidth <= el.clientWidth || innerWidth > 900));
    const film = page.locator("video");
    assert.equal(await film.getAttribute("src"), await page.locator("a[download]").getAttribute("href"));
    if (process.env.QA_BROWSER === "chrome" && [375, 1440].includes(width)) {
      const result = await film.evaluate(async video => {
        video.muted = true;
        await video.play();
        await new Promise((resolve, reject) => {
          video.onseeked = resolve;
          video.onerror = reject;
          video.currentTime = 42;
        });
        video.pause();
        return [video.videoWidth, video.videoHeight, Math.round(video.duration)];
      });
      assert.deepEqual(result, [1600, 900, 75]);
    }
    await page.locator("summary").click();
    assert.equal(await page.locator("details").evaluate(el => el.open), true);
    await page.locator("summary").click();
    for (const link of await page.locator('a[href^="#"]').all()) {
      const target = await link.getAttribute("href");
      await link.click();
      assert.equal(new URL(page.url()).hash, target);
      assert.equal(await page.locator(target).count(), 1);
    }
    for (const [name, expected] of [["Timeout","600 ms"],["Database","0 partial orders"],["Replay","1 charge"]]) {
      const button = page.getByRole("button",{name});
      await button.click();
      assert.equal(await button.getAttribute("aria-pressed"),"true");
      assert.equal(await page.locator("#good").textContent(),expected);
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    assert.deepEqual(errors, []);
    if (process.env.QA_CAPTURE === "1" && [375,1440].includes(width)) {
      await page.evaluate(() => window.scrollTo(0,0));
      await page.screenshot({path: `captures/site-${width}.png`,fullPage:true});
    }
    await page.close();
    console.log("Portfolio passed", width);
  }
} finally {
  await browser.close();
}
