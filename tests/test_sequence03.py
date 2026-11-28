import random
from pathlib import Path
import unittest

from abstract.runtime import Interpreter


class SequenceTests(unittest.TestCase):
    def test_self_implemented_algorithms(self):
        lib = Path("packages/序列/main.抽").read_text(encoding="utf-8")
        rng = random.Random(362)
        calls, expected = ["搖人 序列。"], []
        for _ in range(20):
            values = [rng.randrange(-10,11) for _ in range(rng.randrange(10))]
            sorted_values = sorted(values)
            target = rng.randrange(-10,11)
            result = sorted_values.index(target) if target in sorted_values else -1
            calls.append(f"銳評 序列::插入排序（{values}）。銳評 序列::二分查找（{sorted_values}，{target}）。")
            expected.extend((str(sorted_values)+"\n",str(result)+"\n"))
        calls.append("銳評 序列::整數最大公因數（-48，18）。")
        expected.append("6\n")
        out = []
        Interpreter(output=out.append,modules=lambda *_:("序列.抽",lib)).run("\n".join(calls))
        self.assertEqual(out,expected)
