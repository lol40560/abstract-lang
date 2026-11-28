"""抽象 LSP，使用 Content-Length JSON-RPC 管線。"""

from bisect import bisect_right
from dataclasses import dataclass
import json
from pathlib import Path
import sys
from urllib.parse import unquote, urlparse

from . import __version__
from .diagnostics import Diagnostic
from .dialects import DEFAULT_SYNTAX, DEPRECATED, REGISTRY, keywords, project_syntax
from .formatter import convert
from .lexer import Lexer
from .parser import parse
from .semantics import analyze
from .symbols import SymbolIndex, flatten, nodes

CLASSES = ("keyword", "operator", "string", "number", "comment", "variable", "function", "parameter", "struct", "namespace")
KINDS = {"函式": 12, "結構": 23, "模組": 2, "常數": 14}
LIMIT = 262_144


def path_from_uri(uri):
    value = urlparse(uri)
    if value.scheme == "file" and value.netloc in ("", "localhost"):
        path = unquote(value.path)
        if sys.platform == "win32" and len(path) >= 3 and path[2] == ":":
            path = path[1:]
        return Path(path)
    return None


class ResponseError(Exception):
    pass


@dataclass
class Source:
    uri: str
    text: str
    config: object
    version: int | None = None

    def __post_init__(self):
        self.heads = [0] + [i + 1 for i, char in enumerate(self.text) if char == "\n"]
        self.error = self.index = self.tree = None
        self.tokens = self.comments = ()
        try:
            self.tree, self.tokens, self.comments = parse(self.text, self.uri, self.config)
            analyze(self.tree)
            self.index = SymbolIndex(self.tree, self.tokens)
        except Diagnostic as exc:
            self.error = exc
            if not self.tokens:
                lexer = Lexer(self.text, self.uri, self.config)
                available = []
                try:
                    for token in lexer.scan():
                        available.append(token)
                except Diagnostic:
                    pass
                self.tokens, self.comments = tuple(available), tuple(lexer.comments)
        self.lexical = sorted((t for t in flatten(self.tokens) if t.kind != "EOF"),
                              key=lambda t: t.span.start)

    def point(self, offset):
        n = bisect_right(self.heads, offset) - 1
        width = len(self.text[self.heads[n]:offset].encode("utf-16-le")) // 2
        return {"line": n, "character": width}

    def offset(self, point):
        line = min(max(point["line"], 0), len(self.heads) - 1)
        begin = self.heads[line]
        end = self.heads[line + 1] - 1 if line + 1 < len(self.heads) else len(self.text)
        wanted = max(0, point["character"])
        column = 0
        for index in range(begin, end):
            if column >= wanted:
                return index
            column += 2 if ord(self.text[index]) > 0xFFFF else 1
        return end

    def range(self, span):
        return {"start": self.point(span.start), "end": self.point(span.end)}

    def full(self):
        return {"start": self.point(0), "end": self.point(len(self.text))}

    def locations(self, symbol, include=False):
        spots = set(symbol.reads + symbol.writes)
        if include:
            spots.add(symbol.span)
        return [{"uri": self.uri, "range": self.range(span)} for span in sorted(spots, key=lambda s:s.start)]

    def warnings(self):
        if self.config.version == "0.1":
            return []
        return [(token, DEPRECATED[token.raw]) for token in self.lexical
                if token.kind in REGISTRY and token.raw in DEPRECATED]

    def diagnostics(self):
        result = []
        if self.error:
            d = self.error
            result.append({"range": self.range(d.span), "severity": 1, "code": d.code,
                           "message": d.message, "source": "抽象", "data": {"建議": d.suggestion}})
        result.extend({"range": self.range(token.span), "severity": 2, "tags": [2], "code": "A0201",
                       "source": "抽象", "message": f"「{token.raw}」為舊版別名。新版用「{word}」。"}
                      for token, word in self.warnings())
        return result

    def symbols(self, query=""):
        if not self.index:
            return []
        return [{"name": s.name, "kind": KINDS.get(s.kind, 13), "location": {
            "uri": self.uri, "range": self.range(s.span)}, "containerName": s.kind}
            for s in self.index.symbols if query.casefold() in s.name.casefold()]

    def outputs(self, kind, params):
        index = self.index
        offset = self.offset(params["position"]) if "position" in params else 0
        symbol = index.at(offset) if index else None
        if kind == "completion":
            additions = [s.name for s in index.symbols] if index else []
            result = [{"label": w, "kind": 14, "sortText": f"{n:04d}"}
                      for n,w in enumerate(keywords(self.config))]
            result.extend({"label": w, "kind": 6} for w in dict.fromkeys(additions))
            return {"isIncomplete": False, "items": result}
        if kind == "hover":
            if symbol:
                label = signature(symbol) if symbol.signature or symbol.kind == "函式" else symbol.name
                return {"contents": {"kind":"plaintext", "value": symbol.kind + " " + label}}
            token = next((t for t in self.lexical if t.span.start <= offset < t.span.end), None)
            if token and token.kind in REGISTRY:
                detail = "／".join(dict.fromkeys(REGISTRY[token.kind]))
                return {"contents": {"kind":"plaintext", "value": detail + "\n" + DESCRIPTIONS.get(token.kind, "語法保留字")},
                        "range": self.range(token.span)}
            return None
        if kind == "definition":
            return {"uri": self.uri, "range": self.range(symbol.span)} if symbol else None
        if kind == "references":
            return self.locations(symbol, params.get("context", {}).get("includeDeclaration")) if symbol else []
        if kind == "rename":
            return self.rename(symbol, params["newName"])
        if kind == "signatureHelp":
            stack = []
            previous = None
            for token in self.lexical:
                if token.span.start >= offset:
                    break
                if token.kind == "(":
                    stack.append([previous, 0, ")"])
                elif token.kind in ("[", "{"):
                    stack.append([None, 0, "]" if token.kind == "[" else "}"])
                elif stack and token.kind == stack[-1][2]:
                    stack.pop()
                elif stack and token.kind == ",":
                    stack[-1][1] += 1
                previous = token
            for callee, active, _ in reversed(stack):
                target = index.at(callee.span.start) if index and callee and callee.kind == "ID" else None
                if target and target.kind in ("函式", "結構"):
                    return {"signatures": [{"label": signature(target), "parameters": [
                        {"label": p.fields[0]} for p in target.signature]}],
                        "activeSignature": 0, "activeParameter": min(active, max(0, len(target.signature)-1))}
            return None
        if kind == "formatting":
            value = convert(self.text, file=self.uri, source_syntax=self.config, target_syntax=self.config,
                            dialect="實驗" if self.config.packs else ("抽象 1.0" if self.config.version == "0.1" else "抽象"))
            return [{"range": self.full(), "newText": value}] if value != self.text else []
        if kind == "documentSymbol":
            return self.symbols()
        if kind == "codeAction":
            start = self.offset(params["range"]["start"])
            end = self.offset(params["range"]["end"])
            return [{"title": f"改用「{word}」", "kind": "quickfix",
                     "edit": {"changes": {self.uri:[{"range": self.range(token.span), "newText": word}]}}}
                    for token, word in self.warnings() if token.span.start <= end and token.span.end >= start]
        if kind == "semanticTokens/full":
            return self.semantic()
        return None

    def semantic(self):
        result, last_line, last_column, last_end = [], 0, 0, -1
        for token in sorted((*self.lexical, *self.comments), key=lambda t: t.span.start):
            if token.span.start < last_end:
                continue
            start, end = self.point(token.span.start), self.point(token.span.end)
            if start["line"] != end["line"] or start == end:
                continue
            groups = {"STRING":"string", "NUMBER":"number", "COMMENT":"comment", "ID":"variable"}
            category = "keyword" if token.kind in REGISTRY else groups.get(token.kind)
            if token.kind in ("+", "-", "*", "/", "%", "**", "==", "!=", "=", ">=", "<=", "&&", "||"):
                category = "operator"
            if not category:
                continue
            symbol = self.index.at(token.span.start) if category == "variable" and self.index else None
            if symbol:
                category = {"函式":"function", "結構":"struct", "模組":"namespace", "參數":"parameter"}.get(symbol.kind, category)
            line, column = start["line"], start["character"]
            result.extend([line-last_line, column-last_column if line == last_line else column,
                           end["character"]-column, CLASSES.index(category), 0])
            last_line, last_column, last_end = line, column, token.span.end
        return {"data": result}

    def rename(self, symbol, replacement):
        if (not symbol or symbol.exported or symbol.kind in {"模組", "欄位"}):
            raise ResponseError("只能安全重命名本檔內的非匯出綁定。")
        if not replacement.isidentifier() or replacement in self.config.aliases:
            raise ResponseError("新名稱須為非保留識別字。")
        if any(s.name == replacement and s is not symbol for s in self.index.symbols):
            raise ResponseError("這個名稱已存在，可能會改變作用域解析。")
        if any(name == replacement for name, _ in self.index.unresolved):
            raise ResponseError("這個名稱可能會接管原有參照。")
        spans = set([symbol.span] + symbol.reads + symbol.writes)
        key_spans = [n.span for n in nodes(self.tree) if n.kind == "unpack_map"]
        if any(s.start <= symbol.span.start < s.end for s in key_spans):
            raise ResponseError("字典解構名稱可能同時表示鍵，請手動重命名。")
        updated = self.text
        for span in sorted(spans, key=lambda s:s.start, reverse=True):
            updated = updated[:span.start] + replacement + updated[span.end:]
        verified = Source(self.uri, updated, self.config)
        if verified.error:
            raise ResponseError("重命名會使程式失去有效語法。")
        return {"changes": {self.uri:[{"range": self.range(span), "newText": replacement}
                                      for span in sorted(spans, key=lambda s:s.start)]}}


def signature(symbol):
    return symbol.name + "（" + "，".join(("..." if p.fields[3] else "") + p.fields[0] +
            ("：" + p.fields[1] if p.fields[1] else "") + (" = …" if p.fields[2] else "")
            for p in symbol.signature) + "）"


DESCRIPTIONS = {
    "PRINT":"將運算式輸出一行。", "ASSERT":"條件為假時終止程式並回報 E2010。",
    "THROW":"拋出可由捕捉分支接收的值。", "VAR":"宣告可變綁定。", "CONST":"宣告唯讀綁定。",
    "FN":"宣告函式或建立匿名函式。", "TRY":"建立例外處理區塊。", "CATCH":"捕捉抽象程式拋出的值。",
    "FINALLY":"執行清理區塊。", "RETURN":"離開目前的函式。",
}


class Server:
    def __init__(self, emit):
        self.docs, self.roots, self.emit = {}, [], emit
        self.closed = False

    def config(self, uri):
        path = path_from_uri(uri)
        if not path:
            return DEFAULT_SYNTAX
        boundary = next((r for r in self.roots if path.resolve().is_relative_to(r)), path.parent)
        return project_syntax(path, root=boundary)

    def load(self, uri, text=None, version=None):
        path = path_from_uri(uri)
        if text is None:
            if not path or not path.is_file() or path.stat().st_size > LIMIT * 4:
                return None
            text = path.read_text(encoding="utf-8")
        if len(text) > LIMIT:
            raise ResponseError("來源超過語言伺服器限制。")
        try:
            config = self.config(uri)
        except ValueError as exc:
            raise ResponseError(str(exc)) from exc
        return Source(uri, text, config, version)

    def dispatch(self, method, params):
        if method == "initialize":
            folders = params.get("workspaceFolders") or [{"uri": params["rootUri"]}] if params.get("rootUri") else params.get("workspaceFolders") or []
            self.roots = [p.resolve() for f in folders if (p := path_from_uri(f["uri"]))]
            return {"serverInfo":{"name":"抽象語言伺服器","version":__version__}, "capabilities":{
                "positionEncoding":"utf-16", "textDocumentSync":{"openClose":True,"change":1},
                "completionProvider":{}, "hoverProvider":True, "definitionProvider":True, "referencesProvider":True,
                "renameProvider":True, "documentSymbolProvider":True, "workspaceSymbolProvider":True,
                "signatureHelpProvider":{"triggerCharacters":["(", "（", ",", "，"]},
                "codeActionProvider":True, "documentFormattingProvider":True,
                "semanticTokensProvider":{"legend":{"tokenTypes":list(CLASSES), "tokenModifiers":[]},"full":True},
            }}
        if method == "shutdown":
            self.closed = True
            return None
        if method == "workspace/symbol":
            query = params.get("query", "")
            result = [s for file in self.docs.values() for s in file.symbols(query)]
            scanned = 0
            for root in self.roots:
                for file in root.rglob("*"):
                    if scanned >= 150:
                        return result[:500]
                    if (file.suffix not in (".抽", ".abs") or file.is_symlink()
                            or any(p.startswith(".") or p in ("node_modules","dist") for p in file.relative_to(root).parts)):
                        continue
                    scanned += 1
                    uri = file.as_uri()
                    if uri not in self.docs:
                        try:
                            doc = self.load(uri)
                            if doc:
                                result.extend(doc.symbols(query))
                        except (OSError, ValueError, ResponseError):
                            pass
            return result[:500]
        if not method.startswith("textDocument/"):
            return None
        kind = method.split("/", 1)[1]
        info = params["textDocument"]
        uri = info["uri"]
        if kind == "didClose":
            self.docs.pop(uri, None)
            self.publish(uri, [], None)
        elif kind in ("didOpen", "didChange"):
            text = info["text"] if kind == "didOpen" else params["contentChanges"][-1]["text"]
            try:
                doc = self.docs[uri] = self.load(uri, text, info.get("version"))
                self.publish(uri, doc.diagnostics(), info.get("version"))
            except ResponseError as exc:
                self.docs.pop(uri, None)
                self.publish(uri, [{"range":{"start":{"line":0,"character":0}, "end":{"line":0,"character":0}},
                                   "severity":1,"code":"A0202","source":"抽象","message":str(exc)}], info.get("version"))
        else:
            doc = self.docs.get(uri) or self.load(uri)
            if doc:
                return doc.outputs(kind, params)

    def publish(self, uri, diagnostics, version):
        params = {"uri":uri,"diagnostics":diagnostics}
        if version is not None:
            params["version"] = version
        self.emit({"method":"textDocument/publishDiagnostics","params":params})


def serve(incoming=None, outgoing=None):
    incoming = incoming or sys.stdin.buffer
    outgoing = outgoing or sys.stdout.buffer
    def send(packet):
        body = json.dumps({"jsonrpc":"2.0", **packet}, ensure_ascii=False).encode("utf-8")
        outgoing.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
        outgoing.flush()
    server = Server(send)
    while True:
        length = 0
        while (line := incoming.readline(8193)) not in (b"\r\n", b"\n", b""):
            if line.lower().startswith(b"content-length:"):
                try:
                    length = int(line.split(b":",1)[1])
                except ValueError:
                    return 1
        if not line or not 0 < length <= 8_388_608:
            return 0 if server.closed else 1
        try:
            message = json.loads(incoming.read(length))
        except (UnicodeError, ValueError):
            send({"id":None,"error":{"code":-32700,"message":"無效的 JSON。"}})
            continue
        if not isinstance(message, dict):
            continue
        method, request_id = message.get("method"), message.get("id")
        if method == "exit":
            return 0 if server.closed else 1
        try:
            data = server.dispatch(method or "", message.get("params") or {})
        except (ResponseError, Diagnostic, ValueError, KeyError, OSError, TypeError, IndexError) as exc:
            if "id" in message:
                send({"id":request_id,"error":{"code":-32602,"message":
                      str(exc) if isinstance(exc, (ResponseError, Diagnostic)) else "請求參數或來源無效。"}})
        else:
            if "id" in message:
                send({"id":request_id,"result":data})
