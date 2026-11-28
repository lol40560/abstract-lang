import re
from dataclasses import dataclass

from .diagnostics import Diagnostic, Span
from .dialects import DEFAULT_SYNTAX

PUNCT = dict(zip("。；;，、：（）［］【】｛｝＋－＊／％＝＜＞！＆｜", "...,,:()[][]{}+-*/%=<>!&|"))
OPERATORS = ("...", "::", "..", "**", "==", "!=", ">=", "<=", "&&", "||", "+=", "-=", "*=", "/=")
SYMBOLS = "+-*/%><!=.,:(){}[]"
NUMBER = re.compile(r"[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")
QUOTES = {'"': '"', "'": "'", "「": "」", "『": "』"}
ESCAPES = {"n": "\n", "r": "\r", "t": "\t", "\\": "\\", "$": "$", **{x: x for x in '「」『』"\''}}


@dataclass(frozen=True, slots=True)
class Token:
    kind: str
    value: object
    raw: str
    span: Span


@dataclass(frozen=True, slots=True)
class Interpolation:
    tokens: tuple


def id_start(char):
    return bool(char) and char.isidentifier()


def id_continue(char):
    return bool(char) and ("_" + char).isidentifier()


class Lexer:
    def __init__(self, source, file="<程式>", syntax=DEFAULT_SYNTAX):
        self.source, self.file, self.syntax = source, file, syntax
        self.i, self.line, self.col = 0, 1, 1
        self.comments = []
        self.interpolation_depth = 0

    def mark(self):
        return self.i, self.line, self.col

    def span(self, mark):
        start, line, col = mark
        return Span(self.file, line, col, self.line, self.col, start, self.i)

    def peek(self, offset=0):
        return self.source[self.i + offset:self.i + offset + 1]

    def take(self):
        char = self.peek()
        if char:
            self.i += 1
            self.line, self.col = (self.line + 1, 1) if char == "\n" else (self.line, self.col + 1)
        return char

    def token(self, kind, value, mark):
        return Token(kind, value, self.source[mark[0]:self.i], self.span(mark))

    def fail(self, message, mark):
        raise Diagnostic("E1002", message, self.span(mark))

    def scan(self, interpolation=False):
        depth = 0
        while (char := self.peek()):
            mark = self.mark()
            if char.isspace():
                self.take()
                continue
            if char == "#" or self.source.startswith("//", self.i):
                while self.peek() and self.peek() != "\n":
                    self.take()
                self.comments.append(self.token("COMMENT", None, mark))
                continue
            if char in QUOTES:
                yield self.string(mark)
                continue
            if char == "`":
                self.take()
                start = self.i
                while id_continue(self.peek()):
                    self.take()
                name = self.source[start:self.i]
                if self.take() != "`" or not name.isidentifier():
                    self.fail("反引號內必須是完整識別字。", mark)
                yield self.token("ID", name, mark)
                continue
            if id_start(char):
                self.take()
                while id_continue(self.peek()):
                    self.take()
                name = self.source[mark[0]:self.i]
                yield self.token(self.syntax.aliases.get(name, "ID"), name, mark)
                continue
            if char.isascii() and char.isdigit():
                raw = NUMBER.match(self.source, self.i).group()
                self.i += len(raw)
                self.col += len(raw)
                if id_continue(self.peek()):
                    self.fail("數字及後續識別字之間需要分隔。", mark)
                yield self.token("NUMBER", raw, mark)
                continue
            normalized = "".join(PUNCT.get(item, item) for item in self.source[self.i:self.i + 3])
            symbol = next((op for op in OPERATORS if normalized.startswith(op)), normalized[:1])
            if interpolation and symbol in ("{", "}"):
                if symbol == "}" and depth == 0:
                    yield self.token("EOF", None, mark)
                    self.take()
                    return
                depth += 1 if symbol == "{" else -1
            for _ in symbol:
                self.take()
            if symbol not in OPERATORS and symbol not in SYMBOLS:
                self.fail(f"無法辨識記號「{char}」。", mark)
            yield self.token(symbol, symbol, mark)
        if interpolation:
            self.fail("字串插值缺少右大括號。", self.mark())
        yield self.token("EOF", None, self.mark())

    def string(self, mark):
        end = QUOTES[self.take()]
        parts, chars = [], []
        while (char := self.take()) != end:
            if not char or char == "\n":
                self.fail("字串缺少結尾引號。", mark)
            if char == "\\":
                escape = self.take()
                if escape not in ESCAPES:
                    self.fail(f"無效的字串跳脫「\\{escape}」。", mark)
                chars.append(ESCAPES[escape])
            elif char == "$" and self.peek() == "{":
                self.take()
                parts.append("".join(chars))
                chars.clear()
                if self.interpolation_depth >= 24:
                    self.fail("字串插值的巢狀深度超限。", mark)
                self.interpolation_depth += 1
                parts.append(Interpolation(tuple(self.scan(True))))
                self.interpolation_depth -= 1
            else:
                chars.append(char)
        parts.append("".join(chars))
        return self.token("STRING", tuple(parts), mark)
