"""直接輸出 WebAssembly 1.0 二進位的小整數子集。"""

from dataclasses import asdict


def uleb(value):
    out = bytearray()
    while value >= 128:
        out.append((value & 127) | 128)
        value >>= 7
    out.append(value)
    return bytes(out)


def sleb(value):
    out = bytearray()
    while True:
        part = value & 127
        value >>= 7
        final = (value == 0 and not part & 64) or (value == -1 and part & 64)
        out.append(part | (0 if final else 128))
        if final:
            return bytes(out)


def name(text):
    value = text.encode("utf-8")
    return uleb(len(value)) + value


def section(kind, value):
    return bytes([kind]) + uleb(len(value)) + value


def compile_wasm(tree):
    from .portable_ir import lower, OPS

    plan = lower(tree)
    stream, spans = bytearray(), []
    for instruction in plan.instructions:
        op, arg, span = instruction.op, instruction.arg, instruction.span
        spans.append({"offset":len(stream),"span":asdict(span)})
        stream.append(OPS[op])
        if op == "i32.const":
            stream.extend(sleb(arg))
        elif arg is not None:
            stream.extend(uleb(arg))
    stream.append(0x0b)
    variables = range(plan.locals)
    local = b"\x01"+uleb(len(variables))+b"\x7f" if variables else b"\x00"
    function = local + stream
    module = (b"\0asm\x01\0\0\0" + section(1,b"\x02\x60\x01\x7f\x00\x60\x00\x00") +
              section(2,b"\x01"+name("env")+name("print_i32")+b"\x00\x00") +
              section(3,b"\x01\x01") + section(7,b"\x01"+name("run")+b"\x00\x01") +
              section(10,b"\x01"+uleb(len(function))+function))
    return module, {"version":1,"function":"run","instructions":spans}
