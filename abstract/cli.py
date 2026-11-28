import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from time import monotonic

from . import __version__
from .debugger import Debugger, Tracer
from .diagnostics import Diagnostic, PERSONALITIES
from .dialects import DIALECTS, REGISTRY_VERSION, SYNTAX_MODES, project_syntax
from .formatter import convert
from .modules import EXTENSIONS, disk_modules
from .parser import parse
from .ranking import rank_source
from .runtime import Interpreter, Limits, display
from .semantics import analyze

ALIASES = {"開整": "run", "驗牌": "check", "沉澱": "fmt", "何意味": "debug", "整活": "repl", "哈基包": "package", "鑑定": "rank"}
COMMANDS = {
    "run": "執行原始碼", "check": "檢查語法與作用域規則", "fmt": "整理縮排及轉換方言",
    "debug": "使用來源陳述式除錯器", "repl": "啟動互動式直譯器", "ast": "輸出帶有來源位置的語法樹",
    "compile": "編譯堆疊位元碼或實驗 Wasm", "disasm": "顯示位元碼及來源位置",
    "transpile": "轉譯至 Python 或 JavaScript", "test": "執行 .test.抽 或 .test.abs 驗牌檔",
    "obfuscate": "重新命名同檔私有區域綁定",
    "generate": "生成可重現的合法整數程式",
    "lsp": "啟動語言伺服器（標準輸入輸出）",
    "migrate": "遷移舊版抽象語法並預覽差異", "lint": "分析程式碼並列出問題位置",
    "rank": "顯示娛樂性靜態排名", "package": "操作哈基包", "help": "查看使用說明",
}


class ChineseParser(argparse.ArgumentParser):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, add_help=False, **kwargs)
        self._positionals.title = "位置引數"
        self._optionals.title = "選項"
        self.add_argument("-h", "--help", action="help", help="顯示使用說明")

    def format_usage(self):
        return super().format_usage().replace("usage:", "用法：", 1)

    def format_help(self):
        return super().format_help().replace("usage:", "用法：", 1)

    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(2, "命令列引數無效。請用 --help 查看此命令的用法。\n")


def configure():
    parser = ChineseParser(prog="abstract", description="抽象語言的執行與開發工具")
    parser.add_argument("--version", action="version", version=f"抽象 {__version__}", help="顯示版本")
    sub = parser.add_subparsers(dest="command", metavar="命令")
    for name, description in COMMANDS.items():
        command = sub.add_parser(name, help=description, description=description)
        if name == "generate":
            command.add_argument("--seed", type=int, default=303)
            command.add_argument("--count", type=int, default=1)
            continue
        if name == "lsp":
            continue
        if name in ("help", "package"):
            if name == "help":
                command.add_argument("topic", nargs="?", metavar="命令")
            else:
                command.add_argument("action", choices=("init", "install", "list", "remove", "verify", "tree", "registry-init", "publish", "search"),
                                     nargs="?", default="list", metavar="操作")
                command.add_argument("package", nargs="?", metavar="名稱或路徑")
                command.add_argument("--registry", type=Path, help="本機套件倉庫目錄")
                command.add_argument("--json", action="store_true", help="輸出 JSON")
            continue
        if name != "repl":
            command.add_argument("file", nargs="?" if name == "test" else None,
                                 default="." if name == "test" else None, metavar="來源")
        command.add_argument("--syntax", choices=SYNTAX_MODES, help="來源語法版本")
        command.add_argument("--personality", choices=PERSONALITIES, default="正經", help="診斷風格")
        command.add_argument("--dialect", choices=DIALECTS, help="輸出方言，供沉澱使用；輸入永遠可混寫")
        command.add_argument("--json", action="store_true", help="以 JSON 輸出")
        command.add_argument("--no-color", action="store_true", help="使用純文字（預設）")
        if name in ("run", "debug", "repl", "test"):
            command.add_argument("--max-steps", type=int, default=Limits().steps, help="最大執行步數")
            command.add_argument("--timeout", type=float, default=Limits().timeout, help="執行秒數")
            command.add_argument("--memory-limit", type=int, default=Limits().memory, help="估算配置位元組上限")
            command.add_argument("--trace", action="store_true", help="記錄最多 600 個來源事件")
            command.add_argument("--allow-file", type=Path, metavar="目錄", help="允許指定目錄下的檔案作業")
            command.add_argument("--allow-net", action="store_true", help="允許 HTTP 請求")
            command.add_argument("--root", type=Path, metavar="目錄", help="指定模組根目錄")
            command.add_argument("--isolated", action="store_true", help="停用時鐘、專案匯入及主機權限")
            command.add_argument("--stdin-source", action="store_true", help="從標準輸入讀未儲存的來源") if name == "run" else None
        if name == "check":
            command.add_argument("--stdin-source", action="store_true", help="從標準輸入讀未儲存的來源")
        if name == "run":
            command.add_argument("--backend", choices=("interpreter","vm"), default="interpreter")
            command.add_argument("--input", action="append", metavar="文字", help="依順序預先提供輸入")
        if name in ("rank", "lint"):
            command.add_argument("--tests", type=Path, help="實際執行指定驗牌檔或目錄，納入通過率")
        if name == "migrate":
            command.add_argument("--from", dest="previous", choices=("0.1", "0.2"), default="0.1")
            command.add_argument("--to", dest="target", choices=("0.2", "0.1"), default="0.2")
            writing = command.add_mutually_exclusive_group()
            writing.add_argument("--write", action="store_true", help="備份來源後寫回")
            writing.add_argument("--dry-run", action="store_true", help="只預覽差異（預設）")
            command.add_argument("--diff", action="store_true", help="在寫回時也顯示差異")
        if name == "fmt":
            command.add_argument("--write", action="store_true", help="寫回檔案，可指定目錄批次轉換")
            command.add_argument("--golf", action="store_true", help="移除多餘縮排與空行並檢查 AST")
        if name == "ast":
            command.add_argument("--tokens", action="store_true", help="同時顯示記號")
        if name in ("compile", "transpile"):
            command.add_argument("-o", "--output", type=Path, metavar="檔案", help="指定輸出檔")
            command.add_argument("--source-map", type=Path, metavar="檔案", help="另存來源對映")
        if name == "compile":
            command.add_argument("--target", choices=("vm","ast","wasm","native","assembly"), default="vm")
            command.add_argument("--optimize", action="store_true", help="原生後端啟用常數折疊及 C 編譯器最佳化")
        if name == "transpile":
            command.add_argument("--target", choices=("python","javascript"), required=True)
        if name == "debug":
            command.add_argument("--replay", action="store_true", help="記錄可逆向檢視的隔離時間軸")
            command.add_argument("--condition", help="回放斷點的唯讀條件")
            command.add_argument("--reverse-continue", action="store_true", help="從回放結尾尋找上一個斷點")
            command.add_argument("--protocol", action="store_true", help="使用 JSON Lines 除錯通訊")
            command.add_argument("--break", dest="breaks", type=int, action="append", default=[], metavar="行")
    return parser, sub.choices


def reply(data, output=None):
    line = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if output is None:
        print(line, flush=True)
    else:
        output.write_text(line + "\n", encoding="utf-8")


def source_file(path, stdin=False):
    if stdin or path == "-":
        source = sys.stdin.read(262_145)
        if len(source) > 262_144:
            raise ValueError("標準輸入原始碼超過 262144 字元。")
        return source
    if Path(path).stat().st_size > 1_048_576:
        raise ValueError("來源檔案超過 1 MiB。")
    source = Path(path).read_text(encoding="utf-8")
    if len(source) > 262_144:
        raise ValueError("來源檔案超過 262144 字元。")
    return source


def get_root(path, explicit):
    if explicit is not None:
        return explicit
    parent = Path(path).resolve().parent if path != "-" else Path.cwd()
    if path == "-":
        return parent
    return next((p for p in (parent, *parent.parents) if (p / "哈基包.json").is_file() or (p / "哈基包.lock").is_file()), parent)


def execution(args, filename, hook=None, event=None):
    trace = Tracer() if args.trace else None
    def observe(*info):
        if trace:
            trace(*info)
        if hook:
            hook(*info)

    out, prepared = [], iter(getattr(args, "input", []) or [])
    allow_interactive = not args.isolated and not getattr(args, "stdin_source", False) and filename != "-" and not event
    def acquire(prompt):
        if (line := next(prepared, None)) is not None:
            return line
        if allow_interactive:
            try:
                return input(prompt)
            except EOFError:
                pass
        from .diagnostics import Span
        raise Diagnostic("E3002", "沒有剩餘的輸入。", Span(filename, 1, 1, 1, 1, 0, 0))
    def write(line):
        out.append(line)
        if event:
            event({"event": "output", "text": line})
        elif not args.json:
            sys.stdout.write(line)
            sys.stdout.flush()
    engine = Interpreter
    kwargs = {}
    if getattr(args, "backend", None) == "vm":
        from .vm import VirtualMachine
        engine, kwargs = VirtualMachine, {"inspect": args.trace}
    rt = engine(**kwargs, syntax=project_syntax(filename, args.syntax, root=args.root), limits=Limits(args.max_steps, args.timeout, args.memory_limit),
                     modules=None if args.isolated else disk_modules(get_root(filename, args.root)),
                     file_root=None if args.isolated else args.allow_file,
                     networking=not args.isolated and args.allow_net, clock=not args.isolated,
                     output=write, input_fn=acquire, personality=args.personality,
                     hook=observe if trace or hook else None)
    return rt, trace, out


def error_result(rt, error, args, sources, out=None, trace=None):
    personality = rt.personality if rt else args.personality
    if args.json:
        reply({"ok": False, "diagnostic": error.record(personality), "output": "".join(out or ()),
               "trace": trace.events if trace else []})
    else:
        print(error.render(sources, personality), file=sys.stderr)
    return 1


def run(args, source, file):
    rt, trace, out = execution(args, file)
    start = monotonic()
    try:
        value = rt.run(source, file)
    except Diagnostic as exc:
        return error_result(rt, exc, args, rt.sources, out, trace)
    if args.json:
        reply({"ok": True, "output": "".join(out), "steps": rt.steps, "milliseconds": round((monotonic() - start) * 1000, 2),
               "value": display(value) if value is not None else None,
               "trace": getattr(rt, "history", trace.events if trace else [])})
    elif getattr(rt, "history", None):
        for item in rt.history:
            print(f"{item['pc']:>5} {item['op']}  {item['span']['file']}:{item['span']['line']}", file=sys.stderr)
    elif trace:
        for item in trace.events:
            span = item["span"]
            print(f"{item['step']:>5} {span['file']}:{span['line']}  {item['kind']}  深度 {item['depth']}", file=sys.stderr)
    return 0


def debug(args, source, file):
    incoming = None
    if args.protocol:
        import os
        incoming = os.fdopen(os.dup(sys.stdin.fileno()), "rb", buffering=0)

    def packet():
        line = incoming.readline(65_537)
        try:
            data = json.loads(line) if line else {}
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    def command():
        try:
            line = input("何意味 > ").strip()
        except EOFError:
            line = "stop"
        key, _, expression = line.partition(" ")
        return {"command": {"i": "into", "n": "over", "o": "out", "c": "continue", "q": "stop",
                            "w": "watch"}.get(key, key), "expression": expression}
    def event(item):
        if args.protocol:
            reply(item)
        elif item["event"] == "paused":
            span = item["span"]
            print(f"{span['file']}:{span['line']}:{span['column']}")
            print(source.split("\n")[span["line"] - 1] if span["file"] == file else "")
            print("  ".join(f"{k}={v}" for k, v in item["variables"].items() if not v.startswith("<函式")))
        elif item["event"] == "watch":
            print(item.get("value", item.get("error")))
    initial = {(file, line) for line in args.breaks}
    if args.protocol:
        setup = packet()
        if setup.get("command") != "start":
            return 130
        for filename, lines in setup.get("breakpoints", {}).items():
            initial.update((str(Path(filename).resolve()), line) for line in lines)
        stop_on_entry = setup.get("stopOnEntry", False)
    else:
        print("i 步入 · n 步過 · o 步出 · c 繼續 · w 運算式 · q 結束")
        stop_on_entry = True
    poll = None
    if args.protocol:
        from queue import Empty, Queue
        from threading import Thread
        queue = Queue(maxsize=100)
        def receive():
            while (data := packet()):
                queue.put(data)
            queue.put({})
        def drain():
            while True:
                try:
                    yield queue.get_nowait()
                except Empty:
                    return
        Thread(target=receive, daemon=True).start()
        command, poll = queue.get, drain
    rt, trace, out = execution(args, file, Debugger(command, event, initial, stop_on_entry, poll),
                               event if args.protocol else None)
    try:
        rt.run(source, file)
    except Diagnostic as exc:
        if args.protocol:
            event({"event": "diagnostic", "diagnostic": exc.record(rt.personality)})
        else:
            error_result(rt, exc, args, rt.sources, out, trace)
        return 1
    if args.protocol:
        event({"event": "finished", "steps": rt.steps, "trace": trace.events if trace else []})
    return 0


def repl(args):
    rt, _, out = execution(args, "<互動>")
    print("抽象世界。輸入 :退出 離開，:清空 放棄片段，:重設 重啟工作階段。")
    pending = []
    while True:
        try:
            line = input("… " if pending else "抽象 > ")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if line == ":退出":
            return 0
        if line == ":重設":
            rt, _, out = execution(args, "<互動>")
            pending.clear()
            continue
        if line == ":清空":
            pending.clear()
            continue
        pending.append(line)
        fragment = "\n".join(pending)
        try:
            analyze(parse(fragment, "<互動>", rt.syntax)[0])
        except Diagnostic as exc:
            if exc.actual == "檔案結尾":
                continue
            print(exc.render({"<互動>": fragment}, args.personality), file=sys.stderr)
            pending.clear()
            continue
        rt.deadline = monotonic() + rt.limits.timeout
        rt.steps = rt.bytes_output = 0
        out.clear()
        try:
            result = rt.run(fragment, "<互動>")
            if result is not None:
                print(display(result))
        except Diagnostic as exc:
            print(exc.render(rt.sources, rt.personality), file=sys.stderr)
        pending.clear()


def collect_test_report(args):
    root = Path(args.file)
    files = [root] if root.is_file() else sorted(
        file for file in root.rglob("*") if file.is_file() and file.name.endswith((".test.抽", ".test.abs"))
        and not any(part.startswith(".") for part in file.relative_to(root).parts)
    )
    if not files:
        raise ValueError("沒有找到 .test.抽 或 .test.abs 驗牌檔。")
    report = []
    for path in files:
        file = str(path.resolve())
        rt, _, out = execution(args, file, event=lambda _: None)
        try:
            rt.run(source_file(file), file)
        except Diagnostic as exc:
            report.append({"file": file, "ok": False, "diagnostic": exc.record(rt.personality)})
            if not args.json:
                print(exc.render(rt.sources, rt.personality), file=sys.stderr)
        else:
            report.append({"file": file, "ok": True})
            if not args.json:
                print(f"通過  {path}")
    return report


def test(args):
    report = collect_test_report(args)
    passed = sum(item["ok"] for item in report)
    if args.json:
        reply({"ok": passed == len(report), "tests": report})
    else:
        if args.personality == "抽象":
            print("夯。" if passed == len(report) else "拉完了。", file=sys.stderr)
        print(f"{passed} 項測試通過，{len(report)-passed} 項測試失敗。")
    return int(passed != len(report))


def packages(args):
    from . import packages as local
    from .registry import Registry
    import os
    root = Path.cwd()
    registry = Registry(args.registry) if args.registry else None
    token = os.environ.get("ABSTRACT_PUBLISH_TOKEN")
    match args.action:
        case "registry-init" | "search" | "publish":
            if not registry:
                raise ValueError("請用 --registry 指定本機套件倉庫。")
            if args.action == "registry-init":
                registry.init(token)
                print("已初始化本機套件倉庫。")
            else:
                result = registry.search(args.package or "") if args.action == "search" else registry.publish(args.package or ".",token)
                reply(result)
        case "tree":
            lock = local.read_lock(root)
            if args.json:
                reply(lock)
            else:
                def show(name, depth=0, trail=()):
                    if name in trail:
                        raise ValueError("套件鎖定檔含循環相依。")
                    item = lock["套件"][name]
                    print("  " * depth + f"{name}@{item['版本']}")
                    for dep in item["依賴"]:
                        show(dep,depth+1, (*trail,name))
                for name in lock["直接依賴"]:
                    show(name)
        case "init":
            local.init(root)
            print("已建立哈基包清單。")
        case "install":
            if not args.package:
                raise ValueError("請指定套件名稱或本機路徑。")
            print(f"已安裝「{local.install(root, args.package, registry)}」。")
        case "remove":
            local.remove(root, args.package)
            print(f"已移除「{args.package}」的直接依賴。")
        case "list" | "verify":
            entries = local.verify(root) if args.action == "verify" else local.read_lock(root)["套件"]
            for name, info in sorted(entries.items()):
                print(name, info["版本"], info["SHA256"])
            if not entries:
                print("沒有已安裝的套件。")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "搖人":
        argv[:1] = ["package", "install"]
    elif argv:
        argv[0] = ALIASES.get(argv[0], argv[0])
    parser, choices = configure()
    args = parser.parse_args(argv)
    source, file = "", "<程式>"
    try:
        if args.command in (None, "help"):
            topic = getattr(args, "topic", None)
            if topic and (target := choices.get(ALIASES.get(topic, topic))) is None:
                raise ValueError(f"未知命令「{topic}」。")
            (target if topic else parser).print_help()
            if not topic:
                print("別名：" + "、".join(f"{alias}（{command}）" for alias, command in ALIASES.items()))
            return 0
        if args.command == "generate":
            from .generative import programs
            if not 1 <= args.count <= 100:
                raise ValueError("生成數量須介於 1 與 100。")
            for case in programs(args.seed,args.count):
                print(case.source,end="")
            return 0
        if args.command == "lsp":
            from .lsp import serve
            return serve()
        if args.command == "package":
            packages(args)
            return 0
        if args.command == "migrate":
            from .migration import migrate
            report = migrate(Path(args.file), args.previous, args.target, args.write)
            if args.json:
                reply({"ok": True, "written": args.write, "changes": report})
            elif args.write and not args.diff:
                print(f"已遷移 {len(report)} 個檔案。")
            else:
                for change in report:
                    print(change["diff"], end="")
            return 0
        if args.command == "repl":
            return repl(args)
        if args.command == "test":
            return test(args)
        if args.command == "fmt" and Path(args.file).is_dir():
            if args.golf:
                raise ValueError("Code Golf 只接受單一來源檔。")
            if not args.write:
                raise ValueError("轉換整個專案時須加 --write。")
            root = Path(args.file)
            paths = sorted(path for path in root.rglob("*") if path.suffix in EXTENSIONS and path.is_file()
                           and not path.is_symlink() and not any(p.startswith(".") or p == "node_modules"
                                                                  for p in path.relative_to(root).parts))
            converted = []
            for path in paths:
                file, source = str(path), source_file(path)
                converted.append((path, convert(source, args.dialect or "抽象", file, source_syntax=project_syntax(file, args.syntax))))
            for path, data in converted:
                path.write_text(data, encoding="utf-8")
            if args.json:
                reply({"ok": True, "files": [str(path) for path, _ in converted]})
            else:
                print(f"已沉澱 {len(converted)} 個檔案。")
            return 0
        file = str(Path(args.file).resolve()) if args.file != "-" and args.command in ("run", "debug") else args.file
        source = source_file(file, getattr(args, "stdin_source", False))
        if args.command == "run":
            return run(args, source, file)
        if args.command == "debug":
            if args.replay:
                from .replay import record, previous
                result = record(source,file,syntax=project_syntax(file,args.syntax),breakpoints=args.breaks,
                                condition=args.condition)
                result["cursor"] = previous(result["events"],len(result["events"]),args.reverse_continue)
                reply(result)
                return int(result["diagnostic"] is not None)
            return debug(args, source, file)
        if args.command in ("rank", "lint"):
            results = None
            if args.tests:
                flags = ["test", str(args.tests), "--isolated", "--json"]
                if args.syntax:
                    flags.extend(["--syntax",args.syntax])
                report = collect_test_report(parser.parse_args(flags))
                results = (sum(item["ok"] for item in report),len(report))
            item = rank_source(source, file, project_syntax(file, args.syntax), results)
            if args.json:
                reply(item)
            else:
                print(f"{item['rank']} · {item['score']}/100（娛樂性靜態評分）")
                if args.command == "lint":
                    for issue in item["issues"]:
                        span = issue["span"]
                        print(f"{span['file']}:{span['line']}:{span['column']} {issue['message']} {issue['suggestion'] or ''}")
                else:
                    print("\n".join(item["reasons"]))
            return int(args.command == "lint" and bool(item["issues"]))
        if args.command == "fmt":
            config = project_syntax(file, args.syntax)
            if args.golf:
                from .generative import golf
                result = golf(source,args.dialect or "抽象",config)
            else:
                result = convert(source, args.dialect or "抽象", file, source_syntax=config)
            if args.write:
                if file == "-":
                    raise ValueError("從標準輸入讀取時無法寫回。")
                Path(file).write_text(result, encoding="utf-8")
            if args.json:
                reply({"ok": True, "source": result})
            elif not args.write:
                print(result, end="")
            return 0
        if args.command == "obfuscate":
            from .generative import obscure
            output = obscure(source,project_syntax(file,args.syntax))
            if args.json:
                reply({"source":output})
            else:
                print(output,end="")
            return 0
        tree, tokens, _ = parse(source, file, project_syntax(file, args.syntax))
        analyze(tree)
        if args.command == "transpile":
            from .transpile import transpile
            result, mapping = transpile(tree, args.target, file)
            if args.source_map:
                reply(mapping, args.source_map)
            if args.output:
                args.output.write_text(result, encoding="utf-8")
            elif args.json:
                reply({"source":result,"map":mapping})
            else:
                print(result, end="")
        elif args.command in ("compile","disasm") and getattr(args,"target","vm") != "ast":
            if getattr(args,"target",None) in ("native","assembly"):
                from .native import build
                if args.output is None:
                    raise ValueError("原生後端需要以 -o 指定輸出。")
                if file != "-" and args.output.resolve() == Path(file).resolve():
                    raise ValueError("原生輸出不可覆蓋來源檔。")
                plan = build(tree,args.output,optimize=args.optimize,assembly=args.target=="assembly")
                if args.source_map:
                    reply(plan.record(),args.source_map)
                if args.json:
                    reply({"file":str(args.output),"bytes":args.output.stat().st_size})
            elif getattr(args,"target",None) == "wasm":
                from .wasm import compile_wasm
                binary, mapping = compile_wasm(tree)
                output = args.output or (Path(file).with_suffix(".wasm") if file != "-" else None)
                if not output:
                    raise ValueError("從標準輸入編譯 Wasm 時，請以 -o 指定輸出檔。")
                output.write_bytes(binary)
                if args.source_map:
                    reply(mapping,args.source_map)
                if args.json:
                    reply({"file":str(output),"bytes":len(binary)})
            else:
                from .bytecode import compile_tree, disassemble
                code = compile_tree(tree)
                if args.command == "disasm" and not args.json:
                    print("\n".join(disassemble(code)))
                else:
                    reply({"format":"抽象-位元碼","version":1,"aliases":REGISTRY_VERSION,
                           "code":code.record()}, getattr(args,"output",None))
        elif args.command == "check":
            reply({"ok": True}) if args.json else print("靜態檢查通過。")
        else:
            record = {"ast": tree.tree(locations=True)}
            if getattr(args, "tokens", False):
                record["tokens"] = [{"kind": t.kind, "raw": t.raw, "span": asdict(t.span)} for t in tokens]
            if args.command == "compile":
                record = {"format": "抽象-AST", "version": 1, "aliases": REGISTRY_VERSION, **record}
            reply(record, getattr(args, "output", None))
        return 0
    except Diagnostic as exc:
        return error_result(None, exc, args, {file: source})
    except (ValueError, OSError) as exc:
        message = str(exc) if isinstance(exc, ValueError) and not isinstance(exc, UnicodeError) else "無法讀寫指定檔案或解碼 UTF-8。"
        if getattr(args, "json", False):
            reply({"ok": False, "error": message})
        else:
            print(message, file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n已停止。", file=sys.stderr)
        return 130
