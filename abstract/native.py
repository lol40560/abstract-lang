"""C11 原生編譯。僅從受檢查的整數 IR 產生程式。"""

import os
from pathlib import Path
from shutil import which
import subprocess
from tempfile import TemporaryDirectory

from .portable_ir import fold, lower


def emit_c(plan):
    lines = ['#include <stdint.h>', '#include <inttypes.h>', '#include <stdio.h>', 'int main(void) {']
    stack = []
    for n, item in enumerate(plan.instructions):
        op, arg = item.op, item.arg
        dest = f"t{n}"
        if op == "local.set":
            lines.append(f"  int32_t v{arg} = {stack.pop()};")
            continue
        if op == "call":
            lines.append(f'  if (printf("%" PRId32 "\\n", {stack.pop()}) < 0) return 1;')
            continue
        if op == "i32.const":
            value = str(arg)
        elif op == "local.get":
            value = f"v{arg}"
        else:
            right,left = stack.pop(),stack.pop()
            operator = {"i32.add":"+","i32.sub":"-","i32.mul":"*"}[op]
            value = f"(int32_t)((int64_t){left} {operator} {right})"
        lines.append(f"  int32_t {dest} = {value};")
        stack.append(dest)
    return "\n".join(lines + ["  return 0;", "}"]) + "\n"


def build(tree, output, *, optimize=False, assembly=False):
    compiler = which("cc")
    if compiler is None:
        raise ValueError("原生後端需要 PATH 中的 C11 編譯器 cc。")
    plan = lower(tree,"原生 C i32")
    code = emit_c(fold(plan) if optimize else plan)
    with TemporaryDirectory(prefix=".abstract-native-", dir=output.parent) as folder:
        source = Path(folder)/"program.c"
        binary = Path(folder)/"program"
        source.write_text(code,encoding="utf-8")
        args = [compiler, "-std=c11", "-O2" if optimize else "-O0", str(source), "-o", str(binary)]
        if assembly:
            args.insert(1,"-S")
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=20, check=False)
        except subprocess.TimeoutExpired:
            raise ValueError("C 編譯逾時。") from None
        if result.returncode:
            raise ValueError("C 編譯失敗。\n" + result.stderr[:3000])
        os.replace(binary,output)
    return plan
