"""將可攜的抽象 AST 子集翻譯為目標語言原始碼。"""

from dataclasses import asdict
import json

from .bytecode import locals_of, unsupported


PY_HELPERS = """import math as _math
_unset = object()
def _get(x):
    if x is _unset: raise RuntimeError("E2001")
    return x
def _bool(x):
    if type(x) is not bool: raise RuntimeError("E2002")
    return x
def _text(x):
    if x is None: return "空值"
    if type(x) is bool: return "真" if x else "假"
    return str(x)
def _num(x):
    if type(x) not in (int, float): raise RuntimeError("E2002")
    return x
def _finite(x):
    if (type(x) is int and x.bit_length() > 4096): raise RuntimeError("E2007")
    if type(x) is float and not _math.isfinite(x) or type(x) is complex: raise RuntimeError("E2002")
    return x
def _un(op,x):
    if op == "!": return not _bool(x)
    return _finite(-_num(x) if op == "-" else +_num(x))
def _bin(op,a,b):
    n = type(a) in (int,float) and type(b) in (int,float)
    if op in ("==","!="):
        hit = (n or type(a) is type(b)) and a == b
        return hit if op == "==" else not hit
    if op in ("<",">","<=",">="):
        if not n and not type(a) is type(b) is str: raise RuntimeError("E2002")
        return {"<":lambda:a<b,">":lambda:a>b,"<=":lambda:a<=b,">=":lambda:a>=b}[op]()
    if op=="+" and type(a) is type(b) is str: return a+b
    if op=="*" and type(a) is str and type(b) is int: return a*max(0,b)
    if not n: raise RuntimeError("E2002")
    if op in ("/","%") and b==0: raise RuntimeError("E2003")
    if op=="**" and abs(b)>4096: raise RuntimeError("E2007")
    try: return _finite({"+":lambda:a+b,"-":lambda:a-b,"*":lambda:a*b,"/":lambda:a/b,"%":lambda:a%b,"**":lambda:a**b}[op]())
    except ZeroDivisionError: raise RuntimeError("E2003") from None
    except OverflowError: raise RuntimeError("E2002") from None
def _check(x):
    if not _bool(x): raise RuntimeError("E2010")
def _call(f,*args):
    if not callable(f): raise RuntimeError("E2002")
    if len(args) != f.__code__.co_argcount: raise RuntimeError("E2002")
    return f(*args)
"""

JS_HELPERS = """const _unset = Symbol();
const _get = x => { if (x === _unset) throw Error("E2001"); return x; };
const _bool = x => { if (typeof x !== "boolean") throw Error("E2002"); return x; };
const _num = x => { if (typeof x !== "bigint" && typeof x !== "number") throw Error("E2002"); return x; };
function _text(x) {
  if (x === null) return "空值";
  if (typeof x === "boolean") return x ? "真" : "假";
  if (Object.is(x,-0)) return "-0.0";
  if (typeof x === "number") {
    if (x !== 0 && (Math.abs(x) < 0.0001 || Math.abs(x) >= 1e16)) return x.toExponential().replace(/e([+-])(\\d)$/, "e$10$2");
    if (Number.isInteger(x)) return x.toFixed(1);
  }
  return String(x);
}
function _finite(x) {
  if (typeof x === "bigint" && (x < 0n ? -x : x).toString(2).length > 4096) throw Error("E2007");
  if (typeof x === "number" && !Number.isFinite(x)) throw Error("E2002");
  return x;
}
const _un = (op,x) => op === "!" ? !_bool(x) : _finite(op === "-" ? -_num(x) : _num(x));
function _bin(op,a,b) {
  const n = [a,b].every(x=>typeof x==="bigint" || typeof x==="number");
  if (op==="==" || op==="!=") {
    const same = n ? a==b : a===b;
    return op==="==" ? same : !same;
  }
  if (["<",">","<=",">="].includes(op)) {
    if (!n && !(typeof a === "string" && typeof b === "string")) throw Error("E2002");
    if (typeof a === "string") {
      const left = Array.from(a, c => c.codePointAt(0)), right = Array.from(b, c => c.codePointAt(0));
      let i=0; while (i<left.length && i<right.length && left[i]===right[i]) i++;
      const diff = i<left.length && i<right.length ? left[i]-right[i] : left.length-right.length;
      a = diff; b = 0;
    }
    return ({"<":()=>a<b,">":()=>a>b,"<=":()=>a<=b,">=":()=>a>=b})[op]();
  }
  if (op==="+" && typeof a==="string" && typeof b==="string") return a+b;
  if (op==="*" && typeof a==="string" && typeof b==="bigint") {
    if (b > 20000n) throw Error("E2007"); return a.repeat(Number(b>0n?b:0n));
  }
  if (!n) throw Error("E2002");
  if ((op==="/" || op==="%") && (b===0n || b===0)) throw Error("E2003");
  if (op==="**" && (b>4096 || b< -4096)) throw Error("E2007");
  if (op==="**" && (a===0 || a===0n) && b<0) throw Error("E2003");
  if (op==="/" || typeof a!==typeof b || (op==="**" && b<0)) { a=Number(a); b=Number(b); }
  const mod = () => { const r=a%b; if (r===0) return b<0 ? -0 : 0;
    return (r!==0n && (r<0)!==(b<0)) ? r+b : r; };
  return _finite(({"+":()=>a+b,"-":()=>a-b,"*":()=>a*b,"/":()=>a/b,"%":mod,"**":()=>a**b})[op]());
}
const _check = x => { if (!_bool(x)) throw Error("E2010"); };
const _call = (f,...args) => { if (typeof f!=="function" || args.length!==f.length) throw Error("E2002"); return f(...args); };
"""


class Emitter:
    def __init__(self, target):
        self.target = target
        self.py = target == "python"
        self.lines = (PY_HELPERS if self.py else JS_HELPERS).splitlines()
        self.source_spans = {}
        self.serial = 0
        self.indent = 0

    def out(self, line, node=None):
        if node:
            self.source_spans[len(self.lines)] = node.span
        self.lines.append("    " * self.indent + line)

    def scope(self, parent, names):
        current = dict(parent)
        for name in names:
            current[name] = f"_v{self.serial}"
            self.serial += 1
        return current

    def literal(self, value):
        if self.py:
            return repr(value)
        return str(value)+"n" if type(value) is int else json.dumps(value, ensure_ascii=False)

    def declarations(self, scope, names, node):
        for name in names:
            self.out(("" if self.py else "let ") + scope[name] + " = _unset" + ("" if self.py else ";"), node)

    def block(self, children, node, parent, nesting):
        scope = self.scope(parent, locals_of(children))
        self.indent += 1
        self.declarations(scope, locals_of(children), node)
        for child in children:
            self.statement(child, scope, nesting)
        if not children and self.py:
            self.out("pass", node)
        self.indent -= 1

    def expression(self, node, scope):
        kind, f = node.kind, node.fields
        if kind == "literal":
            return self.literal(f[0])
        if kind == "name":
            if f[0] not in scope:
                unsupported(node, self.target)
            return "_get(" + scope[f[0]] + ")"
        if kind == "string":
            return "(" + " + ".join(self.literal(item) if isinstance(item, str) else "_text(" + self.expression(item,scope) + ")"
                                    for item in f[0]) + ")"
        if kind == "binary":
            op, left, right = f
            a, b = self.expression(left,scope), self.expression(right,scope)
            if op in ("&&","||"):
                selected = {"&&":"and","||":"or"}[op] if self.py else op
                return f"(_bool({a}) {selected} _bool({b}))"
            if op == "..":
                unsupported(node, self.target)
            return f"_bin({self.literal(op)}, {a}, {b})"
        if kind == "unary":
            return f"_un({self.literal(f[0])}, {self.expression(f[1],scope)})"
        if kind == "call":
            return "_call(" + ", ".join(self.expression(item,scope) for item in (f[0],*f[1])) + ")"
        unsupported(node, self.target)

    def statement(self, node, scope, nesting=0):
        kind, f = node.kind, node.fields
        value = lambda expr: self.expression(expr,scope)
        end = "" if self.py else ";"
        if kind == "decl":
            if f[0].kind != "bind" or f[1] or f[3]:
                unsupported(node, self.target)
            self.out(scope[f[0].fields[0]] + " = " + value(f[2]) + end, node)
        elif kind == "assign":
            name, op, expr = f
            if name.kind != "name" or name.fields[0] not in scope:
                unsupported(node, self.target)
            dest = scope[name.fields[0]]
            self.out(f"_get({dest})"+end, node)
            calc = value(expr) if op == "=" else f"_bin({self.literal(op[0])}, {dest}, {value(expr)})"
            self.out(dest+" = "+calc+end, node)
        elif kind in ("print", "return", "assert", "expr"):
            expr = value(f[0]) if f[0] else self.literal(None)
            if kind == "print":
                expr = ("print" if self.py else "console.log") + "(_text(" + expr + "))"
            elif kind == "return":
                expr = "return " + expr
            elif kind == "assert":
                expr = "_check(" + expr + ")"
            self.out(expr+end,node)
        elif kind in ("break","continue"):
            self.out(kind+end,node)
        elif kind == "function" and nesting == 0:
            name, params, body, _ = f
            if any(p.fields[1] or p.fields[2] or p.fields[3] for p in params):
                unsupported(node,self.target)
            local = self.scope(scope,[p.fields[0] for p in params])
            args = ", ".join(local[p.fields[0]] for p in params)
            if self.py:
                # Assignment to top-level bindings is explicit in Python's lexical rules.
                self.out(f"def {scope[name]}({args}):",node)
                if scope:
                    self.indent += 1
                    self.out("global " + ", ".join(scope.values()),node)
                    self.indent -= 1
            else:
                self.out(f"{scope[name]} = function ({args}) {{",node)
            self.block(body,node,local,1)
            if not self.py:
                self.indent += 1; self.out("return null;",node); self.indent -= 1
                self.out("};",node)
        elif kind == "if":
            for i, (cond, body) in enumerate(f[0]):
                keyword = "if" if i==0 else "elif" if self.py else "else if"
                guard = "_bool(" + value(cond)+")"
                self.out(keyword+" "+guard+":" if self.py else keyword+" ("+guard+") {",node)
                self.block(body,node,scope,nesting+1)
                if not self.py:
                    self.out("}",node)
            if f[1] is not None:
                self.out("else:" if self.py else "else {",node)
                self.block(f[1],node,scope,nesting+1)
                if not self.py:
                    self.out("}",node)
        elif kind == "while":
            guard = "_bool(" + value(f[1]) + ")"
            self.out("while "+guard+":" if self.py else "while ("+guard+") {",node)
            self.block(f[2],node,scope,nesting+1)
            if not self.py:
                self.out("}",node)
        else:
            unsupported(node,self.target)

    def compile(self, tree, file):
        stmts = tree.fields[0]
        names = locals_of(stmts)
        scope = self.scope({}, names)
        self.declarations(scope,names,tree)
        for node in stmts:
            self.statement(node,scope)
        mapping = []
        line0 = col0 = 0
        for line in range(len(self.lines)):
            span = self.source_spans.get(line)
            if span:
                mapping.append("".join(vlq(v) for v in (0,0,span.line-1-line0,span.column-1-col0)))
                line0, col0 = span.line-1,span.column-1
            else:
                mapping.append("")
        return "\n".join(self.lines)+"\n", {"version":3,"sources":[file],"names":[],"mappings":";".join(mapping),
                "abstractSpans":{str(n+1):asdict(s) for n,s in self.source_spans.items()}}


def vlq(value):
    chars = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    value = (abs(value)<<1) | int(value<0)
    encoded = ""
    while value >= 32:
        encoded += chars[(value&31)|32]
        value >>= 5
    return encoded + chars[value]


def transpile(tree, target, file="<程式>"):
    return Emitter(target).compile(tree, file)
