const vscode = require("vscode");
const { spawn, execFile } = require("node:child_process");
const { createInterface } = require("node:readline");
const common = require("./common");

class Adapter {
  changes = new vscode.EventEmitter();
  onDidSendMessage = this.changes.event;
  seq = 0;
  child;
  launch;
  state;
  watches = new Map();
  breakpoints = Object.create(null);
  started = false;
  finished = false;

  send(data) { this.changes.fire({ seq: ++this.seq, ...data }); }
  event(event, body) { this.send({ type: "event", event, body }); }
  respond(request, body = {}, success = true, message) {
    this.send({ type: "response", request_seq: request.seq, command: request.command, success, body, message });
  }
  input(data) {
    if (this.child?.stdin.writable) this.child.stdin.write(JSON.stringify(data) + "\n");
  }
  end() {
    if (this.finished) return;
    this.finished = true;
    for (const request of this.watches.values()) this.respond(request, {}, false, "除錯已結束。");
    this.watches.clear();
    this.event("terminated");
  }
  dispose() {
    this.child?.kill();
    this.changes.dispose();
  }
  execute() {
    if (this.started || !this.launch) return;
    this.started = true;
    const conf = vscode.workspace.getConfiguration("abstract");
    this.child = spawn(conf.get("python", "python3"), ["-I", "-u", "-m", "abstract", "debug", this.launch.program,
      "--protocol", "--isolated", "--personality", conf.get("personality", "正經")], { stdio: ["pipe", "pipe", "pipe"] });
    this.child.on("error", () => {
      this.event("output", { category: "stderr", output: "無法啟動 Python。請確認擴充主機已安裝 Python 與 Abstract Lang。\n" });
      this.end();
    });
    this.child.stdin.on("error", () => this.end());
    this.child.stderr.on("data", chunk => this.event("output", { category: "stderr", output: chunk.toString() }));
    this.child.on("close", () => this.end());
    createInterface({ input: this.child.stdout }).on("line", line => {
      try { this.read(JSON.parse(line)); }
      catch { this.event("output", { category: "stderr", output: "除錯主機回傳無效資料。\n" }); }
    });
    this.input({ command: "start", breakpoints: this.breakpoints, stopOnEntry: this.launch.stopOnEntry !== false });
  }
  read(data) {
    switch (data.event) {
      case "paused":
        this.state = data;
        this.event("stopped", { reason: data.reason, threadId: 1, allThreadsStopped: true });
        break;
      case "output":
        this.event("output", { category: "stdout", output: data.text });
        break;
      case "diagnostic": {
        const d = data.diagnostic;
        this.event("output", { category: "stderr", output: "[" + d.code + "] " + d.title + "\n" +
          d.span.file + ":" + d.span.line + ":" + d.span.column + " " + d.message + "\n" });
        break;
      }
      case "watch": {
        const request = this.watches.get(data.id);
        if (!request) break;
        this.watches.delete(data.id);
        if (data.error) this.respond(request, {}, false, data.error);
        else this.respond(request, { result: data.value, variablesReference: 0 });
        break;
      }
      case "finished":
        this.end();
        break;
    }
  }
  handleMessage(request) {
    const arg = request.arguments || {};
    switch (request.command) {
      case "initialize":
        this.respond(request, { supportsConfigurationDoneRequest: true, supportsTerminateRequest: true });
        break;
      case "launch":
        if (!vscode.workspace.isTrusted || typeof arg.program !== "string" || !/\.(抽|abs)$/.test(arg.program)) {
          this.respond(request, {}, false, "來源除錯需要已信任的工作區及 .抽 或 .abs 檔案。");
          break;
        }
        this.launch = arg;
        this.respond(request);
        this.event("initialized");
        break;
      case "configurationDone":
        this.respond(request);
        this.execute();
        break;
      case "setBreakpoints": {
        const path = arg.source?.path;
        const lines = (arg.breakpoints || []).map(item => item.line);
        if (path) {
          this.breakpoints[path] = lines;
          if (this.started) this.input({ command: "breakpoints", file: path, lines });
        }
        this.respond(request, { breakpoints: lines.map(line => ({ verified: Boolean(path), line })) });
        break;
      }
      case "threads":
        this.respond(request, { threads: [{ id: 1, name: "抽象世界" }] });
        break;
      case "stackTrace": {
        const paused = this.state;
        const place = (span, id, name) => ({ id, name, line: span.line, column: span.column,
          source: { name: span.file.split(/[/\\]/).pop(), path: span.file } });
        const frames = paused ? [place(paused.span, 1, paused.stack.at(-1)?.name || "程式"),
          ...paused.stack.slice().reverse().map((frame, i, stack) =>
            place(frame.span, i + 2, stack[i + 1]?.name || "程式"))] : [];
        this.respond(request, { stackFrames: frames, totalFrames: frames.length });
        break;
      }
      case "scopes":
        this.respond(request, { scopes: arg.frameId === 1 ?
          [{ name: "目前可見變數", variablesReference: 1, expensive: false }] : [] });
        break;
      case "variables":
        this.respond(request, { variables: Object.entries(this.state?.variables || {})
          .map(([name, value]) => ({ name, value, variablesReference: 0 })) });
        break;
      case "evaluate":
        if (!this.state || arg.frameId && arg.frameId !== 1 || typeof arg.expression !== "string" || arg.expression.length > 1500) {
          this.respond(request, {}, false, "請在目前暫停的陳述式使用唯讀監看。");
          break;
        }
        this.watches.set(request.seq, request);
        this.input({ command: "watch", expression: arg.expression, id: request.seq });
        break;
      case "continue":
      case "next":
      case "stepIn":
      case "stepOut": {
        const action = { continue: "continue", next: "over", stepIn: "into", stepOut: "out" }[request.command];
        this.state = undefined;
        this.input({ command: action });
        this.respond(request, { allThreadsContinued: true });
        this.event("continued", { threadId: 1, allThreadsContinued: true });
        break;
      }
      case "pause":
        if (!this.state) this.input({ command: "pause" });
        this.respond(request);
        break;
      case "disconnect":
      case "terminate":
        this.child?.kill();
        this.respond(request);
        this.end();
        break;
      default:
        this.respond(request, {}, false, "這項除錯請求尚未支援。");
    }
  }
}

exports.activate = async context => {
  const python = vscode.workspace.getConfiguration("abstract").get("python", "python3");
  const available = vscode.workspace.isTrusted && await new Promise(resolve =>
    execFile(python, ["-I", "-c", "import abstract.lsp"], { timeout: 4000 }, error => resolve(!error)));
  common.activate(context, subscriptions => {
    subscriptions.push(vscode.debug.registerDebugAdapterDescriptorFactory("abstract", {
      createDebugAdapterDescriptor: () => new vscode.DebugAdapterInlineImplementation(new Adapter()),
    }));
    if (available) {
      const { LanguageClient } = require("vscode-languageclient/node");
      const client = new LanguageClient("abstractLsp", "抽象語言伺服器",
        { command: python, args: ["-I", "-m", "abstract", "lsp"] },
        { documentSelector: [{ language: "abstract" }] });
      subscriptions.push(client);
      client.start().catch(error => console.error("抽象語言伺服器無法啟動", error));
    }
  }, available);
};
