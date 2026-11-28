"""有界限、可重跑的唯讀來源時間軸。"""
from collections import deque
from dataclasses import asdict

from .debugger import watch
from .dialects import DEFAULT_SYNTAX
from .diagnostics import Diagnostic
from .runtime import Interpreter, Limits


def record(source, file="<回放>", *, syntax=DEFAULT_SYNTAX, inputs=(), breakpoints=(), condition=None, maximum=180):
    timeline, output, offered = deque(maxlen=maximum), [], iter(inputs)
    lines = frozenset(breakpoints)
    total = 0

    def read(_):
        try:
            return next(offered)
        except StopIteration:
            raise ValueError("回放缺少預先提供的輸入。") from None

    def capture(node, env, rt, iteration):
        nonlocal total
        total += 1
        hit = node.span.line in lines
        if hit and condition:
            result = watch(condition,env,rt.limits,rt.syntax, raw=True)
            if type(result) is not bool:
                raise ValueError("斷點條件必須產生布林。")
            hit = result
        timeline.append({"event":total,"span":asdict(node.span),"variables":env.snapshot(),
                         "stack":list(rt.frames),"output_count":len(output),"breakpoint":hit})

    rt = Interpreter(clock=False, syntax=syntax, input_fn=read, output=output.append, hook=capture,
                     limits=Limits(steps=70_000,timeout=2.8,collection=8000,memory=8_000_000,output=32768))
    error = None
    try:
        rt.run(source,file)
    except Diagnostic as fault:
        error = fault.record()
    return {"events":list(timeline),"total":total,"output":"".join(output),"diagnostic":error}


def previous(events, current, breakpoint=False):
    for index in range(min(current,len(events))-1,-1,-1):
        if not breakpoint or events[index]["breakpoint"]:
            return index
    return None
