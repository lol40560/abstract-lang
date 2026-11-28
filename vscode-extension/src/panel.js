/* global acquireVsCodeApi */
const vscode = acquireVsCodeApi();
const status = document.querySelector("#status");
const output = document.querySelector("#output");
const config = document.body.dataset;
let worker;
let workerBoot;
let timer;
const queue = [];
let active;

function dispose() {
  clearTimeout(timer);
  worker?.terminate();
  worker = undefined;
  workerBoot = undefined;
}

function stop(error = "執行已停止。") {
  dispose();
  if (active) vscode.postMessage({ id: active.id, error });
  for (const job of queue.splice(0)) vscode.postMessage({ id: job.id, error });
  if (active?.job.action === "run") {
    status.textContent = error;
    output.textContent = "";
  }
  active = undefined;
}

async function next() {
  if (active || !queue.length) return;
  const current = active = queue.shift();
  const show = current.job.action === "run";
  if (show) {
    status.textContent = worker ? "執行中" : "載入直譯器…";
    output.textContent = "";
  }
  try {
    if (!workerBoot) {
      workerBoot = Promise.all([
        fetch(config.worker).then(response => {
          if (!response.ok) throw new Error("無法載入執行緒。");
          return response.blob();
        }),
        Promise.all(["pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "abstract.zip"].map(async name => {
          const response = await fetch(new URL(name, config.assets));
          if (!response.ok) throw new Error("無法載入直譯器資源。");
          return [name, await response.arrayBuffer()];
        })),
      ]).then(([script, binaries]) => {
        const url = URL.createObjectURL(script);
        try {
          return { instance: new Worker(url), assets: Object.fromEntries(binaries) };
        } finally {
          URL.revokeObjectURL(url);
        }
      });
    }
    const fresh = !worker;
    timer = setTimeout(() => stop(fresh ? "直譯器載入超時。" : "執行超時，已終止執行緒。"), fresh ? 25_000 : 5000);
    const { instance, assets } = await workerBoot;
    if (active !== current) {
      if (instance !== worker) instance.terminate();
      return;
    }
    worker = instance;
    worker.onmessage = ({ data }) => {
      if (active !== current || current.id !== data.id) return;
      clearTimeout(timer);
      if (data.error) dispose();
      if (show) {
        const r = data.result;
        status.textContent = r?.ok ? "執行完成　" + r.steps + " 步 · " + r.milliseconds + " ms"
          : (r?.diagnostic ? "[" + r.diagnostic.code + "] " + r.diagnostic.title : data.error || "執行失敗");
        const issue = r?.diagnostic;
        output.textContent = (r?.output || "") + (issue
          ? "\n" + issue.span.file + ":" + issue.span.line + ":" + issue.span.column + "\n" + issue.message +
            (issue.suggestion ? "\n建議：" + issue.suggestion : "") +
            issue.stack.slice().reverse().map(frame => "\n  於 " + frame.name + "（" + frame.span.file + ":" + frame.span.line + "）").join("")
          : "");
        vscode.setState({ status: status.textContent, output: output.textContent });
      }
      vscode.postMessage(data);
      active = undefined;
      next();
    };
    worker.onerror = () => stop("無法啟動直譯器執行緒。");
    const bootstrap = fresh ? assets : undefined;
    worker.postMessage({ ...current, assets: bootstrap }, bootstrap ? Object.values(bootstrap) : []);
  } catch (error) {
    if (active === current) stop(String(error));
  }
}

const previous = vscode.getState();
if (previous) {
  status.textContent = previous.status;
  output.textContent = previous.output;
}
document.querySelector("#stop").addEventListener("click", () => vscode.postMessage({ stop: true }));
window.addEventListener("message", ({ data }) => {
  if (data.stop) return stop();
  if (data.id && data.job) {
    if (data.job.action === "run") queue.unshift(data);
    else queue.push(data);
    next();
  }
});
vscode.postMessage({ ready: true });
