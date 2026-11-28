const vscode = require("vscode");
const content = require("../dist/content.json");
const PACKET_PREFIX = "抽象1.";
const SOURCE_LIMIT = 100_000;
const SHARE_LIMIT = 120_000;
const PROJECT_LIMIT = 350_000;
const labels = {
  program: "程式", decl: "宣告", function: "函式宣告", struct: "結構宣告", assign: "賦值",
  binary: "二元運算", unary: "一元運算", call: "呼叫", if: "條件", while: "條件迴圈", for: "迭代",
  try: "例外處理", match: "比對", name: "識別字", literal: "常值", string: "字串",
  import: "匯入", return: "返回", print: "輸出", param: "參數", bind: "綁定", lambda: "匿名函式",
  array: "陣列", dict: "字典", set: "集合", index: "索引", slice: "切片", member: "成員",
};

function escapeAttr(value) {
  return String(value).replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;");
}

function lab(context, disposables) {
  let panel, ready, openResolve, current;
  let sequence = 0;
  const pending = new Map();
  function stop() {
    panel?.webview.postMessage({ stop: true });
    for (const { reject } of pending.values()) reject(new Error("執行已停止。"));
    pending.clear();
    current = undefined;
  }
  disposables.push({ dispose: () => panel?.dispose() });
  function open(show) {
    if (panel) {
      if (show) panel.reveal(vscode.ViewColumn.Beside, true);
      return;
    }
    const roots = vscode.Uri.joinPath(context.extensionUri, "dist");
    panel = vscode.window.createWebviewPanel("abstractLab", "抽象實驗室", {
      viewColumn: vscode.ViewColumn.Beside, preserveFocus: true,
    }, { enableScripts: true, retainContextWhenHidden: true, localResourceRoots: [roots] });
    const view = panel.webview;
    const uri = (...parts) => view.asWebviewUri(vscode.Uri.joinPath(roots, ...parts)).toString();
    const base = new URL(".", uri("assets", "pyodide.asm.wasm")).href;
    const csp = "default-src 'none'; style-src " + view.cspSource + "; script-src " + view.cspSource +
      " 'wasm-unsafe-eval'; connect-src " + view.cspSource + "; worker-src blob:;";
    ready = new Promise(resolve => { openResolve = resolve; });
    view.onDidReceiveMessage(message => {
      if (message.ready) return openResolve(true);
      if (message.stop) return stop();
      const entry = pending.get(message.id);
      if (!entry) return;
      pending.delete(message.id);
      if (message.error) {
        if (message.detail) console.error(message.detail);
        entry.reject(new Error(message.error));
      } else entry.resolve(message.result);
    });
    panel.onDidDispose(() => {
      openResolve(false);
      stop();
      panel = undefined;
    });
    view.html = '<!doctype html><html lang="zh-Hant"><head><meta charset="UTF-8">' +
      '<meta name="viewport" content="width=device-width,initial-scale=1">' +
      '<meta http-equiv="Content-Security-Policy" content="' + escapeAttr(csp) + '">' +
      '<link rel="stylesheet" href="' + escapeAttr(uri("panel.css")) + '"></head>' +
      '<body data-worker="' + escapeAttr(uri("worker.js")) + '" data-assets="' + escapeAttr(base) + '">' +
      '<header><h1>程式輸出</h1><button id="stop" type="button">停止</button></header>' +
      '<main><p id="status" role="status">等待執行</p><pre id="output" aria-label="程式輸出"></pre></main>' +
      '<script src="' + escapeAttr(uri("panel.js")) + '"></script></body></html>';
  }
  async function run(job) {
    open(job.action === "run");
    if (!await ready || !panel) throw new Error("抽象實驗室已關閉。");
    const id = ++sequence;
    if (job.action === "run") current = id;
    return new Promise((resolve, reject) => {
      pending.set(id, { resolve, reject });
      panel.webview.postMessage({ id, job }).then(sent => {
        if (!sent && pending.delete(id)) reject(new Error("與直譯器的連線已關閉。"));
      });
    }).finally(() => { if (current === id) current = undefined; });
  }
  return { run, stop, busy: () => current !== undefined, available: () => Boolean(panel) };
}

function cursor(document, line, column) {
  const row = Math.max(0, Math.min(document.lineCount - 1, line - 1));
  const char = Array.from(document.lineAt(row).text).slice(0, Math.max(0, column - 1)).join("").length;
  return new vscode.Position(row, char);
}

function rangeFor(document, span) {
  return new vscode.Range(cursor(document, span.line, span.column), cursor(document, span.end_line, span.end_column));
}

function treeProvider() {
  const change = new vscode.EventEmitter();
  let items = [];
  return {
    onDidChangeTreeData: change.event,
    set(values) { items = values; change.fire(); },
    dispose() { change.dispose(); },
    getChildren: item => item?.children || items,
    getTreeItem(value) {
      const item = new vscode.TreeItem(value.label, value.children?.length
        ? vscode.TreeItemCollapsibleState.Collapsed : vscode.TreeItemCollapsibleState.None);
      if (value.description) item.description = value.description;
      if (value.span && value.document) {
        item.command = { command: "abstract.reveal", title: "顯示來源", arguments: [value.document, value.span] };
      }
      return item;
    },
  };
}

function inspectValue(value, doc, count) {
  if (++count.n > 1500) return [];
  if (value?.kind && value?.span) {
    const description = value.fields?.find(field => typeof field === "string" || typeof field === "number");
    return [{
      label: (labels[value.kind] || value.kind) + (value.raw ? "  " + value.raw.slice(0, 65) : ""),
      description: description === undefined ? "第 " + value.span.line + " 行" : String(description).slice(0, 80),
      children: inspectValue(value.fields, doc, count), span: value.span, document: doc,
    }];
  }
  if (Array.isArray(value)) return value.flatMap(item => inspectValue(item, doc, count));
  return [];
}

function isSource(path) { return /\.(抽|abs)$/.test(path); }

function validPath(path) {
  return typeof path === "string" && path.length <= 200 && isSource(path) &&
    path.split("/").every(part => /^[\p{L}\p{M}\p{N}_ .-]+$/u.test(part)
      && !part.startsWith(".") && !part.endsWith(" ") && !part.endsWith("."));
}

async function projectSources(document) {
  const folder = document && vscode.workspace.getWorkspaceFolder(document.uri);
  if (!folder) return {};
  const files = await vscode.workspace.findFiles(new vscode.RelativePattern(folder, "**/*.{抽,abs}"),
    "**/{.git,node_modules,.哈基包,.venv,dist}/**", 65);
  const result = Object.create(null);
  let total = 0;
  for (const uri of files.slice(0, 60)) {
    const name = uri.path.slice(folder.uri.path.replace(/\/$/, "").length + 1);
    if (!validPath(name)) continue;
    try {
      const live = vscode.workspace.textDocuments.find(item => item.uri.toString() === uri.toString());
      const metadata = await vscode.workspace.fs.stat(uri);
      if (metadata.type & vscode.FileType.SymbolicLink || !live && metadata.size > SOURCE_LIMIT * 4) continue;
      const source = live?.getText() ?? new TextDecoder("utf-8", { fatal: true }).decode(await vscode.workspace.fs.readFile(uri));
      if (source.length > SOURCE_LIMIT || total + source.length > PROJECT_LIMIT) continue;
      result[name] = source;
      total += source.length;
    } catch {
      // 暫時無法存取或編碼無效的檔案不會列入快照。
    }
  }
  return result;
}

function encodeShare(data) {
  const bytes = new TextEncoder().encode(JSON.stringify({ version: 1, ...data }));
  if (bytes.length > 80_000) throw new Error("超過 80 KB 分享額度。");
  let raw = "";
  for (let i = 0; i < bytes.length; i += 8192) raw += String.fromCharCode(...bytes.subarray(i, i + 8192));
  return PACKET_PREFIX + btoa(raw).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

function parseShare(text) {
  if (text.length > SHARE_LIMIT || !text.startsWith(PACKET_PREFIX)) throw new Error("分享格式或長度無效。");
  try {
    const raw = atob(text.slice(PACKET_PREFIX.length).replaceAll("-", "+").replaceAll("_", "/"));
    if (raw.length > 80_000) throw new Error();
    const result = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(Uint8Array.from(raw, c => c.charCodeAt(0))));
    if (result.version !== 1 || typeof result.source !== "string" || result.source.length > SOURCE_LIMIT) throw new Error();
    return result.source;
  } catch {
    throw new Error("無法解碼抽象分享文字。");
  }
}

function activate(context, debuggerRegistration, languageServer = false) {
  const subscriptions = context.subscriptions;
  const diagnostics = vscode.languages.createDiagnosticCollection("抽象");
  const runtime = lab(context, subscriptions);
  const history = treeProvider();
  const ast = treeProvider();
  const logs = [];
  const previews = new Map();
  let previewId = 0;
  subscriptions.push(diagnostics, history, ast,
    vscode.window.registerTreeDataProvider("abstract.tree", ast),
    vscode.window.registerTreeDataProvider("abstract.history", history),
    vscode.workspace.registerTextDocumentContentProvider("abstract-preview", {
      provideTextDocumentContent(uri) { return previews.get(uri.toString()) || ""; },
    }));
  const selected = () => {
    const doc = vscode.window.activeTextEditor?.document;
    if (doc?.languageId !== "abstract") throw new Error("請先開啟 .抽 或 .abs 檔案。");
    return doc;
  };
  const tell = error => vscode.window.showErrorMessage(error.message || String(error));
  const register = (name, run) => subscriptions.push(vscode.commands.registerCommand("abstract." + name,
    async (...args) => { try { return await run(...args); } catch (error) { tell(error); } }));
  async function sourceProfile(doc) {
    const settings = vscode.workspace.getWorkspaceFolder(doc.uri);
    if (!settings) return {};
    const uri = vscode.Uri.joinPath(settings.uri, "抽象.json");
    try {
      if ((await vscode.workspace.fs.stat(uri)).size > 65536) throw new Error("抽象.json 超過 64 KiB。");
      const value = JSON.parse(new TextDecoder().decode(await vscode.workspace.fs.readFile(uri)));
      return { syntax: value.語法 || "auto", packs: value.別名套件 || [] };
    } catch (error) {
      if (error instanceof vscode.FileSystemError && error.code === "FileNotFound") return {};
      throw error;
    }
  }
  const job = async (action, doc, options = {}) => {
    const conf = vscode.workspace.getConfiguration("abstract", doc.uri);
    return runtime.run({ action, file: doc.fileName, source: doc.getText(),
      personality: conf.get("personality", "正經"), trace: conf.get("trace", false), ...await sourceProfile(doc), ...options });
  };
  const report = (doc, result) => {
    const issue = result.diagnostic;
    if (!issue) {
      diagnostics.delete(doc.uri);
      return;
    }
    const matches = issue.span.file === doc.fileName;
    const target = matches ? rangeFor(doc, issue.span) : new vscode.Range(0, 0, 0, 0);
    const detail = (matches ? "" : issue.span.file + ":" + issue.span.line + " ") + issue.message;
    const warning = new vscode.Diagnostic(target, issue.title + " " + detail +
      (issue.suggestion ? " 建議：" + issue.suggestion : ""));
    warning.code = issue.code;
    warning.source = "抽象";
    diagnostics.set(doc.uri, [warning]);
  };
  register("run", async () => {
    const doc = selected();
    if (runtime.busy()) runtime.stop();
    let inputs = [];
    if (/(?:問|輸入|等你說|麥克風給你)\s*[（(]/u.test(doc.getText())) {
      const response = await vscode.window.showInputBox({ title: "程式輸入",
        prompt: "用 JSON 字串陣列依序提供輸入，例如 [\"2\",\"9\"]", value: "[]" });
      if (response === undefined) return;
      try {
        inputs = JSON.parse(response);
        if (!Array.isArray(inputs) || inputs.length > 100 || inputs.some(item => typeof item !== "string" || item.length > 8000)) throw new Error();
      } catch { throw new Error("輸入必須是最多 100 個字串的 JSON 陣列。"); }
    }
    const result = await job("run", doc, { inputs, modules: await projectSources(doc) });
    report(doc, result);
    const description = result.ok ? result.steps + " 步 · " + result.milliseconds + " ms"
      : result.diagnostic?.code || "執行失敗";
    logs.unshift({ label: doc.fileName.split(/[/\\]/).pop(), description,
      children: (result.trace || []).map(item => ({
        label: labels[item.kind] || item.kind, description: "第 " + item.span.line + " 行 · 深度 " + item.depth,
        span: item.span.file === doc.fileName ? item.span : undefined, document: doc.uri,
      })) });
    if (logs.length > 30) logs.pop();
    history.set(logs.slice());
    return result;
  });
  register("stop", runtime.stop);
  register("check", async () => {
    const doc = selected();
    const result = await job("check", doc);
    report(doc, result);
    if (result.ok) vscode.window.setStatusBarMessage("抽象：靜態檢查通過", 2800);
  });
  const edits = async doc => {
    const result = await job("fmt", doc, { dialect: "抽象" });
    report(doc, result);
    return result.ok ? [vscode.TextEdit.replace(new vscode.Range(doc.positionAt(0), doc.positionAt(doc.getText().length)), result.source)] : [];
  };
  if (!languageServer) subscriptions.push(vscode.languages.registerDocumentFormattingEditProvider("abstract", {
    provideDocumentFormattingEdits: edits,
  }));
  register("format", () => { selected(); return vscode.commands.executeCommand("editor.action.formatDocument"); });
  register("convert", async () => {
    const doc = selected();
    const preferred = vscode.workspace.getConfiguration("abstract", doc.uri).get("dialect", "抽象");
    const dialect = await vscode.window.showQuickPick([preferred, ...["抽象", "白話", "文言", "抽象 1.0", "實驗"].filter(x => x !== preferred)],
      { title: "轉換為以下方言" });
    if (!dialect) return;
    const version = doc.version;
    const result = await job("fmt", doc, { dialect });
    report(doc, result);
    if (!result.ok) return;
    if (previews.size >= 20) previews.delete(previews.keys().next().value);
    const uri = vscode.Uri.from({ scheme: "abstract-preview", path: "/" + (++previewId) + "/" + dialect + ".抽" });
    previews.set(uri.toString(), result.source);
    await vscode.commands.executeCommand("vscode.diff", doc.uri, uri, "方言轉換預覽 · " + dialect);
    const apply = await vscode.window.showInformationMessage("已開啟方言差異預覽。", "套用轉換");
    if (apply) {
      if (doc.version !== version) throw new Error("來源已變更，請重新產生方言預覽。");
      const update = new vscode.WorkspaceEdit();
      update.replace(doc.uri, new vscode.Range(doc.positionAt(0), doc.positionAt(doc.getText().length)), result.source);
      await vscode.workspace.applyEdit(update);
    }
  });
  register("ast", async () => {
    const doc = selected();
    const result = await job("ast", doc);
    report(doc, result);
    if (!result.ok) return;
    ast.set([...inspectValue(result.ast, doc.uri, { n: 0 }), { label: "詞法記號", children:
      inspectValue(result.tokens, doc.uri, { n: 0 }) }]);
    await vscode.commands.executeCommand("abstract.tree.focus");
  });
  register("reveal", async (uri, span) => {
    const editor = await vscode.window.showTextDocument(uri, { preview: true, preserveFocus: true });
    const r = rangeFor(editor.document, span);
    editor.selection = new vscode.Selection(r.start, r.end);
    editor.revealRange(r, vscode.TextEditorRevealType.InCenterIfOutsideViewport);
  });
  const rankCache = new Map();
  register("rank", async () => {
    const result = await job("rank", selected());
    if (!result.ok) return;
    const compared = rankCache.get(selected().uri.toString());
    rankCache.set(selected().uri.toString(), result.score);
    const findings = (result.issues || []).map(i => "- 第 " + i.span.line + " 行　" + i.message + " " + (i.suggestion || ""));
    const doc = await vscode.workspace.openTextDocument({ language: "markdown", content:
      "# " + result.rank + " · " + result.score + "/100\n\n娛樂性靜態評分。\n\n" +
      (compared === undefined ? "" : "上次 " + compared + " 分。\n\n") +
      result.reasons.map(reason => "- " + reason).concat(findings).join("\n") });
    await vscode.commands.executeCommand("markdown.showPreviewToSide", doc.uri);
  });
  const docIndex = Object.entries(content.docs).flatMap(([file, source]) =>
    source.split("\n").flatMap((line, number) => /^#{1,3} /.test(line)
      ? [{ label: line.replace(/^#+ /, ""), description: file, file, line: number }] : []));
  register("docs", async () => {
    const item = await vscode.window.showQuickPick(docIndex, { title: "搜尋抽象聖經", matchOnDescription: true });
    if (!item) return;
    const uri = vscode.Uri.from({ scheme: "abstract-preview", path: "/聖經/" + item.file });
    previews.set(uri.toString(), content.docs[item.file]);
    const doc = await vscode.workspace.openTextDocument(uri);
    const target = new vscode.Position(item.line, 0);
    await vscode.window.showTextDocument(doc, { selection: new vscode.Range(target, target), viewColumn: vscode.ViewColumn.Beside });
  });
  register("examples", async () => {
    const name = await vscode.window.showQuickPick(Object.keys(content.examples), { title: "抽象範例" });
    if (!name) return;
    const doc = await vscode.workspace.openTextDocument({ language: "abstract", content: content.examples[name] });
    await vscode.window.showTextDocument(doc);
  });
  register("share", async () => {
    await vscode.env.clipboard.writeText(encodeShare({ source: selected().getText() }));
    vscode.window.setStatusBarMessage("已複製第 1 版分享文字", 2500);
  });
  register("openShare", async () => {
    const text = await vscode.window.showInputBox({ title: "開啟分享文字" });
    if (!text) return;
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument({
      language: "abstract", content: parseShare(text.trim()),
    }));
  });
  register("exportProject", async () => {
    const doc = selected();
    const files = await projectSources(doc);
    if (!Object.keys(files).length) throw new Error("請先開啟包含來源檔的工作區。");
    const uri = await vscode.window.showSaveDialog({ filters: { "抽象專案": ["json"] },
      defaultUri: vscode.Uri.joinPath(vscode.workspace.getWorkspaceFolder(doc.uri).uri, "抽象專案.json") });
    if (uri) await vscode.workspace.fs.writeFile(uri, new TextEncoder().encode(JSON.stringify({ version: 1, files }, null, 2)));
  });
  register("importProject", async () => {
    const [source] = await vscode.window.showOpenDialog({ filters: { "抽象專案": ["json"] } }) || [];
    if (!source) return;
    if ((await vscode.workspace.fs.stat(source)).size > PROJECT_LIMIT * 6) throw new Error("專案超過匯入額度。");
    const project = JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(await vscode.workspace.fs.readFile(source)));
    if (project.version !== 1 || !project.files || Array.isArray(project.files) || typeof project.files !== "object")
      throw new Error("專案格式無效。");
    const entries = Object.entries(project.files);
    if (entries.length > 60 || !entries.length || entries.some(([path, value]) =>
      !validPath(path) || typeof value !== "string" || value.length > SOURCE_LIMIT) ||
      entries.reduce((total, [, value]) => total + value.length, 0) > PROJECT_LIMIT) throw new Error("來源檔名或總大小無效。");
    const folders = vscode.workspace.workspaceFolders || [];
    const folder = folders.length > 1 ? await vscode.window.showWorkspaceFolderPick() : folders[0];
    if (!folder) throw new Error("請先開啟匯入目的地工作區。");
    const destination = "匯入專案-" + Date.now();
    const base = vscode.Uri.joinPath(folder.uri, destination);
    await vscode.workspace.fs.createDirectory(base);
    for (const [path, source] of entries) {
      const parts = path.split("/");
      const uri = vscode.Uri.joinPath(base, ...parts);
      if (parts.length > 1) await vscode.workspace.fs.createDirectory(vscode.Uri.joinPath(base, ...parts.slice(0, -1)));
      await vscode.workspace.fs.writeFile(uri, new TextEncoder().encode(source));
    }
    await vscode.window.showTextDocument(await vscode.workspace.openTextDocument(vscode.Uri.joinPath(base, entries[0][0])));
  });
  register("debug", async () => {
    const doc = selected();
    if (!debuggerRegistration) throw new Error("這個擴充主機不支援逐步除錯。可啟用執行軌跡。");
    if (!vscode.workspace.isTrusted || doc.uri.scheme === "untitled") throw new Error("逐步除錯需要已信任的工作區及已儲存的檔案。");
    if (doc.isDirty && !await doc.save()) throw new Error("無法儲存除錯來源。");
    await vscode.debug.startDebugging(vscode.workspace.getWorkspaceFolder(doc.uri), {
      type: "abstract", request: "launch", name: "何意味", program: doc.uri.fsPath, stopOnEntry: true,
    });
  });
  const hoverMap = Object.fromEntries(docIndex
    .filter(item => item.file === "語法.md")
    .flatMap(item => item.label.split("／").map(word => [word.trim(), item])));
  if (!languageServer) subscriptions.push(vscode.languages.registerCompletionItemProvider("abstract", {
    provideCompletionItems() {
      return content.keywords.map(word => new vscode.CompletionItem(word, vscode.CompletionItemKind.Keyword));
    },
  }), vscode.languages.registerHoverProvider("abstract", {
    provideHover(doc, position) {
      const range = doc.getWordRangeAtPosition(position, /[\p{L}\p{M}\p{N}_]+/gu);
      const word = range && doc.getText(range);
      if (!content.keywords.includes(word)) return;
      const details = hoverMap[word];
      return new vscode.Hover(details
        ? "**" + details.label + "**\n\n" + (content.docs[details.file].split("\n")[details.line + 2] || "")
        : "**" + word + "** · 抽象保留字", range);
    },
  }));
  let timer;
  if (!languageServer) subscriptions.push(vscode.workspace.onDidChangeTextDocument(({ document }) => {
    if (document.languageId !== "abstract" || !runtime.available()) return;
    clearTimeout(timer);
    timer = setTimeout(async () => {
      if (!runtime.available() || runtime.busy() || document.isClosed) return;
      const version = document.version;
      try {
        const result = await job("check", document);
        if (document.version === version) report(document, result);
      } catch {
        // 關閉或停止工作區執行緒時，已過期的檢查無須發通知。
      }
    }, 450);
  }), vscode.workspace.onDidCloseTextDocument(doc => diagnostics.delete(doc.uri)));
  if (debuggerRegistration) debuggerRegistration(subscriptions);
}

module.exports = { activate };
