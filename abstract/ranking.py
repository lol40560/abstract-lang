from collections import Counter
from dataclasses import asdict
import json

from .ast import Node
from .diagnostics import Diagnostic
from .dialects import DEFAULT_SYNTAX
from .parser import parse
from .semantics import analyze
from .stdlib import RANKS
from .symbols import SymbolIndex, nodes

LABELS = dict(zip(("unused","unused-fn","unreachable","duplicates","nesting","complexity","recursion","loop","naming","exception"),
                  ("未使用變數","未使用函式","不可到達","重複運算","巢狀深度","循環複雜度","可疑遞迴","潛在無限迴圈","命名一致性","例外處理")))

TERMINALS = {"return", "break", "continue", "throw"}
CONTROL = {"if", "match", "while", "for", "try"}
COST = {"unused": 4, "unused-fn": 4, "unreachable": 7, "duplicates": 2, "nesting": 8,
        "complexity": 2, "recursion": 8, "loop": 8, "naming": 2, "exception": 4}


def rank_source(source, file="<程式>", syntax=DEFAULT_SYNTAX, tests=None):
    try:
        tree, tokens, _ = parse(source, file, syntax)
        analyze(tree)
    except Diagnostic as exc:
        return {"rank": RANKS[-1], "score": 0, "metrics": {"syntax": False},
                "reasons": [f"語法或靜態檢查失敗（{exc.code}）。"],
                "issues": [{"id": exc.code, "span": asdict(exc.span), "message": exc.message, "suggestion": exc.suggestion}]}
    symbols = SymbolIndex(tree, tokens)
    issues, metrics = [], Counter()
    repeated = Counter()
    def issue(kind, span, message, suggestion):
        metrics[kind] += 1
        issues.append({"id": kind, "span": asdict(span), "message": message, "suggestion": suggestion})

    for symbol in symbols.symbols:
        if (not symbol.exported and not symbol.reads and not symbol.name.startswith("_")
                and symbol.kind in {"變數", "常數", "函式", "結構", "模組"}):
            issue("unused-fn" if symbol.kind in {"函式", "結構"} else "unused", symbol.span,
                  f"「{symbol.name}」已宣告但未讀取。", "刪除不用的宣告，或補上使用位置。")
    styles = Counter("中文" if any("\u3400" <= c <= "\u9fff" for c in s.name)
                     else "底線" if "_" in s.name.strip("_") else "其他" for s in symbols.symbols)
    if styles["底線"] and styles["中文"] and min(styles["底線"], styles["中文"]) >= 2:
        issue("naming", tree.span, "命名同時大量使用中文及英文底線風格。", "在同一公開介面採用一致的風格。")

    def walk_block(stmts, depth, function=None, in_try=False):
        unreachable = False
        for stmt in stmts:
            tag, f, span = stmt.kind, stmt.fields, stmt.span
            if unreachable:
                issue("unreachable", span, "此陳述式位於無條件終止之後。", "移除該段或調整分支。")
            if tag in TERMINALS:
                unreachable = True
            if tag == "function":
                descendants = list(nodes(f[2]))
                recursive = any(n.kind == "call" and n.fields[0].kind == "name"
                                and n.fields[0].fields[0] == f[0] for n in descendants)
                if recursive and not any(n.kind in ("if", "match") for n in descendants):
                    issue("recursion", span, f"「{f[0]}」直接呼叫自身，且找不到分支。", "檢查遞迴基底條件。")
                walk_block(f[2], 0, f[0], False)
                continue
            if tag in CONTROL:
                level = depth + 1
                metrics["max_depth"] = max(metrics["max_depth"], level)
                if level > 3:
                    issue("nesting", span, f"流程巢狀達 {level} 層。", "考慮提早返回或拆出具名函式。")
                if tag in ("if", "match"):
                    metrics["branches"] += len(f[-2])
                    for _, body in f[-2]:
                        walk_block(body, level, function, in_try)
                    walk_block(f[-1] or (), level, function, in_try)
                elif tag in ("while", "for"):
                    metrics["branches"] += 1
                    if (tag == "while" and f[1].kind == "literal" and f[1].fields[0] is True
                            and not any(n.kind in ("break", "return", "throw") for n in nodes(f[2]))):
                        issue("loop", span, "固定為真的迴圈未發現退出路徑。", "加入條件或可達的跳出語句。")
                    walk_block(f[2], level, function, in_try)
                else:
                    metrics["branches"] += int(f[1] is not None)
                    walk_block(f[0], level, function, f[1] is not None or in_try)
                    if f[1] is not None and not f[2]:
                        issue("exception", span, "捕捉區塊為空。", "保留必要的處理或明確記錄忽略原因。")
                    walk_block(f[2], level, function, in_try)
                    if len(f) == 4:
                        walk_block(f[3], level, function, in_try)
            elif tag in ("assign", "decl", "print", "assert", "expr", "return"):
                for item in nodes(f):
                    if item.kind == "binary":
                        shape = json.dumps(item.tree(), ensure_ascii=False, sort_keys=True)
                        repeated[shape] += 1
                        if repeated[shape] > 2:
                            issue("duplicates", item.span, "相同的運算式至少出現三次。", "評估是否可提取成中間變數。")

    walk_block(tree.fields[0], 0)
    metrics["cyclomatic"] = metrics["branches"] + 1 + sum(
        n.kind == "binary" and n.fields[0] in ("&&", "||") for n in nodes(tree))
    if metrics["cyclomatic"] > 11:
        for _ in range(min(metrics["cyclomatic"] - 11, 15)):
            issue("complexity", tree.span, "分支複雜度高於 11。", "分拆判斷或縮小函式責任。")
    deduction = sum(min(metrics[key] * cost, 30) for key, cost in COST.items())
    reasons = [f"{LABELS[key]}共 {metrics[key]} 項，扣 {min(metrics[key] * cost, 30)} 分。"
               for key, cost in COST.items() if metrics[key]]
    if tests is not None:
        passed, total = tests
        if total:
            deduction += round(30 * (total - passed) / total)
            reasons.append(f"實際執行測試 {passed}/{total} 通過。")
            metrics["tests_passed"], metrics["tests_total"] = passed, total
    score = max(0, 100 - deduction)
    return {"rank": next(label for level, label in zip((90, 75, 60, 40, 0), RANKS) if score >= level),
            "score": score, "metrics": {"syntax": True, **metrics},
            "reasons": reasons or ["沒有觸發評級指標的扣分條件。"], "issues": sorted(issues, key=lambda x:x["span"]["start"])}
