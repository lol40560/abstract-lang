let runtime;
const embeddedOrigin = "https://abstract-runtime.invalid/";
const binaryTypes = {
  "pyodide.asm.wasm": "application/wasm",
  "python_stdlib.zip": "application/zip",
  "pyodide-lock.json": "application/json",
};

async function initialize(assets) {
  if (!assets) throw new Error("未接收到直譯器資源。");
  const archive = assets["abstract.zip"];
  delete assets["abstract.zip"];
  globalThis.fetch = async request => {
    const url = typeof request === "string" ? request : request.url || String(request);
    const name = url.startsWith(embeddedOrigin) && url.slice(embeddedOrigin.length);
    if (!name || !Object.hasOwn(binaryTypes, name) || !assets[name]) {
      throw new TypeError("抽象執行緒只會讀取封裝的直譯器資源。");
    }
    return new Response(assets[name], { headers: { "Content-Type": binaryTypes[name] } });
  };
  const py = await globalThis.loadPyodide({ indexURL: embeddedOrigin });
  py.unpackArchive(archive, "zip", { extractDir: "/app" });
  py.runPython("import sys\nsys.path.insert(0, '/app')\nfrom abstract.lab import request");
  return py.globals.get("request");
}

self.onmessage = async ({ data }) => {
  const { id, assets, job } = data;
  try {
    runtime ||= initialize(assets);
    const execute = await runtime;
    self.postMessage({ id, result: JSON.parse(execute(JSON.stringify(job))) });
  } catch (error) {
    runtime = undefined;
    self.postMessage({ id, error: "直譯器無法完成這次作業。", detail: String(error) });
  }
};
