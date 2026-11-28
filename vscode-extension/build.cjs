const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const path = require("node:path");
const esbuild = require("esbuild");

async function build() {
  const assets = "dist/assets";
  fs.mkdirSync(assets, { recursive: true });
  const pyodide = path.dirname(require.resolve("pyodide"));
  for (const file of ["pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"]) {
    fs.copyFileSync(path.join(pyodide, file), path.join(assets, file));
  }
  fs.copyFileSync(path.join(pyodide, "README.md"), path.join(assets, "Pyodide-README.md"));
  if (fs.existsSync(path.join(pyodide, "LICENSE"))) {
    fs.copyFileSync(path.join(pyodide, "LICENSE"), path.join(assets, "Pyodide-LICENSE"));
  }
  const notices = require("../scripts/dependency_notices.cjs");
  fs.writeFileSync("dist/THIRD-PARTY-NOTICES.txt", notices(process.cwd(),
    name => name.startsWith("vscode-language") || name === "vscode-jsonrpc" || name === "minimatch"));
  fs.copyFileSync("src/panel.css", "dist/panel.css");
  fs.writeFileSync("dist/worker.js", Buffer.concat([
    fs.readFileSync(path.join(pyodide, "pyodide.asm.js")), Buffer.from("\n"),
    fs.readFileSync(path.join(pyodide, "pyodide.js")), Buffer.from("\n"), fs.readFileSync("src/worker.js"),
  ]));
  const python = process.env.ABSTRACT_PYTHON || "python3";
  const result = spawnSync(python, ["../scripts/extension_assets.py"], { stdio: "inherit" });
  if (result.status !== 0) throw new Error("無法封裝直譯器。");
  await Promise.all([
    esbuild.build({ entryPoints: ["src/desktop.js"], outfile: "dist/desktop.cjs", bundle: true,
      external: ["vscode"], platform: "node", format: "cjs", target: "node20" }),
    esbuild.build({ entryPoints: ["src/browser.js"], outfile: "dist/browser.cjs", bundle: true,
      external: ["vscode"], platform: "browser", format: "cjs", target: "es2022" }),
    esbuild.build({ entryPoints: ["src/panel.js"], outfile: "dist/panel.js", bundle: true,
      platform: "browser", target: "es2022", format: "iife" }),
  ]);
}
build().catch(error => { console.error(error); process.exitCode = 1; });
