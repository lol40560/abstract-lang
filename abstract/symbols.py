"""共用的詞法作用域索引，保留宣告與引用的精確來源區間。"""

from bisect import bisect_left
from dataclasses import asdict, dataclass, field

from .ast import Node
from .diagnostics import Span
from .lexer import Interpolation


def nodes(value):
    if isinstance(value, Node):
        yield value
        yield from nodes(value.fields)
    elif isinstance(value, tuple):
        for item in value:
            yield from nodes(item)


def flatten(tokens):
    for token in tokens:
        yield token
        if token.kind == "STRING":
            for part in token.value:
                if isinstance(part, Interpolation):
                    yield from flatten(part.tokens)


@dataclass
class Symbol:
    name: str
    kind: str
    span: Span
    scope: int
    exported: bool = False
    signature: tuple = ()
    reads: list = field(default_factory=list)
    writes: list = field(default_factory=list)

    def record(self):
        return {"name": self.name, "kind": self.kind, "scope": self.scope, "span": asdict(self.span),
                "reads": len(self.reads), "writes": len(self.writes), "exported": self.exported}


@dataclass
class Scope:
    parent: object
    span: Span
    number: int
    entries: dict = field(default_factory=dict)

    def lookup(self, name):
        scope = self
        while scope is not None:
            if name in scope.entries:
                return scope.entries[name]
            scope = scope.parent
        return None


class SymbolIndex:
    def __init__(self, tree, tokens):
        self.tokens = sorted((t for t in flatten(tokens) if t.kind == "ID"), key=lambda t: t.span.start)
        self.offsets = [t.span.start for t in self.tokens]
        self.scopes = []
        self.symbols = []
        self.occurrences = {}
        self.unresolved = []
        self.root = self.scope(None, tree.span)
        self.block(tree.fields[0], self.root)

    def scope(self, parent, span):
        scope = Scope(parent, span, len(self.scopes))
        self.scopes.append(scope)
        return scope

    def names_in(self, span):
        i = bisect_left(self.offsets, span.start)
        while i < len(self.tokens) and self.tokens[i].span.end <= span.end:
            yield self.tokens[i]
            i += 1

    def locate(self, name, span, *, last=False, before=None):
        candidates = [token.span for token in self.names_in(span) if token.value == name
                      and (before is None or token.span.start < before)]
        return candidates[-1 if last else 0] if candidates else span

    def add(self, scope, name, kind, span, exported=False, signature=()):
        symbol = Symbol(name, kind, span, scope.number, exported, signature)
        self.symbols.append(symbol)
        scope.entries[name] = symbol
        self.occurrences[span.start] = symbol
        return symbol

    def binding(self, scope, pattern, kind, exported=False):
        tag, data = pattern.kind, pattern.fields[0]
        if tag == "bind":
            self.add(scope, data, kind, self.locate(data, pattern.span), exported)
        elif tag == "unpack":
            for name in data:
                self.add(scope, name, kind, self.locate(name, pattern.span), exported)
        else:
            used = set()
            for key, name in data:
                parts = [token.span for token in self.names_in(pattern.span)
                         if token.value == name and token.span.start not in used]
                span = (parts[-1] if key == name and len(parts) == 2 else parts[0]) if parts else pattern.span
                used.add(span.start)
                self.add(scope, name, kind, span, exported)

    def block(self, statements, scope):
        for node in statements:
            f = node.fields
            if node.kind == "decl":
                self.binding(scope, f[0], "常數" if f[3] else "變數", f[4])
            elif node.kind in ("function", "struct"):
                before = f[1][0].span.start if f[1] else None
                self.add(scope, f[0], "函式" if node.kind == "function" else "結構",
                         self.locate(f[0], node.span, before=before), f[-1], f[1])
            elif node.kind == "import":
                self.add(scope, f[1], "模組", self.locate(f[1], node.span, last=True))
        for node in statements:
            self.visit(node, scope)

    def nested(self, statements, parent, span):
        self.block(statements, self.scope(parent, span))

    def visit(self, value, scope, access="read"):
        if isinstance(value, tuple):
            for item in value:
                self.visit(item, scope)
            return
        if not isinstance(value, Node):
            return
        tag, f, span = value.kind, value.fields, value.span
        if tag == "name":
            exact = self.locate(f[0], span)
            symbol = scope.lookup(f[0])
            if symbol:
                self.occurrences[exact.start] = symbol
                if access in ("read", "both"):
                    symbol.reads.append(exact)
                if access in ("write", "both"):
                    symbol.writes.append(exact)
            else:
                self.unresolved.append((f[0], exact))
        elif tag == "decl":
            self.visit(f[2], scope)
        elif tag in ("function", "lambda", "struct"):
            params, body = (f[0], f[1]) if tag == "lambda" else (f[1], f[2] if tag == "function" else ())
            child = self.scope(scope, span)
            for param in params:
                name, _, default, _ = param.fields
                self.visit(default, child)
                self.add(child, name, "參數" if tag != "struct" else "欄位", self.locate(name, param.span))
            self.block(body, child)
        elif tag == "assign":
            self.visit(f[0], scope, "write" if f[1] == "=" else "both")
            self.visit(f[2], scope)
        elif tag in ("if", "match"):
            if tag == "match":
                self.visit(f[0], scope)
            for condition, body in f[-2]:
                self.visit(condition, scope)
                self.nested(body, scope, body[0].span.through(body[-1].span) if body else span)
            if f[-1] is not None:
                self.nested(f[-1], scope, f[-1][0].span.through(f[-1][-1].span) if f[-1] else span)
        elif tag in ("while", "for"):
            self.visit(f[1], scope)
            child = self.scope(scope, span)
            if f[0]:
                self.binding(child, f[0], "迭代變數")
            self.block(f[2], child)
        elif tag == "try":
            self.nested(f[0], scope, span)
            if f[1] is not None:
                child = self.scope(scope, span)
                start = f[0][-1].span.end if f[0] else span.start
                end = f[2][0].span.start if f[2] else span.end
                exact = next((t.span for t in self.names_in(span) if t.value == f[1]
                              and start <= t.span.start < end), span)
                self.add(child, f[1], "例外", exact)
                self.block(f[2], child)
            if len(f) == 4:
                self.nested(f[3], scope, span)
        elif tag != "import":
            self.visit(f, scope)

    def at(self, offset):
        i = bisect_left(self.offsets, offset)
        for index in (i, i - 1):
            if 0 <= index < len(self.tokens):
                token = self.tokens[index]
                if token.span.start <= offset < token.span.end:
                    return self.occurrences.get(token.span.start)
        return None


def flow_graph(tree):
    graph = []
    def connect(stmts, end=None):
        for i, item in enumerate(stmts):
            follow = stmts[i + 1].span.start if i + 1 < len(stmts) else end
            tag, f = item.kind, item.fields
            targets = []
            if tag in ("if", "match"):
                arms = [body for _, body in f[-2]]
                if f[-1] is not None:
                    arms.append(f[-1])
                elif follow is not None:
                    targets.append(follow)
                for body in arms:
                    targets.append(body[0].span.start if body else follow)
                    connect(body, follow)
            elif tag in ("while", "for"):
                targets.extend([f[2][0].span.start if f[2] else item.span.start, follow])
                connect(f[2], item.span.start)
            elif tag not in ("return", "throw", "break", "continue"):
                targets.append(follow)
                if tag == "function":
                    connect(f[2])
            graph.append({"id": item.span.start, "kind": tag, "span": asdict(item.span),
                          "next": list(dict.fromkeys(t for t in targets if t is not None))})
    connect(tree.fields[0])
    return sorted(graph, key=lambda item: item["id"])
