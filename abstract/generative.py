"""可重現的共同整數子集樣本。"""

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    source: str
    value: int


def programs(seed, count):
    rng = random.Random(seed)

    def expression(depth):
        if not depth or rng.randrange(4) == 0:
            n = rng.randrange(-10, 11)
            return str(n), n
        a, x = expression(depth - 1)
        b, y = expression(depth - 1)
        op = rng.choice(("+", "-", "*"))
        return f"（{a} {op} {b}）", {"+": x+y, "-": x-y, "*": x*y}[op]

    for i in range(count):
        left, a = expression(3)
        right, b = expression(3)
        decl, out = rng.choice((("吾有", "曰"), ("給到", "銳評"), ("變數", "輸出")))
        label = f"驗證𠀀{i}"
        yield Sample(f"{decl} {label} = {left}。\n{out} {label} + {right}。\n", a+b)


def golf(source, dialect, syntax):
    """縮短換行與縮排，並用正規 AST 核對。"""
    from .formatter import convert
    from .parser import parse

    formatted = convert(source,dialect,source_syntax=syntax)
    tree = parse(formatted)[0].tree()
    candidate = "\n".join(line.strip() for line in formatted.splitlines() if line.strip())
    return candidate+"\n" if candidate and parse(candidate)[0].tree()==tree else formatted


def obscure(source, config):
    """只重新命名同檔私有的區域綁定，確保每處參照維持原綁定。"""
    from .lsp import ResponseError, Source

    original = Source("untitled:<混淆>",source,config)
    if original.error:
        raise original.error
    occupied = set(t.value for t in original.index.tokens) | set(config.aliases)
    changes = {}
    serial = 0
    for binding in original.index.symbols:
        if not binding.scope or binding.exported or binding.kind in {"模組","欄位","例外"}:
            continue
        if len(changes) >= 1200:
            break
        while True:
            serial += 1
            replacement = f"_區{serial}"
            if replacement not in occupied:
                break
        # 同一套重命名限制也保護解構鍵與匯入。
        try:
            edits = original.rename(binding,replacement)["changes"][original.uri]
        except ResponseError:
            continue
        for edit in edits:
            span = edit["range"]
            changes[original.offset(span["start"]),original.offset(span["end"])] = replacement
        occupied.add(replacement)
    output = source
    for (start,end),name in sorted(changes.items(),reverse=True):
        output = output[:start] + name + output[end:]
    verified = Source(original.uri, output, config)
    if verified.error:
        raise ValueError("混淆後來源不符合語法。")
    before = [(s.scope,s.kind,len(s.reads),len(s.writes)) for s in original.index.symbols]
    after = [(s.scope,s.kind,len(s.reads),len(s.writes)) for s in verified.index.symbols]
    if before != after or [n for n,_ in original.index.unresolved] != [n for n,_ in verified.index.unresolved]:
        raise ValueError("混淆會改變作用域索引。")
    return output
