# Idea → POC

把一句想法丟進來，帶走一個真的可以點的原型。

做產品最難的不是寫程式，是一開始就做對東西。很多 AI 工具會把你的想法直接變成一堆漂亮畫面，按下去才發現什麼都不能用。

Idea → POC 讓 4 個 AI Agent 分工：先問清楚、再查市場、接著設計、最後做出來，而且做完會自己驗收。每個重要決定都會停下來讓你確認。

想幫忙測試？看[測試者指南](docs/TESTER_GUIDE.md)，大約 15 分鐘就能跑起來。有問題請到 [Issues](https://github.com/Luke19990919/Final-Project/issues/new/choose) 回報。

## 安裝（5 分鐘）

### 1. 準備工具

你需要 Python 3.11 以上、[uv](https://docs.astral.sh/uv/)、Node.js 18 以上。

<details>
<summary>macOS / Linux</summary>

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Node.js 到 [nodejs.org](https://nodejs.org/) 下載 LTS 版。

</details>

<details>
<summary>Windows</summary>

啟動腳本是 bash，請先安裝 [WSL](https://learn.microsoft.com/windows/wsl/install)，之後在 WSL 裡照 macOS / Linux 的步驟做。

</details>

### 2. 下載並安裝

```bash
git clone https://github.com/Luke19990919/Final-Project.git
cd Final-Project
cd frontend && npm install && cd ..
cd poc-runtime/screenshot && npm install && npx playwright install chromium && cd ../..
```

後端套件會在第一次啟動時自動安裝。

### 3. 啟動

```bash
./backend/demo_up.sh
```

打開 <http://localhost:5173>，看到「Demo 已就緒」就能用了。按 `Ctrl-C` 全部關掉。

這個指令只能看 3 個事先做好的範例專案，不會用到 AI，所以什麼都不用申請。想用 AI 做自己的專案，要先準備一組「金鑰」。

**什麼是金鑰？** 這個工具靠 Google 的 AI（Gemini）來思考。金鑰是一串像密碼的文字，證明「這個人可以使用 Google 的 AI」。用 Google 帳號到 [Google AI Studio](https://aistudio.google.com/apikey) 按一下就能免費拿到，每天的免費次數足夠做好幾個專案。

<details>
<summary>用 AI 做自己的新專案（要先拿到免費金鑰）</summary>

```bash
cp backend/agents/common/.env.example .env
```

用文字編輯器打開資料夾裡的 `.env` 檔，把金鑰貼在 `GEMINI_API_KEY=` 後面，存檔。`TAVILY_API_KEY` 是搜尋用的，可以不填。

```bash
MODE=live ./backend/demo_up.sh
```

金鑰只存在你自己的電腦，`.env` 不會被上傳到 GitHub。請不要把金鑰貼給別人。

「競品分析」和「設計」兩步預設用比較強的模型（回答比較好，但會用掉較多額度）。想改回平常的模型：

```bash
IDEA2POC_ANALYSIS_TIER=cheap IDEA2POC_DESIGN_TIER=cheap MODE=live ./backend/demo_up.sh
```

啟動腳本預設會開「Persona 辯論／專家問卷／真人證據」（第 4～6 步）和「痛點挑選」；想關掉，啟動時加 `IDEA2POC_VALIDATION=0` 或 `IDEA2POC_PAIN_GATE=0`。

強的模型額度不夠或失敗時，那一步會自動改回平常的模型，報告裡會多一句提醒。

</details>

<details>
<summary>不想申請金鑰，只想先熟悉操作流程</summary>

```bash
LLM_MOCK=1 MODE=live ./backend/demo_up.sh
```

可以從輸入想法一路點到交付，但 AI 不會真的思考，每一步的回答都是事先寫好的假內容。適合先熟悉畫面和流程。

</details>

<details>
<summary>讓 AI 回覆用聯發科的語音念（選用）</summary>

```bash
bash poc-runtime/scripts/install_tts.sh
```

大約下載 150 MB。裝好之後，新產生的原型會用聯發科的語音念 AI 回覆，畫面會顯示「（聯發科語音）」。沒裝也能用，會改用瀏覽器的中文語音。

</details>

<details>
<summary>打不開或出錯</summary>

- **瀏覽器顯示「This site can't be reached」**：改用 <http://127.0.0.1:5173>。
- **`uv: command not found`**：還沒裝 uv，回到第 1 步。
- **`permission denied`**：改用 `bash backend/demo_up.sh`。
- **埠被占用（address already in use）**：換埠，例如 `FRONT_PORT=5180 PORT=8100 ./backend/demo_up.sh`。
- **驗收截圖失敗**：確認第 2 步的 `npx playwright install chromium` 有跑完。

</details>

## 為什麼做這個

### #1：想法講不清楚

**問題**：腦中的點子通常只有一句話。直接拿去做，做出來的東西很少是你要的。

**解法**：[#0 PM Agent](backend/agents/pm/) 一次問一題，把目標使用者、要解決的問題、必要功能和驗收條件問清楚。不想打字可以直接按麥克風用說的。

### #2：不知道值不值得做

**問題**：花時間做完才發現早就有人做了，或根本沒人需要。

**解法**：[#1 研究 Agent](backend/agents/research/) 到 PTT、App Store 和網路上找真實的抱怨和競品，附上原文出處，再建議第一版該做哪些功能。

### #3：AI 做的原型按了沒反應

**問題**：畫面很漂亮，按鈕卻是裝飾。最後要靠你一個一個點才發現。

**解法**：[#3 開發 Agent](backend/agents/dev/) 做完後，#1 研究 Agent 會用瀏覽器自動點過每個按鈕、截圖對照驗收條件。沒過就退回修，最多 3 輪。真的做不到的功能會標上紅框「此功能尚未實作」，不會用假頁面騙你。

### #4：AI 一路做到底，做歪了才發現

**問題**：全自動聽起來很方便，但方向一錯，後面全部白做。

**解法**：需求、功能、風格、試用，4 個地方都會停下來等你確認。選錯了可以回到任一步重來，重做前會先告訴你要重跑哪些階段。

### 總結

你出想法和做決定，Agent 負責問、查、設計、做和檢查。最後拿到一個可以點的原型，以及一包可以下載的完整成果。

## 參考

### 4 個 Agent

- **[#0 PM Agent](backend/agents/pm/)**：用問答把想法整理成需求書（目標使用者、問題、必要功能、驗收條件）。
- **[#1 研究 Agent](backend/agents/research/)**：找痛點和競品，建議第一版功能；最後也負責截圖驗收。
- **[#2 UIUX Agent](backend/agents/uiux/)**：規劃頁面、元件、使用流程和視覺風格。
- **[#3 開發 Agent](backend/agents/dev/)**：把設計做成 React 原型，在瀏覽器裡就能操作。

### 主要功能

- **4 個把關點**：需求、功能、風格、試用，每一步都要你按確認才往下走。
- **自動驗收**：截圖對照驗收條件。介面問題退回 #2，功能問題退回 #3；同樣的問題兩輪沒進展就換人修，還是不行就交給你決定。
- **功能巡檢**：自動點過每個按鈕、連結和輸入框，算出「可用功能 N/M」。
- **誠實標示**：試用前列出哪些可以用、哪些還沒做、哪些是模擬，以及還沒通過的驗收條件。
- **語音輸入**：回答問題、試用回饋都能用說的（Chrome / Edge）。
- **原型能用麥克風、相機、匯出、複製**：在預覽框裡就能真的說話、拍照、下載檔案。
- **撤回決策**：回到任一把關點重新選，舊的產出會保留並標成過期。
- **下載完整成果**：交付後一鍵下載 ZIP，裡面有需求書、研究報告、設計規格、驗收報告、截圖和原型原始碼。
- **預錄回放**：專案可以匯出再匯入，Demo 時不用呼叫模型也能完整展示。
- **額度保護**：所有 Agent 共用一本用量帳，快超過免費額度會自動等待，不會超支。

### 技術選用

- **[React 18](https://react.dev/) + TypeScript + [Vite 5](https://vitejs.dev/)**：前端畫面。React 生態最大；TypeScript 讓前後端的資料格式對得上；Vite 啟動快。
- **[FastAPI](https://fastapi.tiangolo.com/)（Python 3.11+）**：後端 API。Agent 都用 Python 寫，前後端共用同一種語言最省事；用 SSE 即時推送每個 Agent 在做什麼。
- **[LangGraph](https://langchain-ai.github.io/langgraph/)**：串起整個流程。流程裡有分支、退回、暫停等你確認，LangGraph 內建這些能力，重開程式也能從中斷的地方接著跑。
- **SQLite**：存專案和流程狀態。不用另外架資料庫，資料留在你自己的電腦。
- **[Pydantic](https://docs.pydantic.dev/)**：定義 Agent 之間交接的資料格式（[`shared/schemas/`](shared/schemas/)），格式不對會直接擋下來。
- **[pypdf](https://pypi.org/project/pypdf/)、[python-docx](https://python-docx.readthedocs.io/)**：使用者附 PDF、Word 檔時抽出文字給 Agent 讀（只讀有文字層的 PDF 和 .docx；掃描檔不會偷編內容，會白話告知讀不到）。
- **[LiteLLM](https://docs.litellm.ai/)**：呼叫模型的共用層。換模型只要改設定，不用改程式。
- **[Google Gemini](https://ai.google.dev/)**：預設用 `gemini-3.5-flash-lite`，需要時才升級 `gemini-3.8-flash`。免費額度夠用，而且看得懂截圖，可以拿來驗收。
- **網路搜尋**：有金鑰時用 [Tavily](https://tavily.com/) 或 Brave，沒有就用免金鑰的 [ddgs](https://pypi.org/project/ddgs/)。
- **原型範本：React + Vite + [Tailwind CSS 3](https://tailwindcss.com/) + React Router**：原型只能用範本內建的元件，不能自己加套件，所以 build 穩定又安全。
- **[Playwright](https://playwright.dev/)（Chromium）**：自動開瀏覽器點按鈕、截圖，給驗收和功能巡檢用。
- **[Breeze2-VITS](https://huggingface.co/MediaTek-Research/Breeze2-VITS-onnx)（聯發科）＋ [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx)**：把 AI 回覆念出來的台灣華語語音。產生原型時就先把回覆念成音檔，按下去馬上播；一句不到 2 秒，只用 CPU。模型卡沒有寫授權（同系列是 Apache-2.0），只用於 Demo。
- **Web Speech API**：瀏覽器內建的語音輸入（說話轉文字），也是沒安裝聯發科語音時的備用朗讀。免費、不用另外安裝。
- **[uv](https://docs.astral.sh/uv/)**：管理 Python 套件，一個指令就裝好。

### 測試

```bash
uv run --project backend python -m pytest           # 一般測試，約 5 分鐘
uv run --project backend python -m pytest -m slow   # 會真的 build 和截圖的慢速測試
```

測試都用模擬回答，不花模型額度。

### 文件

- **[測試者指南](docs/TESTER_GUIDE.md)**：給測試者：怎麼安裝、測什麼、怎麼回報。
- **[生產流程與技術說明](docs/生產流程與技術說明.md)**：白話版的完整說明，含 SRS、SAD、SDS。
- **[PM 計畫書](docs/PM_計畫書.md)**：規劃、分工、時程和每一個決策紀錄。
- **[API 文件](docs/API.md)**：後端 API 和事件格式。
- **[Demo 操作手冊](docs/DEMO_RUNBOOK.md)**：Demo 當天的步驟和出狀況時怎麼辦。
- **[POC 執行環境](poc-runtime/README.md)**：原型範本和可用元件清單。
- **[模型共用層](backend/agents/common/README.md)**：模型和額度設定。

### 安全設計

- 原型在另一個埠的沙盒框裡執行，讀不到主畫面，也不能把主畫面導走。
- 原型 build 時會清空環境變數，碰不到你的 API 金鑰。
- 下載的成果和匯出的專案都會掃描並排除金鑰、`.env` 和資料庫。

### 團隊

- **PM**：規劃、派工、驗收、決策紀錄。
- **架構師**：後端、流程、資料格式、Demo 工具。
- **AI 工程師**：#0 PM Agent、#1 研究 Agent 和驗收、模型共用層。
- **UIUX**：#2 UIUX Agent、設計系統、簡報。
- **前端工程師**：前端畫面。
- **開發工程師**：#3 開發 Agent、原型執行環境。
