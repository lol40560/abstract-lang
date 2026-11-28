"""抽象實驗室的純資料介面，與 IDE 和處理序通訊方式無關。"""
import json
from dataclasses import asdict
from time import monotonic

from .debugger import Tracer
from .diagnostics import Diagnostic, PERSONALITIES, Span
from .dialects import DIALECTS, syntax, keywords
from .formatter import convert
from .modules import EXTENSIONS, valid_module
from .parser import parse
from .ranking import rank_source
from .runtime import Interpreter, Limits
from .semantics import analyze


def request(payload):
    job = json.loads(payload)
    action, source = job["action"], job["source"]
    file, personality = job.get("file", "<實驗室>"), job.get("personality", "正經")
    if personality not in PERSONALITIES:
        personality = "正經"
    span = Span(file, 1, 1, 1, 1, 0, 0)
    out, trace, rt = [], None, None
    try:
        packs = job.get("packs", [])
        if not isinstance(packs, list) or len(packs) > 12 or len(json.dumps(packs)) > 65_536:
            raise ValueError("別名套件超出額度。")
        config = syntax(job.get("syntax", "auto"), packs)
        if len(source) > 100_000:
            raise Diagnostic("E2007", "實驗室來源檔上限為 100000 個字元。", span)
        if action == "run":
            offered = job.get("inputs", [])
            inputs = iter(offered[:100])
            trace = Tracer(maximum=240) if job.get("trace") else None
            virtual = job.get("modules", {})
            def load(name, current, where):
                if valid_module(name):
                    for ext in EXTENSIONS:
                        filename = name + ext
                        if filename in virtual:
                            return filename, virtual[filename]
                return None
            def read(prompt):
                value = next(inputs, None)
                if value is None:
                    raise Diagnostic("E3002", "沒有預先提供更多輸入。", span)
                return value
            engine, options = Interpreter, {}
            if job.get("backend") == "vm":
                from .vm import VirtualMachine
                engine, options = VirtualMachine, {"inspect": bool(job.get("trace"))}
            rt = engine(**options, limits=Limits(timeout=3.5, steps=100_000, memory=8_000_000,
                                           collection=8000, output=32_768, depth=60),
                             clock=False, syntax=config, output=out.append, input_fn=read, modules=load,
                             hook=trace, personality=personality)
            start = monotonic()
            rt.run(source, file)
            result = {"output": "".join(out), "steps": rt.steps, "milliseconds": round((monotonic() - start) * 1000, 2),
                      "trace": getattr(rt, "history", trace.events if trace else [])}
        elif action == "replay":
            from .replay import record
            condition = job.get("condition")
            if condition and len(condition) > 500:
                raise ValueError("斷點條件最多 500 個字元。")
            result = record(source,file,syntax=config,inputs=job.get("inputs",[])[:100],
                            breakpoints=job.get("breakpoints",[])[:20],condition=condition)
        elif action == "compare":
            result = {"runs": {backend: json.loads(request(json.dumps({
                **job,"action":"run","backend":backend,"trace":False,"modules":{},"inputs":[]
            }))) for backend in ("interpreter","vm")}}
            try:
                from .wasm import compile_wasm
                binary,_ = compile_wasm(analyze(parse(source,file,config)[0]))
                if len(binary) > 25000:
                    raise ValueError("Wasm 產物超過瀏覽器比較額度。")
                result["wasm"] = list(binary)
            except Diagnostic as error:
                result["wasm_error"] = error.record()
        elif action == "fmt":
            dialect = job.get("dialect")
            result = {"source": convert(source, dialect if dialect in DIALECTS else "抽象", file, source_syntax=config)}
        elif action == "rank":
            result = rank_source(source, file, config)
        elif action == "dialects":
            result = {"keywords": keywords(config)}
        else:
            tree, tokens, _ = parse(source, file, config)
            analyze(tree)
            if action == "explore":
                from .explore import inspect
                result = inspect(tree,tokens,job.get("view"),file)
            elif action == "bytecode":
                from .bytecode import compile_tree, disassemble
                code = compile_tree(tree)
                result = {"code": code.record(), "disassembly": "\n".join(disassemble(code))}
            elif action == "ast":
                if len(tokens) > 8000:
                    raise Diagnostic("E2007", "語法樹介面最多處理 8000 個記號。", span)
                from .symbols import SymbolIndex, flow_graph
                index = SymbolIndex(tree, tokens)
                result = {"ast": tree.tree(locations=True), "symbols": [item.record() for item in index.symbols],
                          "scopes": [{"id": item.number, "parent": item.parent.number if item.parent else None,
                                      "span": asdict(item.span)} for item in index.scopes], "flow": flow_graph(tree),
                          "tokens": [{"kind": item.kind, "raw": item.raw, "span": asdict(item.span)} for item in tokens]}
            else:
                result = {}
        return json.dumps({"ok": True, **result}, ensure_ascii=False)
    except Diagnostic as exc:
        return json.dumps({"ok": False, "diagnostic": exc.record(rt.personality if rt else personality),
                           "output": "".join(out), "trace": getattr(rt, "history", trace.events if trace else [])}, ensure_ascii=False)
    except ValueError as exc:
        return json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False)
    except RecursionError:
        issue = Diagnostic("E2007", "實驗室資料巢狀超出瀏覽器額度。", span)
        return json.dumps({"ok": False, "diagnostic": issue.record(personality)}, ensure_ascii=False)
