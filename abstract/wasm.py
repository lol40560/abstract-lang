"""直接輸出 WebAssembly 1.0 二進位的小整數子集。"""

from dataclasses import asdict
from .bytecode import unsupported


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
    stream, spans, variables = bytearray(), [], {}

    def emit(op, node, arg=b""):
        spans.append({"offset":len(stream),"span":asdict(node.span)})
        stream.extend(bytes([op]) + arg)

    def integer(value,node):
        if type(value) is not int or not -(2**31) <= value < 2**31:
            unsupported(node,"Wasm i32")
        return value

    def expr(node):
        f = node.fields
        if node.kind == "literal":
            value = integer(f[0],node)
            emit(0x41,node,sleb(value))
            return value
        if node.kind == "name" and f[0] in variables:
            index,value = variables[f[0]]
            emit(0x20,node,uleb(index))
            return value
        if node.kind == "unary" and f[0] == "-":
            emit(0x41,node,sleb(0))
            value = integer(-expr(f[1]),node)
            emit(0x6B,node)
            return value
        if node.kind == "binary" and f[0] in ("+","-","*"):
            op,left,right = f
            a,b = expr(left),expr(right)
            value = integer({"+":lambda:a+b,"-":lambda:a-b,"*":lambda:a*b}[op](),node)
            emit({"+":0x6A,"-":0x6B,"*":0x6C}[op],node)
            return value
        unsupported(node,"Wasm")

    for stmt in tree.fields[0]:
        f = stmt.fields
        if stmt.kind == "decl" and f[0].kind == "bind" and f[1] in (None,"整數"):
            value = expr(f[2])
            index = len(variables)
            variables[f[0].fields[0]] = index,value
            emit(0x21,stmt,uleb(index))
        elif stmt.kind == "print":
            expr(f[0])
            emit(0x10,stmt,uleb(0))
        else:
            unsupported(stmt,"Wasm")
    stream.append(0x0B)
    local = b"\x01"+uleb(len(variables))+b"\x7f" if variables else b"\x00"
    function = local + stream
    module = (b"\0asm\x01\0\0\0" + section(1,b"\x02\x60\x01\x7f\x00\x60\x00\x00") +
              section(2,b"\x01"+name("env")+name("print_i32")+b"\x00\x00") +
              section(3,b"\x01\x01") + section(7,b"\x01"+name("run")+b"\x00\x01") +
              section(10,b"\x01"+uleb(len(function))+function))
    return module, {"version":1,"function":"run","instructions":spans}
