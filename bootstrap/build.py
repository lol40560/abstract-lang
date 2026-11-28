"""Stage 0 宿主只負責載入、JSON 傳輸與執行已產生的位元碼。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from abstract.bytecode import Code, Instruction, verify
from abstract.diagnostics import Diagnostic, Span
from abstract.generative import programs
from abstract.runtime import Interpreter, Limits
from abstract.vm import VirtualMachine

COMPILER = Path(__file__).with_name("compiler.抽")


def stage1(source):
    output = []
    rt = Interpreter(clock=False,output=output.append,input_fn=lambda _: source,
                     limits=Limits(steps=800_000,timeout=10,collection=100_000,memory=80_000_000,output=1_000_000))
    rt.run(COMPILER.read_text(encoding="utf-8"), str(COMPILER))
    return json.loads("".join(output))


def execute(compiled,source):
    def location(offset):
        line = source.count("\n",0,offset)+1
        column = offset-source.rfind("\n",0,offset)
        return Span("<stage1>",line,column,line,column,offset,offset)
    code = Code("<stage1>",(),tuple(compiled["名稱"]),tuple(compiled["常值"]),
                tuple(Instruction(op,tuple(arg) if op=="DEF" else arg,location(pos))
                      for op,arg,pos in compiled["指令"]))
    output=[]
    VirtualMachine(clock=False,output=output.append).run_code(verify(code))
    return "".join(output)


def check():
    for case in programs(303,20):
        a,b = stage1(case.source),stage1(case.source)
        if a!=b or execute(a,case.source)!=str(case.value)+"\n":
            raise ValueError("Stage 1 位元碼或輸出不一致。")
    print("Stage 0 → Stage 1：20 個可重現樣本通過。")


def main(argv=None):
    parser=argparse.ArgumentParser(description="抽象自舉實驗")
    parser.add_argument("stage",choices=("check","stage1","stage2"))
    parser.add_argument("source",nargs="?",type=Path)
    args=parser.parse_args(argv)
    try:
        if args.stage=="check":
            check()
        elif args.stage=="stage2":
            stage1(COMPILER.read_text(encoding="utf-8"))
            print("Stage 2 候選已產生，仍需執行及固定點驗證。")
            return 1
        elif args.source:
            print(json.dumps(stage1(args.source.read_text(encoding="utf-8")),ensure_ascii=False))
        else:
            parser.error("Stage 1 需要來源檔。")
    except Diagnostic as exc:
        print(f"{args.stage}：{exc.code}，{exc.message}",file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
