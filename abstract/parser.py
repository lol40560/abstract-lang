import math

from .ast import Node
from .diagnostics import Diagnostic
from .dialects import DEFAULT_SYNTAX, REGISTRY
from .lexer import Interpolation, Lexer

ANNOTATION_KEYWORDS = {"NULL", "FN", "SET"}

PRECEDENCE = {
    "||": 10, "&&": 20, "==": 30, "!=": 30, "<": 40, ">": 40, "<=": 40, ">=": 40,
    "..": 45, "+": 50, "-": 50, "*": 60, "/": 60, "%": 60, "**": 80,
}
ASSIGNMENTS = ("=", "+=", "-=", "*=", "/=")
POSTFIX = ("(", "[", "::")
EXPR_START = {"ID", "NUMBER", "STRING", "TRUE", "FALSE", "NULL", "INPUT", "FN", "SET",
              "(", "[", "{", "-", "+", "!"}
EXAMPLES = {"ID": "識別字", "EOF": "檔案結尾", ".": "句點「。」"}


class Parser:
    def __init__(self, tokens):
        self.tokens, self.i = tokens, 0

    @property
    def current(self):
        return self.tokens[self.i]

    @property
    def next_kind(self):
        return self.tokens[min(self.i + 1, len(self.tokens) - 1)].kind

    def take(self):
        token = self.current
        if token.kind != "EOF":
            self.i += 1
        return token

    def accept(self, kind):
        return self.take() if self.current.kind == kind else None

    def error(self, kinds, token=None):
        token = token or self.current
        names = "、".join("／".join(REGISTRY[k]) if k in REGISTRY else EXAMPLES.get(k, k) for k in kinds)
        actual = f"「{token.raw}」" if token.raw else "檔案結尾"
        raise Diagnostic("E1001", f"預期出現 {names}。", token.span, expected=names, actual=actual)

    def expect(self, kind):
        return self.accept(kind) or self.error((kind,))

    def node(self, kind, start, *fields):
        begin = start.span
        end = self.tokens[max(0, self.i - 1)].span
        return Node(kind, begin.through(end) if end.end >= begin.end else begin, fields)

    def seq(self, ends):
        result = []
        while self.current.kind not in ends:
            if self.current.kind == "EOF":
                self.error(ends)
            result.append(self.statement())
        return tuple(result)

    def program(self):
        start = self.current
        result = self.seq(("EOF",))
        return self.node("program", start, result)

    def binding(self):
        start = self.current
        if self.accept("["):
            names = self.list_of(lambda: self.expect("ID").value, "]", require=True)
            return self.node("unpack", start, names)
        if self.accept("{"):
            def entry():
                key = self.take()
                if key.kind == "STRING" and len(key.value) == 1:
                    value = key.value[0]
                elif key.kind == "ID":
                    value = key.value
                else:
                    self.error(("ID", "STRING"), key)
                name = self.expect("ID").value if self.accept(":") else value
                if not name.isidentifier():
                    self.error(("ID",), key)
                return value, name
            return self.node("unpack_map", start, self.list_of(entry, "}", require=True))
        return self.node("bind", start, self.expect("ID").value)

    def annotation(self):
        if not self.accept(":"):
            return None
        if self.current.kind in ANNOTATION_KEYWORDS:
            return self.take().value
        return self.expect("ID").value

    def list_of(self, item, closing, require=False):
        items = []
        if require or self.current.kind != closing:
            while True:
                items.append(item())
                if not self.accept(",") or self.current.kind == closing:
                    break
        self.expect(closing)
        return tuple(items)

    def parameters(self):
        self.expect("(")
        def parameter():
            start = self.current
            rest = bool(self.accept("..."))
            name = self.expect("ID").value
            typ = self.annotation()
            default = self.expr() if self.accept("=") else None
            return self.node("param", start, name, typ, default, rest)
        return self.list_of(parameter, ")")

    def statement(self):
        start = self.current
        exported = bool(self.accept("EXPORT"))
        kind = self.current.kind
        if exported and kind not in ("VAR", "CONST", "FN", "STRUCT"):
            self.error(("VAR", "CONST", "FN", "STRUCT"))
        if kind in ("VAR", "CONST"):
            self.take()
            binding = self.binding()
            annotation = self.annotation()
            self.expect("=")
            fields = (binding, annotation, self.expr(), kind == "CONST", exported)
            tag = "decl"
        elif kind == "FN" and (exported or self.next_kind == "ID"):
            self.take()
            name = self.expect("ID").value
            params = self.parameters()
            body = self.seq(("END",))
            self.expect("END")
            tag, fields = "function", (name, params, body, exported)
        elif kind == "STRUCT":
            self.take()
            tag, fields = "struct", (self.expect("ID").value, self.parameters(), exported)
        elif kind in ("IF", "MATCH"):
            self.take()
            subject = self.expr()
            self.expect("THEN")
            arms = []
            tag = kind.lower()
            if kind == "IF":
                next_arm = "ELIF"
                arms.append((subject, self.seq(("ELIF", "ELSE", "END"))))
            else:
                next_arm = "CASE"
                if self.current.kind not in ("CASE", "ELSE"):
                    self.error(("CASE", "ELSE"))
            while self.accept(next_arm):
                guard = self.expr()
                self.expect("THEN")
                arms.append((guard, self.seq((next_arm, "ELSE", "END"))))
            otherwise = self.seq(("END",)) if self.accept("ELSE") else None
            self.expect("END")
            fields = (tuple(arms), otherwise) if tag == "if" else (subject, tuple(arms), otherwise)
        elif kind in ("WHILE", "FOR"):
            self.take()
            binding = self.binding() if kind == "FOR" else None
            if binding:
                self.expect("IN")
            subject = self.expr()
            self.expect("THEN")
            fields = (binding, subject, self.seq(("END",)))
            self.expect("END")
            tag = kind.lower()
        elif kind == "TRY":
            self.take()
            attempt = self.seq(("CATCH", "FINALLY"))
            name, handler = None, ()
            if self.accept("CATCH"):
                name = self.expect("ID").value
                handler = self.seq(("FINALLY", "END"))
            fields = (attempt, name, handler)
            if self.accept("FINALLY"):
                fields += (self.seq(("END",)),)
            self.expect("END")
            tag = "try"
        elif kind == "IMPORT":
            self.take()
            name = self.take()
            if name.kind == "ID":
                module = name.value
            elif name.kind == "STRING" and len(name.value) == 1:
                module = name.value[0]
            else:
                self.error(("ID", "STRING"), name)
            if self.accept("AS"):
                alias = self.expect("ID").value
            else:
                alias = module
                if not alias.isidentifier():
                    self.error(("AS",))
            tag, fields = "import", (module, alias)
        elif kind in ("PRINT", "THROW", "ASSERT", "RETURN", "BREAK", "CONTINUE"):
            self.take()
            tag = kind.lower()
            if kind in ("BREAK", "CONTINUE"):
                fields = ()
            elif kind == "RETURN" and self.current.kind == ".":
                fields = (None,)
            else:
                fields = (self.expr(),)
        else:
            left = self.expr()
            if self.current.kind in ASSIGNMENTS:
                operator = self.take().kind
                tag, fields = "assign", (left, operator, self.expr())
            else:
                tag, fields = "expr", (left,)
        self.expect(".")
        return self.node(tag, start, *fields)

    def prefix(self):
        start = self.take()
        kind, raw = start.kind, start.value
        if kind == "ID":
            return self.node("name", start, raw)
        if kind == "NUMBER":
            try:
                if len(raw) > 1024:
                    raise ValueError
                value = float(raw) if "." in raw or "e" in raw.lower() else int(raw)
                if isinstance(value, float) and not math.isfinite(value):
                    raise ValueError
            except ValueError:
                raise Diagnostic("E1002", "數字常值超出初始實作的範圍。", start.span) from None
            return self.node("literal", start, value)
        if kind == "STRING":
            pieces = []
            for part in raw:
                if isinstance(part, Interpolation):
                    parser = Parser(part.tokens)
                    pieces.append(parser.expr())
                    parser.expect("EOF")
                else:
                    pieces.append(part)
            return self.node("string", start, tuple(pieces))
        if kind in ("TRUE", "FALSE", "NULL"):
            if raw == "非" and self.current.kind in EXPR_START - {"[", "+", "-"}:
                return self.node("unary", start, "!", self.expr(70))
            return self.node("literal", start, {"TRUE": True, "FALSE": False, "NULL": None}[kind])
        if kind in ("-", "+", "!"):
            return self.node("unary", start, kind, self.expr(70))
        if kind == "(":
            inside = self.expr()
            self.expect(")")
            return Node(inside.kind, start.span.through(self.tokens[self.i - 1].span), inside.fields)
        if kind == "[":
            return self.node("array", start, self.list_of(self.expr, "]"))
        if kind == "{":
            def pair():
                key = self.expr()
                self.expect(":")
                return key, self.expr()
            return self.node("dict", start, self.list_of(pair, "}"))
        if kind == "SET":
            self.expect("{")
            return self.node("set", start, self.list_of(self.expr, "}"))
        if kind == "FN":
            params = self.parameters()
            body = self.seq(("END",))
            self.expect("END")
            return self.node("lambda", start, params, body)
        if kind == "INPUT":
            self.expect("(")
            prompt = None if self.current.kind == ")" else self.expr()
            self.expect(")")
            return self.node("input", start, prompt)
        self.error(("運算式",), start)

    def postfix(self, left):
        kind = self.take().kind
        if kind == "(":
            return self.node("call", left, left, self.list_of(self.expr, ")"))
        if kind == "::":
            return self.node("member", left, left, self.expect("ID").value)
        if self.accept("::"):
            step = self.expr() if self.current.kind != "]" else None
            self.expect("]")
            return self.node("slice", left, left, None, None, step)
        head = None if self.current.kind == ":" else self.expr(slice_head=True)
        if self.accept("::"):
            step = self.expr() if self.current.kind != "]" else None
            self.expect("]")
            return self.node("slice", left, left, head, None, step)
        if not self.accept(":"):
            self.expect("]")
            return self.node("index", left, left, head)
        tail = None if self.current.kind in (":", "]") else self.expr()
        step = self.expr() if self.accept(":") and self.current.kind != "]" else None
        self.expect("]")
        return self.node("slice", left, left, head, tail, step)

    def expr(self, minimum=0, *, slice_head=False):
        left = self.prefix()
        while True:
            kind = self.current.kind
            if kind == "::" and slice_head and self.next_kind != "ID":
                return left
            if kind in POSTFIX and minimum <= 90:
                left = self.postfix(left)
                continue
            precedence = PRECEDENCE.get(kind, -1)
            if precedence < minimum:
                return left
            self.take()
            right = self.expr(precedence + (kind != "**"), slice_head=slice_head)
            left = self.node("binary", left, kind, left, right)


def parse(source, file="<程式>", syntax=DEFAULT_SYNTAX):
    lexer = Lexer(source, file, syntax)
    tokens = tuple(lexer.scan())
    try:
        return Parser(tokens).program(), tokens, tuple(lexer.comments)
    except RecursionError:
        raise Diagnostic("E1001", "語法的巢狀深度超過解析器限制。", tokens[0].span) from None
