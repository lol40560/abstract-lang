import math
import sys
from dataclasses import asdict, dataclass
from time import monotonic

from .ast import Node
from .diagnostics import Diagnostic
from .dialects import DEFAULT_SYNTAX
from .parser import parse
from .semantics import analyze


@dataclass(slots=True)
class Limits:
    steps: int = 200_000
    timeout: float = 4.0
    memory: int = 16_777_216
    depth: int = 72
    collection: int = 20_000
    output: int = 65_536

    def __post_init__(self):
        if min(self.steps, self.timeout, self.memory, self.depth, self.collection, self.output) <= 0:
            raise ValueError("執行額度必須大於零。")
        if not math.isfinite(self.timeout):
            raise ValueError("時間額度必須是有限數值。")


@dataclass(slots=True)
class Cell:
    value: object
    const: bool = False
    annotation: str | None = None


class Environment:
    def __init__(self, parent=None):
        self.parent = parent
        self.cells = {}

    def get(self, name):
        scope = self
        while scope:
            if name in scope.cells:
                return scope.cells[name]
            scope = scope.parent
        return None

    def define(self, name, value, const=False, annotation=None):
        self.cells[name] = Cell(value, const, annotation)

    def snapshot(self, depth=4):
        result = {}
        scope = self
        while scope and len(result) < 80:
            for name, cell in scope.cells.items():
                if len(result) >= 80:
                    break
                if name not in result:
                    result[name] = display(cell.value, depth, 8, 180)[:480]
            scope = scope.parent
        return result


@dataclass(eq=False, slots=True)
class Function:
    name: str
    params: tuple
    body: tuple
    env: Environment
    structure: bool = False


@dataclass(eq=False, slots=True)
class Native:
    name: str
    fn: object
    minimum: int
    maximum: int


@dataclass(eq=False, slots=True)
class Module:
    name: str
    entries: dict


@dataclass(eq=False, slots=True)
class Record:
    kind: Function
    entries: dict
    annotations: dict


class Return(Exception):
    pass


class Break(Exception):
    pass


class Continue(Exception):
    pass


class Raised(Exception):
    def __init__(self, value, span, stack):
        self.value, self.span, self.stack = value, span, stack


TYPE_NAMES = {
    int: "整數", float: "浮點數", bool: "布林", str: "字串", type(None): "空值",
    list: "陣列", dict: "字典", set: "集合", Function: "函式", Native: "函式",
    Record: "物件", Module: "模組", range: "範圍",
}
NUMBERS = (int, float)
KEY_TYPES = (str, int, bool, float, type(None))


def type_name(value):
    return TYPE_NAMES.get(type(value), "未知")


def check_type(value, annotation, span):
    if annotation in (None, "任意", type_name(value)) or annotation == "數值" and type(value) in NUMBERS:
        return
    raise Diagnostic("E2002", f"預期「{annotation}」，實際為「{type_name(value)}」。", span)


def display(value, depth=6, width=40, text_limit=65_536, nested=False):
    if isinstance(value, str):
        text = value[:text_limit] + ("…" if len(value) > text_limit else "")
        return repr(text) if nested else text
    if value is None:
        return "空值"
    if type(value) is bool:
        return "真" if value else "假"
    if isinstance(value, (Function, Native)):
        return f"<函式 {value.name}>" if not isinstance(value, Function) or not value.structure else f"<結構 {value.name}>"
    if isinstance(value, Module):
        return f"<模組 {value.name}>"
    if isinstance(value, range):
        return f"範圍({value.start}, {value.stop}, {value.step})"
    if isinstance(value, (dict, list, set, Record)):
        if depth <= 0:
            return "…"
        from itertools import islice
        def item(v):
            return display(v, depth - 1, width, text_limit, True)
        values = value.entries if isinstance(value, Record) else value
        if isinstance(values, dict):
            pieces = (f"{item(key)}: {item(v)}" for key, v in islice(values.values(), width)) if isinstance(value, dict) else (
                f"{key}: {item(v)}" for key, v in islice(values.items(), width))
        elif isinstance(values, set):
            pieces = (item(key[1]) for key in islice(sorted(values, key=repr), width))
        else:
            pieces = (item(v) for v in islice(values, width))
        left, right = ("[", "]") if isinstance(value, list) else ("集合{", "}") if isinstance(value, set) else (
            f"{value.kind.name}{{" if isinstance(value, Record) else "{", "}")
        parts, size = [], len(left) + len(right)
        for component in pieces:
            size += len(component) + 2
            if size > text_limit:
                parts.append("…")
                break
            parts.append(component)
        else:
            if len(values) > width:
                parts.append("…")
        return left + ", ".join(parts) + right
    return str(value)


def key_value(value, span):
    if type(value) not in KEY_TYPES:
        raise Diagnostic("E2002", f"無法將「{type_name(value)}」用作字典鍵或集合元素。", span)
    tag = "數值" if type(value) in NUMBERS else type_name(value)
    return tag, value


def equal(left, right, seen=None, tick=None):
    if tick:
        tick()
    if type(left) in NUMBERS and type(right) in NUMBERS:
        return left == right
    if type(left) is not type(right):
        return False
    if left is right:
        return True
    if isinstance(left, (list, dict)):
        if len(left) != len(right):
            return False
        pair = id(left), id(right)
        if seen is None:
            seen = set()
        if pair in seen:
            return True
        seen.add(pair)
        if isinstance(left, list):
            return all(equal(a, b, seen, tick) for a, b in zip(left, right))
        return left.keys() == right.keys() and all(equal(v[1], right[k][1], seen, tick) for k, v in left.items())
    return left == right


def iterable(value, span):
    if isinstance(value, dict):
        return (pair[0] for pair in value.values())
    if isinstance(value, set):
        return (pair[1] for pair in sorted(value, key=repr))
    if isinstance(value, (range, str, list)):
        return iter(value)
    raise Diagnostic("E2002", f"「{type_name(value)}」不可迭代。", span)


class Interpreter:
    def __init__(self, *, limits=None, output=None, input_fn=None, modules=None,
                 file_root=None, networking=False, clock=True, personality="正經",
                 hook=None, inspector=None, syntax=DEFAULT_SYNTAX):
        self.limits = limits or Limits()
        self.syntax = syntax
        self.output = output or print
        self.input_fn = input_fn
        self.file_root, self.networking, self.clock = file_root, networking, clock
        self.personality, self.hook, self.inspector = personality, hook, inspector
        self.steps = self.bytes_output = self.allocations = 0
        self.deadline = monotonic() + self.limits.timeout
        self.frames, self.sources = [], {}
        self.modules, self.module_cache, self.loading = modules, {}, set()
        self.globals = self.new_environment()

    def new_environment(self):
        from .stdlib import builtins
        base = Environment()
        for name, value in builtins().items():
            base.define(name, value, True)
        return Environment(base)

    def run(self, source, file="<程式>", env=None):
        if len(source) > min(self.limits.memory, 262_144):
            from .diagnostics import Span
            raise Diagnostic("E2007", "原始碼超過大小額度。", Span(file, 1, 1, 1, 1, 0, 0))
        self.sources[file] = source
        tree = analyze(parse(source, file, self.syntax)[0])
        try:
            return self.block(tree.fields[0], env or self.globals)
        except Raised as exc:
            issue = Diagnostic("E2009", f"未捕捉的例外值：{display(exc.value, text_limit=400)}", exc.span)
            issue.stack = exc.stack
            raise issue from None
        except RecursionError:
            raise Diagnostic("E2004", "求值超過參考直譯器的堆疊深度。", tree.span) from None

    def tick(self, span):
        self.steps += 1
        if self.steps > self.limits.steps or monotonic() > self.deadline:
            raise Diagnostic("E2005", "已超過執行步數或時間額度。", span)

    def charge(self, amount, span):
        self.allocations += amount
        if self.allocations > self.limits.memory:
            raise Diagnostic("E2007", "已超過估算配置額度。", span)

    def size_guard(self, size, span):
        if size > self.limits.collection:
            raise Diagnostic("E2007", "集合或字串超過大小額度。", span)

    def account(self, value, span):
        if type(value) in (str, list, dict, set, range):
            self.size_guard(len(value), span)
        if type(value) is int and value.bit_length() > 4096:
            raise Diagnostic("E2007", "整數超過 4096 位元。", span)
        if type(value) is float and not math.isfinite(value):
            raise Diagnostic("E2002", "運算結果必須是有限數值。", span)
        self.charge(sys.getsizeof(value), span)
        return value

    def check_growth(self, kind, size, span):
        self.size_guard(size, span)
        if size * (4 if kind is str else 8) > self.limits.memory - self.allocations:
            raise Diagnostic("E2007", "結果將超過估算配置額度。", span)

    def write(self, text, span):
        self.bytes_output += len(text.encode("utf-8"))
        if self.bytes_output > self.limits.output:
            raise Diagnostic("E2007", "輸出已超過位元組額度。", span)
        self.output(text)

    def fail(self, node, message, code="E2002"):
        raise Diagnostic(code, message, node.span)

    def reference(self, name, env, node):
        value = env.get(name)
        if value is None:
            self.fail(node, f"名稱「{name}」尚未定義。", "E2001")
        return value

    def block(self, statements, env):
        result = None
        for node in statements:
            self.tick(node.span)
            if self.hook:
                self.hook(node, env, self, False)
            result = self.statement(node, env)
        return result

    def bind(self, pattern, value, env, const=False, annotation=None):
        kind, v = pattern.kind, pattern.fields[0]
        if kind == "bind":
            check_type(value, annotation, pattern.span)
            entries = [(v, value)]
        elif kind == "unpack":
            if not isinstance(value, (list, str, range)) or len(value) != len(v):
                self.fail(pattern, f"陣列解構需要長度為 {len(v)} 的序列。")
            entries = zip(v, value)
        else:
            if not isinstance(value, dict):
                self.fail(pattern, "字典解構需要字典。")
            try:
                entries = [(name, value[key_value(k, pattern.span)][1]) for k, name in v]
            except KeyError:
                self.fail(pattern, "字典解構找不到指定鍵。")
        for name, item in entries:
            self.charge(96, pattern.span)
            env.define(name, item, const, annotation)

    def statement(self, node, env):
        kind, f, span = node.kind, node.fields, node.span
        evaluate = lambda child: self.expression(child, env)
        if kind == "decl":
            self.bind(f[0], evaluate(f[2]), env, f[3], f[1])
        elif kind == "function":
            env.define(f[0], self.account(Function(f[0], f[1], f[2], env), span), True)
        elif kind == "struct":
            env.define(f[0], self.account(Function(f[0], f[1], (), env, True), span), True)
        elif kind == "import":
            env.define(f[1], self.load(f[0], span), True)
        elif kind == "assign":
            self.assign(f[0], f[1], f[2], env)
        elif kind == "print":
            self.write(display(evaluate(f[0]), depth=5, width=200, text_limit=self.limits.output) + "\n", span)
        elif kind == "expr":
            return evaluate(f[0])
        elif kind == "return":
            raise Return(evaluate(f[0]) if f[0] else None)
        elif kind == "break":
            raise Break()
        elif kind == "continue":
            raise Continue()
        elif kind == "throw":
            raise Raised(evaluate(f[0]), span, list(self.frames))
        elif kind == "assert":
            if not self.boolean(evaluate(f[0]), f[0]):
                self.fail(node, "斷言條件為假。", "E2010")
        elif kind in ("if", "match"):
            subject = evaluate(f[0]) if kind == "match" else None
            for guard, body in f[-2]:
                value = evaluate(guard)
                if (equal(subject, value, tick=lambda: self.tick(guard.span)) if kind == "match" else self.boolean(value, guard)):
                    return self.block(body, Environment(env))
            if f[-1] is not None:
                return self.block(f[-1], Environment(env))
        elif kind in ("while", "for"):
            if kind == "while":
                values = self.conditions(f[1], env)
            else:
                collection = evaluate(f[1])
                values = iterable(collection, span)
                if not isinstance(collection, (str, range)):
                    self.charge(8 * len(collection), span)
                    values = iter(tuple(values))
            for value in values:
                self.tick(span)
                if self.hook:
                    self.hook(node, env, self, True)
                inner = Environment(env)
                if f[0]:
                    self.bind(f[0], value, inner)
                try:
                    self.block(f[2], inner)
                except Continue:
                    continue
                except Break:
                    break
        elif kind == "try":
            try:
                self.block(f[0], Environment(env))
            except Raised as exc:
                if f[1] is None:
                    raise
                inner = Environment(env)
                inner.define(f[1], exc.value, True)
                self.block(f[2], inner)
            finally:
                if len(f) == 4 and not isinstance(sys.exc_info()[1], Diagnostic):
                    self.block(f[3], Environment(env))
        else:
            raise RuntimeError(kind)
        return None

    def conditions(self, condition, env):
        while self.boolean(self.expression(condition, env), condition):
            yield None

    def boolean(self, value, node):
        check_type(value, "布林", node.span)
        return value

    def expression(self, node, env):
        kind, f, span = node.kind, node.fields, node.span
        self.tick(span)
        evaluate = lambda child: self.expression(child, env)
        if kind == "literal":
            return self.account(f[0], span) if type(f[0]) in NUMBERS else f[0]
        if kind == "name":
            return self.reference(f[0], env, node).value
        if kind == "string":
            if len(f[0]) == 1:
                return self.account(f[0][0], span)
            parts, size = [], 0
            for part in f[0]:
                text = display(evaluate(part), text_limit=self.limits.collection) if isinstance(part, Node) else part
                size += len(text)
                self.check_growth(str, size, span)
                parts.append(text)
            return self.account("".join(parts), span)
        if kind == "array":
            self.check_growth(list, len(f[0]), span)
            return self.account([evaluate(item) for item in f[0]], span)
        if kind in ("dict", "set"):
            self.size_guard(len(f[0]), span)
            if kind == "set":
                return self.account({key_value(evaluate(item), item.span) for item in f[0]}, span)
            result = {}
            for key, value in f[0]:
                name = evaluate(key)
                result[key_value(name, key.span)] = (name, evaluate(value))
            return self.account(result, span)
        if kind == "unary":
            operator, child = f
            value = evaluate(child)
            if operator == "!":
                return not self.boolean(value, child)
            check_type(value, "數值", child.span)
            return self.account(-value if operator == "-" else +value, span)
        if kind == "binary":
            operator, left, right = f
            value = evaluate(left)
            if operator == "&&":
                return self.boolean(value, left) and self.boolean(evaluate(right), right)
            if operator == "||":
                return self.boolean(value, left) or self.boolean(evaluate(right), right)
            return self.binary(operator, value, evaluate(right), node)
        if kind == "lambda":
            return self.account(Function("<匿名>", f[0], f[1], env), span)
        if kind == "input":
            if self.input_fn is None:
                self.fail(node, "執行環境未提供輸入。", "E3002")
            prompt = display(evaluate(f[0]), text_limit=1000) if f[0] else ""
            try:
                value = self.input_fn(prompt)
            except Diagnostic as exc:
                raise Diagnostic(exc.code, exc.message, span) from None
            self.tick(span)
            return self.account(value, span)
        if kind == "call":
            return self.call(evaluate(f[0]), [evaluate(item) for item in f[1]], span)
        if kind == "member":
            base = evaluate(f[0])
            return self.read_member(base, f[1], node)
        if kind == "index":
            return self.read_index(evaluate(f[0]), evaluate(f[1]), node)
        if kind == "slice":
            base = evaluate(f[0])
            values = [evaluate(item) if item else None for item in f[1:]]
            if not isinstance(base, (str, range, list)) or any(v is not None and type(v) is not int for v in values) or values[2] == 0:
                self.fail(node, "切片需要字串、陣列或範圍，且界線為整數、步長不為零。")
            return self.account(base[slice(*values)], span)
        raise RuntimeError(kind)

    def binary(self, operator, left, right, node):
        span = node.span
        if operator in ("==", "!="):
            return equal(left, right, tick=lambda: self.tick(span)) == (operator == "==")
        if operator in (">", "<", ">=", "<="):
            if (type(left) in NUMBERS and type(right) in NUMBERS) or type(left) is type(right) is str:
                import operator as ops
                return {">": ops.gt, "<": ops.lt, ">=": ops.ge, "<=": ops.le}[operator](left, right)
            self.fail(node, "排序比較需要兩個數值或兩個字串。")
        if operator == "..":
            if type(left) is not int or type(right) is not int:
                self.fail(node, "範圍端點必須是整數。")
            self.size_guard(abs(right - left) + 1, span)
            step = 1 if left <= right else -1
            return self.account(range(left, right + step, step), span)
        if operator == "+" and type(left) is type(right) and type(left) in (str, list):
            self.check_growth(type(left), len(left) + len(right), span)
            return self.account(left + right, span)
        if operator == "*" and type(left) in (str, list) and type(right) is int:
            self.check_growth(type(left), len(left) * max(0, right), span)
            return self.account(left * min(max(right, 0), self.limits.collection + 1), span)
        if type(left) not in NUMBERS or type(right) not in NUMBERS:
            self.fail(node, f"運算「{operator}」不接受「{type_name(left)}」與「{type_name(right)}」。")
        if operator == "**" and abs(right) > 4096:
            self.fail(node, "指數超過額度。", "E2007")
        if operator == "**" and type(left) is type(right) is int and right > 0 and (abs(left).bit_length() - 1) * right > 4096:
            self.fail(node, "冪運算結果超過 4096 位元。", "E2007")
        import operator as ops
        try:
            result = {"+": ops.add, "-": ops.sub, "*": ops.mul, "/": ops.truediv,
                      "%": ops.mod, "**": ops.pow}[operator](left, right)
        except ZeroDivisionError:
            self.fail(node, "除數不得為零。", "E2003")
        except (ValueError, OverflowError):
            self.fail(node, "運算結果超出可表示的數值範圍。")
        if type(result) not in NUMBERS:
            self.fail(node, "抽象不支援複數。")
        return self.account(result, span)

    def read_member(self, base, member, node):
        if isinstance(base, (Module, Record)) and member in base.entries:
            return base.entries[member]
        self.fail(node, f"「{type_name(base)}」沒有成員「{member}」。", "E2001")

    def read_index(self, base, index, node):
        try:
            if isinstance(base, dict):
                return base[key_value(index, node.span)][1]
            if isinstance(base, (str, list, range)) and type(index) is int:
                return base[index]
        except (IndexError, KeyError):
            self.fail(node, "找不到指定的索引或鍵。")
        self.fail(node, "索引的容器或型別不適用。")

    def assign(self, target, operator, value_node, env):
        kind, fields = target.kind, target.fields
        span = target.span
        before = None
        if kind == "name":
            cell = self.reference(fields[0], env, target)
            if cell.const:
                self.fail(target, f"不可重新賦值給「{fields[0]}」。", "E2006")
            if operator != "=":
                before = cell.value
        else:
            base = self.expression(fields[0], env)
            index = fields[1] if kind == "member" else self.expression(fields[1], env)
            if kind == "member":
                if not isinstance(base, Record) or index not in base.entries:
                    self.fail(target, "只能修改物件中已宣告的欄位。")
                if operator != "=":
                    before = self.read_member(base, index, target)
            elif isinstance(base, list):
                before = self.read_index(base, index, target)
            elif isinstance(base, dict):
                key = key_value(index, span)
                if operator != "=":
                    before = self.read_index(base, index, target)
                if key not in base:
                    self.size_guard(len(base) + 1, span)
                    self.charge(160, span)
            else:
                self.fail(target, "只能修改陣列索引或字典鍵。")
        rhs = self.expression(value_node, env)
        value = rhs if operator == "=" else self.binary(operator[0], before, rhs, target)
        if kind == "name":
            check_type(value, cell.annotation, span)
            cell.value = value
        elif kind == "member":
            check_type(value, base.annotations.get(index), span)
            base.entries[index] = value
        elif isinstance(base, list):
            try:
                base[index] = value
            except IndexError:
                self.fail(target, "賦值期間陣列縮短，索引已不存在。")
        else:
            base[key] = (index, value)

    def call(self, callee, args, span):
        if not isinstance(callee, (Function, Native)):
            raise Diagnostic("E2002", f"「{type_name(callee)}」不可呼叫。", span)
        if len(self.frames) >= self.limits.depth:
            raise Diagnostic("E2004", "已超過最大呼叫深度。", span)
        self.frames.append({"name": callee.name, "span": asdict(span)})
        try:
            if isinstance(callee, Native):
                if not callee.minimum <= len(args) <= callee.maximum:
                    raise Diagnostic("E2002", f"「{callee.name}」需要 {callee.minimum} 至 {callee.maximum} 個引數。", span)
                return callee.fn(self, span, *args)
            scope = Environment(callee.env)
            self.charge(96 * (1 + len(callee.params)), span)
            for i, param in enumerate(callee.params):
                name, typ, default, rest = param.fields
                if rest:
                    values = args[i:]
                    for value in values:
                        check_type(value, typ, span)
                    scope.define(name, self.account(values, span))
                    break
                if i < len(args):
                    value = args[i]
                elif default:
                    value = self.expression(default, scope)
                else:
                    raise Diagnostic("E2002", f"「{callee.name}」缺少引數「{name}」。", span)
                check_type(value, typ, span)
                scope.define(name, value, annotation=typ)
            else:
                if len(args) > len(callee.params):
                    raise Diagnostic("E2002", f"「{callee.name}」收到過多引數。", span)
            if callee.structure:
                return self.account(Record(callee, {k: v.value for k, v in scope.cells.items()},
                                           {k: v.annotation for k, v in scope.cells.items()}), span)
            try:
                self.block(callee.body, scope)
            except Return as exc:
                return exc.args[0]
            return None
        except Diagnostic as exc:
            if not exc.stack:
                exc.stack = list(self.frames)
            raise
        except RecursionError:
            exc = Diagnostic("E2004", "求值超過參考直譯器的堆疊深度。", span)
            exc.stack = list(self.frames)
            raise exc from None
        finally:
            self.frames.pop()

    def load(self, name, span):
        from .stdlib import ORIGINAL_MODULES, standard_module
        if name in self.module_cache:
            return self.module_cache[name]
        module = standard_module(name, self.syntax.version)
        if module is not None and name in ORIGINAL_MODULES:
            self.module_cache[name] = module
            return module
        if name in self.loading:
            raise Diagnostic("E3001", f"模組「{name}」構成循環匯入。", span)
        entry = self.modules(name, span.file, span) if self.modules else None
        if entry is None:
            if module is None:
                raise Diagnostic("E3001", f"找不到模組「{name}」。", span)
            self.module_cache[name] = module
            return module
        if len(self.loading) >= 30:
            raise Diagnostic("E3001", "模組巢狀已超過 30 層。", span)
        file, source = entry
        if len(source) > 262_144:
            raise Diagnostic("E2007", "模組原始碼超過大小額度。", span)
        self.charge(len(source.encode("utf-8")), span)
        self.sources[file] = source
        self.loading.add(name)
        scope = self.new_environment()
        try:
            tree = analyze(parse(source, file, self.syntax)[0])
            self.block(tree.fields[0], scope)
            from .semantics import binding_names
            exported = {}
            for node in tree.fields[0]:
                if node.kind in ("decl", "function", "struct") and node.fields[-1]:
                    names = binding_names(node.fields[0]) if node.kind == "decl" else (node.fields[0],)
                    exported.update((item, scope.cells[item].value) for item in names)
            module = Module(name, exported)
            self.module_cache[name] = module
            return module
        finally:
            self.loading.remove(name)
