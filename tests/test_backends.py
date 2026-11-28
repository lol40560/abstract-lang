from dataclasses import replace
import json
from pathlib import Path
import random
from shutil import which
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from abstract.bytecode import Instruction, compile_tree, verify
from abstract.diagnostics import Diagnostic
from abstract.parser import parse
from abstract.registry import Registry
from abstract.packages import PackageError, install, verify as verify_package
from abstract.runtime import Interpreter
from abstract.semantics import analyze
from abstract.transpile import transpile
from abstract.vm import VirtualMachine
from abstract.wasm import compile_wasm

NODE = which("node")


def run(engine, source):
    values = []
    runtime = engine(output=values.append)
    result = runtime.run(source)
    return "".join(values), result


def generated(source, target):
    tree = analyze(parse(source)[0])
    text, mapping = transpile(tree,target,"測試.抽")
    return subprocess.run([sys.executable if target == "python" else NODE, "-"],
                          input=text,text=True,capture_output=True,timeout=5),mapping


class BackendTests(unittest.TestCase):
    def test_closures_loop_exception_and_output_agree(self):
        source = """起手 工廠（起點）
          給到 計數 = 起點。
          交卷 起手（量）
            計數 += 量。
            交卷 計數。
          收。
        收。
        給到 計 = 工廠（5）。
        給到 甲 = 0。
        一直 甲 < 4 就
          甲 += 1。
          要是 甲 == 2 就 接著。收。
          要是 甲 == 4 就 寄。收。
          銳評 計（甲）。
        收。
        試試 拉完了「被捕捉」。兜底 原因 銳評 原因。收。
        計（0）。
        """
        expected = ("6\n9\n被捕捉\n", 9)
        self.assertEqual(run(Interpreter,source),expected)
        self.assertEqual(run(VirtualMachine,source),expected)
        vm=VirtualMachine(inspect=True,output=lambda _:None)
        vm.run(source)
        self.assertTrue(any(event["frames"] and event["pc"] >= 0 for event in vm.history))
        self.assertTrue(any(event["stack"] for event in vm.history))

    def test_generated_cases_and_exception_categories(self):
        rng = random.Random(222)
        for _ in range(40):
            values = [rng.randrange(-200, 200) for _ in range(4)]
            line = "銳評（%d * %d - %d） %%（%d）。" % (*values[:3], values[3] or 1)
            self.assertEqual(run(VirtualMachine,line),run(Interpreter,line))
        for engine in [Interpreter,VirtualMachine]:
            for source, code in [("銳評 5 / 0。","E2003"), ("拉完了「未處理」。","E2009"),
                                 ("焊死 定值 = 1。定值 = 9。","E2006")]:
                with self.assertRaises(Diagnostic) as caught:
                    run(engine,source)
                self.assertEqual(caught.exception.code,code)

    def test_verifier_rejects_invalid_program_and_backend_boundary(self):
        tree=analyze(parse("銳評 12。")[0])
        code=compile_tree(tree)
        original = code.instructions
        for op,arg in [("JUMP", 1000), ("POP",None), ("PUSH",1000), ("LEAVE",None)]:
            with self.assertRaises(ValueError):
                verify(replace(code,instructions=(Instruction(op,arg,tree.span),*original[1:])))
        with self.assertRaises(Diagnostic) as issue:
            run(VirtualMachine,"試試 銳評 1。收尾 銳評 2。收。")
        self.assertEqual(issue.exception.code,"E4001")

    @unittest.skipUnless(NODE,"JavaScript 與 Wasm 測試需要 Node")
    def test_executable_transpilers_source_maps_and_wasm(self):
        file=Path("examples/費氏數列.抽").read_text(encoding="utf-8")
        mixed = file + '銳評 -5 % 3。銳評 2 / 2。銳評「' + chr(36) + '{2 ** 3}」。'
        for target in ("python","javascript"):
            result, mapping = generated(mixed,target)
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertEqual(result.stdout,run(Interpreter,mixed)[0])
            self.assertTrue(mapping["mappings"] and mapping["abstractSpans"])
            failed,_=generated("銳評 2 / 0。",target)
            self.assertNotEqual(failed.returncode,0)
            self.assertIn("E2003",failed.stderr)
        wasm,mapping=compile_wasm(analyze(parse("給到 值 = 6。 銳評 值 * 7。")[0]))
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/"測試.wasm"; file.write_bytes(wasm)
            script='WebAssembly.instantiate(require("fs").readFileSync(process.argv[1]),{env:{print_i32:console.log}}).then(x=>x.instance.exports.run());'
            result=subprocess.run([NODE,"-e",script,str(file)],text=True,capture_output=True,timeout=5)
        self.assertEqual(result.stdout,"42\n")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertGreater(len(mapping["instructions"]),2)

    def test_registry_auth_immutable_dependencies_and_integrity(self):
        token = "套件發行測試專用憑證二十四字以上" * 2
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            registry=Registry(root/"倉庫")
            registry.init(token)
            project=root/"專案"; project.mkdir()
            for name,deps in (("基底",{}),("應用",{"基底":{"版本":"1.0.0"}})):
                folder=root/name; folder.mkdir()
                (folder/"哈基包.json").write_text(json.dumps(
                    {"名稱":name,"版本":"1.0.0","入口":"值.抽","依賴":deps},ensure_ascii=False))
                (folder/"值.抽").write_text("公開 給到 值 = 1。",encoding="utf-8")
                with self.assertRaises(PackageError):
                    registry.publish(folder,"沒有權限的憑證" * 4)
                registry.publish(folder,token)
                with self.assertRaises(PackageError):
                    registry.publish(folder,token)
            self.assertEqual(registry.search("應")[0]["名稱"],"應用")
            with self.assertRaises(PackageError):
                registry.resolve("../應用")
            install(project,"應用@1.0.0",registry)
            self.assertEqual(set(verify_package(project)),{"基底","應用"})
            (registry.resolve("應用")/"值.抽").write_text("銳評 999。",encoding="utf-8")
            with self.assertRaises(PackageError):
                registry.resolve("應用")
            self.assertEqual(set(verify_package(project)),{"基底","應用"})

    def test_standard_library_extensions(self):
        source = """搖人 JSON。搖人 統計。搖人 矩陣。搖人 CSV。搖人 編碼。
        銳評 JSON::解析（「{"數":42}」）[「數」]。
        銳評 統計::平均（[1，2，3]）。
        銳評 矩陣::相乘（[[1，2]]，[[4]，[6]]）。
        銳評 CSV::解析（「a,b」）[0][1]。
        銳評 編碼::解Base64（編碼::Base64（「抽象」））。
        """
        self.assertEqual(run(Interpreter,source)[0],"42\n2\n[[16]]\nb\n抽象\n")
