"""具局部欄位、閉包與實際指令堆疊的抽象虛擬機。"""
from dataclasses import asdict, dataclass

from .ast import Node
from .bytecode import compile_tree, verify
from .diagnostics import Diagnostic, Span
from .parser import parse
from .runtime import (Cell, Environment, Interpreter, Raised, TYPE_NAMES,
                      check_type, display, key_value)
from .semantics import analyze


class Slots(Environment):
    def __init__(self, names, parent):
        super().__init__(parent)
        self.slots = [None] * len(names)
        self.names = names

    def put(self, offset, value, const=False, annotation=None):
        cell = Cell(value, const, annotation)
        self.slots[offset] = cell
        self.cells[self.names[offset]] = cell


@dataclass(eq=False)
class Closure:
    name: str
    code: object
    closure: Slots

    def __str__(self):
        return f"<函式 {self.name}>"


TYPE_NAMES[Closure] = "函式"


class VirtualMachine(Interpreter):
    def __init__(self, *, inspect=False, **kwargs):
        super().__init__(**kwargs)
        self.inspect = inspect
        self.history = []

    def run(self, source, file="<程式>", env=None):
        if len(source) > min(self.limits.memory, 262_144):
            raise Diagnostic("E2007", "原始碼超過大小額度。", Span(file,1,1,1,1,0,0))
        self.sources[file] = source
        tree = analyze(parse(source, file, self.syntax)[0])
        return self.run_code(compile_tree(tree), env)

    def run_code(self, code, env=None):
        verify(code)
        try:
            self.root_slots = Slots(code.locals, env or self.globals)
            return self.execute(code, self.root_slots)
        except Raised as exc:
            issue = Diagnostic("E2009", f"未捕捉的例外值：{display(exc.value, text_limit=400)}", exc.span)
            issue.stack = exc.stack
            raise issue from None

    def load(self, name, span):
        from .stdlib import standard_module
        if name not in self.module_cache:
            module = standard_module(name,self.syntax.version)
            if module is None:
                raise Diagnostic("E4001", f"VM 目前只支援標準模組，無法匯入「{name}」。", span)
            self.module_cache[name] = module
        return self.module_cache[name]

    def call(self, callee, args, span):
        if not isinstance(callee, Closure):
            return super().call(callee, args, span)
        if len(self.frames) >= self.limits.depth:
            raise Diagnostic("E2004", "已超過最大呼叫深度。", span)
        code = callee.code
        if len(args) != len(code.params):
            raise Diagnostic("E2002", f"「{callee.name}」需要 {len(code.params)} 個引數。", span)
        scope = Slots(code.locals, callee.closure)
        self.charge(96*(1+len(args)), span)
        for i, ((_, annotation), value) in enumerate(zip(code.params, args)):
            check_type(value, annotation, span)
            scope.put(i, value, annotation=annotation)
        self.frames.append({"name":callee.name,"span":asdict(span)})
        try:
            return self.execute(code, scope, function=True)
        except Diagnostic as exc:
            if not exc.stack:
                exc.stack = list(self.frames)
            raise
        finally:
            self.frames.pop()

    def execute(self, code, initial, function=False):
        stack, scopes, handlers = [], [initial], []
        result, pc = None, 0

        def take(count):
            if not count:
                return []
            values = stack[-count:]
            del stack[-count:]
            return values

        while True:
            item = code.instructions[pc]
            op, arg, span = item.op, item.arg, item.span
            self.tick(span)
            current = scopes[-1]
            node = Node(op.lower(), span)
            if self.inspect and len(self.history) < 600:
                self.history.append({"pc":pc,"op":op,"span":asdict(span),
                                     "stack":[display(v, 2, 5, 60) for v in stack[-15:]],
                                     "locals":{k:display(v.value, 2, 5, 60) for k,v in list(current.cells.items())[:30]},
                                     "globals":{k:display(v.value, 2, 5, 60) for k,v in list(self.root_slots.cells.items())[:30]},
                                     "frames":list(self.frames)})
            pc += 1
            try:
                if op == "RESET":
                    result = None
                elif op == "PUSH":
                    value = code.constants[arg]
                    stack.append(self.account(value, span) if type(value) in (int,float,str) else value)
                elif op == "FUNCTION":
                    nested = code.constants[arg]
                    stack.append(self.account(Closure(nested.name,nested,current), span))
                elif op == "LOAD":
                    stack.append(self.reference(arg,current,node).value)
                elif op == "DEF":
                    index, const, annotation = arg
                    value = stack.pop()
                    check_type(value, annotation, span)
                    self.charge(96,span)
                    current.put(index,value,const,annotation)
                elif op == "PREPARE":
                    cell = self.reference(arg[0],current,node)
                    if cell.const:
                        self.fail(node,f"不可重新賦值給「{arg[0]}」。","E2006")
                    if arg[1]:
                        stack.append(cell.value)
                elif op == "STORE":
                    cell = self.reference(arg,current,node)
                    value = stack.pop()
                    check_type(value,cell.annotation,span)
                    cell.value = value
                elif op == "IMPORT":
                    stack.append(self.load(arg,span))
                elif op in ("PRINT","ASSERT","THROW","RETURN","RESULT"):
                    value = stack.pop()
                    if op == "PRINT":
                        self.write(display(value, depth=5, width=200, text_limit=self.limits.output) + "\n",span)
                    elif op == "ASSERT":
                        if not self.boolean(value,node):
                            self.fail(node,"斷言條件為假。","E2010")
                    elif op == "THROW":
                        raise Raised(value,span,list(self.frames))
                    elif op == "RETURN":
                        return value
                    else:
                        result = value
                elif op == "HALT":
                    return None if function else result
                elif op == "BINARY":
                    right,left = stack.pop(),stack.pop()
                    stack.append(self.binary(arg,left,right,node))
                elif op == "UNARY":
                    value = stack.pop()
                    if arg == "!":
                        stack.append(not self.boolean(value,node))
                    else:
                        check_type(value,"數值",span)
                        stack.append(self.account(-value if arg=="-" else +value,span))
                elif op == "BOOL":
                    self.boolean(stack[-1],node)
                elif op == "DUP":
                    stack.append(stack[-1])
                elif op == "POP":
                    stack.pop()
                elif op == "CALL":
                    values = take(arg)
                    stack.append(self.call(stack.pop(),values,span))
                elif op == "ARRAY":
                    self.check_growth(list,arg,span)
                    stack.append(self.account(take(arg),span))
                elif op == "COLLECTION_LIMIT":
                    self.size_guard(arg, span)
                elif op == "PAIR":
                    value, key = stack.pop(), stack.pop()
                    stack.append((key_value(key, span), (key, value)))
                elif op == "BUILD_DICT":
                    stack.append(self.account(dict(take(arg)), span))
                elif op == "DICT":
                    raw = take(2*arg)
                    result_map = {key_value(key,span):(key,value) for key,value in zip(raw[::2],raw[1::2])}
                    stack.append(self.account(result_map,span))
                elif op == "MEMBER":
                    stack.append(self.read_member(stack.pop(),arg,node))
                elif op == "INDEX":
                    index, base = stack.pop(),stack.pop()
                    stack.append(self.read_index(base,index,node))
                elif op == "STRING":
                    stack.append(display(stack.pop(),text_limit=self.limits.collection))
                elif op == "JOIN":
                    values = take(arg)
                    self.check_growth(str,sum(map(len,values)),span)
                    stack.append(self.account("".join(values),span))
                elif op == "ENTER":
                    scopes.append(Slots(arg,current))
                elif op == "LEAVE":
                    scopes.pop()
                elif op == "HANDLER":
                    handlers.append((arg,len(scopes),len(stack)))
                elif op == "CLEAR_HANDLER":
                    handlers.pop()
                elif op == "JUMP":
                    pc = arg
                elif op == "UNWIND":
                    pc, depth = arg
                    del scopes[depth+1:]
                    while handlers and handlers[-1][1] > depth+1:
                        handlers.pop()
                elif op in ("JFALSE","JTRUE"):
                    if self.boolean(stack.pop(),node) == (op=="JTRUE"):
                        pc = arg
            except Raised as exc:
                if not handlers:
                    raise
                pc, depth, height = handlers.pop()
                del scopes[depth:]
                del stack[height:]
                stack.append(exc.value)
