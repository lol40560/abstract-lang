import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from abstract.dialects import syntax
from abstract.lsp import Source, serve
from abstract.ranking import rank_source


class LSPTests(unittest.TestCase):
    def test_real_framing_diagnostics_definition_references_and_rename(self):
        raw = "給到 𠀀值 = 2。 開香檳 𠀀值。"
        uri = "untitled:測試.抽"
        src = Source(uri, raw, syntax())
        mark = src.point(raw.rindex("𠀀值"))
        def message(id, command, params):
            result = {"jsonrpc":"2.0","method":command,"params":params}
            if id is not None:
                result["id"] = id
            payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
            return f"Content-Length: {len(payload)}\r\n\r\n".encode("ascii") + payload
        info = {"textDocument":{"uri":uri}, "position":mark}
        packets = [
            (1,"initialize",{}),
            (None,"textDocument/didOpen",{"textDocument":{"uri":uri, "text":raw, "version":1}}),
            (2,"textDocument/definition",info),
            (3,"textDocument/references",dict(info,context={"includeDeclaration":True})),
            (4,"textDocument/rename",dict(info,newName="值")),
            (5,"textDocument/semanticTokens/full",info),
            (6,"shutdown",{}),(None,"exit",{}),
        ]
        inbox = io.BytesIO(b"".join(message(*item) for item in packets))
        out = io.BytesIO()
        self.assertEqual(serve(inbox, out), 0)
        out.seek(0)
        parsed = []
        while head := out.readline():
            count = int(head.split(b":")[1])
            out.readline()
            parsed.append(json.loads(out.read(count)))
        self.assertEqual(parsed[0]["result"]["capabilities"]["positionEncoding"],"utf-16")
        diagnostic = parsed[1]["params"]["diagnostics"][0]
        self.assertEqual(diagnostic["code"], "A0201")
        self.assertEqual(diagnostic["range"]["start"]["character"], raw.index("開香檳")+1)
        self.assertEqual(parsed[2]["result"]["range"]["end"]["character"], 6)
        self.assertEqual(len(parsed[3]["result"]), 2)
        self.assertEqual(len(parsed[4]["result"]["changes"][uri]), 2)
        self.assertTrue(parsed[5]["result"]["data"])

    def test_keyword_actions_symbols_aliases_signature_and_metrics(self):
        config = syntax("auto",[{"名稱":"短句","版本":"1.0.0","別名":{"PRINT":["有一說一"]}}])
        raw = "起手 加倍（數）\n交卷 數 * 2。\n收。\n開香檳 加倍（2）。\n一直 包的 就 收。"
        src = Source("untitled:例", raw, config)
        self.assertFalse(src.error)
        position = src.point(raw.rindex("2"))
        self.assertEqual(src.outputs("signatureHelp", {"position":position})["signatures"][0]["label"], "加倍（數）")
        self.assertEqual(src.outputs("completion", {})["items"][0]["label"], "有一說一")
        self.assertIn("銳評", src.outputs("codeAction", {"range":src.full()})[0]["title"])
        result = rank_source(raw,syntax=config)
        self.assertEqual(result["metrics"]["loop"], 1)
        self.assertEqual(result["issues"][0]["span"]["line"], 5)
