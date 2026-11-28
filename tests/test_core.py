import json
import operator
import random
import unittest
from pathlib import Path

from abstract.diagnostics import Diagnostic
from abstract.dialects import DIALECTS, REGISTRY
from abstract.formatter import convert
from abstract.lexer import Lexer
from abstract.parser import parse
from abstract.runtime import Interpreter, Limits
from abstract.semantics import analyze

ROOT = Path(__file__).resolve().parents[1]


def execute(source, **kwargs):
    out = []
    rt = Interpreter(output=out.append, **kwargs)
    rt.run(source, "測試.抽")
    return "".join(out)


class CoreTests(unittest.TestCase):
    def error(self, code, source, **kwargs):
        with self.assertRaises(Diagnostic) as caught:
            execute(source, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_phase_one_lexer_and_registry(self):
        for kind, dialects in REGISTRY.items():
            for word in dialects:
                with self.subTest(word=word):
                    tokens = list(Lexer(f"{word} {word}前 {chr(96)}{word}{chr(96)}").scan())
                    self.assertEqual([t.kind for t in tokens], [kind, "ID", "ID", "EOF"])
        self.assertEqual(execute("變數 á = 7。 變數 全形𠀀 = 5。 輸出 á + 全形𠀀。"), "12\n")
        with self.assertRaises(Diagnostic):
            tuple(Lexer("開香檳（１）。").scan())

    def test_precedence_and_operators(self):
        code = "曰 -2 冪 2 ** 3 加 10 乘 3。 曰 非（然）。 曰 非。 曰 8 除 2 大於等於 4。"
        self.assertEqual(execute(code), "-226\n假\n假\n真\n")
        self.assertEqual(execute("曰 然 或 不存在。 曰 非 且 不存在。"), "真\n假\n")
        tree = parse("曰 1 + 2 * 3。")[0].fields[0][0].fields[0]
        self.assertEqual((tree.fields[0], tree.fields[2].fields[0]), ("+", "*"))

    def test_strings_dicts_sets_ranges_and_slices(self):
        dollar = chr(36)
        source = f'''變數 文本 =「甲{dollar}{{2 ** 3}}𠀀」。
        輸出 文本[::-1]。
        變數 𠀀值 = {{「名」：文本，真：1，1：2}}。
        變數 {{名：名次}} = 𠀀值。
        輸出 名次。
        輸出 𠀀值[1.0]。
        輸出 長度（集合{{2，2.0，真，2，假}}）。
        對於 項 之中 3 .. 1 那麼
            輸出 項。
        結束。'''
        self.assertEqual(execute(source), "𠀀8甲\n甲8𠀀\n2\n3\n3\n2\n1\n")

    def test_closures_defaults_variadics_and_higher_order(self):
        source = """函式 工廠（起點：整數，倍率 = 起點 + 1，...尾：整數）
            變數 計數 = 起點 + 長度（尾）。
            返回 函式（份 = 1）
                計數 += 份 * 倍率。
                返回 計數。
            結束。
        結束。
        變數 更新 = 工廠（4）。
        變數 第二個 = 工廠（4，2，10，20）。
        輸出 更新（）。
        輸出 更新（2）。
        輸出 第二個（）。
        """
        self.assertEqual(execute(source), "9\n19\n8\n")
        self.error("E2002", "術 加法（...數：整數）歸 長度（數）。終。曰 加法（「以假亂真」）。")

    def test_structures_constants_and_reference_mutation(self):
        source = """結構 玩家（姓名：字串，金錢：整數 = 3）。
        常數 甲 = 玩家（「小李」）。
        變數 乙 = 甲。
        乙::金錢 += 4。
        輸出 甲::金錢。
        變數 真相：空值 = 無。
        輸出 真相。
        """
        self.assertEqual(execute(source), "7\n空值\n")
        self.error("E2006", "定 x = 1。x += 1。")
        self.error("E2002", "變數 x：整數 = 1。x = 1.5。")
        self.error("E2008", "結構 玩家（甲，甲）。")
        self.error("E2008", "若 然 則 出 定 x = 1。終。")
        self.error("E2008", "止。")

    def test_scope_and_binding_then_switch_and_exception(self):
        src = """吾有 外 = 1。
        試
            遍歷 [甲，乙] 於 [[1，2]，[3，4]，[5，6]] 則
                若 甲 == 1 則 續。終。
                吾有 外 = 甲 + 乙。
                若 外 >= 7 則 擲 外。終。
            終。
        捕 值
            比對 值 那麼
            情形 6 那麼 曰「未足」。
            情形 7 那麼 曰「甚善」。
            不然 曰「其他」。
            結束。
        終。
        曰 外。"""
        self.assertEqual(execute(src), "甚善\n1\n")
        self.error("E2008", "給到 甲 = 1。吾有 甲 = 2。")
        self.error("E2001", "若 然 則 吾有 內 = 1。終。曰 內。")
        self.error("E2003", "嘗試 曰 1 / 0。捕捉 原因 曰 原因。結束。")
        self.error("E2009", "擲「未處理」。")

    def test_mutating_collections_and_cyclic_equality(self):
        source = """匯入 資料。
        變數 甲 = []。
        變數 乙 = []。
        資料::追加（甲，甲）。
        資料::追加（乙，乙）。
        輸出 甲 == 乙。
        輸出 真 == 1。
        變數 張 = [1，2]。
        對於 數 之中 張 那麼
            輸出 數。
            資料::追加（張，數）。
        結束。
        輸出 長度（張）。
        """
        self.assertEqual(execute(source), "真\n假\n1\n2\n4\n")

    def test_diagnostics_and_frames(self):
        error = self.error("E2003", "術 除法（x）\n    歸 x / 0。\n終。\n曰 除法（4）。")
        self.assertEqual((error.span.line, error.span.column), (2, 7))
        self.assertEqual(error.stack[0]["name"], "除法")
        self.assertEqual(len({error.record(p)["title"] for p in ("正經", "文言", "抽象", "紅溫")}), 4)
        issue = self.error("E1001", "曰 1。\n如果 真 那麼\n 曰 2。")
        self.assertIn("檔案結尾", issue.actual)
        self.assertIn("結束", issue.expected)

    def test_limits(self):
        self.error("E2005", "無限續杯 包的 直接 收。", limits=Limits(steps=20))
        self.error("E2005", "曰 1。", limits=Limits(timeout=0.000_000_001))
        self.error("E2004", "術 套娃（）歸 套娃（）。終。曰 套娃（）。", limits=Limits(depth=12))
        self.error("E2007", "曰 [0] * 50000。")
        self.error("E2007", "曰 999 ** 4096。")
        self.error("E2007", "曰「輸出」。", limits=Limits(output=5))
        self.error("E2007", "曰 [0] * 100。", limits=Limits(memory=100))
        self.error("E2007", "匯入 網路。匯入 資料。變數 陣 = []。資料::追加（陣，陣）。網路::編碼（陣）。")

    def test_browser_permissions_and_standard_modules(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            src = "引 檔案。檔案::寫入（「a」，「資料」）。曰 檔案::讀取（「a」）。"
            self.assertEqual(execute(src, file_root=folder), "資料\n")
            self.error("E3002", src)
            self.error("E3002", "引 檔案。曰 檔案::讀取（「../a」）。", file_root=folder)
        self.error("E3002", "引 網路。網路::請求（「https://example.test」）。")
        self.error("E3002", "引 時間。曰 時間::現在（）。", clock=False)
        self.assertEqual(execute("引 算數。曰 算數::四捨五入（-2.5）。引 時間。曰 時間::轉日期（0）。"),
                         "-3\n1970-01-01T00:00:00+00:00\n")

    def test_examples_repeat_across_all_dialects(self):
        examples = ROOT / "examples"
        expectations = json.loads((examples / "預期輸出.json").read_text(encoding="utf-8"))
        self.assertEqual(set(expectations), {p.name for p in examples.glob("*.抽")})
        for name, expected in expectations.items():
            text = (examples / name).read_text(encoding="utf-8")
            modes = [text]
            with self.subTest(file=name):
                tree = analyze(parse(text)[0]).tree()
                for dialect in DIALECTS:
                    modes.append(convert(modes[-1], dialect))
                    self.assertEqual(parse(modes[-1])[0].tree(), tree)
                for src in modes:
                    values = iter(expected["input"])
                    self.assertEqual(execute(src, input_fn=lambda _: next(values)), expected["output"])

    def test_formatter_preserves_comments_and_escapes(self):
        symbol = chr(96)
        text = f'# 給到\n變數 {symbol}假如{symbol} = "開香檳"。  # 程式註解\n假如 非（假） 直接\n曰 {symbol}假如{symbol}。\n收。'
        for dialect in DIALECTS:
            new = convert(text, dialect)
            self.assertEqual(execute(new), "開香檳\n")
            self.assertIn('# 給到', new)
            self.assertIn('"開香檳"。  # 程式註解', new)
            self.assertIn(symbol + "假如" + symbol, new)
            self.assertTrue(any(line.startswith("    ") for line in new.splitlines()))
            self.assertEqual(convert(new, dialect), new)

    def test_generated_expression_trees(self):
        rng = random.Random(225)
        ops = {"+": operator.add, "-": operator.sub, "*": operator.mul}
        def expr(depth):
            if not depth or rng.randrange(4) == 0:
                digit = rng.randint(0, 9)
                return str(digit), digit
            op = rng.choice(list(ops))
            a, x = expr(depth - 1)
            b, y = expr(depth - 1)
            return f"（{a} {op} {b}）", ops[op](x, y)
        for _ in range(100):
            expr_text, expected = expr(rng.randint(1, 5))
            text = f"開香檳 {expr_text}。"
            self.assertEqual(execute(text), str(expected) + "\n")

    def test_grammar_fuzzing_no_host_exception(self):
        rng = random.Random(2)
        vocabulary = ("吾有", "如果", "}", "(", "。", "+", "終了", "1", "名稱", "試", "：", "「x」", "非")
        for _ in range(450):
            source = " ".join(rng.choices(vocabulary, k=rng.randint(1, 26)))
            try:
                analyze(parse(source)[0])
            except Diagnostic as issue:
                self.assertGreaterEqual(issue.span.column, 1)
