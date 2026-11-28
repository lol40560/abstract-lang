"""抽象的堆疊指令、編譯與控制流程驗證。"""
from dataclasses import asdict, dataclass

from .diagnostics import Diagnostic
from .semantics import binding_names


@dataclass(frozen=True)
class Instruction:
    op: str
    arg: object
    span: object


@dataclass(frozen=True)
class Code:
    name: str
    params: tuple
    locals: tuple
    constants: tuple
    instructions: tuple

    def record(self):
        return {"name": self.name, "params": self.params, "locals": self.locals,
                "constants": [v.record() if isinstance(v, Code) else v for v in self.constants],
                "instructions": [asdict(i) for i in self.instructions]}


def unsupported(node, engine="VM"):
    raise Diagnostic("E4001", f"{engine} 尚未支援「{node.kind}」。", node.span)


def locals_of(stmts):
    names = []
    for node in stmts:
        if node.kind == "decl":
            names.extend(binding_names(node.fields[0]))
        elif node.kind in ("function", "struct"):
            names.append(node.fields[0])
        elif node.kind == "import":
            names.append(node.fields[1])
    return names


class Compiler:
    def __init__(self, name, params=()):
        self.name, self.params = name, params
        self.ins, self.constants, self.loops = [], [], []
        self.scopes = []

    def emit(self, op, node, arg=None):
        self.ins.append(Instruction(op, arg, node.span))
        return len(self.ins) - 1

    def patch(self, index, value):
        old = self.ins[index]
        self.ins[index] = Instruction(old.op, value, old.span)

    def constant(self, node, value, op="PUSH"):
        self.emit(op, node, len(self.constants))
        self.constants.append(value)

    def compile(self, body, block):
        local_names = tuple(dict.fromkeys([*(p[0] for p in self.params), *locals_of(body)]))
        self.scopes.append(local_names)
        for node in body:
            self.statement(node)
        self.emit("HALT", block)
        return Code(self.name, self.params, local_names, tuple(self.constants), tuple(self.ins))

    def enter(self, body, node, extra=()):
        scope = tuple(dict.fromkeys([*extra, *locals_of(body)]))
        self.emit("ENTER", node, scope)
        self.scopes.append(scope)

    def local(self, node, name, const=False, annotation=None):
        self.emit("DEF", node, (self.scopes[-1].index(name), const, annotation))

    def block(self, body, node):
        self.enter(body, node)
        for stmt in body:
            self.statement(stmt)
        self.emit("LEAVE", node)
        self.scopes.pop()

    def fn(self, node, name, params, body):
        spec = []
        for p in params:
            namep, typ, default, rest = p.fields
            if default or rest:
                unsupported(p)
            spec.append((namep, typ))
        self.constant(node, Compiler(name, tuple(spec)).compile(body, node), "FUNCTION")

    def statement(self, node):
        kind, f = node.kind, node.fields
        self.emit("RESET", node)
        if kind == "decl":
            pattern = f[0]
            if pattern.kind != "bind":
                unsupported(pattern)
            self.expression(f[2])
            self.local(node, pattern.fields[0], f[3], f[1])
        elif kind == "function":
            self.fn(node, f[0], f[1], f[2])
            self.local(node, f[0], True)
        elif kind == "import":
            self.emit("IMPORT", node, f[0])
            self.local(node, f[1], True)
        elif kind == "assign":
            target, op, expression = f
            if target.kind != "name":
                unsupported(target)
            name = target.fields[0]
            self.emit("PREPARE", target, (name, op != "="))
            self.expression(expression)
            if op != "=":
                self.emit("BINARY", target, op[0])
            self.emit("STORE", target, name)
        elif kind in ("print", "assert", "throw", "expr", "return"):
            value = f[0]
            if value is None:
                self.constant(node, None)
            else:
                self.expression(value)
            op = {"print":"PRINT", "assert":"ASSERT", "throw":"THROW", "expr":"RESULT", "return":"RETURN"}[kind]
            self.emit(op, node)
        elif kind == "if":
            exits = []
            for condition, body in f[0]:
                self.expression(condition)
                skip = self.emit("JFALSE", condition)
                self.block(body, node)
                exits.append(self.emit("JUMP", node))
                self.patch(skip, len(self.ins))
            if f[1] is not None:
                self.block(f[1], node)
            for index in exits:
                self.patch(index, len(self.ins))
        elif kind == "while":
            _, condition, body = f
            start = len(self.ins)
            self.expression(condition)
            done = self.emit("JFALSE", condition)
            loop = start, len(self.scopes)-1, []
            self.loops.append(loop)
            self.block(body, node)
            self.loops.pop()
            self.emit("JUMP", node, start)
            exit_pos = len(self.ins)
            self.patch(done, exit_pos)
            for index in loop[2]:
                self.patch(index, (exit_pos, loop[1]))
            self.emit("RESET", node)
        elif kind in ("break", "continue"):
            start, depth, stops = self.loops[-1]
            i = self.emit("UNWIND", node, (start, depth) if kind == "continue" else None)
            if kind == "break":
                stops.append(i)
        elif kind == "try" and len(f) == 3 and f[1] is not None:
            catch = self.emit("HANDLER", node)
            self.block(f[0], node)
            self.emit("CLEAR_HANDLER", node)
            end = self.emit("JUMP", node)
            self.patch(catch, len(self.ins))
            self.enter(f[2], node, (f[1],))
            self.local(node, f[1], True)
            for stmt in f[2]:
                self.statement(stmt)
            self.emit("LEAVE", node)
            self.scopes.pop()
            self.patch(end, len(self.ins))
            self.emit("RESET", node)
        else:
            unsupported(node)

    def expression(self, node):
        kind, f = node.kind, node.fields
        if kind == "literal":
            self.constant(node, f[0])
        elif kind == "name":
            self.emit("LOAD", node, f[0])
        elif kind == "string":
            for part in f[0]:
                if isinstance(part, str):
                    self.constant(node, part)
                else:
                    self.expression(part)
                    self.emit("STRING", part)
            if len(f[0]) > 1:
                self.emit("JOIN", node, len(f[0]))
        elif kind == "binary":
            op, left, right = f
            self.expression(left)
            if op in ("&&", "||"):
                self.emit("DUP", node)
                patch = self.emit("JFALSE" if op == "&&" else "JTRUE", left)
                self.emit("POP", node)
                self.expression(right)
                self.emit("BOOL", right)
                self.patch(patch, len(self.ins))
            else:
                self.expression(right)
                self.emit("BINARY", node, op)
        elif kind == "unary":
            self.expression(f[1])
            self.emit("UNARY", node, f[0])
        elif kind == "array":
            for item in f[0]:
                self.expression(item)
            self.emit("ARRAY", node, len(f[0]))
        elif kind == "dict":
            self.emit("COLLECTION_LIMIT", node, len(f[0]))
            for key, value in f[0]:
                self.expression(key)
                self.expression(value)
                self.emit("PAIR", key)
            self.emit("BUILD_DICT", node, len(f[0]))
        elif kind == "index":
            self.expression(f[0]); self.expression(f[1])
            self.emit("INDEX", node)
        elif kind == "member":
            self.expression(f[0])
            self.emit("MEMBER", node, f[1])
        elif kind == "call":
            self.expression(f[0])
            for item in f[1]:
                self.expression(item)
            self.emit("CALL", node, len(f[1]))
        elif kind == "lambda":
            self.fn(node, "<匿名>", f[0], f[1])
        else:
            unsupported(node)


STACK = {
    "RESET": (0,0), "PUSH": (0,1), "LOAD": (0,1), "FUNCTION": (0,1), "IMPORT": (0,1),
    "DEF": (1,0), "STORE": (1,0), "PRINT": (1,0), "ASSERT": (1,0), "RESULT": (1,0),
    "THROW": (1,0), "RETURN": (1,0), "JUMP": (0,0), "JFALSE": (1,0), "JTRUE": (1,0),
    "UNWIND": (0,0), "ENTER": (0,0), "LEAVE": (0,0), "HANDLER": (0,0), "CLEAR_HANDLER": (0,0),
    "BINARY": (2,1), "UNARY": (1,1), "MEMBER": (1,1), "INDEX": (2,1), "STRING": (1,1),
    "PAIR": (2,1), "COLLECTION_LIMIT": (0,0),
    "DUP": (1,2), "POP": (1,0), "BOOL": (1,1), "HALT": (0,0),
}


def verify(code):
    instructions = code.instructions
    if not instructions or instructions[-1].op != "HALT":
        raise ValueError("位元碼缺少 HALT。")
    def jump(target):
        if type(target) is not int or not 0 <= target < len(instructions):
            raise ValueError("位元碼跳轉目標無效。")
        return target
    for item in instructions:
        op, arg = item.op, item.arg
        if op not in STACK and op not in ("ARRAY", "DICT", "BUILD_DICT", "JOIN", "CALL", "PREPARE"):
            raise ValueError("位元碼指令無效。")
        if op in ("PUSH","FUNCTION"):
            if type(arg) is not int or not 0 <= arg < len(code.constants):
                raise ValueError("位元碼常值索引無效。")
            value = code.constants[arg]
            if op == "FUNCTION":
                if not isinstance(value, Code):
                    raise ValueError("位元碼函式無效。")
                verify(value)
            elif type(value) not in (int,float,bool,str,type(None)):
                raise ValueError("位元碼常值型別無效。")
        if op in ("JUMP","JFALSE","JTRUE","HANDLER"):
            jump(arg)
        if op in ("DEF", "PREPARE", "UNWIND"):
            count = {"DEF": 3, "PREPARE": 2, "UNWIND": 2}[op]
            if not isinstance(arg, tuple) or len(arg) != count:
                raise ValueError("位元碼操作數結構無效。")
        if op == "DEF" and (type(arg[0]) is not int or type(arg[1]) is not bool):
            raise ValueError("位元碼綁定操作數無效。")
        if op == "PREPARE" and (not isinstance(arg[0], str) or type(arg[1]) is not bool):
            raise ValueError("位元碼賦值操作數無效。")
        if op == "ENTER" and (not isinstance(arg, tuple) or not all(isinstance(v, str) for v in arg)):
            raise ValueError("位元碼作用域欄位無效。")
        if op == "UNWIND":
            jump(arg[0])
            if type(arg[1]) is not int or arg[1] < 0:
                raise ValueError("位元碼作用域深度無效。")
        if op in ("CALL","ARRAY","DICT","BUILD_DICT","JOIN","COLLECTION_LIMIT") and (type(arg) is not int or arg < 0):
            raise ValueError("位元碼操作數量無效。")

    visited, pending = {}, [(0,0,(len(code.locals),),())]
    while pending:
        pc, height, scope, handlers = pending.pop()
        jump(pc)
        if pc in visited:
            if visited[pc] != (height, scope, handlers):
                raise ValueError("位元碼分支的堆疊或作用域不一致。")
            continue
        visited[pc] = height, scope, handlers
        op, arg, _ = (instructions[pc].op, instructions[pc].arg, instructions[pc].span)
        before, after = STACK.get(op, (0,0))
        if op in ("ARRAY","DICT","BUILD_DICT","JOIN","CALL"):
            before, after = (arg*2 if op=="DICT" else arg+int(op=="CALL")), 1
        elif op == "PREPARE":
            after = int(arg[1])
        if height < before:
            raise ValueError("位元碼操作數堆疊不足。")
        height += after-before
        if op == "ENTER":
            scope = (*scope, len(arg))
        elif op == "LEAVE":
            if len(scope) <= 1:
                raise ValueError("位元碼嘗試離開根作用域。")
            scope = scope[:-1]
        elif op == "DEF" and not 0 <= arg[0] < scope[-1]:
            raise ValueError("位元碼局部欄位索引無效。")
        elif op == "CLEAR_HANDLER":
            if not handlers:
                raise ValueError("位元碼缺少例外處理框架。")
            handlers = handlers[:-1]
        if op in ("HALT","RETURN","THROW"):
            continue
        if op == "UNWIND":
            if arg[1] >= len(scope):
                raise ValueError("位元碼作用域展開無效。")
            pending.append((arg[0],height,scope[:arg[1]+1],tuple(d for d in handlers if d <= arg[1]+1)))
            continue
        if op in ("JUMP","JFALSE","JTRUE","HANDLER"):
            pending.append((arg, height + int(op=="HANDLER"), scope, handlers))
            if op == "JUMP":
                continue
            if op == "HANDLER":
                handlers = (*handlers,len(scope))
        pending.append((pc+1,height,scope,handlers))
    return code


def compile_tree(tree):
    return verify(Compiler("<程式>").compile(tree.fields[0], tree))


def disassemble(code, level=0):
    indent = "  " * level
    yield indent + code.name + "（局部欄位 " + "、".join(code.locals) + "）"
    for i, instruction in enumerate(code.instructions):
        where = instruction.span
        arg = "" if instruction.arg is None else repr(instruction.arg)
        yield f"{indent}{i:04d}  {instruction.op:<15} {arg:<20} {where.line}:{where.column}"
    for value in code.constants:
        if isinstance(value, Code):
            yield from disassemble(value, level+1)
