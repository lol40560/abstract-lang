"""樹界定陳述式與區塊，記號及來源區間保留註解和原始引號。"""
from .ast import Node
from .dialects import DEFAULT_SYNTAX, LEGACY_REGISTRY, REGISTRY, WORD_OPERATORS, syntax
from .lexer import Interpolation
from .parser import parse
from .semantics import analyze

WORD_FOR = {symbol: word for word, symbol in WORD_OPERATORS.items()}


def statements_and_expr(tree):
    layouts = {}
    def walk(value, depth):
        if isinstance(value, Node):
            f, kind = value.fields, value.kind
            if kind == "program":
                body(f[0], depth)
            elif kind in ("function", "lambda"):
                walk(f[1] if kind == "function" else f[0], depth)
                body(f[2] if kind == "function" else f[1], depth + 1)
            elif kind in ("if", "match"):
                if kind == "match":
                    walk(f[0], depth)
                for guard, children in f[-2]:
                    walk(guard, depth)
                    body(children, depth + 1)
                body(f[-1] or (), depth + 1)
            elif kind in ("while", "for"):
                walk(f[1], depth)
                body(f[2], depth + 1)
            elif kind == "try":
                body(f[0], depth + 1)
                body(f[2], depth + 1)
                if len(f) == 4:
                    body(f[3], depth + 1)
            else:
                walk(f, depth)
        elif isinstance(value, tuple):
            for child in value:
                walk(child, depth)
    def body(items, depth):
        for stmt in items:
            layouts[stmt.span.start] = depth
            walk(stmt, depth)
    walk(tree, 0)
    return layouts


def convert(source, dialect="抽象", file="<程式>", *, source_syntax=DEFAULT_SYNTAX, target_syntax=None):
    tree, tokens, _ = parse(source, file, source_syntax)
    analyze(tree)
    index = {"文言": 0, "白話": 1, "抽象": 2, "抽象 1.0": 2, "實驗": 2}.get(dialect)
    mapping = LEGACY_REGISTRY if dialect == "抽象 1.0" else REGISTRY
    if target_syntax is None:
        target_syntax = syntax("0.1") if dialect == "抽象 1.0" else (
            source_syntax if dialect in (None, "實驗") else DEFAULT_SYNTAX
        )
    starts = statements_and_expr(tree)
    negations = set()

    def negation_spans(value):
        if isinstance(value, Node):
            if value.kind == "unary" and value.fields[0] == "!":
                negations.add(value.span.start)
            negation_spans(value.fields)
        elif isinstance(value, tuple):
            for child in value:
                negation_spans(child)

    negation_spans(tree)
    edits = []
    line_tokens = {}
    depth = 0

    def aliases(item):
        if item.kind == "STRING":
            for part in item.value:
                if isinstance(part, Interpolation):
                    for token in part.tokens:
                        aliases(token)
        elif index is not None:
            replacement = item.raw
            if item.kind == "ID" and item.raw == item.value and item.raw in target_syntax.aliases:
                replacement = chr(96) + item.raw + chr(96)
            if item.kind in REGISTRY:
                if item.raw == "非" and (
                    item.span.start in negations or source[item.span.end:].lstrip().startswith(("(", "（"))
                ):
                    replacement = "非" if dialect == "文言" else "!"
                elif item.kind in ("NULL", "FN", "SET") and item.raw in ("空值", "函式", "集合") and previous.get(item.span.start) == ":":
                    # 型別標註的正式名稱保持不變。
                    replacement = item.raw
                else:
                    if item.kind not in mapping:
                        from .diagnostics import Diagnostic
                        raise Diagnostic("E1001", "此文法無法以目標方言表示。", item.span)
                    replacement = (target_syntax.preferred.get(item.kind) if dialect == "實驗" else None) or mapping[item.kind][index]
            elif item.kind in WORD_FOR and item.raw in WORD_OPERATORS:
                replacement = WORD_FOR[item.kind]
            if item.raw != replacement:
                edits.append((item.span.start, item.span.end, replacement))

    previous = {item.span.start: tokens[pos - 1].kind for pos, item in enumerate(tokens) if pos}
    for pos, item in enumerate(tokens):
        if item.kind == "EOF":
            continue
        aliases(item)
        if item.span.start in starts:
            depth = starts[item.span.start]
        if item.span.line not in line_tokens:
            if item.kind in ("END", "ELSE", "ELIF", "CASE", "CATCH", "FINALLY") and pos:
                depth = max(0, depth - (tokens[pos - 1].kind == "."))
            line_tokens[item.span.line] = depth
    offset = 0
    current = 0
    for number, line in enumerate(source.split("\n"), 1):
        body = line.lstrip(" \t")
        if number in line_tokens:
            current = line_tokens[number]
        if body.strip():
            prefix = len(line) - len(body)
            wanted = " " * (current * 4)
            if line[:prefix] != wanted:
                edits.append((offset, offset + prefix, wanted))
        offset += len(line) + 1

    def assemble(changes):
        result = source
        for start, end, replacement in sorted(changes, reverse=True):
            result = result[:start] + replacement + result[end:]
        newline = "\r\n" if "\r\n" in source and source.count("\r\n") == source.count("\n") else "\n"
        return result.rstrip() + newline if result.strip() else ""

    result = assemble(edits)
    def agrees(text):
        from .diagnostics import Diagnostic
        try:
            return parse(text, file, target_syntax)[0].tree() == tree.tree()
        except Diagnostic:
            return False

    if not agrees(result):
        result = assemble([edit for edit in edits if edit[2] not in {"非", "假", "並非", "!"}])
        if not agrees(result):
            raise ValueError("轉換後的語法樹不符，來源未變更。")
    return result
