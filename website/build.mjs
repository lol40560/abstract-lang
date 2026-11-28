import * as fs from "node:fs/promises";
import path from "node:path";
import { spawnSync } from "node:child_process";
import { build } from "esbuild";
import MarkdownIt from "markdown-it";
import notices from "../scripts/dependency_notices.cjs";

const root = path.resolve("..");
const dist = path.resolve("dist");
const ide = path.join(root, "vscode-extension");
const result = spawnSync("node", ["build.cjs"], { cwd: ide, stdio: "inherit" });
if (result.status !== 0) throw new Error("無法編譯共用瀏覽器直譯器。");
await fs.mkdir(path.join(dist, "runtime"), { recursive: true });
await fs.mkdir(path.join(dist, "docs"), { recursive: true });
await fs.mkdir(path.join(dist, "playground"), { recursive: true });
await fs.mkdir(path.join(dist, "compiler"), { recursive: true });
await fs.writeFile(path.join(dist,"THIRD-PARTY-NOTICES.txt"), notices(process.cwd(),
  name => /^(?:codemirror|@codemirror\/|@lezer\/|@marijn\/|style-mod|crelt|w3c-keyname)/u.test(name)));
const target = path.join(ide, "dist");
await Promise.all([
  fs.copyFile(path.join(target, "worker.js"), path.join(dist, "runtime/worker.js")),
  fs.copyFile(path.join(root, "LICENSE"), path.join(dist, "LICENSE")),
  fs.copyFile(path.join(ide, "media/pyodide-LICENSE.txt"), path.join(dist, "runtime/pyodide-LICENSE.txt")),
  fs.copyFile(path.join(ide, "media/cpython-LICENSE.txt"), path.join(dist, "runtime/cpython-LICENSE.txt")),
  ...["pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "abstract.zip"].map(file =>
    fs.copyFile(path.join(target, "assets", file), path.join(dist, "runtime", file))),
  fs.copyFile("src/site.css", path.join(dist, "site.css")),
  build({ entryPoints: ["src/play.js", "src/search.js"], outdir: dist, bundle: true, format: "esm", target: "es2022" }),
]);
const content = JSON.parse(await fs.readFile(path.join(target, "content.json"), "utf8"));
const order = [
  ["start", "快速開始", "入門.md"], ["install", "安裝指南", "安裝.md"],
  ["syntax", "語法參考與方言比較", "語法.md"], ["spec", "語言規格", "LANGUAGE_SPEC.md"],
  ["library", "標準函式庫", "標準函式庫.md"], ["examples", "程式範例", "@examples"],
  ["packages", "套件", "@packages"], ["tools", "開發工具", "工具.md"], ["migrate", "0.1 遷移指南", "遷移.md"],
  ["backends", "執行後端", "後端.md"], ["benchmarks", "效能測試", "效能.md"], ["contribute", "貢獻指南", "CONTRIBUTING.md"],
  ["changelog", "版本更新", "CHANGELOG.md"], ["architecture", "執行架構", "ARCHITECTURE.md"],
  ["security", "安全模型", "SECURITY.md"],
];
const md = new MarkdownIt({ html: false, linkify: false });
const esc = value => String(value).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;").replaceAll('"', "&quot;");
const raw = Object.fromEntries(await Promise.all(order.map(async ([slug, name, source]) => {
  let file = source.startsWith("@") ? source.slice(1) + "/README.md" : source.startsWith("docs/") ? source : "docs/" + source;
  if (["LANGUAGE_SPEC.md", "CHANGELOG.md", "ARCHITECTURE.md", "SECURITY.md", "CONTRIBUTING.md"].includes(source)) file = source;
  const text = await fs.readFile(path.join(root, file), "utf8").catch(() => "");
  return [slug, text || "# " + name + "\n\n請參閱專案 README 中的本機操作方式。"];
})));
const lookup = new Map(order.map(([slug, , src]) => [src, slug]));
md.renderer.rules.link_open = (tokens, idx, options, env, self) => {
  const target = tokens[idx].attrGet("href");
  if (target && !/^([a-z]+:|#)/i.test(target)) {
    const clean = target.split("#")[0];
    let name = clean.split("/").at(-1);
    if (clean.endsWith("examples/README.md")) name = "@examples";
    if (clean.endsWith("packages/README.md")) name = "@packages";
    if (lookup.has(name)) tokens[idx].attrSet("href", "./" + lookup.get(name) + ".html");
    else if (name === "GRAMMAR.ebnf" || name === "預期輸出.json" || /^results-0\.[23]\.0\.json$/.test(name)) tokens[idx].attrSet("href", "./" + encodeURIComponent(name));
    else tokens[idx].attrSet("href", "./");
  }
  return self.renderToken(tokens, idx, options);
};
const nav = base => '<header class="shell top"><a class="brand" href="' + base + '"><b>抽象</b><span>Abstract Lang</span></a><nav aria-label="主導覽"><a href="' + base + 'docs/start.html">快速開始</a><a href="' + base + 'docs/">文件</a><a href="' + base + 'playground/">Playground</a><a href="' + base + 'compiler/">編譯器</a></nav></header>';
const footer = base => '<footer class="shell footer"><span>抽象 Abstract Lang</span><a href="' + base + 'docs/changelog.html">0.3.0</a><a href="' + base + 'docs/security.html">安全模型</a><a href="' + base + 'LICENSE">MIT</a></footer>';
const page = (title, base, body, script) => '<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="description" content="抽象 Abstract Lang，支援繁體中文與多方言的開源程式語言。"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'self\' \'wasm-unsafe-eval\'; style-src \'self\' \'unsafe-inline\'; worker-src blob:; connect-src \'self\'; img-src \'self\' blob: data:; base-uri \'none\'; form-action \'none\'"><title>' + esc(title) + '</title><link rel="stylesheet" href="' + base + 'site.css"></head><body><a class="skip" href="#main">跳到主要內容</a>' + nav(base) + body + footer(base) + (script ? '<script type="module" src="' + base + script + '"></script>' : '') + '</body></html>';
const lab = (expanded = false) => '<section class="lab" aria-label="程式編輯與執行" data-lab data-expanded="' + expanded + '"><div class="lab-head"><span class="file">程式.抽</span><label class="quiet">範例 <select id="example" aria-label="範例"></select></label><button id="run" class="run" type="button">執行</button><button id="stop" type="button" disabled>停止</button></div><div id="editor"></div><div class="result" aria-label="執行結果"><div class="result-head"><b>輸出</b><span id="status" role="status">尚未執行</span></div><pre id="result" tabindex="0"></pre></div>' + (expanded ? '<div class="tools"><label>轉換方言 <select id="dialect"><option value="">請選擇</option><option>抽象</option><option>白話</option><option>文言</option><option>抽象 1.0</option><option>實驗</option></select></label><button id="ast" type="button">語法樹</button><button id="bytecode" type="button">位元碼</button><button id="rank" type="button">程式碼評級</button><button id="share" type="button">複製分享連結</button><button id="import-button" type="button">匯入</button><input type="file" id="import" accept=".抽,.abs,.txt" hidden><button id="export" type="button">匯出</button></div><details class="settings"><summary>執行與方言設定</summary><label>程式輸入，每行一筆<textarea id="stdin" rows="2"></textarea></label><label>執行後端<select id="backend"><option value="interpreter">參考直譯器</option><option value="vm">位元碼 VM</option></select></label><label>語法版本<select id="syntax"><option value="auto">混合相容</option><option value="0.2">0.2 嚴格</option><option value="0.1">0.1 相容</option></select></label><label>別名套件 JSON 陣列<textarea id="packs" rows="4">[]</textarea></label><div><button id="apply" type="button">套用設定</button><button id="export-packs" type="button">匯出方言套件</button></div></details><div id="inspection" class="inspection" hidden></div>' : "") + '</section>';
const hero = '<main id="main" class="shell"><div class="hero"><div class="hero-copy"><h1>一門不太正經的<br>正經程式語言<span>。</span></h1><p>用繁體中文寫程式。文言、白話、抽象三種方言可以混寫，由同一個直譯器執行。</p><div class="hero-actions"><a class="primary" href="./playground/">開啟 Playground</a><a href="./docs/start.html">讀快速開始</a></div></div>' + lab() + '</div><section class="reading"><h2>同一個程式，三種說法。</h2><div class="dialect-strip"><div><h3>文言</h3><code>曰「你好，世界」。</code></div><div><h3>白話</h3><code>輸出「你好，世界」。</code></div><div><h3>抽象</h3><code>銳評「你好，世界」。</code></div></div><a href="./docs/syntax.html">查看方言對照</a></section><section class="reading link-grid"><h2>深入一點。</h2><ul><li><a href="./docs/install.html">安裝與本機執行</a></li><li><a href="./docs/spec.html">語言規格</a></li><li><a href="./docs/library.html">標準函式庫</a></li><li><a href="./docs/migrate.html">從 0.1 遷移</a></li></ul></section></main>';
await fs.writeFile(path.join(dist, "index.html"), page("抽象 Abstract Lang", "./", hero, "play.js"));
await fs.writeFile(path.join(dist, "playground/index.html"), page("Playground｜抽象", "../",
  '<main id="main" class="shell playpage"><h1>Playground</h1><p>修改程式後按「執行」。程式留在這個瀏覽器。</p>' + lab(true) + ' <p><a href="../docs/security.html">瀏覽器安全與執行限制</a></p></main>', "play.js"));
const compilerControls = '<div class="tools" id="explorer-tools"><label>產物<select id="compiler-view"><option value="tokens">詞法記號</option><option value="ast">語法樹</option><option value="semantic">語意分析</option><option value="ir">整數 IR</option><option value="optimized">最佳化 IR</option><option value="optimization">最佳化前後</option><option value="vm">VM 位元碼</option><option value="python">Python</option><option value="javascript">JavaScript</option><option value="wat">WebAssembly 文字</option><option value="c">原生 C 來源</option></select></label><button type="button" id="compile-view">檢視產物</button><button type="button" id="compare">比較執行</button><button type="button" id="replay">記錄回放</button><label>斷點行<input id="breakline" type="number" min="1" inputmode="numeric"></label><label>條件<input id="condition" maxlength="500"></label></div>';
await fs.writeFile(path.join(dist, "compiler/index.html"), page("抽象編譯器實驗室", "../",
  '<main id="main" class="shell playpage compiler-page"><h1>抽象編譯器實驗室</h1><p>檢視源碼如何轉成不同產物，並比對瀏覽器內可執行的後端。</p>' +
  lab(true).replace('<details class="settings">',compilerControls+'<details class="settings">') +
  '<p><a href="../docs/backends.html">後端支援範圍</a>　<a href="../docs/benchmarks.html">本機效能實測</a></p></main>',"play.js"));
const listing = order.map(([slug, title]) => '<li><a href="./' + slug + '.html">' + esc(title) + '</a></li>').join("");
const search = '<div class="search"><label for="search">搜尋文件</label><input id="search" type="search" placeholder="找語法、模組或指令"><ul id="hits" aria-live="polite"></ul></div>';
const sidebar = '<aside aria-label="文件目錄">' + search + '<nav aria-label="文件章節"><ul>' + listing + '</ul></nav></aside>';
const docs = article => '<main class="shell docs" id="main">' + sidebar + '<article>' + article + '</article></main>';
const index = [];
for (const [slug, title] of order) {
  const tokens = md.parse(raw[slug], {});
  let heading = 0;
  for (let i = 0; i < tokens.length; i++) {
    if (tokens[i].type === "heading_open") {
      const id = "段落-" + (++heading);
      tokens[i].attrSet("id", id);
      const text = tokens[i+1]?.content ?? title;
      const body = tokens[i+4]?.type === "inline" ? tokens[i+4].content : "";
      index.push({ title, text, body, link: slug + ".html#" + id });
    }
  }
  await fs.writeFile(path.join(dist, "docs", slug + ".html"),
    page(title + "｜抽象", "../", docs(md.renderer.render(tokens, md.options, {})), "search.js"));
}
await fs.writeFile(path.join(dist, "docs/index.html"), page("文件｜抽象", "../", docs('<h1>文件</h1><p>從快速開始入門，或搜尋語法、函式庫與工具。</p><ul class="doc-list">' + listing + '</ul>'), "search.js"));
await fs.writeFile(path.join(dist, "docs/index.json"), JSON.stringify(index));
await fs.copyFile(path.join(root, "GRAMMAR.ebnf"), path.join(dist, "docs/GRAMMAR.ebnf"));
await fs.copyFile(path.join(root, "examples/預期輸出.json"), path.join(dist, "docs/預期輸出.json"));
await fs.copyFile(path.join(root,"benchmarks/results-0.3.0.json"),path.join(dist,"docs/results-0.3.0.json"));
await fs.copyFile(path.join(root,"benchmarks/results-0.2.0.json"),path.join(dist,"docs/results-0.2.0.json"));
await fs.writeFile(path.join(dist, "samples.json"), JSON.stringify({ keywords: content.keywords, examples: content.examples }));
