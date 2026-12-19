# Idea → POC

> 把一句想法丟進來，帶走一個可以點的原型（POC）。

**想幫忙測試？** 請看 [測試者指南](docs/TESTER_GUIDE.md)，約 15 分鐘就能在自己的電腦跑起來；問題請到 [Issues](https://github.com/Luke19990919/Final-Project/issues/new/choose) 回報。

Idea → POC 是一個多 Agent 協作工具。使用者輸入一個產品想法後：
- **#0 PM Agent** 會先透過問答把需求釐清。
- **#1 研究 Agent**、**#2 UIUX Agent**、**#3 開發 Agent** 接著分工，做出一個瀏覽器裡可以實際操作的 POC。
- 最後由 #1 研究 Agent 對照驗收條件截圖驗收，沒過就退回重做。

每個重要決定都會停下來讓使用者確認，確認過的決定也可以撤回重來。

---

## 流程

```mermaid
flowchart LR
    U([使用者輸入想法]) --> PM["#0 PM Agent<br/>問答釐清需求"]
    PM --> C1{{把關 1<br/>確認需求}}
    C1 --> R["#1 研究 Agent<br/>痛點・競品・MVP 建議"]
    R --> C2{{把關 2<br/>選 MVP 功能}}
    C2 --> D["#2 UIUX Agent<br/>頁面・流程・風格"]
    D --> C3{{把關 3<br/>選視覺風格}}
    C3 --> DEV["#3 開發 Agent<br/>產生並 build POC"]
    DEV --> V["#1 驗收<br/>Playwright 截圖對照驗收條件"]
    V -- 未通過（最多 3 輪） --> DEV
    V -- 介面問題 --> D
    V -- 通過 --> C4{{把關 4<br/>試用 POC}}
    C4 --> OUT([交付：可點 POC＋報告])
```

| 階段 | Agent | 產出 |
| --- | --- | --- |
| clarify | #0 PM Agent | `IdeaBrief`：目標使用者、問題、必要功能、驗收條件 |
| research | #1 研究 Agent | `ResearchReport`：痛點（附原文出處）、競品比較、MVP 建議 |
| design | #2 UIUX Agent | `DesignSpec`：頁面、元件、使用者流程、設計 tokens |
| develop | #3 開發 Agent | `POCBuild`：React＋Vite＋Tailwind 原型，可在預覽視窗操作 |
| verify | #1 研究 Agent | `AcceptanceReport`：逐條驗收結果、截圖證據、問題歸屬 |

各階段的資料格式定義在 [`shared/schemas/`](shared/schemas/)。

## 主要功能

- **4 個把關點**：需求、MVP、風格、試用，每個都要使用者確認才往下走。
- **自動驗收與退回**：截圖驗收後，問題歸給開發就退回 #3 修正，歸給介面就退回 #2；最多 3 輪，之後交給使用者決定。同樣的問題連續兩輪沒有進展時，先改派另一方，仍沒有進展就直接交給使用者，並說明卡在哪裡。
- **功能巡檢**：每輪驗收自動點過 POC 上每個按鈕、連結與輸入框，抓出按了沒反應、出錯、連到不存在的頁面、寫著「匯出」「分析」卻只會換頁的按鈕，以及只有文字的空殼頁面，算出「可用功能 N/M」；有問題就退回修正。
- **誠實標示**：POC 做不到的功能會顯示紅框「此功能尚未實作」，不會用假頁面帶過；試用前列出可以試用、尚未實作、以模擬方式呈現的功能（硬體、推播等歸在模擬）。
- **回饋處理透明**：試用卡顯示「上次回饋的處理結果」：你說了什麼、交給誰、各 Agent 做了什麼、有沒有真的改到；同樣的要求沒做到會列在「尚未實作」。
- **撤回決策**：可以回到任一把關點重新選擇。重做前會先顯示要重跑哪些階段和預估花費；舊的產出會保留，並標示為過期。
- **即時進度**：用 SSE 推送每個 Agent 正在做什麼。
- **語音輸入**：輸入點子、回答問題（含「其他（自己輸入）」）、試用回饋都能用 🎤 說話輸入（Chrome／Edge，由瀏覽器辨識）。
- **POC 可用麥克風、相機、匯出與複製**：POC 能做出語音輸入頁與拍照頁，在預覽框內就能真的說話、拍照（拍照後的辨識結果為模擬）；匯出會真的下載 Markdown／CSV／TXT 檔，也能複製到剪貼簿；「AI 分析結果」是標示「模擬 AI」的示範回覆。陪伴、聊天類的點子會做成「AI 對話」：按住麥克風說話，文字直接進對話框，AI 的示範回覆會用瀏覽器內建語音念出來；也有「一鍵」動作（例如緊急求助，按一下就新增紀錄）。
- **下載完整成果**：交付後一鍵下載 ZIP，內含需求書、研究報告、設計規格、驗收報告與截圖、POC 原始碼，以及打開 POC 的說明。
- **預錄回放**：專案可以匯出成 `.i2p.zip` 再匯入，Demo 時不用呼叫模型也能完整展示。
- **額度保護**：所有 Agent 共用一本用量帳，依模型控管每分鐘和每日的呼叫次數；遇到限速或服務過載會自動等待重試。

## 技術架構

| 層 | 技術 |
| --- | --- |
| 前端 | React 18＋TypeScript＋Vite |
| 後端 | FastAPI＋LangGraph（流程與中斷點）＋SQLite |
| Agent | Python，透過 LiteLLM 共用層呼叫模型 |
| 模型 | Google Gemini（預設 `gemini-3.5-flash-lite`，必要時升級 `gemini-3.8-flash`） |
| 搜尋 | Tavily（台灣在地化），沒有金鑰時改用免金鑰搜尋 |
| POC 執行環境 | React＋Vite＋Tailwind 範本、沙盒 build、靜態預覽伺服器 |
| 驗收截圖 | Playwright（Chromium） |

## 快速開始

### 1. 需求

- **macOS 或 Linux**。啟動腳本是 bash，Windows 請在 [WSL](https://learn.microsoft.com/windows/wsl/install) 裡執行。
- Python ≥ 3.11、[uv](https://docs.astral.sh/uv/)（安裝：`curl -LsSf https://astral.sh/uv/install.sh | sh`）
- Node.js ≥ 18、npm
- Git（或在 GitHub 頁面按「Code → Download ZIP」下載後解壓縮）

```bash
git clone https://github.com/Luke19990919/Final-Project.git
cd Final-Project
```

### 2. 安裝

```bash
# 前端
cd frontend && npm install && cd ..

# 驗收截圖工具（Playwright + Chromium）
cd poc-runtime/screenshot && npm install && npx playwright install chromium && cd ../..

# 後端依賴：第一次執行 uv run 時會自動安裝
```

### 3. 設定金鑰

```bash
cp backend/agents/common/.env.example .env
```

編輯根目錄的 `.env`，填入：

| 變數 | 說明 |
| --- | --- |
| `GEMINI_API_KEY` | Google AI Studio 金鑰，免費額度即可 |
| `TAVILY_API_KEY` | 選填，用於研究階段的網路搜尋 |

> `.env` 已列在 `.gitignore`，**請勿 commit**。沒有金鑰也能用 `LLM_MOCK=1` 離線跑完整流程。

### 4. 啟動

一個指令就能啟動預覽伺服器、後端和前端，並匯入 3 個預錄專案：

```bash
# 只看預錄專案（不呼叫模型、不需金鑰）
./backend/demo_up.sh

# 正常模式：可以從零建立新專案（需要金鑰）
MODE=live ./backend/demo_up.sh

# 沒有金鑰：用內建模擬回應走完整流程
LLM_MOCK=1 MODE=live ./backend/demo_up.sh
```

啟動後打開 <http://localhost:5173>。看到「Demo 已就緒」才算啟動完成；第一次啟動會安裝依賴，需要多等一下。按 `Ctrl-C` 可以一起關掉。

> 如果瀏覽器顯示「This site can't be reached」，請改用 <http://127.0.0.1:5173>，兩個網址擇一能開即可。

| 服務 | 預設埠 | 調整方式 |
| --- | --- | --- |
| 前端 | 5173 | `FRONT_PORT` |
| 後端 API | 8000 | `PORT` |
| POC 預覽 | 4173 | `POC_PREVIEW_PORT` |

### 常見問題

| 狀況 | 處理方式 |
| --- | --- |
| `uv: command not found` | 還沒安裝 uv，見「需求」 |
| `permission denied: ./backend/demo_up.sh` | 改用 `bash backend/demo_up.sh` |
| 埠被占用（address already in use） | 換埠，例如 `FRONT_PORT=5180 PORT=8100 ./backend/demo_up.sh` |
| 驗收截圖失敗 | 確認做過「安裝」裡的 `npx playwright install chromium` |
| 沒有 Gemini 金鑰 | 用 `./backend/demo_up.sh` 看預錄專案，或用 `LLM_MOCK=1 MODE=live` 體驗流程 |

只啟動後端時可以用 `./backend/run.sh`，用 curl 走完整流程的範例在 `./backend/demo.sh`。

## 測試

```bash
# 在 repo 根目錄執行（預設略過較慢的端到端測試）
uv run --project backend python -m pytest

# 包含會真的 build 和截圖的慢速測試
uv run --project backend python -m pytest -m slow
```

測試預設使用模擬回應，不會消耗模型額度。

## 目錄結構

```
.
├── backend/
│   ├── app/              # FastAPI、LangGraph 流程、資料庫、預算、匯出入、事件
│   ├── agents/
│   │   ├── common/       # LiteLLM 共用層、額度帳本
│   │   ├── pm/           # #0 PM Agent
│   │   ├── research/     # #1 研究 Agent＋驗收
│   │   ├── uiux/         # #2 UIUX Agent
│   │   └── dev/          # #3 開發 Agent
│   ├── demo_bundles/     # 預錄專案（.i2p.zip）
│   ├── demo_up.sh        # 一鍵啟動
│   └── tests/
├── frontend/             # React 前端
├── poc-runtime/          # POC 範本、沙盒 build、預覽伺服器、截圖工具
├── shared/schemas/       # 各階段資料格式（Pydantic＋JSON Schema）
├── design/               # 設計 tokens、線框稿、簡報
├── docs/                 # 計畫書、API 文件、Demo 操作手冊
└── scripts/              # 錄製備用 Demo 影片
```

## 文件

| 文件 | 內容 |
| --- | --- |
| [`docs/PM_計畫書.md`](docs/PM_計畫書.md) | 專案規劃、Agent 流程圖、分工、時程、決策紀錄 |
| [`docs/TESTER_GUIDE.md`](docs/TESTER_GUIDE.md) | 給測試者：安裝、測試重點、回報方式 |
| [`docs/生產流程與技術說明.md`](docs/生產流程與技術說明.md) | 白話版：生產流程、用了哪些技術、遇到的問題；含 SRS、SAD、SDS |
| [`docs/API.md`](docs/API.md) | 後端 API 與事件格式 |
| [`docs/DEMO_RUNBOOK.md`](docs/DEMO_RUNBOOK.md) | Demo 當天操作步驟與出狀況時的處理 |
| [`poc-runtime/README.md`](poc-runtime/README.md) | POC 執行環境與元件清單 |
| [`backend/agents/common/README.md`](backend/agents/common/README.md) | 模型共用層與額度設定 |

## 安全設計

- POC 不能新增 npm 套件，只能使用範本內建的元件。
- 預覽 iframe 使用 `sandbox="allow-scripts allow-forms allow-same-origin allow-downloads"` 加 `allow="microphone; camera; clipboard-write"`：POC 放在另一個來源（埠 4173），讀不到主畫面，也不能開新視窗或導走主畫面；`allow-downloads`、`clipboard-write` 是為了讓匯出與複製能用。POC 也設有 CSP，只能連回自己的來源。
- 成果 ZIP 不含金鑰、`.env` 與資料庫，打包後會再掃描一次疑似金鑰。
- POC build 時會清空環境變數，不會帶到 API 金鑰。
- 匯出預錄專案時會掃描並排除金鑰，匯入時會擋下路徑穿越。

## 團隊分工

| 角色 | 負責範圍 |
| --- | --- |
| PM | 規劃、派工、驗收、決策紀錄 |
| 架構師 | 後端、LangGraph 流程、資料格式、Demo 工具 |
| AI 工程師 | #0 PM Agent、#1 研究 Agent 與驗收、模型共用層 |
| UIUX | #2 UIUX Agent、設計系統、簡報 |
| 前端工程師 | React 前端 |
| 開發工程師 | #3 開發 Agent、POC 執行環境 |
