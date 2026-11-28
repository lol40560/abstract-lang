"""可重現的共同整數子集樣本。"""

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Sample:
    source: str
    value: int


def programs(seed, count):
    rng = random.Random(seed)

    def expression(depth):
        if not depth or rng.randrange(4) == 0:
            n = rng.randrange(-25, 26)
            return str(n), n
        a, x = expression(depth - 1)
        b, y = expression(depth - 1)
        op = rng.choice(("+", "-", "*"))
        return f"（{a} {op} {b}）", {"+": x+y, "-": x-y, "*": x*y}[op]

    for i in range(count):
        left, a = expression(3)
        right, b = expression(3)
        decl, out = rng.choice((("吾有", "曰"), ("給到", "銳評"), ("變數", "輸出")))
        label = f"驗證𠀀{i}"
        yield Sample(f"{decl} {label} = {left}。\n{out} {label} + {right}。\n", a+b)
