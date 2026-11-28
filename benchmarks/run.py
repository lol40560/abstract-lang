from pathlib import Path
from statistics import median
import sys
from time import perf_counter

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from abstract.runtime import Interpreter

for name in ("費氏數列", "九九乘法表", "快速排序", "百雞問題"):
    code = (root / "examples" / f"{name}.抽").read_text(encoding="utf-8")
    times = []
    for _ in range(7):
        runtime = Interpreter(output=lambda _: None)
        start = perf_counter()
        runtime.run(code)
        times.append((perf_counter() - start) * 1000)
    print(f"{name:　<8}  {runtime.steps:>6} 步　中位數 {median(times):>7.2f} ms")
