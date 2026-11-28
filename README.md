# 抽象 Abstract Lang

一門不太正經的正經程式語言。

一門以繁體中文為載體、文言文為骨架、簡中互聯網抽象文化為靈魂的程式語言。抽象器以 Python 3.11+ 實作，抽象世界直接執行自己的語法樹。語言核心可離線使用，MIT 授權。

Abstract Lang is an MIT-licensed programming language with interoperable Traditional Chinese, Classical Chinese, and internet-inspired dialects. It includes a reference interpreter, a bytecode VM, and a browser compiler explorer.


## 快速開始

在原始碼根目錄執行以下指令。若取得 wheel，將第一行的 . 換成 wheel 路徑即可。

    python3 -m pip install .
    abstract run examples/費氏數列.抽
    abstract fmt examples/費氏數列.抽 --dialect 文言
    abstract debug examples/階乘.抽
    abstract test examples

費氏數列輸出 55。檔案支援 .抽 和 .abs，編碼使用 UTF-8。尚未安裝時，也可在根目錄以 python3 -m abstract 執行同一組命令。

    術 費氏（數）
        若 數 <= 1 則
            交卷 數。
        終。
        歸 費氏（數 - 1） + 費氏（數 - 2）。
    收。

    銳評 費氏（10）。

上面的輸出依序只有一行 55。更多可執行來源與逐一驗證的輸出索引見 [範例](examples/README.md)。

## 抽象實驗室

實驗室以 [OpenVSCode Server](https://github.com/gitpod-io/openvscode-server) 提供瀏覽器工作台。桌面 VS Code 也可安裝同一份 VSIX。現有檔案總管、編輯器、搜尋取代、佈局操作與主題由 IDE 提供。

1. 在桌面 VS Code 執行「從 VSIX 安裝」，選擇抽象實驗室擴充套件。
2. 開啟 .抽 或 .abs，從右上方按「執行」，或在命令面板搜尋「抽象」。
3. 若想用瀏覽器，在專案根目錄執行 playground/start.sh。若沒有附帶建置檔，先執行 scripts/release.sh。開啟 http://127.0.0.1:3000/?folder=/home/workspace，預設會掛載 examples。Docker 必須啟動，並且初次建置需要下載相依項目。
4. 要使用來源除錯，請在擴充主機安裝套件並按「除錯」。OpenVSCode Server 的專案 Docker 映像會一併安裝。

手機窄螢幕使用 OpenVSCode 原生佈局，可折疊檔案總管及側欄以保留編輯區。執行透過 Web Worker 中的 Pyodide，使用同一份 Python 直譯器。除了執行與停止，也能從 IDE 啟動方言差異、語法樹、排名、驗牌、範例、文件搜尋及分享。

## 抽象聖經

- [快速入門與教學](docs/入門.md)
- [語法對照與常見問題](docs/語法.md)
- [0.1 遷移指南](docs/遷移.md)
- [精確語意](LANGUAGE_SPEC.md)與 [EBNF 文法](GRAMMAR.ebnf)
- [標準函式庫](docs/標準函式庫.md)
- [命令列、除錯與套件](docs/工具.md)
- [架構](ARCHITECTURE.md)、[安全模型](SECURITY.md)及[貢獻說明](CONTRIBUTING.md)
- [版本紀錄](CHANGELOG.md)及[實作清單](CHECKLIST.md)

## 開發

    python3 -m unittest discover -s tests -v
    python3 benchmarks/run.py
    cd vscode-extension
    npm ci
    npx playwright install chromium
    npm test

瀏覽器整合測試、發行檔重建、執行額度與相容性詳見 [貢獻說明](CONTRIBUTING.md)。


## 0.2.0 新功能

新版抽象使用「銳評」輸出、「我要驗牌」斷言、「拉完了」拋出。舊程式可用 --syntax 0.1 執行，或使用 abstract migrate 預覽遷移。靜態網站和公開輕量 Playground 可於本機建置，且保留獨立的 OpenVSCode 進階工作台。

- [安裝與靜態部署](docs/安裝.md)
- [VM、轉譯與 Wasm 支援範圍](docs/後端.md)
- [效能測試與量測方法](docs/效能.md)


## 三種方言

以下程式皆輸出「你好，世界」。不同方言可在同一來源檔混用。

| 方言 | 範例 |
| --- | --- |
| 文言 | `曰「你好，世界」。` |
| 白話 | `輸出「你好，世界」。` |
| 抽象 | `銳評「你好，世界」。` |

## 執行與編譯後端

| 後端 | 支援狀態 | 使用方式 |
| --- | --- | --- |
| Python 參考直譯器 | 完整語言規格 | `abstract run 程式.抽` |
| 堆疊 VM | 部分語法，包含閉包、固定參數函式與捕捉例外 | `abstract run 程式.抽 --backend vm` |
| Python／JavaScript 轉譯 | 可攜純量、條件、while 與頂層函式子集 | `abstract transpile 程式.抽 --target python` 或 `--target javascript` |
| WebAssembly | 實驗性直線 i32 子集 | `abstract compile 程式.抽 --target wasm -o 程式.wasm` |
| C11 原生／組合語言 | 實驗性直線 i32 子集，需本機 `cc` | `abstract compile 程式.抽 --target native -o 程式` 或 `--target assembly` |

未支援的後端功能會回報 E4001。完整支援表與範例見 [執行後端](docs/後端.md)。

## 專案架構

- `abstract/` 收錄語言核心、執行後端、CLI 與 LSP。
- `bootstrap/` 收錄抽象自製編譯器及建置驗證。
- `website/` 收錄靜態官網、Playground 和編譯器實驗室。
- `vscode-extension/` 與 `playground/` 分別提供編輯器擴充與 OpenVSCode Server。
- `tests/`、`examples/`、`benchmarks/` 收錄測試、相容性樣本與實測資料。

## 0.3.0 已知限制

Stage 1 是整數子集編譯器，Stage 2 自編譯仍受陣列語法限制。瀏覽器可比較直譯器、VM 和 Wasm；Python、JavaScript 與原生 C 可檢視來源。回放最多保留最近 180 個事件，供唯讀檢查。詳見 [發行說明](RELEASE-0.3.0.md)。
