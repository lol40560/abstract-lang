import { basicSetup, EditorView } from "codemirror";
import { Compartment, EditorState } from "@codemirror/state";
import { StreamLanguage, HighlightStyle, syntaxHighlighting } from "@codemirror/language";
import { autocompletion } from "@codemirror/autocomplete";
import { setDiagnostics } from "@codemirror/lint";
import { tags } from "@lezer/highlight";

const $ = id => document.getElementById(id);
const base = new URL(".", import.meta.url);
const sample = await (await fetch(new URL("samples.json", base))).json();
const expanded = document.querySelector("[data-lab]").dataset.expanded === "true";
const storageKey = "abstract-lab-v02";
const sequence = ["費氏數列.抽", "你好世界.抽", "分數判定.抽", "階乘.抽", "例外處理.抽"];
const encoder = new TextEncoder(), decoder = new TextDecoder("utf-8", { fatal: true });
const size = value => encoder.encode(value).byteLength;
const save = data => { try { localStorage.setItem(storageKey, JSON.stringify(data)); } catch { /* 私密瀏覽模式 */ } };
let profile = { source: sample.examples[sequence[0]], syntax: "auto", packs: [] };
let badShare = false;
function validProfile(data) {
  return data && typeof data.source === "string" && size(data.source) <= 100_000
    && ["auto", "0.1", "0.2"].includes(data.syntax) && Array.isArray(data.packs) && size(JSON.stringify(data.packs)) <= 65_536;
}
try {
  const stored = expanded ? JSON.parse(localStorage.getItem(storageKey)) : null;
  if (validProfile(stored)) profile = stored;
  const hash = location.hash;
  if (expanded && hash.startsWith("#v2.")) {
    if (hash.length > 75_000) throw new Error();
    const bytes = Uint8Array.from(atob(hash.slice(4).replaceAll("-", "+").replaceAll("_", "/")), c => c.charCodeAt(0));
    const incoming = JSON.parse(decoder.decode(bytes));
    if (!validProfile(incoming)) throw new Error();
    profile = incoming;
  }
} catch { badShare = location.hash.startsWith("#v2."); }

const sampleNames = [...new Set([...sequence, ...Object.keys(sample.examples)])];
for (const name of sampleNames) $("example").append(new Option(name.slice(0, -2), name));
const custom = new Option("目前程式", "");
$("example").append(custom);
$("example").value = sampleNames.find(name => sample.examples[name] === profile.source) || "";
const word = /[\p{L}\p{M}\p{N}_]+/u;
const words = new Compartment();
function language(list) {
  const keywords = new Set(list);
  return [
    StreamLanguage.define({
      token(stream) {
        if (stream.eatSpace()) return null;
        if (stream.match(/^(?:#|\/\/).*/)) return "comment";
        const q = stream.peek();
        const right = { "「": "」", "『": "』", '"': '"', "'": "'" }[q];
        if (right) {
          stream.next();
          for (let ch; (ch = stream.next());) {
            if (ch === "\\") stream.next();
            else if (ch === right) break;
          }
          return "string";
        }
        if (stream.match(/^[0-9]+(?:\.[0-9]+)?/)) return "number";
        if (stream.match(/^[+*\/=%<>!-]/)) return "operator";
        const item = stream.match(word);
        if (item) return keywords.has(item[0]) ? "keyword" : "variableName";
        stream.next();
        return null;
      },
    }),
    autocompletion({ override: [context => {
      const token = context.matchBefore(word);
      if (!token && !context.explicit) return null;
      return { from: token?.from ?? context.pos, options: list.map((label, n) => ({ label, type: "keyword", boost: Math.max(-90, 90 - n) })) };
    }] }),
  ];
}
let editor;
function text() { return editor.state.doc.toString(); }
function edit(source) {
  editor.dispatch({ changes: { from: 0, to: editor.state.doc.length, insert: source } });
}
editor = new EditorView({
  state: EditorState.create({ doc: profile.source, extensions: [
    basicSetup, words.of(language(sample.keywords)), EditorView.lineWrapping,
    EditorView.contentAttributes.of({ "aria-label": "抽象程式碼", spellcheck: "false" }),
    syntaxHighlighting(HighlightStyle.define([
      { tag: tags.keyword, color: "#aec7ff" }, { tag: tags.string, color: "#a9ccab" },
      { tag: tags.number, class: "abstract-number" }, { tag: tags.operator, class: "abstract-operator" }, { tag: tags.comment, color: "#a0a3a7" },
    ])),
    EditorView.updateListener.of(update => {
      if (update.docChanged) {
        profile.source = update.state.doc.toString();
        $("example").value = sampleNames.find(name => sample.examples[name] === profile.source) || "";
        if (expanded && size(profile.source) <= 100_000) save(profile);
      }
    }),
  ] }),
  parent: $("editor"),
});

let worker, boot, generation = 0, counter = 0;
const inFlight = new Map();
function reset(message) {
  generation++;
  worker?.terminate();
  worker = boot = undefined;
  for (const task of inFlight.values()) {
    clearTimeout(task.timer);
    task.reject(new Error(message));
  }
  inFlight.clear();
}
function status(message, error = false) {
  $("status").textContent = message;
  $("status").dataset.error = String(error);
}
async function launch(version) {
  const runtime = new URL("runtime/", base);
  const read = async (name, blob = false) => {
    const res = await fetch(new URL(name, runtime));
    if (!res.ok) throw new Error("無法載入直譯器資源。");
    return blob ? res.blob() : res.arrayBuffer();
  };
  const [script, ...assets] = await Promise.all(["worker.js", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "abstract.zip"]
    .map((name, i) => read(name, i === 0)));
  if (version !== generation) throw new Error("已停止。");
  const url = URL.createObjectURL(script);
  try { worker = new Worker(url); } finally { URL.revokeObjectURL(url); }
  worker.onmessage = ({ data }) => {
    const task = inFlight.get(data.id);
    if (!task) return;
    inFlight.delete(data.id);
    clearTimeout(task.timer);
    if (data.error) {
      task.reject(new Error(data.error));
      reset(data.error);
    } else task.resolve(data.result);
  };
  worker.onerror = () => reset("直譯器無法啟動。");
  return Object.fromEntries(["pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json", "abstract.zip"].map((name, i) => [name, assets[i]]));
}
async function perform(action, extras = {}) {
  const source = text();
  if (size(source) > 100_000) throw new Error("程式碼超過 100 KB。");
  const version = generation, first = !boot;
  const deadline = setTimeout(() => { if (version === generation && !worker) reset("載入逾時。"); }, 20_000);
  let payload;
  try {
    boot ||= launch(version);
    const data = await Promise.race([boot, new Promise((_, reject) => {
      if (first) setTimeout(() => reject(new Error("載入逾時。")), 20_000);
    })]);
    if (version !== generation || !worker) throw new Error("已停止。");
    payload = first ? data : undefined;
  } finally {
    clearTimeout(deadline);
  }
  const id = ++counter;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reset("執行逾時，已停止。"), first ? 18_000 : 5500);
    inFlight.set(id, { resolve, reject, timer });
    worker.postMessage({ id, assets: payload, job: { action, file: "程式.抽", source, syntax: profile.syntax, packs: profile.packs, ...extras } },
      payload ? Object.values(payload) : []);
  });
}
function offset(line, column) {
  const doc = editor.state.doc;
  const item = doc.line(Math.max(1, Math.min(doc.lines, line)));
  return item.from + Array.from(item.text).slice(0, Math.max(0, column - 1)).join("").length;
}
function select(span) {
  if (!span) return;
  editor.dispatch({ selection: { anchor: offset(span.line, span.column), head: offset(span.end_line, span.end_column) }, scrollIntoView: true });
  editor.focus();
}
function report(result) {
  const d = result.diagnostic;
  editor.dispatch(setDiagnostics(editor.state, d ? [{ from: offset(d.span.line, d.span.column),
    to: offset(d.span.end_line, d.span.end_column), severity: "error", message: d.message }] : []));
  if (result.ok) return;
  $("result").textContent = (result.output || "") + (d ? d.code + " · " + d.title + "\n第 " + d.span.line + " 行，第 " + d.span.column + " 欄\n" + d.message +
    (d.suggestion ? "\n建議：" + d.suggestion : "") + (d.stack || []).slice().reverse().map(frame => "\n  " + frame.name + " · 第 " + frame.span.line + " 行").join("") : result.error);
  status("請檢查程式", true);
}
let activeOperation;
async function operation(action, extras, accept) {
  if (activeOperation) return;
  const operationId = activeOperation = Symbol();
  $("run").disabled = true;
  $("stop").disabled = false;
  status(worker ? "處理中…" : "載入直譯器…");
  try {
    const result = await perform(action, extras);
    if (activeOperation !== operationId) return;
    report(result);
    if (result.ok) accept(result);
  } catch (error) {
    if (activeOperation !== operationId) return;
    if (!worker) reset(error.message);
    status(error.message, error.message !== "已停止。");
  } finally {
    if (activeOperation === operationId) {
      activeOperation = undefined;
      $("run").disabled = false;
      $("stop").disabled = true;
    }
  }
}
$("run").addEventListener("click", () => {
  $("result").textContent = "";
  const input = $("stdin")?.value;
  const backend = $("backend")?.value || "interpreter";
  operation("run", { inputs: input ? input.split("\n") : [], backend, trace: backend === "vm" }, result => {
    $("result").textContent = result.output || "（沒有輸出）";
    status("執行完成");
    if (backend === "vm") showHistory(result.trace);
  });
});
$("stop").addEventListener("click", () => {
  activeOperation = undefined;
  reset("已停止。");
  $("run").disabled = false;
  $("stop").disabled = true;
  status("已停止");
});
$("example").addEventListener("change", e => { if (e.target.value) edit(sample.examples[e.target.value]); });
editor.dom.addEventListener("keydown", e => {
  if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); $("run").click(); }
});
if (badShare) status("分享連結格式無效。", true);

function download(name, value, type = "text/plain") {
  const url = URL.createObjectURL(new Blob([value], { type: type + ";charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const labels = {program:"程式", function:"函式", assign:"賦值", name:"名稱", literal:"常值",
  binary:"二元運算", unary:"一元運算", call:"呼叫", decl:"宣告", param:"參數", print:"輸出",
  return:"返回", if:"條件", while:"迴圈", for:"遍歷", match:"比對", catch:"捕捉",
  try:"例外處理", import:"匯入", throw:"拋出", assert:"斷言", string:"字串"};

function showHistory(history) {
  if (!$("inspection") || !history?.length) return;
  const panel = inspection("VM 執行軌跡");
  const range = document.createElement("input"), label = document.createElement("label");
  range.type = "range"; range.min = 0; range.max = history.length - 1; range.value = 0;
  label.textContent = "指令步驟 "; label.append(range);
  const instruction = document.createElement("button"), state = document.createElement("pre");
  instruction.type = "button";
  function update() {
    const item = history[Number(range.value)];
    instruction.textContent = "#" + range.value + "　" + item.pc + " " + item.op + " · 第 " + item.span.line + " 行";
    const render = value => JSON.stringify(value, null, 2);
    state.textContent = "運算元堆疊  " + render(item.stack) + "\n區域變數  " + render(item.locals) +
      "\n全域欄位  " + render(item.globals) + "\n呼叫框架  " + render(item.frames.map(f => f.name));
  }
  range.addEventListener("input",update);
  instruction.addEventListener("click",() => select(history[Number(range.value)].span));
  update(); panel.append(label,instruction,state);
}
function inspection(title) {
  const panel = $("inspection");
  const heading = document.createElement("h2"); heading.textContent = title;
  panel.hidden = false; panel.replaceChildren(heading);
  return panel;
}
function renderTree(parent, values, count) {
  for (const node of values || []) {
    if (count.n++ > 400) return;
    if (Array.isArray(node)) { renderTree(parent, node, count); continue; }
    if (!node?.span) continue;
    const entry = document.createElement("li");
    const button = document.createElement("button");
    button.textContent = (labels[node.kind] || node.kind) + (node.raw ? " " + node.raw : "") + " · " + node.span.line;
    button.addEventListener("click", () => select(node.span));
    entry.append(button);
    const child = document.createElement("ul");
    renderTree(child, node.fields, count);
    if (child.childNodes.length) entry.append(child);
    parent.append(entry);
  }
}
if (expanded) {
  $("syntax").value = profile.syntax;
  $("packs").value = JSON.stringify(profile.packs, null, 2);
  $("dialect").addEventListener("change", e => {
    if (!e.target.value) return;
    operation("fmt", { dialect: e.target.value }, result => { edit(result.source); status("已轉換方言"); });
    e.target.value = "";
  });
  $("ast").addEventListener("click", () => operation("ast", {}, result => {
    const panel = inspection("語法樹");
    const tree = document.createElement("ul"); renderTree(tree, [result.ast], { n: 0 });
    const tokens = document.createElement("details"), title = document.createElement("summary");
    title.textContent = "詞法記號";
    const list = document.createElement("ul"); renderTree(list, result.tokens, { n: 0 });
    tokens.append(title, list); panel.append(tree, tokens);
    if (result.symbols?.length) {
      const details = document.createElement("details"), label = document.createElement("summary"), list = document.createElement("ul");
      label.textContent = "符號與作用域";
      for (const symbol of result.symbols) {
        const li = document.createElement("li"), button = document.createElement("button");
        button.textContent = symbol.name + " · " + symbol.kind + " · 第 " + symbol.span.line + " 行";
        button.addEventListener("click", () => select(symbol.span)); li.append(button); list.append(li);
      }
      details.append(label, list); panel.append(details);
    }
    if (result.flow?.length) {
      const details = document.createElement("details"), label = document.createElement("summary"), list = document.createElement("ul");
      label.textContent = "控制流摘要";
      const lineOf = new Map(result.flow.map(i => [i.id,i.span.line]));
      for (const item of result.flow) {
        const li = document.createElement("li"), button = document.createElement("button");
        button.textContent = (labels[item.kind] || item.kind) + " · 第 " + item.span.line + " 行" +
          (item.next.length ? "　後續 " + item.next.map(n => lineOf.get(n)).filter(Boolean).join("、") : "");
        button.addEventListener("click",() => select(item.span)); li.append(button); list.append(li);
      }
      details.append(label,list); panel.append(details);
    }
    status("語法樹已更新");
  }));
  $("bytecode").addEventListener("click", () => operation("bytecode", {}, result => {
    const panel = inspection("堆疊位元碼");
    const list = document.createElement("ul");
    function append(code) {
      for (const [pc,item] of code.instructions.entries()) {
        const li = document.createElement("li"), button = document.createElement("button");
        button.textContent = code.name + " · " + pc + " " + item.op + " · 第 " + item.span.line + " 行";
        button.addEventListener("click", () => select(item.span)); li.append(button); list.append(li);
      }
      for (const nested of code.constants) if (nested?.instructions) append(nested);
    }
    append(result.code); panel.append(list); status("位元碼已更新");
  }));
  let priorRank;
  $("rank").addEventListener("click", () => operation("rank", {}, result => {
    const changed = priorRank === undefined ? "" : "（上次 " + priorRank + "）";
    const panel = inspection(result.rank + " · " + result.score + "/100 " + changed);
    priorRank = result.score;
    const list = document.createElement("ul");
    for (const issue of result.issues || []) {
      const li = document.createElement("li"), button = document.createElement("button");
      button.textContent = "第 " + issue.span.line + " 行　" + issue.message + " " + issue.suggestion;
      button.addEventListener("click", () => select(issue.span)); li.append(button); list.append(li);
    }
    if (!list.childNodes.length) for (const line of result.reasons || []) {
      const li = document.createElement("li"); li.textContent = line; list.append(li);
    }
    panel.append(list); status("評級已更新");
  }));
  $("share").addEventListener("click", async () => {
    const value = encoder.encode(JSON.stringify(profile));
    if (value.length > 50_000) return status("分享內容超過 50 KB。", true);
    let bytes = "";
    for (let i=0; i<value.length; i+=8192) bytes += String.fromCharCode(...value.subarray(i,i+8192));
    const url = new URL(location.href); url.hash = "v2." + btoa(bytes).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/u, "");
    try { await navigator.clipboard.writeText(url.href); status("已複製分享連結"); }
    catch { status("瀏覽器未開放剪貼簿。", true); }
  });
  $("import-button").addEventListener("click", () => $("import").click());
  $("import").addEventListener("change", async e => {
    const file = e.target.files[0];
    if (!file) return;
    if (file.size > 100_000) return status("匯入檔案超過 100 KB。", true);
    try { edit(decoder.decode(await file.arrayBuffer())); $("example").value = ""; status("已匯入程式"); }
    catch { status("無法讀取 UTF-8 原始碼。", true); }
    e.target.value = "";
  });
  $("export").addEventListener("click", () => download("程式.抽", text()));
  $("export-packs").addEventListener("click", () => download("抽象.json",
    JSON.stringify({ 語法: profile.syntax, 別名套件: profile.packs }, null, 2), "application/json"));
  $("apply").addEventListener("click", () => {
    let packs;
    try { packs = JSON.parse($("packs").value); } catch { return status("別名套件 JSON 格式無效。", true); }
    const settings = { syntax: $("syntax").value, packs };
    operation("dialects", settings, result => {
      profile = { ...profile, ...settings }; save(profile);
      editor.dispatch({ effects: words.reconfigure(language(result.keywords)) });
      status("已套用方言設定");
    });
  });
  if (profile.packs.length || profile.syntax !== "auto") {
    operation("dialects", {}, result => {
      editor.dispatch({ effects: words.reconfigure(language(result.keywords)) });
      status("已載入方言設定");
    });
  }
}

if ($("compile-view")) {
  const heading = () => $("compiler-view").selectedOptions[0].textContent;
  function button(label, action) {
    const control = document.createElement("button");
    control.type = "button";
    control.textContent = label;
    control.addEventListener("click", action);
    return control;
  }
  $("compile-view").addEventListener("click", () => operation("explore", {view:$("compiler-view").value}, result => {
    const panel = inspection(heading());
    if (result.tree) {
      const list = document.createElement("ul");
      renderTree(list,[result.tree],{n:0});
      panel.append(list);
    } else if (result.rows.length) {
      const lines = document.createElement("div");
      lines.className = "artifact-lines";
      for (const row of result.rows) {
        const line = row.span ? button(row.text, () => select(row.span)) : document.createElement("span");
        if (!row.span) line.textContent = row.text;
        lines.append(line);
      }
      panel.append(lines);
    } else {
      const pre = document.createElement("pre");
      pre.textContent = result.text || "沒有可列出的符號。";
      panel.append(pre);
    }
    status("產物已更新");
  }));
  $("compare").addEventListener("click", () => operation("compare", {}, result => {
    const panel = inspection("後端執行比較");
    let wasm;
    const render = (name, output, timing) => {
      const heading = document.createElement("h3"), data = document.createElement("pre");
      heading.textContent = name;
      data.textContent = output;
      panel.append(heading,data);
      if (timing !== undefined) {
        const meta = document.createElement("small");
        meta.textContent = timing.toFixed(2) + " ms，本次量測";
        panel.append(meta);
      }
    };
    const describe = r => r.ok ? r.output : r.diagnostic?.code + " " + r.diagnostic?.message;
    render("參考直譯器",describe(result.runs.interpreter),result.runs.interpreter.milliseconds);
    render("VM",describe(result.runs.vm),result.runs.vm.milliseconds);
    let wasmTime;
    if (result.wasm) {
      const out = [], started = performance.now();
      const instance = new WebAssembly.Instance(new WebAssembly.Module(Uint8Array.from(result.wasm)),
        {env:{print_i32:value => out.push(String(value))}});
      instance.exports.run();
      wasm = out.map(value => value+"\n").join("");
      wasmTime = performance.now() - started;
    }
    render("WebAssembly（含載入）", wasm ?? (result.wasm_error?.code + " " + result.wasm_error?.message),wasmTime);
    status(result.runs.interpreter.ok && result.runs.vm.ok && wasm !== undefined &&
      result.runs.interpreter.output === result.runs.vm.output && result.runs.vm.output === wasm ? "三個後端輸出一致" : "比較已更新");
  }));
  $("replay").addEventListener("click", () => {
    const line = Number($("breakline").value);
    operation("replay", {breakpoints:line ? [line] : [],condition:$("condition").value,
      inputs:$("stdin").value ? $("stdin").value.split("\n") : []}, result => {
      const panel = inspection("來源時間軸");
      const events = result.events;
      let cursor = events.length - 1;
      const content = document.createElement("pre");
      const range = document.createElement("input");
      range.type = "range"; range.min = 0; range.max = Math.max(0,cursor);
      range.setAttribute("aria-label","回放位置");
      const update = (jump = true) => {
        range.value = cursor;
        const e = events[cursor];
        content.textContent = e ? "事件 " + e.event + " / " + result.total + " · 第 " + e.span.line + " 行\n" +
          JSON.stringify({變數:e.variables,呼叫:e.stack.map(f => f.name),輸出次數:e.output_count},null,2) :
          result.diagnostic?.message || "沒有事件。";
        if (e && jump) select(e.span);
      };
      range.addEventListener("input", () => {cursor=Number(range.value);update(false);});
      panel.append(button("上一步", () => {if (cursor>0) cursor--; update();}),
        button("上一個斷點", () => {
          const next=events.slice(0,cursor).findLastIndex(e=>e.breakpoint);
          if (next>=0) {cursor=next;update();} else status("保留範圍內沒有更早的斷點");
        }),range,content);
      update(false);
      status(result.diagnostic?.message || "回放已就緒");
    });
  });
}
