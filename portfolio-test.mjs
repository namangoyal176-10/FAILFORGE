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
    assert.equal(await page.locator("img").evaluateAll(images =>
      images.length === 2 && images.every(image => image.naturalWidth > 0)), true);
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
