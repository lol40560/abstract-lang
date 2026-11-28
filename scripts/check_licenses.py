"""列出鎖定依賴的 SPDX 資訊，並核對隨附執行環境告知。"""

from collections import Counter
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
for license in ("LICENSE","vscode-extension/media/pyodide-LICENSE.txt","vscode-extension/media/cpython-LICENSE.txt"):
    if not (ROOT/license).is_file():
        raise SystemExit("缺少授權文字 "+license)
for package in ("website","vscode-extension"):
    lock=json.loads((ROOT/package/"package-lock.json").read_text(encoding="utf-8"))
    total=Counter()
    for name,item in lock["packages"].items():
        if not name:
            continue
        license=item.get("license")
        if not license:
            print("需人工確認",package,name)
        else:
            total[license]+=1
    print(package, dict(sorted(total.items())))
