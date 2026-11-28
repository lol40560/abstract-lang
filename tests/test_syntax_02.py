import json
from pathlib import Path
import tempfile
import unittest

from abstract.dialects import DEPRECATED, syntax
from abstract.diagnostics import Diagnostic
from abstract.formatter import convert
from abstract.migration import migrate
from abstract.parser import parse
from abstract.runtime import Interpreter


def run(source, config, offered=()):
    output, inputs = [], iter(offered)
    Interpreter(syntax=config, output=output.append, input_fn=lambda _: next(inputs)).run(source)
    return "".join(output)


class Syntax02Tests(unittest.TestCase):
    def test_all_original_examples_in_legacy_and_migrated_in_strict_02(self):
        folder = Path(__file__).parent / "fixtures" / "0.1"
        legacy, modern = syntax("0.1"), syntax("0.2")
        fixture = json.loads((folder / "預期輸出.json").read_text(encoding="utf-8"))
        self.assertEqual(len(fixture), 30)
        for name, expected in fixture.items():
            with self.subTest(name=name):
                source = (folder / name).read_text(encoding="utf-8")
                result = convert(source, source_syntax=legacy, target_syntax=modern)
                self.assertEqual(parse(source, syntax=legacy)[0].tree(), parse(result, syntax=modern)[0].tree())
                for text, config in [(source, legacy), (result, modern)]:
                    self.assertEqual(run(text, config, expected["input"]), expected["output"])

    def test_migration_keeps_new_keyword_identifiers_escaped(self):
        a = "吾有 銳評 = 42。 # 開香檳\n開香檳「開香檳 " + chr(36) + "{銳評}」。\n"
        b = convert(a, source_syntax=syntax("0.1"), target_syntax=syntax("0.2"))
        self.assertIn(chr(96) + "銳評" + chr(96), b)
        self.assertIn("# 開香檳", b)
        self.assertEqual(run(a, syntax("0.1")), run(b, syntax("0.2")))

    def test_assert_throw_and_finally(self):
        self.assertNotIn("我要驗牌", DEPRECATED)
        src = """起手 結果（）
            試試
                拉完了「原本」。
            兜底 原因
                我要驗牌 原因 ==「原本」。
                交卷 1。
            收尾
                銳評「收尾」。
            收。
        收。
        銳評 結果（）。"""
        self.assertEqual(run(src, syntax("0.2")), "收尾\n1\n")
        with self.assertRaises(Diagnostic) as caught:
            run("拉完了 42。", syntax("0.2"))
        self.assertEqual(caught.exception.code, "E2009")
        self.assertEqual(parse("我要驗牌 包的。", syntax=syntax("0.2"))[0].fields[0][0].kind, "assert")

    def test_custom_packs_are_data_and_conflicts_fail(self):
        p = {"名稱":"短句", "版本":"1.0.0", "別名":{"PRINT":["有一說一", "發言"]}}
        cfg = syntax("0.2", [p])
        self.assertEqual(run("有一說一 12。", cfg), "12\n")
        self.assertEqual(convert("曰 12。", "實驗", source_syntax=cfg), "有一說一 12。\n")
        with self.assertRaises(ValueError):
            syntax("0.2", [dict(p, 別名={"THROW": ["銳評"]})])
        with self.assertRaises(ValueError):
            syntax("0.2", [dict(p, 別名={"PRINT": ["換 行"]})])

    def test_migrate_previews_and_backs_up(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "main.抽"
            old = "開香檳「舊字串」。\n"
            path.write_text(old, encoding="utf-8")
            preview = migrate(path, "0.1", "0.2")
            self.assertIn("+銳評", preview[0]["diff"])
            self.assertEqual(path.read_text(encoding="utf-8"), old)
            changes = migrate(Path(folder), "0.1", "0.2", True)
            self.assertEqual(Path(changes[0]["backup"]).read_text(encoding="utf-8"), old)
            self.assertEqual(path.read_text(encoding="utf-8"), "銳評「舊字串」。\n")


    def test_added_standard_names_do_not_take_over_legacy_module(self):
        for version in ("0.1","0.2","auto"):
            out = []
            rt = Interpreter(syntax=syntax(version), output=out.append,
                             modules=lambda name, *args: ("JSON.抽", "出 定 舊值 = 15。") if name=="JSON" else None)
            rt.run("引 JSON。曰 JSON::舊值。")
            self.assertEqual(out,["15\n"])
