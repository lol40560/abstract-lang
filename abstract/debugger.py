from dataclasses import asdict

from .ast import Node
from .diagnostics import Diagnostic
from .lexer import Lexer
from .parser import Parser
from .runtime import display


class Tracer:
    def __init__(self, sink=None, maximum=600):
        self.events, self.sink, self.maximum = [], sink, maximum

    def __call__(self, node, env, rt, iteration):
        if len(self.events) >= self.maximum:
            return
        event = {
            "kind": node.kind, "span": asdict(node.span), "depth": len(rt.frames),
            "step": rt.steps, "iteration": iteration,
        }
        self.events.append(event)
        if self.sink:
            self.sink(event)


def watch(source, env, limits, syntax=None, *, raw=False):
    from .runtime import Interpreter, Limits
    lexer = Lexer(source, "<監看>", syntax) if syntax else Lexer(source, "<監看>")
    parser = Parser(tuple(lexer.scan()))
    expression = parser.expr()
    parser.expect("EOF")
    allowed = {"name", "literal", "string", "unary", "binary", "member", "index", "slice"}
    def visit(value):
        if isinstance(value, Node):
            if value.kind not in allowed:
                raise Diagnostic("E3002", "監看只接受唯讀運算，不允許呼叫函式。", value.span)
            visit(value.fields)
        elif isinstance(value, tuple):
            for child in value:
                visit(child)
    visit(expression)
    rt = Interpreter(limits=Limits(steps=500, timeout=0.15, memory=262_144,
                                  collection=min(limits.collection, 2000)), clock=False)
    value = rt.expression(expression, env)
    return value if raw else display(value, width=12, text_limit=500)


class Debugger:
    def __init__(self, command, event, breakpoints=(), stop_on_entry=True, poll=None):
        self.command, self.event, self.poll = command, event, poll
        self.breakpoints = set(breakpoints)
        self.mode, self.depth = ("into" if stop_on_entry else "continue"), 0
        self.last_break = None

    def configure(self, request):
        file = request.get("file")
        if isinstance(file, str):
            from pathlib import Path
            file = str(Path(file).resolve())
            self.breakpoints = {item for item in self.breakpoints if item[0] != file}
            self.breakpoints.update((file, line) for line in request.get("lines", ()) if type(line) is int)

    def __call__(self, node, env, rt, iteration):
        from time import monotonic
        pending_pause = False
        if self.poll:
            for request in self.poll():
                mode = request.get("command")
                if mode == "breakpoints":
                    self.configure(request)
                elif mode == "pause":
                    pending_pause = True
                elif mode == "watch":
                    self.event({"event": "watch", "id": request.get("id"), "error": "請先暫停程式再監看。"})
                elif mode in ("stop", None):
                    raise SystemExit(130)
        depth = len(rt.frames)
        where = node.span.file, node.span.line
        step = self.mode == "into" or self.mode == "over" and depth <= self.depth or (
            self.mode == "out" and depth < self.depth)
        breakpoint = where in self.breakpoints and (where != self.last_break or iteration)
        if where != self.last_break:
            self.last_break = None
        if not (step or breakpoint or pending_pause):
            return
        self.last_break = where
        start = monotonic()
        self.event({"event": "paused", "reason": "pause" if pending_pause else "breakpoint" if breakpoint else "step",
                    "span": asdict(node.span), "variables": env.snapshot(), "stack": list(rt.frames)})
        while True:
            request = self.command()
            mode = request.get("command")
            if mode in ("into", "over", "out", "continue"):
                self.mode, self.depth = mode, depth
                rt.deadline += monotonic() - start
                return
            if mode == "breakpoints":
                self.configure(request)
            elif mode == "watch":
                try:
                    value = watch(request["expression"], env, rt.limits, rt.syntax)
                except Diagnostic as exc:
                    self.event({"event": "watch", "id": request.get("id"), "error": exc.message})
                except RecursionError:
                    self.event({"event": "watch", "id": request.get("id"), "error": "監看運算式過深。"})
                else:
                    self.event({"event": "watch", "id": request.get("id"), "value": value})
            elif mode in ("stop", None):
                raise SystemExit(130)
