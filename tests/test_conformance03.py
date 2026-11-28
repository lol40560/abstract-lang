import json
from pathlib import Path
import random
import shutil
import subprocess
import sys
import unittest
from tempfile import TemporaryDirectory

from abstract.diagnostics import Diagnostic
from abstract.generative import programs
from abstract.lab import request
from abstract.parser import parse
from abstract.runtime import Interpreter
from abstract.semantics import analyze
from abstract.transpile import transpile
from abstract.vm import VirtualMachine
from abstract.wasm import compile_wasm


class Conformance(unittest.TestCase):
    def test_all_five_generated_common_subset(self):
        node = shutil.which("node")
        self.assertIsNotNone(node, "跨後端測試需要 Node")
        cases = list(programs(303, 72))
        code = "".join(case.source for case in cases)
        expected = "".join(f"{case.value}\n" for case in cases)
        for engine in (Interpreter, VirtualMachine):
            out = []
            engine(output=out.append).run(code)
            self.assertEqual("".join(out), expected)
        tree = analyze(parse(code)[0])
        for target, executable in (("python", sys.executable), ("javascript", node)):
            source, _ = transpile(tree, target)
            proc = subprocess.run([executable, "-"], input=source, text=True, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(proc.stdout, expected)
        wasm, _ = compile_wasm(tree)
        with TemporaryDirectory() as tmp:
            artifact = Path(tmp) / "program.wasm"
            artifact.write_bytes(wasm)
            proc = subprocess.run([node, "-e", 'new WebAssembly.Instance(new WebAssembly.Module(require("fs").readFileSync(process.argv[1])),{env:{print_i32:console.log}}).exports.run()', str(artifact)], capture_output=True, text=True, timeout=10)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout, expected)

    def test_vm_bad_key_does_not_evaluate_later_pairs(self):
        src = '起手 報到（）銳評 7。交卷 1。收。銳評 {[]：1，報到（）：2}。'
        for engine in (Interpreter, VirtualMachine):
            out = []
            with self.assertRaises(Diagnostic) as fault:
                engine(output=out.append).run(src)
            self.assertEqual(fault.exception.code, "E2002")
            self.assertEqual(out, [])

    def test_fuzz_rejects_with_diagnostics_and_limits_hold(self):
        rng = random.Random(202603)
        pieces = ("銳評", "給到", "𠀀", "要是", "收", "1", "。", "（", "）", "［", "］", "「", "」", "+", "，")
        for _ in range(240):
            source = " ".join(rng.choices(pieces, k=rng.randrange(1, 24)))
            try:
                analyze(parse(source)[0])
            except Diagnostic as error:
                self.assertGreaterEqual(error.span.line, 1)
        for source, code in (("搖人 檔案。銳評 檔案::讀取（「任何」）。", "E3002"),
                             ("一直 包的 就 收。", "E2005"), ("銳評 2 ** 4097。", "E2007")):
            payload = json.loads(request(json.dumps({"action":"run","source":source})))
            self.assertEqual(payload["diagnostic"]["code"], code)

    def test_golf_keeps_ast_in_classical_and_modern_dialects(self):
        from abstract.generative import golf
        from abstract.dialects import DEFAULT_SYNTAX
        src = "要是 包的 就\n    銳評「字串內空白 保留」。\n\n收。\n"
        for dialect in ("文言","抽象"):
            tiny = golf(src,dialect,DEFAULT_SYNTAX)
            self.assertLess(len(tiny),len(src))
            self.assertEqual(parse(src)[0].tree(),parse(tiny)[0].tree())

    def test_obfuscation_preserves_lexical_bindings(self):
        from abstract.dialects import DEFAULT_SYNTAX
        from abstract.generative import obscure
        source = "起手 外（外值）給到 內值 = 3。交卷 起手（）交卷 外值 + 內值。收。收。銳評 外（4）（）。"
        modified = obscure(source,DEFAULT_SYNTAX)
        self.assertNotIn("外值",modified)
        self.assertNotIn("內值",modified)
        for program in (source,modified):
            out = []
            Interpreter(output=out.append).run(program)
            self.assertEqual(out,["7\n"])

    def test_transpilers_preserve_float_modulo_zero_sign(self):
        program = "銳評 -4.0 % 2.0。銳評 4.0 % -2.0。"
        for target,exe in (("python",sys.executable),("javascript",shutil.which("node"))):
            generated,_=transpile(analyze(parse(program)[0]),target)
            result=subprocess.run([exe,"-"],input=generated,text=True,capture_output=True,timeout=10)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout,"0.0\n-0.0\n")
