from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

from abstract.diagnostics import Diagnostic
from abstract.generative import programs
from abstract.native import build
from abstract.parser import parse
from abstract.portable_ir import fold, lower, wat
from abstract.semantics import analyze


class NativeTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("cc"), "需要 C 編譯器")
    def test_native_assembly_and_generated_differential(self):
        snippets = list(programs(31, 15))
        tree = analyze(parse("銳評 -2147483648。\n" + "".join(case.source for case in snippets))[0])
        with TemporaryDirectory() as tmp:
            for opt in (False, True):
                binary = Path(tmp)/"run"
                build(tree,binary,optimize=opt)
                answer = subprocess.check_output([str(binary)],text=True,timeout=5)
                self.assertEqual(answer,"-2147483648\n" + "".join(f"{s.value}\n" for s in snippets))
            assembly = Path(tmp)/"run.s"
            build(tree,assembly,assembly=True)
            self.assertIn("main",assembly.read_text())
        original=lower(tree)
        self.assertLess(len(fold(original).instructions),len(original.instructions))
        self.assertIn('call $print',wat(original))

    def test_overflow_is_a_diagnostic(self):
        with self.assertRaises(Diagnostic) as issue:
            lower(analyze(parse("銳評 2147483647 + 1。")[0]))
        self.assertEqual(issue.exception.code,"E4001")
