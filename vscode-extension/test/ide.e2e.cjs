const { test } = require("node:test");
const assert = require("node:assert/strict");
const { existsSync } = require("node:fs");
const { chromium } = require("playwright");

const base = process.env.ABSTRACT_IDE_URL || "http://127.0.0.1:3000";
const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const fail = error => error instanceof Error ? error.message : String(error);

test("OpenVSCode Server 執行範例、瀏覽語法樹並暫停除錯", { timeout: 100_000 }, async () => {
  for (let i = 0; i < 25; i++) {
    try { if ((await fetch(base)).ok) break; } catch { /* IDE 正在啟動。 */ }
    await new Promise(resolve => setTimeout(resolve, 500));
  }
  const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || (existsSync(chrome) ? chrome : undefined) });
  const page = await browser.newPage({ viewport: { width: 1440, height: 920 } });
  const errors = [];
  page.on("pageerror", error => errors.push(fail(error)));
  page.on("console", message => { if (message.type() === "error") errors.push(message.text()); });
  page.on("requestfailed", request => errors.push(request.url() + " " + request.failure()?.errorText));
  try {
    await page.goto(base + "/?folder=/home/workspace");
    const example = page.getByText("費氏數列.抽", { exact: true }).first();
    await example.waitFor({ timeout: 28_000 });
    const trust = page.getByRole("button", { name: "Yes, I trust the authors" });
    if (await trust.isVisible()) await trust.click();
    await example.click();
    const run = page.locator(".editor-actions").getByRole("button", { name: /執行/ }).first();
    await run.waitFor({ timeout: 14_000 });
    await run.click();
    const frames = page.frameLocator("iframe.webview").frameLocator("iframe");
    await frames.locator("#status").filter({ hasText: /執行完成/ }).waitFor({ timeout: 35_000 });
    assert.equal((await frames.locator("#output").innerText()).trim(), "55");
    const stop = frames.getByRole("button", { name: "停止" });
    assert.equal(await stop.count(), 1);
    const workspaceTab = page.locator(".tabs-container").getByText("費氏數列.抽", { exact: true }).first();
    await workspaceTab.click();
    const ast = page.getByRole("button", { name: /檢查語法樹與記號/ }).first();
    await ast.click({ timeout: 8000 });
    await page.getByText("詞法記號", { exact: true }).waitFor({ timeout: 12_000 });
    if (process.env.ABSTRACT_DESKTOP_SCREENSHOT) await page.screenshot({ path: process.env.ABSTRACT_DESKTOP_SCREENSHOT });
    if (process.env.ABSTRACT_MOBILE_SCREENSHOT) {
      await page.setViewportSize({ width: 430, height: 900 });
      await page.screenshot({ path: process.env.ABSTRACT_MOBILE_SCREENSHOT });
    }
    await page.setViewportSize({ width: 1440, height: 920 });
    await workspaceTab.click();
    await page.locator(".editor-actions").getByRole("button", { name: /除錯/ }).first().click({ timeout: 12_000 });
    await page.locator(".debug-toolbar").waitFor({ timeout: 15_000 });
    await page.getByText("目前可見變數", { exact: true }).first().waitFor({ timeout: 12_000 });
    await page.locator(".debug-toolbar").getByRole("button", { name: /Continue/ }).click({ timeout: 5000 });
    await page.locator(".debug-toolbar").waitFor({ state: "hidden", timeout: 10_000 });
    await workspaceTab.click();
    await page.locator(".monaco-editor .view-lines").first().click({position:{x:26,y:12}});
    const apple = await page.evaluate(() => navigator.platform.includes("Mac"));
    await page.keyboard.press(apple ? "Meta+A" : "Control+A");
    await page.keyboard.insertText("開香檳 1。");
    await page.locator(".monaco-editor .squiggly-warning").first().waitFor({ timeout: 12_000 });

  } catch (error) {
    if (process.env.ABSTRACT_FAILURE_SCREENSHOT) await page.screenshot({ path: process.env.ABSTRACT_FAILURE_SCREENSHOT });
    const snapshot = (await page.locator("body").innerText()).slice(0, 2500);
    throw new Error(fail(error) + "\n瀏覽器訊息\n" + errors.slice(-14).join("\n") + "\n介面\n" + snapshot);
  } finally {
    await browser.close();
  }
});
