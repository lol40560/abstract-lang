# 抽象 0.3.0 發行說明

0.3.0 以 0.2.0 的既有工具鏈繼續開發。原有 0.1、0.2 語法模式及工作台維持支援。

## 完整交付

跨五個既有後端驗證共同整數語法，新增本機 C11 編譯與組合語言發行、可部署靜態網站、瀏覽器編譯器實驗室、隔離回放、虛擬 OS、原生抽象序列套件與有種子的程式生成工具。

## 範圍與下一步

Stage 1 為真正用抽象編寫的整數子集編譯器。Stage 2 自編譯目前在陣列語法失敗。下一步可先擴充 Stage 1 的陣列／字典與函式呼叫，再以自身輸出比對固定點。原生 C 與 Wasm 共用直線 i32 子集；擴充控制流前需先建立邊界與求值順序回歸案例。

瀏覽器回放是可逆向查看的有界事件紀錄。沒有恢復任意宿主副作用，亦未加入完整的火焰圖或自動化熱梗更新。風險假設與剩餘工作見 [安全模型](SECURITY.md) 與 [實作清單](CHECKLIST.md)。

## 使用與發行

- 本機編譯：abstract compile 程式.抽 --target native --optimize -o 程式
- 自舉驗證：python3 bootstrap/build.py check
- 執行回放：abstract debug 程式.抽 --replay --break 3 --reverse-continue
- 虛擬電腦：abstract run virtual-os/shell.抽
- 靜態 Explorer：以 HTTP 伺服器提供網站壓縮檔解開的目錄，再進入 /compiler/。
- GitHub Release 可使用手動建置工作流程的產物與 SHA256SUMS。PyPI 可使用已建好的 wheel 與 sdist，由具發行權限的維護者上傳。

[實測報告](docs/效能.md) · [後端支援範圍](docs/後端.md)

## 驗證結果

48 項 Python 測試在 3.11、3.12、3.13 通過。另有 20 個 Stage 1 重現樣本、3 項站點測試、3 項 Worker 測試及 1 項 Docker OpenVSCode 端對端測試。原生效能依實際執行的基準分別記錄 O0 與 O2，並將程序啟動計入壁鐘時間。
