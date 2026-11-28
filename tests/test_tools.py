import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from abstract.packages import PackageError, install, remove, verify
from abstract.ranking import rank_source

ROOT = Path(__file__).resolve().parents[1]


def cli(*args, cwd=ROOT, given=None):
    return subprocess.run([sys.executable, "-m", "abstract", *map(str, args)], cwd=cwd, text=True,
                          input=given, capture_output=True,
                          env={**os.environ, "PYTHONPATH": str(ROOT)}, timeout=10)


class ToolTests(unittest.TestCase):
    def test_command_aliases_and_structured_ast(self):
        result = cli("開整", "-", "--json", "--trace", given="開香檳 1。")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        self.assertEqual(out["output"], "1\n")
        self.assertEqual(out["trace"][0]["kind"], "print")
        response = cli("compile", "-", given="曰 1。")
        self.assertEqual(json.loads(response.stdout)["aliases"], 2)
        a = json.loads(cli("ast", "-", "--tokens", given="曰 1。").stdout)
        self.assertEqual(a["tokens"][0]["kind"], "PRINT")
        self.assertEqual(a["ast"]["fields"][0][0]["span"]["column"], 1)
        self.assertEqual(cli("驗牌", "-", given="吾有").returncode, 1)
        self.assertEqual(cli("help", "用法不明").returncode, 2)
        self.assertEqual(cli("run", "--timeout", "nan", "-", given="曰 1。").returncode, 2)

    def test_repl_and_test_runner(self):
        result = cli("整活", given="變數 買 = 3。\n買 *= 2。\n曰 買。\n:退出\n")
        self.assertIn("6\n", result.stdout)
        self.assertEqual(cli("test", "examples").returncode, 0)
        self.assertEqual(cli("test", "--json").returncode, 0)

    def test_module_resolution_and_project_conversion(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "工作.抽").write_text("上架 給到 目標 = 9。", encoding="utf-8")
            (root / "入口.abs").write_text("搖人 工作。 開香檳 工作::目標。", encoding="utf-8")
            path = root / "入口.abs"
            self.assertEqual(cli("run", path).stdout, "9\n")
            fail = cli("run", path, "--isolated", "--json")
            self.assertEqual(json.loads(fail.stdout)["diagnostic"]["code"], "E3001")
            self.assertEqual(cli("沉澱", root, "--dialect", "文言", "--write").returncode, 0)
            self.assertIn("引 工作", path.read_text(encoding="utf-8"))
            self.assertEqual(cli("run", path).stdout, "9\n")
            (root / "工作.抽").write_text("引 工作。", encoding="utf-8")
            self.assertIn("循環", cli("run", path).stderr)

    def test_package_lifecycle_dependencies_and_integrity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            def package(name, source, deps):
                package = root / name
                package.mkdir()
                (package / "哈基包.json").write_text(json.dumps(
                    {"名稱": name, "入口": "main.抽", "版本": "0.1.0", "依賴": deps}, ensure_ascii=False), encoding="utf-8")
                (package / "main.抽").write_text(source, encoding="utf-8")
            package("甲", "匯入 乙。出 定 值 = 乙::值 + 1。", {"乙": {"路徑": "../乙", "版本": "0.1.0"}})
            package("乙", "出 定 值 = 41。", {})
            self.assertEqual(install(root, "甲"), "甲")
            self.assertEqual(set(verify(root)), {"甲", "乙"})
            file = root / "入口.抽"
            file.write_text("引 甲。曰 甲::值。", encoding="utf-8")
            self.assertEqual(cli("run", file).stdout, "42\n")
            check = verify(root)["乙"]["SHA256"]
            (root / ".哈基包" / check / "main.抽").write_text("出 定 值 = 42。", encoding="utf-8")
            with self.assertRaises(PackageError):
                verify(root)
            self.assertEqual(json.loads(cli("run", file, "--json").stdout)["diagnostic"]["code"], "E3001")
            remove(root, "甲")
            self.assertEqual(verify(root), {})

    def test_debug_protocol_scopes_watch_and_step(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "例.抽")
            path.write_text("術 雙倍（甲）\n歸 甲 * 2。\n終。\n吾有 乙 = 21。\n曰 雙倍（乙）。\n", encoding="utf-8")
            proc = subprocess.Popen([sys.executable, "-m", "abstract", "debug", str(path), "--protocol"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, encoding="utf-8", cwd=ROOT)
            with proc:
                def send(**message):
                    proc.stdin.write(json.dumps(message) + "\n")
                    proc.stdin.flush()
                def event():
                    line = proc.stdout.readline()
                    self.assertTrue(line)
                    return json.loads(line)
                try:
                    send(command="start", stopOnEntry=False, breakpoints={str(path): [5]})
                    paused = event()
                    self.assertEqual((paused["reason"], paused["span"]["line"]), ("breakpoint", 5))
                    self.assertEqual(paused["variables"]["乙"], "21")
                    send(command="watch", expression="乙 + 1", id=4)
                    self.assertEqual(event()["value"], "22")
                    send(command="watch", expression="雙倍（乙）", id=5)
                    self.assertIn("唯讀", event()["error"])
                    send(command="into")
                    call = event()
                    self.assertEqual((call["span"]["line"], call["stack"][0]["name"]), (2, "雙倍"))
                    send(command="out")
                    self.assertEqual(event()["text"], "42\n")
                    self.assertEqual(event()["event"], "finished")
                    self.assertEqual(proc.wait(timeout=5), 0)
                finally:
                    if proc.poll() is None:
                        proc.kill()

    def test_debug_protocol_pause_running_program(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "例.抽")
            path.write_text("曰 1。\n當 然 則 終。", encoding="utf-8")
            proc = subprocess.Popen([sys.executable, "-m", "abstract", "debug", str(path), "--protocol",
                                     "--max-steps", "5000000"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, text=True, encoding="utf-8", cwd=ROOT)
            with proc:
                try:
                    proc.stdin.write('{"command":"start","stopOnEntry":false}\n')
                    proc.stdin.flush()
                    self.assertEqual(json.loads(proc.stdout.readline())["event"], "output")
                    proc.stdin.write('{"command":"pause"}\n')
                    proc.stdin.flush()
                    event = json.loads(proc.stdout.readline())
                    self.assertEqual((event["reason"], event["span"]["line"]), ("pause", 2))
                    proc.stdin.write('{"command":"stop"}\n')
                    proc.stdin.flush()
                    self.assertEqual(proc.wait(timeout=5), 130)
                finally:
                    if proc.poll() is None:
                        proc.kill()

    def test_ranking_determinism(self):
        source = "吾有 尚未使用 = 0。 術 f（）歸 1。曰 2。終。"
        self.assertEqual(rank_source(source), rank_source(source))
        self.assertEqual(rank_source(source)["score"], 85)
        self.assertEqual(rank_source("若")["rank"], "拉完了")

    def test_markdown_readme_example(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        sample = readme.split("    術 費氏", 1)[1].split("\n上面的輸出", 1)[0]
        indented = "    術 費氏" + sample
        source = "\n".join(line[4:] for line in indented.splitlines())
        self.assertEqual(cli("run", "-", given=source).stdout, "55\n")
