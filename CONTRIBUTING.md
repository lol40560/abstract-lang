# 貢獻指南

## 直譯器

需要 Python 3.11 以上。核心無第三方相依項。從專案根目錄執行 python3 -m unittest discover -s tests -v；再執行 python3 -m abstract test examples。測試包含每個教學範例的預期輸出、固定種子的文法探索及完整 CLI／套件流程。效能採樣可用 python3 benchmarks/run.py。

## 擴充套件

需要 Node.js 22+、npm 及 Python 3.11+。在 vscode-extension 執行 npm ci；首次測試可用 npx playwright install chromium 裝 Chromium，再執行 npm test。VSIX 可用 npm run package 重建。Node 測試以真實瀏覽器 Worker 載入同一份 Python 套件。若已啟動 playground，執行 node --test test/ide.e2e.cjs 可測試完整介面。環境變數 ABSTRACT_IDE_URL 可指定位址，預設 http://127.0.0.1:3000。

## 發行

在根目錄執行 scripts/release.sh。需有 uv。腳本建立 wheel 與 VSIX 並放在 playground/artifacts，亦保留 wheel 於 dist。擴充打包需存取 npm 套件來源。更新發行版本時請同步 pyproject.toml、abstract/__init__.py、vscode-extension/package.json 及容器啟動設定。

## 提交

將單一行為修正與其測試放在同一個變更。語意變更需更新文法與版本公告。文件、UI 文案及診斷使用繁體中文。收到可重現案例時，請保留原始碼位置、預期輸出、實際輸出和宿主版本。
