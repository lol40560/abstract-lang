# 專案維護

在倉庫根目錄使用 Python 3.11+，執行 python3 -m unittest discover -s tests -v 與 python3 -m abstract test examples。擴充以 npm ci、npm test 建置及驗證。使用 scripts/release.sh 重建 wheel 與 VSIX。維護 CHECKLIST.md，記錄仍未驗證的項目。

先在 GRAMMAR.ebnf 與 LANGUAGE_SPEC.md 更新文法語意，再改詞法、剖析或執行層。新別名以版本化登錄維護；舊別名不得悄悄改語意。抽象程式一律經過 parser 與直譯器。節點、診斷和追蹤必須保留來源位置。

使用可讀的 Python、明確診斷代碼及純資料工具介面。瀏覽器與命令列共用語言核心。維護繁體中文介面與文件。新增可執行說明時，把對應來源放進自動化範例驗證。涉及執行限制或主機能力的變更，同時更新 SECURITY.md。
