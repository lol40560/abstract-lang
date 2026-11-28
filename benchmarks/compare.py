"""測量相同工作負載的程序壁鐘、啟動、編譯與 RSS。"""

import argparse
import json
from pathlib import Path
import platform
import re
from shutil import which
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from abstract.bytecode import compile_tree
from abstract.diagnostics import Diagnostic
from abstract.parser import parse
from abstract.semantics import analyze
from abstract.transpile import transpile
from abstract.wasm import compile_wasm
from abstract.native import build as native_build

FIB = (ROOT/"examples/費氏數列.抽").read_text(encoding="utf-8").replace("費氏（10）","費氏（16）")
FACT = (ROOT/"examples/階乘.抽").read_text(encoding="utf-8").replace("階乘（5）","階乘（15）")
FIXTURES = {
    "費氏數列": (FIB, "def f(n):\n return n if n<=1 else f(n-1)+f(n-2)\nprint(f(16))", "function f(n){return n<=1?n:f(n-1)+f(n-2)} console.log(f(16))"),
    "階乘": (FACT, "import math\nprint(math.factorial(15))", "let n=1n; for(let i=1n;i<=15n;i++) n*=i; console.log(String(n))"),
    "整數運算": ("給到 和 = 0。給到 甲 = 0。一直 甲 < 1500 就 和 += 甲 * 11 % 29。甲 += 1。收。銳評 和。",
             "print(sum(i*11%29 for i in range(1500)))", "let s=0;for(let i=0;i<1500;i++)s+=i*11%29;console.log(s)"),
    "字串操作": ("給到 文本 =「」。給到 甲 = 0。一直 甲 < 200 就 文本 +=「字」。甲 += 1。收。銳評 文本。",
             'print("字"*200)', 'console.log("字".repeat(200))'),
    "陣列查詢": ("給到 數列 = [1，2，3，4]。給到 和 = 0。給到 甲 = 0。一直 甲 < 500 就 和 += 數列[甲 % 4]。甲 += 1。收。銳評 和。",
              "a=[1,2,3,4]\nprint(sum(a[i%4] for i in range(500)))", "const a=[1,2,3,4];let s=0;for(let i=0;i<500;i++)s+=a[i%4];console.log(s)"),
    "字典查詢": ("給到 表 = {「甲」：5}。給到 和 = 0。給到 乙 = 0。一直 乙 < 400 就 和 += 表[「甲」]。乙 += 1。收。銳評 和。",
              'a={"甲":5}; print(sum(a["甲"] for _ in range(400)))', 'const a={"甲":5};let s=0;for(let i=0;i<400;i++)s+=a["甲"];console.log(s)'),
    "排序": ("搖人 資料。銳評 資料::排序（[16，5，14，2，-2]）。",
           "print(sorted([16,5,14,2,-2]))", 'console.log("["+[16,5,14,2,-2].sort((a,b)=>a-b).join(", ")+"]")'),
    "遞迴": ("起手 加到（數） 要是 數 == 0 就 交卷 0。收。交卷 數 + 加到（數 - 1）。收。銳評 加到（50）。",
           "def f(n):\n return 0 if n==0 else n+f(n-1)\nprint(f(50))", "function f(n){return n===0?0:n+f(n-1)} console.log(f(50))"),
    "函式呼叫": ("起手 加一（數）交卷 數 + 1。收。給到 值 = 0。一直 值 < 500 就 值 = 加一（值）。收。銳評 值。",
              "def f(n): return n+1\nn=0\nwhile n<500: n=f(n)\nprint(n)", "function f(n){return n+1}let n=0;while(n<500)n=f(n);console.log(n)"),
    "迴圈": ("給到 甲 = 0。一直 甲 < 1200 就 甲 += 1。收。銳評 甲。",
           "i=0\nwhile i<1200: i+=1\nprint(i)", "let i=0;while(i<1200)i++;console.log(i)"),
    "模組載入": ("搖人 算數。銳評 算數::絕對值（-42）。", "import math\nprint(abs(-42))",
              "require('node:util'); console.log(Math.abs(-42));"),
    "整數直線": ("給到 值 = 6。銳評 值 * 7。", "x=6;print(x*7)", "let x=6;console.log(x*7)"),
}

TIME = Path("/usr/bin/time")
DARWIN = platform.system()=="Darwin"
WASM_RUN = """const fs=require("node:fs");
WebAssembly.instantiate(fs.readFileSync(process.argv[1]),{env:{print_i32:console.log}})
.then(x=>x.instance.exports.run());"""


def measure(command):
    prefix = [str(TIME),"-l" if DARWIN else "-v"] if TIME.exists() and platform.system() in ("Darwin","Linux") else []
    start=perf_counter()
    result=subprocess.run(prefix+command, cwd=ROOT, capture_output=True, text=True, timeout=15)
    elapsed=(perf_counter()-start)*1000
    if result.returncode:
        raise RuntimeError(result.stderr)
    pattern = r"(\d+)\s+maximum resident set size" if DARWIN else r"Maximum resident set size \(kbytes\):\s+(\d+)"
    found=re.search(pattern,result.stderr)
    return elapsed, (int(found[1])/(1024 if DARWIN else 1) if found else None), result.stdout


def main():
    args=argparse.ArgumentParser(description="抽象後端比較")
    args.add_argument("--repeat",type=int,default=3)
    args.add_argument("--out",type=Path)
    options=args.parse_args()
    node=which("node")
    if not node or options.repeat < 1:
        args.error("需要 Node 及正數重複次數。")
    version = subprocess.check_output([node,"--version"],text=True).strip()
    cpu = platform.processor() or platform.machine()
    if DARWIN:
        cpu=subprocess.check_output(["sysctl","-n","machdep.cpu.brand_string"],text=True).strip()
    payload={"machine":cpu,"system":platform.platform(),"python":platform.python_version(),"node":version,
             "repeats":options.repeat,"startup_ms":{},"workloads":{}}
    for kind,cmd in {"Python":[sys.executable,"-c","pass"],"Node":[node,"-e",""],
                     "抽象 CLI":[sys.executable,"-m","abstract","--version"]}.items():
        payload["startup_ms"][kind]=round(median(measure(cmd)[0] for _ in range(options.repeat)),3)
    with TemporaryDirectory() as temp:
        tmp=Path(temp)
        for title,(source,py,js) in FIXTURES.items():
            original=tmp/"程式.抽"; original.write_text(source,encoding="utf-8")
            commands={"interpreter":[sys.executable,"-m","abstract","run",str(original)],
                      "native-python":[sys.executable,"-c",py], "native-javascript":[node,"-e",js]}
            tree=analyze(parse(source)[0])
            builds={}
            for target,compile in [("vm",lambda:compile_tree(tree)),("python",lambda:transpile(tree,"python")[0]),
                                   ("javascript",lambda:transpile(tree,"javascript")[0]),("wasm",lambda:compile_wasm(tree)[0])]:
                result,times=None,[]
                try:
                    for _ in range(options.repeat):
                        start=perf_counter()
                        result=compile()
                        times.append((perf_counter()-start)*1000)
                except Diagnostic as exc:
                    if exc.code!="E4001":
                        raise
                    continue
                builds[target]=round(median(times),3)
                if target=="vm":
                    commands[target]=commands["interpreter"]+["--backend","vm"]
                else:
                    destination=tmp/("test."+{"python":"py","javascript":"cjs","wasm":"wasm"}[target])
                    if isinstance(result,bytes):
                        destination.write_bytes(result)
                    else:
                        destination.write_text(result,encoding="utf-8")
                    commands[target]=([node,"-e",WASM_RUN,str(destination)] if target=="wasm" else
                                      [sys.executable if target=="python" else node,str(destination)])
            if which("cc"):
                for optimized in (False,True):
                    label = "native-o2" if optimized else "native-o0"
                    destination = tmp/label
                    elapsed = []
                    try:
                        for _ in range(options.repeat):
                            begun = perf_counter()
                            native_build(tree,destination,optimize=optimized)
                            elapsed.append((perf_counter()-begun)*1000)
                    except Diagnostic as exc:
                        if exc.code != "E4001":
                            raise
                        break
                    builds[label] = round(median(elapsed),3)
                    commands[label] = [str(destination)]
            report={}
            expected=None
            for backend,cmd in commands.items():
                runs=[measure(cmd) for _ in range(options.repeat)]
                if backend=="interpreter":
                    expected=runs[0][2]
                if any(output!=expected for _,_,output in runs):
                    raise AssertionError(f"{title} / {backend} 輸出不一致")
                report[backend]={"wall_ms":round(median(r[0] for r in runs),3),
                                 "peak_rss_kib":round(median(r[1] for r in runs),1) if runs[0][1] is not None else None,
                                 "compile_ms":builds.get(backend)}
            payload["workloads"][title]=report
    text=json.dumps(payload,ensure_ascii=False,indent=2)+"\n"
    if options.out:
        options.out.write_text(text,encoding="utf-8")
    else:
        print(text,end="")


if __name__=="__main__":
    main()
