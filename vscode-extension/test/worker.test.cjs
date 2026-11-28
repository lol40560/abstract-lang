const { test, before, after } = require("node:test");
const assert = require("node:assert/strict");
const { createServer } = require("node:http");
const { existsSync, createReadStream } = require("node:fs");
const { resolve } = require("node:path");
const { chromium } = require("playwright");

const chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
let server, browser, page;
before(async () => {
  server = createServer((req, res) => {
    const url = new URL(req.url, "http://localhost");
    if (url.pathname === "/") {
      res.setHeader("Content-Type", "text/html");
      res.setHeader("Content-Security-Policy", "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'; worker-src blob:;");
      return res.end("<!doctype html><title>抽象 Worker 測試</title>");
    }
    const file = resolve("dist", "." + url.pathname);
    if (!file.startsWith(resolve("dist") + "/") || !existsSync(file)) { res.writeHead(404); return res.end(); }
    const type = file.endsWith(".js") ? "text/javascript" :
      file.endsWith(".wasm") ? "application/wasm" : "application/octet-stream";
    res.setHeader("Content-Type", type);
    createReadStream(file).pipe(res);
  });
  await new Promise(resolve => server.listen(0, "127.0.0.1", resolve));
  browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || (existsSync(chrome) ? chrome : undefined) });
  page = await browser.newPage();
  await page.goto("http://127.0.0.1:" + server.address().port);
  await page.evaluate(async () => {
    window.newAbstractWorker = async () => {
      const url = URL.createObjectURL(await (await fetch("/worker.js")).blob());
      const worker = new Worker(url);
      URL.revokeObjectURL(url);
      const names = ["pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "abstract.zip"];
      window.bootstrap = Object.fromEntries(await Promise.all(names.map(async name => [
        name, await (await fetch("/assets/" + name)).arrayBuffer(),
      ])));
      return worker;
    };
    window.worker = await window.newAbstractWorker();
    window.request = job => new Promise((resolve, reject) => {
      window.worker.onmessage = event => event.data.error
        ? reject(new Error(event.data.error + " " + event.data.detail)) : resolve(event.data.result);
      window.worker.onerror = event => reject(new Error(event.message));
      const assets = window.bootstrap;
      window.bootstrap = undefined;
      window.worker.postMessage({ id: 1, assets, job }, assets ? Object.values(assets) : []);
    });
  });
});

after(async () => {
  await browser?.close();
  await new Promise(resolve => server?.close(resolve));
});

test("瀏覽器執行同一套直譯器、虛擬模組及來源追蹤", async () => {
  const result = await page.evaluate(() => window.request({
    action: "run",
    source: "匯入 加法。給到 值 = 加法::雙倍（21）。開香檳 值。",
    modules: { "加法.抽": "出 術 雙倍（數） 歸 數 * 2。終。" },
    trace: true,
  }));
  assert.equal(result.output, "42\n");
  assert.ok(result.trace.some(item => item.span.file === "加法.抽" && item.depth === 1));
});

test("瀏覽器能力預設受限，語法錯誤保留位置", async () => {
  for (const s of [
    "匯入 檔案。檔案::讀取（「test」）。",
    "匯入 網路。網路::請求（「https://example.test」）。",
    "匯入 時間。時間::現在（）。",
  ]) {
    const result = await page.evaluate(source => window.request({ action: "run", source }), s);
    assert.equal(result.diagnostic.code, "E3002");
  }
  const result = await page.evaluate(() => window.request({
    action: "check", file: "測試.抽", source: "給到 甲 = 1。\n  若 真 則\n 曰 甲。",
  }));
  assert.equal(result.diagnostic.span.file, "測試.抽");
  assert.equal(result.diagnostic.span.line, 3);
});

test("停止真實的執行緒後可建立新直譯器", async () => {
  const result = await page.evaluate(async () => {
    const old = window.worker;
    old.postMessage({ id: 7, job: { action: "run", source: "無限續杯 包的 直接 收。" } });
    old.terminate();
    window.worker = await window.newAbstractWorker();
    return window.request({ action: "run", source: "開香檳 120。" });
  });
  assert.equal(result.output, "120\n");
});
