# 抽象自舉

在倉庫根目錄執行 python3 bootstrap/build.py check。Stage 0 由參考直譯器執行 compiler.抽；字元掃描、剖析、語法樹、名稱檢查與指令生成均由該檔完成。宿主傳遞 JSON，使用既有位元碼驗證器與 VM 執行。

Stage 1 支援整數宣告、讀取綁定、負號、括號、加減乘及輸出。建置流程比對兩次產物相同，並在 VM 執行 20 個生成樣本。可使用 python3 bootstrap/build.py stage1 檔案.抽 單獨產出 JSON。語法為完整語言的子集，識別名稱範圍亦有限。

python3 bootstrap/build.py stage2 嘗試讓 Stage 1 編譯自己的來源。當前最早的阻礙是陣列字面值，命令會回報診斷並以非零狀態退出。
