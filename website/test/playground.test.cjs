const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { existsSync } = require("node:fs");
const { chromium } = require("../../vscode-extension/node_modules/playwright");
const { createServer } = require("node:net");

let server, browser, base;
before(async () => {
  const probe = createServer();
  await new Promise(resolve => probe.listen(0, "127.0.0.1", resolve));
  const port = probe.address().port;
  await new Promise(resolve => probe.close(resolve));
  base = "http://127.0.0.1:" + port;
  server = spawn("python3", ["-m", "http.server", String(port), "--bind", "127.0.0.1", "--directory", "dist"], { stdio: "ignore" });
  for (let attempt=0; attempt<30; attempt++) {
    try { if ((await fetch(base)).ok) break; } catch { /* 啟動中 */ }
    await new Promise(resolve => setTimeout(resolve, 100));
  }
  const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
  browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || (existsSync(chrome) ? chrome : undefined) });
});
after(async () => { await browser?.close(); server?.kill(); });

test("首頁實際執行費氏數列，手機畫面完整呈現", { timeout: 24_000 }, async () => {
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 } });
  await page.goto(base);
  await page.getByRole("button", { name: "執行", exact: true }).click();
  await page.getByRole("status").filter({hasText: "執行完成"}).waitFor();
  assert.equal(await page.locator("#result").textContent(), "55\n");
  if (process.env.ABSTRACT_SITE_QA) await page.screenshot({ path: process.env.ABSTRACT_SITE_QA + "/abstract-home.png", fullPage:true });
  await page.setViewportSize({ width: 390, height: 844 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
  await page.getByRole("link", { name: "開啟 Playground" }).click();
  await page.getByRole("combobox", { name: "範例" }).selectOption("你好世界.抽");
  await page.getByRole("button", { name: "執行", exact: true }).click();
  await page.getByRole("status").filter({hasText: "執行完成"}).waitFor();
  assert.match(await page.locator("#result").textContent(), /你好，世界/);
  if (process.env.ABSTRACT_SITE_QA) await page.screenshot({ path: process.env.ABSTRACT_SITE_QA + "/abstract-mobile.png", fullPage:true });
  await page.close();
});
test("轉換、AST、設定套件、工作執行緒停止與重啟、文件搜尋", { timeout: 32_000 }, async () => {
  const page = await browser.newPage();
  await page.goto(base + "/playground/");
  await page.getByRole("combobox", { name: "轉換方言" }).selectOption("文言");
  await page.getByRole("status").filter({ hasText: "已轉換方言" }).waitFor();
  assert.match(await page.locator(".cm-content").textContent(), /曰/);
  await page.getByRole("button", { name: "語法樹", exact: true }).click();
  await page.locator("#inspection").getByRole("heading", { name: "語法樹" }).waitFor();
  await page.getByText("執行與方言設定", { exact: true }).click();
  await page.getByRole("textbox", { name: "別名套件 JSON 陣列" }).fill(
    JSON.stringify([{ 名稱: "短句", 版本: "1.0.0", 別名: { PRINT: ["有一說一"] } }]));
  await page.getByRole("button", { name: "套用設定" }).click();
  await page.getByRole("status").filter({ hasText: "已套用方言設定" }).waitFor();
  await page.getByRole("combobox", { name: "轉換方言" }).selectOption("實驗");
  await page.getByRole("status").filter({ hasText: "已轉換方言" }).waitFor();
  assert.match(await page.locator(".cm-content").textContent(), /有一說一/);
  await page.locator(".cm-content").fill("一直 包的 就 收。");
  await page.evaluate(() => { document.getElementById("run").click(); document.getElementById("stop").click(); });
  await page.getByRole("status").filter({ hasText: "已停止" }).waitFor();
  await page.getByRole("combobox", { name: "範例" }).selectOption("階乘.抽");
  await page.getByRole("button", { name: "執行", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "執行完成" }).waitFor();
  assert.equal(await page.locator("#result").textContent(), "120\n");
  await page.getByRole("combobox", { name: "執行後端" }).selectOption("vm");
  await page.getByRole("button", { name: "執行", exact: true }).click();
  await page.getByRole("heading", { name: "VM 執行軌跡" }).waitFor();
  assert.equal(await page.locator("#result").textContent(), "120\n");
  await page.getByRole("button", { name: "位元碼", exact: true }).click();
  await page.getByRole("heading", { name: "堆疊位元碼" }).waitFor();
  await page.getByRole("link", { name: "文件", exact: true }).click();
  await page.getByRole("searchbox", { name: "搜尋文件" }).fill("我要驗牌");
  await page.locator("#hits").getByRole("link").first().waitFor();
  await page.close();
});

test("編譯器實驗室在手機寬度比較真實後端、IR 與回放", {timeout:25_000}, async () => {
  const page=await browser.newPage({viewport:{width:390,height:844}});
  await page.goto(base+"/compiler/");
  await page.locator(".cm-content").fill("給到 值 = 6 * 7。\n銳評 值。");
  await page.getByRole("combobox",{name:"產物"}).selectOption("optimization");
  await page.getByRole("button",{name:"檢視產物"}).click();
  await page.getByRole("button",{name:"i32.const 42",exact:true}).waitFor();
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth === innerWidth));
  await page.getByRole("button",{name:"i32.const 42",exact:true}).click();
  await page.getByRole("button",{name:"比較執行"}).click();
  await page.getByRole("status").filter({hasText:"三個後端輸出一致"}).waitFor();
  assert.deepEqual(await page.locator("#inspection pre").allTextContents(),["42\n","42\n","42\n"]);
  if (process.env.ABSTRACT_SITE_QA) await page.screenshot({path:process.env.ABSTRACT_SITE_QA+"/compiler03.png",fullPage:true});
  await page.getByRole("button",{name:"記錄回放"}).click();
  await page.getByRole("status").filter({hasText:"回放已就緒"}).waitFor();
  await page.getByRole("button",{name:"上一步",exact:true}).click();
  assert.match(await page.locator("#inspection pre").textContent(),/事件 1 \/ 2/);
  await page.close();
});
