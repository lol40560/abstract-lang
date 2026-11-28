"""經範圍檢查的直線整數 IR，共用於 Wasm 與原生 C。"""

from dataclasses import asdict, dataclass

from .bytecode import unsupported
from .diagnostics import Span

OPS = {"i32.const":0x41, "local.get":0x20, "local.set":0x21, "call":0x10,
       "i32.add":0x6a, "i32.sub":0x6b, "i32.mul":0x6c}


@dataclass(frozen=True)
class Operation:
    op: str
    arg: int | None
    span: Span


@dataclass(frozen=True)
class Plan:
    locals: int
    instructions: tuple[Operation, ...]

    def record(self):
        return asdict(self)


def lower(tree, target="Wasm i32"):
    variables, instructions = {}, []

    def emit(op, node, arg=None):
        instructions.append(Operation(op,arg,node.span))

    def check(value, node):
        if type(value) is not int or not -(2**31) <= value < 2**31:
            unsupported(node, target)
        return value

    def expr(node):
        f = node.fields
        if node.kind == "literal":
            value = check(f[0], node)
            emit("i32.const",node,value)
            return value
        if node.kind == "name" and f[0] in variables:
            index, value = variables[f[0]]
            emit("local.get",node,index)
            return value
        if node.kind == "unary" and f[0] == "-":
            if f[1].kind == "literal" and f[1].fields == (2**31,):
                emit("i32.const",node,-2**31)
                return -2**31
            emit("i32.const",node,0)
            value = check(-expr(f[1]),node)
            emit("i32.sub",node)
            return value
        if node.kind == "binary" and f[0] in ("+", "-", "*"):
            a,b = expr(f[1]),expr(f[2])
            value = check({"+":a+b,"-":a-b,"*":a*b}[f[0]],node)
            emit({"+":"i32.add","-":"i32.sub","*":"i32.mul"}[f[0]],node)
            return value
        unsupported(node,target)

    for stmt in tree.fields[0]:
        f = stmt.fields
        if stmt.kind == "decl" and f[0].kind == "bind" and f[1] in (None,"整數"):
            value = expr(f[2])
            index = len(variables)
            variables[f[0].fields[0]] = index,value
            emit("local.set",stmt,index)
        elif stmt.kind == "print":
            expr(f[0])
            emit("call",stmt,0)
        else:
            unsupported(stmt,target)
    return Plan(len(variables),tuple(instructions))


def fold(plan):
    operations = []
    for item in plan.instructions:
        if (item.op in ("i32.add","i32.sub","i32.mul") and len(operations) >= 2
                and operations[-2].op == operations[-1].op == "i32.const"):
            a,b = operations[-2].arg,operations[-1].arg
            value = {"i32.add":a+b,"i32.sub":a-b,"i32.mul":a*b}[item.op]
            operations[-2:] = [Operation("i32.const",value,item.span)]
        else:
            operations.append(item)
    return Plan(plan.locals,tuple(operations))


def wat(plan):
    lines = ['(module', '  (import "env" "print_i32" (func $print (param i32)))', '  (func (export "run")']
    lines.extend("    (local i32)" for _ in range(plan.locals))
    lines.extend("    " + ("call $print" if i.op == "call" else
                          i.op if i.arg is None else f"{i.op} {i.arg}") for i in plan.instructions)
    return "\n".join(lines + ["  )", ")"]) + "\n"
