from .ast import Node
from .diagnostics import Diagnostic

TYPES = {"整數", "浮點數", "數值", "布林", "字串", "空值", "陣列", "字典", "集合",
         "函式", "物件", "範圍", "模組", "任意"}


def binding_names(binding):
    kind, value = binding.kind, binding.fields[0]
    if kind == "bind":
        return (value,)
    if kind == "unpack":
        return value
    return tuple(name for _, name in value)


class Analyzer:
    def __init__(self):
        self.scopes = [set()]

    def declare(self, names, node):
        for name in names:
            if name in self.scopes[-1]:
                self.fail(node, f"同一作用域已宣告「{name}」。")
            self.scopes[-1].add(name)

    def fail(self, node, message):
        raise Diagnostic("E2008", message, node.span)

    def block(self, nodes, function, loop, names=()):
        self.scopes.append(set(names))
        try:
            for node in nodes:
                self.visit(node, function, loop, False)
        finally:
            self.scopes.pop()

    def parameters(self, params, function, loop, fields=False):
        names = []
        optional = False
        for i, param in enumerate(params):
            name, typ, default, rest = param.fields
            if name in names:
                self.fail(param, f"重複的參數名稱「{name}」。")
            if rest and (fields or i != len(params) - 1 or default):
                self.fail(param, "可變參數只能出現在函式的最後，且不得有預設值。")
            if optional and not (default or rest):
                self.fail(param, "必填參數必須排在有預設值的參數之前。")
            optional |= default is not None
            self.type_name(typ, param)
            if default:
                self.visit(default, function, loop, False)
            names.append(name)
        return names

    def type_name(self, typ, node):
        if typ and typ not in TYPES:
            self.fail(node, f"未知標註型別「{typ}」。")

    def visit(self, node, function=False, loop=False, top=True):
        kind, f = node.kind, node.fields
        if kind in ("return", "break", "continue"):
            if not (function if kind == "return" else loop):
                self.fail(node, "返回只能出現在函式內，跳出與繼續只能出現在迴圈內。")
        if kind in ("decl", "function", "struct"):
            if f[-1] and not top:
                self.fail(node, "匯出必須位於檔案的最外層。")
            names = binding_names(f[0]) if kind == "decl" else (f[0],)
            self.declare(names, node)
            if kind == "decl":
                self.type_name(f[1], node)
                if f[1] and f[0].kind != "bind":
                    self.fail(node, "解構宣告目前不接受型別標註。")
            else:
                params = self.parameters(f[1], function, loop, kind == "struct")
                if kind == "function":
                    self.block(f[2], True, False, params)
                return
        if kind == "import":
            self.declare((f[1],), node)
        if kind == "lambda":
            self.block(f[1], True, False, self.parameters(f[0], function, loop))
            return
        if kind == "assign" and f[0].kind not in ("name", "member", "index"):
            self.fail(f[0], "賦值目標必須是名稱、成員或索引。")
        if kind in ("while", "for"):
            self.visit(f[1], function, loop, False)
            names = binding_names(f[0]) if f[0] else ()
            if len(set(names)) != len(names):
                self.fail(f[0], "迭代解構含有重複名稱。")
            self.block(f[2], function, True, names)
            return
        if kind in ("if", "match"):
            if kind == "match":
                self.visit(f[0], function, loop, False)
            for guard, body in f[-2]:
                self.visit(guard, function, loop, False)
                self.block(body, function, loop)
            if f[-1] is not None:
                self.block(f[-1], function, loop)
            return
        if kind == "try":
            self.block(f[0], function, loop)
            if f[1] is not None:
                self.block(f[2], function, loop, (f[1],))
            if len(f) == 4:
                self.block(f[3], function, loop)
            return
        def descend(value):
            if isinstance(value, Node):
                self.visit(value, function, loop, kind == "program")
            elif isinstance(value, tuple):
                for item in value:
                    descend(item)
        descend(f)


def analyze(tree):
    try:
        Analyzer().visit(tree)
    except RecursionError:
        raise Diagnostic("E1001", "語法樹的巢狀深度超過分析器限制。", tree.span) from None
    return tree
