"""編譯器實驗室共用的純資料產物介面。"""

from dataclasses import asdict

from .bytecode import compile_tree
from .native import emit_c
from .portable_ir import fold, lower, wat
from .symbols import SymbolIndex
from .transpile import transpile


def inspect(tree, tokens, view, file):
    if len(tokens) > 2500:
        raise ValueError("編譯器實驗室最多檢視 2500 個記號。")
    rows, text = [], None
    if view == "tokens":
        rows = [{"text": f"{item.kind}  {item.raw}", "span": asdict(item.span)} for item in tokens]
    elif view == "ast":
        return {"tree":tree.tree(locations=True)}
    elif view == "semantic":
        rows = [{"text": f"{item.kind}  {item.name}  作用域 {item.scope}", "span":asdict(item.span)}
                for item in SymbolIndex(tree,tokens).symbols]
    elif view == "vm":
        def collect(code):
            for n,item in enumerate(code.instructions):
                rows.append({"text":f"{code.name}  {n:04d}  {item.op}  {item.arg if item.arg is not None else ''}",
                             "span":asdict(item.span)})
            for child in code.constants:
                if hasattr(child,"instructions"):
                    collect(child)
        collect(compile_tree(tree))
    elif view in ("python","javascript"):
        text,mapping = transpile(tree,view,file)
        rows = [{"text":value, "span":mapping["abstractSpans"].get(str(i))}
                for i,value in enumerate(text.splitlines(),1)]
    else:
        if view not in ("ir","optimized","optimization","wat","c"):
            raise ValueError("未知的產物類型。")
        plan = lower(tree)
        if view == "optimized":
            plan = fold(plan)
        if view in ("wat","c"):
            text = wat(plan) if view == "wat" else emit_c(plan)
            prologue = 3 + plan.locals if view == "wat" else 4
            for i,line in enumerate(text.splitlines()):
                offset = i-prologue
                span = plan.instructions[offset].span if 0 <= offset < len(plan.instructions) else None
                rows.append({"text":line, "span":asdict(span) if span else None})
        else:
            def listing(heading, instructions):
                rows.append({"text":heading, "span":None})
                for item in instructions:
                    rows.append({"text":item.op + (f" {item.arg}" if item.arg is not None else ""), "span":asdict(item.span)})
            listing("原始 IR" if view != "optimized" else "最佳化 IR", plan.instructions)
            if view == "optimization":
                listing("最佳化 IR", fold(plan).instructions)
    return {"rows":rows,"text":text}
