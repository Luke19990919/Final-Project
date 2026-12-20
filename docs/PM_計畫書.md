# Idea → POC 多 Agent 協作工具｜PM 計畫書 v0.1

> 🧭 **一句話**：使用者把想法丟進來，#0 PM Agent 用一問一答把需求問清楚，再調度 #1 研究、#2 UIUX、#3 開發三隻 Agent 協作，產出一個**可點的 POC**，最後由 #1 驗收、使用者試用確認是否符合需求。
>
> 圖例：橘色＝Agent 執行、灰色六角形＝真人（使用者）把關點、斜邊框＝輸入、雙邊框＝產出、虛線框＝工具
>
> 版本：v0.1（2026-12-13，PM 起草）｜狀態：待組員回饋

---

## 0. 前提與假設（待使用者確認）

| # | 假設 | 為什麼 |
| --- | --- | --- |
| A1 | ✅ 第 4 隻 Agent 是 **#3 開發 Agent**（把設計做成可點的 POC）——使用者 2026-12-13 確認 | 原始描述在第 4 隻處中斷，已確認 |
| A2 | ✅ 期末 Demo：**2027-01-10**（使用者確認） | 時程見第 9 節 |
| A3 | POC 形式＝**前端可點原型＋假資料**（不做真後端、不做登入） | POC 是給使用者「看是否符合需求」，不是上線產品 |
| A4 | 模型走 **LiteLLM**，**改用 Google Gemini 免費額度**（2026-12-13 使用者決定：無 Anthropic 預算）；模型名稱以 AI Studio 免費額度實際可用者為準，可換 | 依成本選模型，換供應商不用改程式；免費版有速率／每日額度限制 |
| A5 | 共用 Demo 題目：**「大學生二手教科書交換平台」** | 大家的假資料、測試、Demo 都用同一題，才接得起來 |

---

## 1. 產品內的 4 隻 Agent

| Agent | 一句話職責 | 主要階段 | 產出（交接物） |
| --- | --- | --- | --- |
| 🟠 **#0 PM Agent**（對接窗口／主管） | 跟使用者一問一答釐清需求；拆解、派工、彙整；遇到把關點就暫停等使用者 | 全程 | `IdeaBrief`（需求摘要＋驗收條件） |
| 🟠 **#1 研究 Agent** | 痛點蒐集、競品分析、爬蟲；最後**驗收整個 POC** | ② 研究、⑤ 驗收 | `ResearchReport`、`AcceptanceReport` |
| 🟠 **#2 UIUX Agent** | 把需求變成使用流程、線框、視覺風格，確認介面符合使用者想法 | ③ 設計 | `DesignSpec` |
| 🟠 **#3 開發 Agent** | 把設計規格做成可點 POC＋預覽網址 | ④ 開發 | `POCBuild` |

---

## 2. #0 PM Agent（主管）— 整體流程

使用者只跟 #0 對話。#0 依階段派工給 #1／#2／#3，彙整結果；遇到灰色把關點就暫停，等使用者決定再繼續。

```mermaid
flowchart TB
  U(["使用者丟出想法"]) --> P0
  P0 -.- N["全程共用<br/>對話記憶・任務狀態・依成本選模型・預算上限"]
  subgraph S1["① 釐清需求"]
    P0["#0 一問一答<br/>目標客群・核心痛點・必要功能・限制"] --> P1["#0 產出 Idea Brief<br/>＋驗收條件"] --> H1{{"使用者：確認需求"}}
  end
  H1 --> R1
  subgraph S2["② 研究"]
    R1["#1 痛點蒐集・競品分析・爬蟲"] --> P2["#0 整理成 MVP 功能建議"] --> H2{{"使用者：選定 MVP 範圍"}}
  end
  H2 --> D1
  subgraph S3["③ 設計"]
    D1["#2 使用流程・線框・2～3 套風格"] --> H3{{"使用者：選定介面風格"}}
  end
  H3 --> E1
  subgraph S4["④ 開發"]
    E1["#3 產生可點 POC＋預覽網址"]
  end
  E1 --> V1
  subgraph S5["⑤ 驗收"]
    V1["#1 依驗收條件自動驗收"] --> H4{{"使用者：試用 POC"}}
  end
  V1 -->|介面不符，退回| D1
  V1 -->|功能不符，退回| E1
  H4 -->|要調整：回饋給 #0| P2
  H4 -->|符合需求| D(["交付：POC 連結＋需求書＋研究報告"])
  classDef agent fill:#FDEBD7,stroke:#F08A26,color:#333
  classDef human fill:#EEEEEE,stroke:#888888,color:#333
  class P0,P1,P2,R1,D1,E1,V1 agent
  class H1,H2,H3,H4 human
```

**重點**

- **4 個使用者把關點**：確認需求、選定 MVP 範圍、選定介面風格、試用 POC
- **驗收條件在第 ① 階段就定好**，寫進 Idea Brief，第 ⑤ 階段 #1 照著驗，避免「做完才發現不是要的」
- **自動退回最多 3 輪**：#1 驗收不過時，依問題歸屬退回 #2（介面）或 #3（功能）；3 輪還不過就交給使用者決定
- #0 每一輪最多問 **3 個問題**，問題要給選項，降低使用者負擔

---

## 3. #1 研究 Agent

左邊是輸入，中間是 #1 的工作，右邊是產出；虛線框是會用到的工具。

```mermaid
flowchart LR
  I1[/"Idea Brief・關鍵字"/] --> A1
  subgraph S2["② 研究"]
    A1["關鍵字展開"] --> A2["爬蟲・搜尋<br/>社群抱怨・App 評論"] --> A3["去重・分群<br/>成痛點清單"] --> A4["競品清單＋比較表"] --> A5["機會點・差異化<br/>MVP 功能建議"]
  end
  A5 --> O1[["Research Report → 給 #0、#2"]]
  I2[/"POC 預覽網址＋版本"/] --> B1
  I3[/"驗收條件・Design Spec"/] --> B1
  subgraph S5["⑤ 驗收"]
    B1["自動操作 POC<br/>走完每條流程＋截圖"] --> B2["逐條比對驗收條件"] --> B3["比對截圖 vs 設計規格"] --> B4["判定＋問題歸屬<br/>（#2 介面／#3 功能）"]
  end
  B4 --> O2[["Acceptance Report<br/>通過／未通過／無法判定"]]
  T1["websearch API・爬蟲<br/>（PTT／Dcard／App Store 評論）"] -.- A2
  T2["Playwright・VLM 看圖判讀"] -.- B1
  classDef agent fill:#FDEBD7,stroke:#F08A26,color:#333
  classDef tool fill:#FFFFFF,stroke:#999999,stroke-dasharray:4 3,color:#555
  class A1,A2,A3,A4,A5,B1,B2,B3,B4 agent
  class T1,T2 tool
```

**重點**

- 研究報告每筆痛點都要附**來源網址＋原文引述**，沒有來源的標「AI 推測」
- 競品比較表至少 3 家：功能、價格、優點、缺點、使用者抱怨
- 驗收時每條驗收條件都要有**截圖證據**，判不出來就標「無法判定」，不要硬判

---

## 4. #2 UIUX Agent

讀需求與研究報告，產出使用流程與線框，給使用者選風格，最後交出 #3 能直接照做的設計規格。

```mermaid
flowchart LR
  I1[/"Idea Brief＋MVP 範圍"/] --> A1
  I2[/"Research Report<br/>競品介面參考"/] --> A1
  subgraph S3["③ 設計"]
    A1["使用者旅程<br/>User Flow"] --> A2["頁面清單・資訊架構"] --> A3["低擬真線框"] --> A4["2～3 套視覺風格<br/>（design tokens）"] --> H1{{"使用者：選定風格"}}
    H1 --> A5["UI 規格<br/>每頁元件・狀態・文案"]
  end
  I3[/"#1 驗收問題（介面類）"/] --> A6
  subgraph S5["⑤ 退回修正"]
    A6["依問題修改規格"]
  end
  A5 --> O1[["Design Spec → 給 #3"]]
  A6 --> O1
  T1["風格預設庫・Mermaid 流程圖・HTML 線框"] -.- A3
  classDef agent fill:#FDEBD7,stroke:#F08A26,color:#333
  classDef human fill:#EEEEEE,stroke:#888888,color:#333
  classDef tool fill:#FFFFFF,stroke:#999999,stroke-dasharray:4 3,color:#555
  class A1,A2,A3,A4,A5,A6 agent
  class H1 human
  class T1 tool
```

**重點**

- 每套風格要附「為什麼適合這個客群」，給使用者選時有依據
- Design Spec 是 #3 唯一的設計依據：**頁面、元件、狀態（空白／載入／錯誤）、文案**都要寫清楚
- 每個頁面要對應到 Idea Brief 的哪個必要功能，方便 #1 驗收時回查

---

## 5. #3 開發 Agent

把設計規格做成可點、可測的 POC，每一版都有預覽網址與版本號。

```mermaid
flowchart LR
  I1[/"Design Spec"/] --> C1
  I2[/"MVP 功能＋驗收條件"/] --> C1
  subgraph S4["④ 開發"]
    C1["選 POC 模板"] --> C2["產生程式碼"] --> C3["假資料・mock API"] --> C4["自動 build<br/>錯誤自動修正"] --> C5["部署預覽＋版本號"]
  end
  I3[/"#1 驗收問題（功能類）"/] --> C6
  subgraph S5["⑤ 退回修正"]
    C6["依問題清單修改"] --> C4
  end
  C5 --> O1[["POC Build<br/>預覽網址 → 給 #1 驗收"]]
  T1["React＋Vite＋Tailwind 模板・沙盒 build・靜態預覽"] -.- C4
  classDef agent fill:#FDEBD7,stroke:#F08A26,color:#333
  classDef tool fill:#FFFFFF,stroke:#999999,stroke-dasharray:4 3,color:#555
  class C1,C2,C3,C4,C5,C6 agent
  class T1 tool
```

**重點**

- POC 只做前端＋假資料，**主流程要能從頭點到尾**
- build 失敗自動修正最多 3 次，還失敗就回報 #0，不要卡住整個流程
- 每版保留原始碼與版本號，驗收報告要對得到是哪一版

---

## 6. Agent 之間的交接物（資料契約 v0）

> 由**架構師**定稿成 `shared/schemas/`（Pydantic＋JSON Schema）。所有交接物都帶 `project_id`、`version`、`created_by`、`created_at`。

| 交接物 | 誰寫 → 誰讀 | 主要欄位 |
| --- | --- | --- |
| `IdeaBrief` | #0 → 全部 | `title`、`one_liner`、`target_users[]`、`pain_points[]`、`must_have[]`、`nice_to_have[]`、`constraints`、`acceptance_criteria[{id, description, type: functional｜visual}]`、`open_questions[]` |
| `ResearchReport` | #1 → #0、#2 | `pain_points[{summary, frequency, evidence[{url, quote, source_type: 爬蟲｜搜尋｜AI推測}]}]`、`competitors[{name, url, features, pricing, strengths, weaknesses}]`、`opportunities[]`、`mvp_suggestions[]` |
| `DesignSpec` | #2 → #3、#1 | `user_flow`（Mermaid）、`pages[{name, purpose, maps_to_feature, components[], states[], copy}]`、`style_options[]`、`chosen_style`（design tokens） |
| `POCBuild` | #3 → #1、#0 | `version`、`preview_url`、`source_path`、`features_implemented[]`、`known_limitations[]`、`build_log` |
| `AcceptanceReport` | #1 → #0、#2、#3 | `poc_version`、`results[{criterion_id, status: pass｜fail｜unknown, evidence_screenshot, owner: uiux｜dev, note}]`、`verdict`、`round` |
| `Checkpoint` | #0 ↔ 使用者 | `stage`、`question`、`options[]`、`user_decision`、`decided_at` |

---

## 7. 系統架構

```mermaid
flowchart LR
  FE["前端 Web App<br/>React＋TS＋Vite<br/>對話・進度・把關卡片・POC 預覽"] <-->|REST＋SSE| API["後端 API<br/>FastAPI"]
  API <--> ORC["調度器<br/>LangGraph<br/>（interrupt＝把關點）"]
  ORC --> A0["#0 PM"] & A1["#1 研究"] & A2["#2 UIUX"] & A3["#3 開發"]
  A0 & A1 & A2 & A3 -.-> LLM["LiteLLM<br/>依成本選模型"]
  ORC <--> DB[("資料庫<br/>Postgres／Supabase<br/>交接物・對話・任務狀態")]
  A1 -.-> T1["搜尋 API・爬蟲・Playwright"]
  A3 --> RT["POC Runtime<br/>沙盒 build＋靜態預覽"]
  RT --> FE
  classDef agent fill:#FDEBD7,stroke:#F08A26,color:#333
  classDef tool fill:#FFFFFF,stroke:#999999,stroke-dasharray:4 3,color:#555
  class A0,A1,A2,A3 agent
  class LLM,T1 tool
```

### 專案目錄（每人只改自己的資料夾）

```
Final Project/
├── docs/                 # PM：計畫書、會議紀錄、決策紀錄
├── shared/schemas/       # 架構師：交接物資料契約（唯一真相）
├── backend/
│   ├── app/              # 架構師：FastAPI、調度器、DB
│   └── agents/
│       ├── pm/           # AI 工程師：#0
│       ├── research/     # AI 工程師：#1
│       ├── uiux/         # UIUX：#2
│       └── dev/          # Dev B：#3
├── poc-runtime/          # Dev B：POC 模板、沙盒 build、預覽
├── frontend/             # Dev A：使用者介面
└── design/               # UIUX：本產品的 Design System、畫面稿
```

---

## 8. 組員分工

| 角色（session） | 負責內容 | 主要技術 | 本週（W1）交付 |
| --- | --- | --- | --- |
| 🔴 **架構師** `架構師待命任務` | 系統骨架、調度器、資料契約、DB、API 文件 | FastAPI、LangGraph、Pydantic、Postgres／SQLite | 用**假資料**從 ① 跑到 ⑤ 的骨架＋`shared/schemas`＋API 文件 |
| 🔴 **AI 工程師** `AI工程師待命工作` | #0 PM Agent、#1 研究 Agent（含驗收）、LiteLLM 設定 | LiteLLM、prompt、websearch、爬蟲、Playwright、VLM | #0 一問一答能產出合格 `IdeaBrief`；#1 研究可跑出 `ResearchReport` 初版 |
| 🟠 **UIUX** `UIUX 角色待命設定` | ①本產品介面與 Design System ②#2 UIUX Agent | Design tokens、HTML 線框、prompt | 本產品 5 個主畫面線框＋tokens；#2 的輸出範本＋3 套風格預設 |
| 🟠 **Dev A** `Dev 角色設定與 PM 分派` | 前端 Web App | React＋TS＋Vite、SSE | 對話頁＋進度時間軸＋把關卡片＋POC 預覽框（先接 mock API） |
| 🟠 **Dev B** `Dev 角色待命` | #3 開發 Agent＋POC Runtime；提供截圖工具給 #1 驗收 | React＋Vite＋Tailwind 模板、沙盒 build、Playwright | POC 模板＋「給 Design Spec → 產生可 build 的 POC → 預覽網址」跑通一次 |
| 🟡 **PM**（本 session） | 需求、排程、交接契約對齊、驗收、Demo | — | 本計畫書、每週進度追蹤、待決事項 |

### 各角色詳細任務與完成標準

**🔴 架構師**
1. 建立目錄骨架（第 7 節），backend 用 FastAPI＋LangGraph
2. 把第 6 節的交接物寫成 Pydantic model＋匯出 JSON Schema 到 `shared/schemas/`
3. LangGraph 流程圖：5 個階段節點＋4 個 interrupt 把關點＋驗收退回分支（最多 3 輪）
4. 每個 Agent 節點先回**假資料**（用 Demo 題目），讓流程能端到端跑完
5. API：建立專案、送訊息、回覆把關點、查進度（SSE 推送）、取交接物；寫成 `docs/API.md` 給 Dev A
6. DB：projects、messages、artifacts（交接物，存 JSON＋版本）、tasks、checkpoints、llm_usage
7. 定義 Agent 介面：`run(state) -> state`，讓其他人照介面替換假資料
- ✅ 完成標準：一行指令啟動後端，用 curl 從建立專案走到「交付」，每個把關點都會暫停

**🔴 AI 工程師**
1. LiteLLM 設定：模型分級（便宜／一般），記錄每次呼叫的 token 與成本
2. #0 PM Agent：一問一答釐清需求（每輪 ≤3 題、附選項），判斷「資訊夠了」就產 `IdeaBrief`，驗收條件要可被檢查
3. #1 研究：關鍵字展開 → 搜尋／爬蟲 → 痛點分群 → 競品比較表 → MVP 建議，每筆附來源
4. #1 驗收（W3）：用 Dev B 提供的截圖工具操作 POC，逐條判定並標問題歸屬
- ✅ 完成標準：Demo 題目丟進去，#0 在 5 輪內產出合格 `IdeaBrief`；#1 研究報告至少 3 個競品、每筆痛點有來源

**🟠 UIUX**
1. 本產品 Design System：顏色、字體、間距、按鈕、卡片、對話泡泡（tokens 放 `design/tokens.json`）
2. 本產品 5 個主畫面線框：首頁（丟想法）、對話頁、進度時間軸、把關決策卡、POC 預覽＋驗收報告
3. #2 UIUX Agent：定義輸出範本（user flow、頁面清單、元件、狀態、文案）、3 套風格預設（如：清爽專業／活潑年輕／溫暖生活），寫 prompt 並依架構師介面實作節點
- ✅ 完成標準：Dev A 能照畫面稿與 tokens 開工；#2 對 Demo 題目能產出 Dev B 看得懂的 `DesignSpec`

**🟠 Dev A**
1. 建 `frontend/`（React＋TS＋Vite），套用 UIUX 的 tokens
2. 頁面：首頁、對話、進度時間軸（5 階段狀態）、把關決策卡（選項按鈕）、POC 預覽（iframe）、報告檢視（研究／驗收）
3. 先用 mock API（照架構師的 `docs/API.md`），W2 再接真後端
- ✅ 完成標準：用假資料可以完整點過一次 Demo 流程

**🟠 Dev B**
1. `poc-runtime/`：React＋Vite＋Tailwind 的 POC 模板、沙盒 build、靜態預覽伺服器、版本目錄
2. #3 開發 Agent：讀 `DesignSpec` → 產生程式碼 → build → 失敗自動修（≤3 次）→ 回 `POCBuild`
3. 截圖工具：給 URL＋操作步驟，回傳每步截圖（給 #1 驗收用，和 AI 工程師對齊介面）
- ✅ 完成標準：拿一份手寫的 Demo `DesignSpec`，能自動產出可點 POC 並拿到預覽網址

---

## 9. 里程碑（Demo：2027-01-10）

| 期間 | 里程碑 | 狀態／驗收方式（PM 檢查） |
| --- | --- | --- |
| ~12/13 | **骨架＋真 Agent 程式跑通**（LLM_MOCK 下 6 節點經 API 到交付、驗收退回迴圈、撤回決策、Demo 保險） | ✅ 已完成（pytest 54 passed、slow 4 passed） |
| 12/14–12/20 | **真模型品質**：Gemini smoke → eval_w1 三題 → broken_poc → #2 三題評估 → #3 fix 評估；依結果調 prompt | 每項有評估報告（md），W1 標準達標 |
| 12/21–12/27 | **真實預錄＋第一次彩排**：架構師用真 LLM 重錄 3 題；Dev A 照 Runbook 彩排、填實測秒數 | demo_check 全綠；預錄檔標 `recorded_with=live` |
| 12/28–01/03 | **緩衝與打磨**：修彩排發現的問題、簡報定稿、錄 Demo 備用影片 | 備用影片可播放；簡報與實作一致 |
| 01/04–01/09 | **凍結**：1/6 程式凍結（只修阻擋性 bug）、1/8 最終彩排、1/9 不做大量真模型測試（保留額度） | 最終彩排一次通過 |
| **01/10** | **期末 Demo** | 照 Runbook：live 主秀＋另兩題預錄；出狀況切 replay |

## 10. 協作規則

- **只改自己的資料夾**；要動別人的東西（尤其 `shared/schemas/`），先發訊息給該負責人並副本 PM
- **介面先行**：架構師的 schema 與 API 文件是共同約定，改動要通知所有人
- **Git**：由使用者 commit（第一個 commit 與每次驗收後）；**組員 session 一律不執行 git 寫入操作**（add／commit／checkout／branch），因為大家共用同一個工作目錄
- **回報**：完成 W1 交付或遇到卡關，發訊息給 PM session（`POC 多 Agent 流程圖`），附：做了什麼、檔案路徑、怎麼跑、卡在哪
- 卡超過半天就回報，不要自己硬撐

---

## 11. 待決事項（需要使用者／真人組員決定）

- [x] 第 4 隻 Agent 確認為「開發 Agent」（A1）
- [x] 期末 Demo 確切日期：2027-01-10
- [x] LLM：Gemini 免費額度（GEMINI_API_KEY）；搜尋：Tavily；預算以等值花費控管（IDEA2POC_BUDGET_USD=3）
- [x] 資料庫：維持本機 SQLite 到 Demo（穩定優先；db.py 是唯一替換點）
- [x] Git：使用者做第一個 commit；之後由使用者在每次驗收後 commit，組員 session 不執行 git

## 12. 決策紀錄

| 日期 | 決策 | 決定者 |
| --- | --- | --- |
| 2026-12-13 | W2 繼續用 SQLite，W3 達成後再評估 Supabase（db.py 是唯一替換點） | PM（使用者可推翻） |
| 2026-12-13 | 階段 id 統一為 `clarify／research／design／develop／verify`，以 `shared/schemas` 為準 | PM |
| 2026-12-13 | 接受架構師 W1 的偏離：`mvp_suggestions` 為物件、`constraints` 為 list、DesignSpec 擴充欄位、假驗收預設退回 1 輪 | PM |
| 2026-12-13 | W1 驗收：前端（Dev A）build 通過；後端 pytest 2 passed，demo.sh 端到端走到 delivered | PM |
| 2026-12-13 | W1 驗收：UIUX（tokens、5 畫面線框、#2 Agent，範例 spec 通過 schema）；Dev B（POC runtime、#3 Agent、截圖工具，Demo 與 UIUX 範例 spec 皆 build 成功） | PM |
| 2026-12-13 | 期末 3 題：大學生二手教科書交換平台（主）、社區寵物臨時托育媒合、小型咖啡店線上點餐＋集點 | PM |
| 2026-12-13 | 產品介面以 UIUX 線框為準：時間軸放右、交接物以卡片放在對話中、POC 為獨立路由 | PM |
| 2026-12-13 | #3 build 失敗維持拋錯→調度器標 failed 可重試；生成的 POC 不得新增 npm 依賴（只用模板內套件） | PM |
| 2026-12-13 | 沙盒非容器隔離，期末 POC 可接受 | PM |
| 2026-12-13 | Checkpoint 選項加 `recommended`、`recommend_reason`、`preview`（架構師實作） | PM |
| 2026-12-13 | 「已決定卡片可修改」延到 W3（後端需支援撤回決策） | PM |
| 2026-12-13 | POC 模板加 CSP（至少 `connect-src 'self'`），禁止連外；依賴白名單已上線並經 PM 實測 | PM |
| 2026-12-13 | W1 驗收（離線）：AI 工程師 #0／#1 在 LLM_MOCK 下產出通過 schema；backend pytest 19 passed。真模型待金鑰 | PM |
| 2026-12-13 | W2 驗收：架構師（驗證、逾時、預算、選項推薦欄位、run.sh 起預覽、.gitignore）、Dev A（httpApi 串真後端、穩定性橫幅）、UIUX（設計驗收、評估題組、視覺驗收清單）、Dev B（LLM fix 流程、CSP） | PM |
| 2026-12-13 | 下一里程碑：4 隻真 Agent 在 LLM_MOCK 下經 API 跑到交付（架構師＋AI 工程師主導）；fake 模式加故障注入供前端實測 | PM |
| 2026-12-13 | 金鑰統一由 PM 向使用者追，組員不各自索取 | PM |
| 2026-12-13 | 撤回決策核可：`POST …/checkpoints/{cid}/reopen`；舊交接物標 stale 保留；撤回前提示重跑階段＋預估花費；四個把關點皆可撤回；預算用完不可撤回；先 spike LangGraph time-travel，>1h 改走備案 | PM |
| 2026-12-13 | 優先順序：真 Agent 整合測試 > 撤回決策（整合測試卡在 #2 mock 未依 brief 對齊，UIUX 優先修） | PM |
| 2026-12-13 | 泛化測試驗收（寵物、咖啡兩題可 build＋走通，dev 測試 14 passed）。元件缺口：P1＝脈絡傳遞、購物車（最小範圍）、圖片；P2＝列表列動作；日期範圍篩選、巢狀資料用變通寫法。新元件先由 Dev B 提 spec 欄位提案、UIUX 確認後才實作 | PM |
| 2026-12-13 | W3 後評估：#2 可標「custom 元件」由 #3 以 LLM 生成（受白名單＋CSP 約束），Dev B 先給可行性看法 | PM |
| 2026-12-13 | **里程碑：6 個真 Agent 節點在 LLM_MOCK 下經 API 跑到 delivered**（含真 vite build＋截圖驗收），test_e2e_real_agents.py 1 passed；backend 22 passed | PM |
| 2026-12-13 | 撤回決策 spike 通過，採 LangGraph time-travel 分叉 | 架構師 |
| 2026-12-13 | 整合測試只留一份，由架構師維護（合併 AI 工程師版本） | PM |
| 2026-12-13 | #2 mock 須依「選定的 MVP」產頁（目前 mock 模式把關 2 需全選，暫時限制） | PM |
| 2026-12-13 | W3 準備：驗收判讀加可控 stub 以測退回迴圈；可程式判定的 AC 不交給 VLM | PM |
| 2026-12-13 | 撤回決策完成並驗收（reopen-preview＋reopen；pytest 24 passed、slow 1 passed）；整合測試合併為 backend/tests/ 一份 | PM |
| 2026-12-13 | W4 Demo 保險：專案匯出／匯入（預錄 3 題）＋一鍵 Demo 啟動，架構師先交設計 | PM |
| 2026-12-13 | Demo 保險設計核可：`.i2p.zip` 含 LangGraph 快照、放 `backend/demo_bundles/` 可進 git（commit 待 Git 流程）；正式預錄用真 LLM，先以 LLM_MOCK 跑通全流程；匯入防 zip slip＋sha256；匯出不含任何機密；MODE=replay 禁止所有 LLM 呼叫 | PM |
| 2026-12-13 | E2E 測試統一由架構師在 `backend/tests/` 維護並標 slow，預設 pytest 目標 ≤30s | PM |
| 2026-12-13 | Dev A 驗收：錯誤橫幅／重試、退回 badge、預算顯示皆以真後端實測。前端不換 /full。撤回決策 UI 開工（照 API＋UIUX 線框，UIUX 補花費預覽與 blocked_reason 呈現後複查）；預留回放模式狀態 | PM |
| 2026-12-13 | 驗收：退回迴圈 3 情境（dev／uiux／3 輪升級）、Demo 保險（slow 3 passed，bundle 無金鑰）、撤回決策 UI（待 UIUX 複查）、#2 mock 依選定 MVP | PM |
| 2026-12-13 | **金鑰位置：repo 根目錄 `.env`**（`llm.py` 以 find_dotenv 讀取，已被 .gitignore 排除）；Tavily 選填 | PM |
| 2026-12-13 | 預算統一：後端執行時以 `options.budget_usd > IDEA2POC_BUDGET_USD > 5` 為唯一標準，`LLM_BUDGET_USD` 只用於單獨 CLI（架構師主導） | PM |
| 2026-12-13 | 交付後 ①～③ 仍可「修改」，只隱藏 ④；主 Demo 劇本：教科書 → … → 驗收退回 1 次 → 交付 → 修改 MVP → 重新交付；另兩題展示預錄 | PM |
| 2026-12-13 | 驗收工具擴充：做 V9（viewport＋scrollWidth）、V1（assert_visible／count），排在 Dev B P1 之後；V4 交 VLM | PM |
| 2026-12-13 | 驗收：Dev B P1／P2 元件（pytest 41 passed，全綠）、Dev A 交付後修改＋LLM_MOCK 全流程、預算統一（`.env.example` 改 `IDEA2POC_BUDGET_USD=3`）。撤回決策 UI 結案 | PM |
| 2026-12-13 | options 依品項顯示（`when`）要做；custom 元件只做階段 0（占位＋蒐集），LLM 產碼延到 Demo 後；POC 預覽 iframe 加 `sandbox="allow-scripts"`；占位頁降級時 #1 判 fail（owner=dev） | PM |
| 2026-12-13 | 預算統一驗收（後端載入根目錄 .env；budget 失敗可調高後 retry；pytest 42 passed）。架構師撰寫 `docs/DEMO_RUNBOOK.md`（前一天檢查、現場步驟、故障切換、可重現的「退回 1 次」開關） | PM |
| 2026-12-13 | Tavily 金鑰生效（PM 實測搜尋回傳結果）；ANTHROPIC_API_KEY 仍待提供 | PM |
| 2026-12-13 | 驗收：Runbook＋demo_check、eval_w1／broken_poc 腳本、options.when／custom 階段 0／截圖工具擴充、iframe sandbox（`allow-scripts allow-forms`，無 allow-same-origin）、真回放模式、簡報 11 張＋分鏡。pytest 48 passed | PM |
| 2026-12-13 | 前端功能凍結（Demo 前只修 bug）；REJECT_ONCE 須每專案只觸發一次；簡報 slide 03 依實作修正工具標示 | PM |
| 2026-12-13 | 「退回 1 次」只在專案首次試用前生效：fake 已修（測試通過）；live 的 REJECT_ONCE 待 AI 工程師改 stub＋架構師補 slow e2e，之前「修改 MVP 後重新交付」視為待驗證 | PM |
| 2026-12-13 | **改用 Gemini 免費額度**（使用者無 Anthropic 預算）：AI 工程師主導 llm.py 去供應商綁定＋429 退避／RPM 限制＋quota 錯誤類型；Dev B 的 dev/llm.py 改走共用 llm.complete；架構師改 demo_check／Runbook／預錄節流；真模型呼叫依 PM 排序以保護每日額度 | 使用者 |
| 2026-12-13 | Tavily 在地化（country=taiwan、排除中國網域、簡體字比例 >6% 過濾），用 24 次查詢驗證、未呼叫 LLM；UIUX 確認 #2 與簡報無 Claude 綁定 | PM |
| 2026-12-13 | REJECT_ONCE stub 已改為只在首次試用前生效（AI 工程師，pytest 50 passed）；待架構師補 slow e2e | PM |
| 2026-12-13 | Gemini 金鑰到位，PM 以 models.list 驗證有效（不耗生成額度）；Gemini 切換驗收（pytest 54 passed、slow 4 passed）；成本記「等值花費」以保留預算保護 | PM |
| 2026-12-13 | REJECT_ONCE 真 stub e2e 通過，Runbook 拿掉「待驗證」改註記；建議 LLM_RPM=8、併發 2、TIMEOUT_SCALE=2 | PM |
| 2026-12-13 | 真模型呼叫順序：① smoke（≤6 次）→ ② eval_w1 textbook → ③ 其餘兩題 → ④ broken_poc → UIUX 3 題評估 → Dev B fix 評估 → 架構師重錄 3 題 → Dev A 彩排；每步回報後才往下 | PM |
| 2026-12-13 | Demo 日期 2027-01-10；Git 由使用者做第一個 commit，之後使用者在驗收後 commit，組員不執行 git 寫入；commit 前 PM 檢查（226 檔、約 12 MB、.env 已排除、無真金鑰） | 使用者 |
| 2026-12-13 | 第 4 隻 Agent 確認為 #3 開發 Agent（A1 成立） | 使用者 |
| 2026-12-13 | 資料庫維持 SQLite 到 Demo，不搬 Supabase；Dev A 以真實注入驗證 rate_limit／quota 畫面 | PM |
| 2026-12-13 | Dev B：dev/llm.py 改走共用 llm.complete、fix_eval 就緒（含正向對照）。broken_poc 加第 3 個「詞彙表做不到」的缺陷以鑑別 LLM 改碼能力；合格＝3/3＋新缺陷修好＋0 回歸 | PM |
| 2026-12-13 | Gemini smoke 通過（3 次呼叫、無 429）：default＝gemini-flash-latest（實為 3.8-flash，thinking，約 23s）、cheap＝flash-lite-latest（3.5-flash-lite，約 1s）、vision 正確。⚠️ 延遲風險：#0 現場問答可能 >30s，eval_w1 textbook 一併量測並提對策 | PM |
| 2026-12-13 | 備用影片工具 `scripts/record_demo_video.py`：--strict 12/12 通過（佔位預錄），暫存改用系統 tempfile；recordings/ 不進 git | PM |
| 2026-12-13 | 第一個 commit `3004b22`（使用者）；誤含 11.8 MB 暫存影片，未推送，建議 amend 移除 | PM |
| 2026-12-13 | eval_w1 textbook（真模型）W1 通過：#0 2 輪、brief 合格、AC 9（6F/3V）；#1 競品 4（3 有出處）、痛點 60% 有證據；等值花費 $0.05。延遲：flash 單次 35～90s，lite 1～3s | PM |
| 2026-12-13 | #0 改用 lite（PM_TIER=cheap 預設），brief 品質不合格才升級 flash；#1 維持 flash，競品與 MVP 並行、限速器依模型分開計數；調 prompt 提高引述保留率；比較 default 候選延遲（≤3 次呼叫） | PM |
| 2026-12-13 | **配額（使用者查證）**：Gemini 3.5 Flash Lite RPM 15／TPM 250k／RPD 500；Gemini 3.8 Flash RPM 5／TPM 250k／**RPD 20**。暫停所有 Flash 呼叫 | 使用者 |
| 2026-12-13 | 因應：固定模型 ID（gemini-3.5-flash-lite、gemini-3.8-flash，不用 -latest 別名）；所有 Agent 預設 lite，新增 strong tier（Flash）只在驗證失敗時升級；跨程序共用配額帳本（RPM lite 12／Flash 4、RPD 500／20、Flash 保留量供 Demo、重試也計入）；Flash 不足時保留 lite 結果並警示 | PM |
| 2026-12-13 | 今日 Flash 已用 9／20（一般可用 6、保留 5），lite 19／500；重置＝台灣 16:00（太平洋午夜）。所有真呼叫須經配額帳本（含 smoke） | PM |
| 2026-12-13 | 全體升級規則：lite 帶錯誤重寫 1 次仍不過才於第 2 次重試升級 strong；截斷重試維持 lite；升級呼叫 tag 含 "escalat"；#3 fix 只在修正全失敗且 Flash 有一般額度時最後升級一次 | PM |
| 2026-12-13 | 配額帳本上線（common/quota.py、backend/data/llm_quota.db；cheap／default／vision＝gemini-3.5-flash-lite、strong＝gemini-3.8-flash；保留額度需 LLM_USE_RESERVE=1，只給 Demo 錄影／現場）。PM 驗證 --status 與 pytest 61 passed 後帳本不變。開跑：AI 工程師 ③ 三題＋④ broken_poc、Dev B fix_eval、UIUX #2 三題（皆 lite） | PM |
| 2026-12-13 | 真模型評估（lite）：#0／#1 三題 W1 全過（#1 43～81s、痛點證據 67～88%）；#2 三題 90／96／92，無升級無截斷；#3 fix 單輪 3/4、0 回歸（D3「共 N 筆」因 hook 放在 Provider 外而失敗） | PM |
| 2026-12-13 | #3 fix：prompt 加模板事實（usePage／useFiltered 只在 <Page> 子樹）；不做 #3 自我驗證（與 #1 重驗重複），fix_eval 改模擬 2 輪；合格＝2 輪內 4/4＋0 回歸；再跑 1 次（lite） | PM |
| 2026-12-13 | #2 重跑 textbook（補「我的交易」類頁面）＋petsitting（日期欄位）驗證新規則；新 textbook spec 供主 Demo 預錄 | PM |
| 2026-12-13 | broken_poc（lite 判讀）：第 1 次缺陷 4/4、owner 4/4、誤判 2（套用他條 AC 規格；選擇器失敗誤判 fail）→ 修 JUDGE prompt＋failed_targets 程式檢查；第 2 次 7/7（但未實際觸發新規則）。再跑 3 次量穩定度＋離線重放選擇器錯誤情境 | PM |
| 2026-12-13 | BRIEF prompt 補強（每個 must_have ≥1 條功能 AC、附具體測試字串、視覺 AC ≥2），只跑 #0 三題驗證，目標 AC ≥8 且不升級。錄影／預錄時其他 session 不得同時跑評估（避免 lite 排隊） | PM |
| 2026-12-13 | #2 重跑（17:05）：textbook 90→91.3（補預約清單頁，但 AC-3 退步：不能選時間地點）、petsitting 96→95（有日期欄位但無篩選）。17:07 第 2 輪遇 Gemini 503。textbook 17:05 版不得用於預錄；17:00 版為備用；約 17:45 再試一輪，仍 503 則明早離峰再跑；不手動修改模型輸出 | PM |
| 2026-12-13 | 503（服務過載）視同 429 退避重試，用盡給 error_kind=unavailable；Runbook 加「超過 2 分鐘未恢復切預錄」；codegen 支援選項「(+N元)」加價（V1 選 a） | PM |
| 2026-12-13 | #3 fix_eval 第 2 次（加模板事實後）：第 1 輪即 4/4、回歸 0、lite 1 次 13s、未升級，勝過重新產碼基準（3/4）。樣本 1 次 → 記為「可通過」非「穩定通過」；V1 完成後再跑 2 次，合格＝4 次中 ≥3 次 2 輪內 4/4 且全部 0 回歸 | PM |
| 2026-12-13 | ✅ #3 fix 穩定通過：新 prompt 3/3 次第 1 輪 4/4、0 回歸、未升級（限同一 fixture，不外推）。V1「(+N元)」加價完成。連線錯誤仍計入 fix 嘗試次數（不改邏輯），attempts 標 connection_error 以利診斷 | PM |
| 2026-12-13 | ✅ #0 BRIEF 補強：3 題 AC 8～10 條、0 升級；✅ broken_poc 穩定度：修正後 2/2 次 7/7（新增 uncovered_strings 防漏抓），重放驗證 failed_targets 兩方向正確；✅ 503／網路錯誤退避重試＋error_kind=unavailable（前後端＋Runbook 已接）。今日 lite 已用一半，其餘真模型評估暫停，只留 UIUX 重跑 2 題 | PM |
| 2026-12-13 | 追加：BRIEF 禁寫色碼；確認 .env 的 LLM_RPM=8 是否仍生效；預設 pytest 變 365s 待修回 ~60s | PM |
| 2026-12-13 | #2 17:56 重跑：textbook 連續 503（退避 5 次仍失敗）→ 12/14 早上離峰重跑；petsitting 95（H1、H8 修好，AC-1 日期篩選仍缺）→ 改程式檢查「選擇／篩選 X」須有對應 filter（0 誤判）。主 Demo 暫用 textbook 17:00 版備用 | PM |
| 2026-12-13 | BRIEF 禁色碼／字型（prompt＋validate 規則＋測試）完成。LLM_RPM=8 只作用於未列表模型，保留。pytest 365s 是在根目錄執行未套用 not slow（非 sleep），backend 內 64 passed／63s；架構師加根目錄 pytest 設定，Dev B 縮短 fix_eval_mock 測試逾時（低優先） | PM |
| 2026-12-13 | ✅ 根目錄 pytest.ini（not slow、testpaths 三處）；修正 backend/pyproject testpaths 原本漏收 agents 測試（只收 28）。根目錄與 backend 皆收 64／69（5 slow 排除），PM 實測一致 | PM |
| 2026-12-13 | ✅ fix_attempts 連線錯誤標 connection_error；test_fix_eval_mock 從 100～250s 降到約 52s（mock 單步等待 700ms、離線只跑 1 輪＋第 2 輪改單元測試；live 不變）。預設 65 passed。已 commit 36f1779、README b087558 | PM |
| 2026-12-13 | #2 18:25 重跑（使用者要求立即跑）：petsitting 94（AC-1 日期篩選 ✅，新 bug：一鍵預約重複新增）；textbook 89（預約清單頁 ✅、AC-3 仍不能選時間地點 ❌，不交 Dev B）。textbook 意外升級 Flash 1 次（遇 503 退避，帳本扣約 5 次）→ Flash 今日一般額度 0，今天禁用 Flash。改程式檢查（表單欄位、重複新增）；mock 證明不升級後再跑一輪 | PM |
| 2026-12-13 | ✅ #2 18:32 重跑（先以 mock 測試證明設上限不升級）：textbook 94（AC-3 可選時間地點 ✅、預約清單頁 ✅、7 頁可達）→ 交 Dev B build，通過即為主 Demo 預錄版；petsitting 96（日期篩選 ✅、重複新增已修）。每題 2 次 lite、Flash 0（帳本確認 Flash 仍剩 5 保留） | PM |
| 2026-12-13 | ✅ 主 Demo textbook 新版（18:32）Dev B build＋主流程全過（0 warning／0 console error）；petsitting 新版確認。V2（新書無圖示）不做。真模型評估階段結束 → 架構師排 3 題預錄重錄計畫（12/14 16:00 額度重置後，先不動用保留 Flash） | PM |
| 2026-12-13 | 重錄計畫核准：提前到 12/14 17:00（額度重置後、美西離峰）開錄，12/21–27 改為第一次彩排＋重錄備用週；估 3 題 lite 約 105～135、Flash 0～6；不預設動用保留額度（--use-reserve）；textbook 退回用 AC-2:dev（展示設定，須誠實說明）；DB 用 backend/data/record.db；新 bundle 先放 _new/ 驗收後再換；第 1 題錄完先回報再續錄 | PM |
| 2026-12-18 | 12/14 重錄未進行（session 未開）→ 改為使用者先親自用真模型實測（live、test.db、不動用保留額度），修完再錄。實測發現：vite 只綁 [::1]，`127.0.0.1:5173` 連不上、`localhost:5173` 可用 → 待修（demo_up 加 --host 127.0.0.1 或文件改 localhost），不打斷實測 | PM |
| 2026-12-18 | 使用者實測（prj_fda46e421d，語音記錄用藥）：5 分鐘出第一版、25 分鐘 3 版，lite 62／Flash 5 次（含重試）。發現：語音輸入 3 版皆未實作（麥克風是連回自己的連結），驗收卻全過（placeholder 被當成內容、按鈕只看外觀）；文案承諾做不到的功能；試用回饋被擴大成新 MVP 且退回選 MVP 重跑 | PM |
| 2026-12-18 | 分派：AI 工程師（驗收讀 input.value、點擊要驗狀態變化；#0 標示 POC 做不到的能力；回饋照字面）；UIUX（程式擋按鈕連回自己、文案不承諾做不到的行為）；Dev B（voice_input 元件，後備「模擬說出」保證可驗收，真語音視 iframe 安全影響由 PM 決定，12/22 前回報）；架構師（試用回饋分流：缺陷走 #2／#3、新功能才回選 MVP，先回報設計）。lite 額度上限 AI 30／UIUX 10／架構師 5，禁 Flash。修完由使用者重跑同一點子驗收，再錄 Demo | PM |
| 2026-12-18 | 試用回饋分流設計核准（triage：fix 走 uiux_revise／dev_fix，new_feature 回選 MVP；模糊偏 fix；頁面結構變動時 dev 改走重新 build）。對外測試：不架公開網址（額度、安全、費用），改發 GitHub＋docs/TESTER_GUIDE.md（測試者用自己的免費金鑰）＋Issue 模板「測試回饋」 | PM |
| 2026-12-18 | ✅ voice_input 後備版（模擬說出、標示「模擬」、值可驗證）。決定：預覽 iframe 不加 allow="microphone"（最小權限，Chrome 語音會把音訊送 Google）；真語音只在新分頁開預覽時嘗試，iframe／自動化／不支援時立即模擬（避免驗收 5 秒逾時）；真語音須由使用者用有麥克風的 Chrome 實測。Dev A 確認 POC 頁有「新分頁開啟」與提示 | PM |
| 2026-12-18 | ✅ 試用回饋分流 graph 側（triage_feedback：fix→uiux_revise→結構變則 dev_rebuild／否則 dev_fix；new_feature→pm_mvp；失敗退回舊路；11 測試）。✅ POC 頁「新分頁開啟」提示（含手機版溢出修正）。trial 選「要調整」後開放「修改」鈕（接受／已交付不開放）。整合後由架構師跑全套 pytest＋slow，再由使用者用同一點子實測 | PM |
| 2026-12-18 | ✅ voice_input：iframe／自動化／不支援時立即模擬，頂層＋支援才真辨識（附 Google 辨識小字）；固定示範版 voice-demo/v1 待使用者用有麥克風的 Chrome 實測。✅ 試用卡「修改」鈕（只在選「要調整」時）。待查：new_feature 後未見 select_mvp 卡；分流訊息依判斷結果區分 | PM |
| 2026-12-18 | ✅ 查明：new_feature 後會建立新的 select_mvp 並在 1 秒內顯示（Dev A 用 API 推流程才沒看到，非 bug；已加測試）。分流訊息分兩種：新功能不提撤回、修正才提撤回 | PM |
| 2026-12-18 | ✅ #2 誠實介面：程式擋按鈕連回自己、文案承諾做不到的功能（語音需 voice_input；拍照、推播一律不可），voice_input 納入詞彙；v1～v9 全抓到、舊 fixture 0 誤判；medvoice 真模型 1 輪通過（lite 10 次）。決定：#2 預設只用 lite、最多 2 次重寫、不升級 Flash（使用者實測時 #2 升級 Flash 單次 353 秒）；改在 agent.py 預設值 | PM |
| 2026-12-18 | ✅ #2 預設只用 lite（3 次、不升級，UIUX_ALLOW_ESCALATE=1 才升級），3 次失敗給可重試的清楚錯誤；JSON 語法本地修補不佔重寫；voice_input 頁必須在導覽列。✅ 實測 Cursor 3.35.4 開資料夾即自動執行 folderOpen 任務（task.allowAutomaticTasks 預設 on）；待使用者在團隊閒置時重開 Cursor 做最終確認 | PM |
| 2026-12-18 | ✅ 驗收修正：只看 input.value、移除計畫自填預期值、點擊後無變化判 fail、提到按鈕卻沒點自動補點、頁面不存在判 fail；v6 AC-1／AC-8 改判 fail(dev)，broken_poc 真跑 7/7。✅ brief 以關鍵字標「POC 以模擬方式呈現」（constraints）。✅ triage（lite，quote 必為原話，5/5）；mvp 新項目須附原話、最多 2 項。lite 28 次、Flash 0。✅ 使用者實測真語音可在頂層 Chrome 辨識 | PM |
| 2026-12-18 | voice_input 改為：填入「最後聚焦的合格欄位」（同 form 的文字欄位／textarea，排除日期、選單等；無則用預設 target），事先顯示「語音將填入：X」並外框標示；input 取代、textarea 換行接續；填完自動移到下一個空白合格欄位；模擬模式同規則（使用者確認規格，Dev B 實作） | PM |
| 2026-12-18 | ✅ 整合驗收（全程 mock）：預設 pytest 117 passed（PM 複跑）、slow 6 passed；真 triage 模組 e2e 的 fix／new_feature 兩路徑皆正確。✅ voice_input 填寫規則（PM 自動測試逐條確認；點不可填欄位時沿用最後合格欄位，避免覆蓋，保留）。待：使用者以真模型用同一點子重測 fix 路徑；commit | PM |
| 2026-12-18 | ✅ Cursor 重開實測：6 個 session 同時自動叫回。commit 6b169f5（57 檔）。使用者第二次實測開始（test2.db）。新需求（Dev A）：首頁點子框、composer、試用回饋框加麥克風（Web Speech，不支援則隱藏）；PM 每題加「其他（自己輸入）」含麥克風。實作於複本，使用者測完才套回 frontend/（避免 HMR 干擾） | PM |
| 2026-12-18 | ✅ 前端語音輸入（Dev A，已套回）：首頁點子框、composer、試用回饋框麥克風（continuous、接在原文後、不支援則隱藏、首次顯示 Google 辨識說明）；PM 每題「其他（自己輸入）」。PM 用使用者專案頁實看確認（3 題各有「其他」、composer 麥克風、無錯誤）。Dev A 無殘留程序 | PM |
| 2026-12-18 | commit 822277d（前端語音輸入＋「其他」自填、TESTER_GUIDE／README 補麥克風說明）已推送。使用者第二次實測只看了新介面（2 個咖啡店專案停在第 1 輪提問，各用 lite 1 次），尚未用真模型走完 fix 路徑；系統已關。下次待辦：用藥點子完整重測 → 架構師重錄 3 個 Demo bundle | PM |
| 2026-12-19 | ✅ 驗收 Dev B《生產流程與技術說明》（使用者直接在 Dev B session 要求：全專案生產流程、技術、問題的白話 markdown，含 SRS／SAD／SDS）。PM 對照程式碼修正 32 處（前端無 Tailwind、CSP、PM 每輪 3 題最多 4 輪、MVP 把關點、triage 修正／新功能路由、3 套風格、API 清單、預算等），補 5.6 全專案問題，移到 docs/ 並連到 README。⚠️ 12/19 第二次用藥實測（test3.db prj_de182278a6，lite 67／Flash 0）：驗收如實 fail、triage 正確判 fix，但 dev 修正 6 輪仍未過，待分析 | PM |
| 2026-12-19 | 🔍 用藥第二次實測 6 輪未過的原因：①詞彙缺口（無拍照元件、語音無重講、navbar 無返回鍵／標題），lite patch 補不出，且 v6 patch 改壞共用 VoiceInput（填完 notify＋導到 /medicines）②AC 含規格沒有的固定文案 ③驗收選取器用規格 label「按住說話」，畫面是「模擬說出」→逾時；AC-5 選取器語法錯；每輪計畫不同 ④設計缺漏判 owner=dev ⑤v5 dev_rebuild 洗掉前面 patch。派工：Dev B photo_capture＋voice_input 名稱／重講＋navbar＋patch 禁改 src/lib；AI 工程師 DOM 探測選取器、計畫沿用、owner 規則、AC 寫法；UIUX AC 覆蓋檢查＋新詞彙；架構師 deliverable.zip API；Dev A 交付後下載按鈕。待使用者決定：預覽框是否開放真麥克風／相機 | PM |
| 2026-12-19 | 🔁 使用者決定：POC 預覽框也開放真麥克風／相機（取代 12/18「iframe 不給 allow=microphone」的 PM 決定）。Dev A：iframe 加 allow="microphone; camera"，實測是否需 allow-same-origin（4173 與 5173 不同來源），其他 sandbox 權限不放寬；Dev B：元件改依 permissionsPolicy 判斷，自動化環境仍立即模擬，拒絕／無裝置退回模擬並提示 | 使用者 |
| 2026-12-19 | ✅ 成果包 ZIP（架構師 GET /api/projects/{pid}/deliverable.zip：README、需求書、研究報告、驗收報告＋截圖、設計規格、poc 原始碼＋dist；有 POC 即可下載；掃描疑似金鑰）PM 用真實用藥專案打包、ditto 解壓、照 README 開 POC 驗證通過；PM 把截圖檔名改成帶驗收編號。✅ Dev A：交付橫幅「下載完整成果（ZIP）」＋交接物抽屜次要按鈕；預覽 iframe 改 sandbox="allow-scripts allow-forms allow-same-origin" allow="microphone; camera"（不加 allow-same-origin 時 getUserMedia 報 Invalid security origin；預覽 4173 與前端不同來源，iframe 讀 parent 仍為 SecurityError；代價：同一 4173 下各 POC 的 localStorage 互通，POC 不放敏感資料）。PM 以 fake media 驗證通過。待：Dev B、AI 工程師、UIUX | PM |
| 2026-12-19 | ✅ UIUX：AC 覆蓋檢查（按鈕 label 一字不差、帶入值須由元件填入、placeholder 不算、做不到用 custom 標缺口），真實 spec 抓到 AC-2／AC-3；待補頁面位置與 navbar back／title。✅ Dev B：VoiceInput 重寫（按鈕名稱＝label、retry／success_text、不導頁、permissionsPolicy??featurePolicy）、PhotoCapture（相機即時畫面→選檔→自動化模擬；fills 帶入並可導頁）、navbar back／title、fixer 只准改 src/generated/**、dev_rebuild 遺失修正記入 fix_lost。PM 驗收：26 passed＋截圖。待：AI 工程師；之後架構師整合全套 | PM |
| 2026-12-19 | ⏸ 使用者要求停止作業並關閉系統。UIUX 已在安全點停下（新元件已入詞彙表＋拍照／導覽列返回鍵／頁面位置／success_text 檢查；uiux tests 42 passed，PM 複跑確認；尚未通知 Dev B）。架構師整合全套暫緩。AI 工程師停止中、待回報。Dev B 下午起的 8000／5173／4173 已依使用者要求關閉 | PM |
| 2026-12-19 | ⏸ AI 工程師在安全點停下：research/locators.py（規劃前以 controls 探測實際畫面、執行前修正選取器語法、找不到元素時試候選選取器）、計畫沿用（AC 與頁面不變就不重新規劃）、research/ownership.py（規格沒有→uiux，有但沒作用→dev，placeholder 不算）、#0 AC 規則（自創介面元素要求修正，lite 一次）。離線重放 test3 v6：選取器全修正、AC-3／AC-6→uiux；broken_poc 35/35 無假通過。PM 複跑預設 pytest：151 passed、7 deselected。全員停止；本輪未 commit。待：AI 工程師↔UIUX 對齊、真模型 1～2 次 lite 驗證規劃器（需核准）、架構師整合、使用者重測 | PM |
| 2026-12-19 | ⚠️ 使用者誤在 Dev B 分頁說「繼續然後再commit and push」，Dev B 提交並推送 eb24099（53 檔＝當時全部改動）。PM 檢查：檔案與 17:00 驗收（151 passed）一致、無敏感檔、內容金鑰掃描 0、前端 tsc／build 通過，不需 revert。修正：文件落後（預覽框麥克風／相機、拍照元件、ZIP、patch 只限 src/generated）→ 更新 README、TESTER_GUIDE、生產流程文件；停止追蹤 frontend/tsconfig.tsbuildinfo。Cursor 一開就停在 Dev B 分頁：6 個任務都 reveal=always、平行啟動，最後一個搶到畫面 → 改成只有 PM reveal=always＋focus，其他 silent，PM 最後啟動（.vscode/tasks.json，本機）。恢復作業：架構師跑整合 | PM |
| 2026-12-19 | ✅ 整合通過（架構師）：預設 151 passed、slow 7 passed；slow 曾因 mock 字串不一致（UIUX「我的交易」vs PM「我的交換」）全卡在 #2，UIUX 改 mock 資料，檢查未放寬。e2e：ZIP 解壓可開 POC、console 0、iframe 屬性一致、mock 驗收 3.5 秒。今日額度（太平洋日）lite 17、Flash 0。使用者第三次真模型重測開始：MODE=live、test4.db；全員暫停真模型與程式修改。待 commit：UIUX demo_llm_output.json | PM |
| 2026-12-19 | 🔍 第三次實測（test4.db prj_a7a41c5c15，瀏覽器擴充功能點子，非用藥）：4 分鐘到交付，lite 33／Flash 0，ZIP 下載成功；探測 8 頁、計畫沿用正常運作。但 3 輪驗收同樣 AC-3／4／8 fail(dev)，PM 實測 v3：①AC-3 POC 正常，是選取器修正把 role=link[name*=人工智慧發展迅速] 降成 role=link，點到第一個連結（logo→首頁）②AC-8 POC 正常（連結可導到 /analysis），是 testid 在外層 div、點擊落在空白處 ③AC-4 假資料兩張卡都標「科技」，AC「只顯示一張」不可能成立，應歸 uiux，且計畫漏了「新增標籤」步驟。計畫沿用把錯誤選取器鎖了 3 輪，dev 修正白做。語音／相機本次未測（點子不含） | PM |
| 2026-12-19 | 派工（使用者核准 4 項）：AI 工程師（選取器修正不可丟目標、只沿用 pass 的計畫、步驟涵蓋 AC 全部動作、資料矛盾判 uiux、test4 v3 回歸）；Dev B（shot.mjs 點擊落到內層可互動元素）；UIUX（假資料須能讓 AC 成立）。另發現：使用者最近兩個真實專案有 13 頁「只有文字和換頁按鈕」（匯出、AI 生成標籤、右鍵分析、拍照等），vocabulary_gaps 卻 0 筆——做不到的功能被默默做成假頁面。品質加強方案待使用者決定 | PM |
| 2026-12-19 | 🚀 使用者核准「POC 品質加強」5 項，目標 12/22：①功能巡檢（Dev B 工具逐一操作每個元素，outcome＝works／no_effect／error／dead_link／nav_only_action；AI 工程師接進驗收，以 SMOKE-n 條目，no_effect／error／dead_link→dev，nav_only_action 且規格無動作元件→uiux）②新元件 export_download、ai_result、tag_editor、copy_button（Dev B；UIUX 加詞彙）③禁止假頁面（UIUX：動作頁須有動作元件，承諾動作的按鈕不可只換頁，做不到用 custom，Dev B 顯示「此功能尚未實作」）④試用畫面列出可用／未實作／模擬功能與可用率（架構師資料、Dev A 畫面、ZIP README）⑤PM 收斂範圍（AI 工程師：前端做不到的列為模擬或加分）。Dev A 另評估 iframe allow-downloads／clipboard-write。架構師最後整合 | 使用者 |
| 2026-12-19 | ✅ Dev A：預覽 iframe 改為 sandbox="allow-scripts allow-forms allow-same-origin allow-downloads" allow="microphone; camera; clipboard-write"（實測：沒有 allow-downloads 時 blob／data: 下載被擋；沒有 clipboard-write 時 clipboard.writeText 會 NotAllowedError）。仍不加 allow-popups／allow-top-navigation。代價：POC 可觸發下載（使用者點擊時），README／文件之後要同步 | PM |
| 2026-12-19 | ✅ 架構師第 4 項後端：trial checkpoint.context.trial_notes（新 schema TrialNotes，extra=forbid：usable／not_implemented／simulated 清單＋smoke 可用率），來源為 features_implemented、vocabulary_gaps、SMOKE-n、brief 模擬行、voice／photo／ai_result 元件；ZIP README 加「試用前請知道」。contracts 放行 SMOKE-*。fake 開關只在 app/fakes。PM 複跑 6 passed | PM |
| 2026-12-19 | ✅ Dev A 第 4 項畫面：試用卡顯示可用率進度條、尚未實作（紅，附原因標籤）、模擬呈現（藍）、可以試用（綠），超過 4 項收合，390px 不溢出；驗收報告 SMOKE 條目顯示「巡檢：<控制項>」。PM 看截圖驗收。發現 pm/simulated.py 與 fakes/pm.py 的拍照說明仍寫「不會開啟相機」，與 photo_capture 不符 → AI 工程師、架構師修正 | PM |
| 2026-12-19 | ✅ UIUX「假資料要讓 AC 成立」（_ac_data_problems＋prompt 第 18 條）：搜尋／篩選後只顯示 Y 但他筆也命中、新增前值已存在、共 N 筆算不出 → 要求改資料。test4 規格抓到 AC-4 兩條，t4_fixed 0 問題，好 spec 0 誤判；另修 PM mock AC-2 誤判與舊篩選檢查誤判。PM 複跑 uiux 48 passed。預設 pytest 有 2 failed 在 dev/test_generalization，原因是 Dev B 20:06 進行中的 tools_design_spec.json（custom 缺口），已提醒他收尾處理 | PM |
| 2026-12-19 | ✅ AI 工程師 test4 四項修正（locators／coverage 新檔／ownership／acceptance）：選取器修正保留目標（name*=→name=，保留 testid 範圍，修不了判 unknown，不退回泛用選取器）；計畫只沿用 pass 的 AC；AC 動作涵蓋檢查（漏步驟就重規劃，仍漏不判 pass、VLM fail(dev) 改 unknown）；假資料矛盾判 uiux。回歸：test4 v3 AC-3、AC-8 pass，AC-4 uiux 並偵測漏步驟；broken_poc 35/35；test3 AC-2／3／6 判 uiux。PM 複跑：test_ai_agents 通過，全套 184 passed／2 failed（UIUX 進行中，重跑 23 passed） | PM |
| 2026-12-19 | ✅ Dev B 品質加強 A／B／C：巡檢 audit.mjs＋pocrt/audit.py（outcome works／no_effect／error／dead_link／nav_only_action／skipped，頁面 issues 代碼，60 秒／80 元素上限，好 fixtures 0 問題）；新元件 export_download、copy_button、ai_result（固定標示模擬 AI）、tag_editor（收藏用 row_actions set_field）；custom 占位改紅框「此功能尚未實作」。PM 複跑 24 passed，看截圖；PM 用 CLI 跑 test4 v3 得 37/50，抓到 13 個 nav_only_action（Dev B 報 32/49，輸入模式不同，請對齊）。追加小修：導覽式連結（前往 X）導到假頁面改記目的頁 fake_feature_page 一次，避免試用卡重複列 | PM |
| 2026-12-19 | ✅ Dev B 巡檢去重：導覽式連結導到假頁面改為連結 works、目的頁記一次 fake_feature_page，頂層 fake_feature_pages；只有承諾動作的按鈕記 nav_only_action。PM 複跑 test_audit 9 passed，並以暫時的靜態伺服器重跑 test4 v3（spec 模式）：45/50，假頁面 /analysis /popup /export /auto-tag。驗收用 spec 模式（README 已寫）。系統已於 20:35 依使用者指示關閉 | PM |
| 2026-12-19 | ✅ UIUX 禁止假頁面（_fake_page_problems、_ac_action_problems，prompt 第 19 條）＋新元件進詞彙表（export_download／copy_button／ai_result／tag_editor 的寫法檢查與覆蓋檢查）。test4 抓到 4 頁＋2 假按鈕＋AC-4 缺 tag_editor；test3 抓到 2 頁＋假匯出鈕；好 spec 0 誤判。PM 複跑 uiux 63 passed。更正：PM 先前說「13 頁假頁面」是粗略規則且算錯（實為 11 頁，含首頁、詳情等非動作頁），真正承諾動作卻做不到的是 t4 4 頁＋med3 2 頁。slow real_agents_e2e 1 failed（SMOKE 條目）→ 轉 AI 工程師；tag_editor 接搜尋 → Dev B | PM |
| 2026-12-19 | ✅ Dev B：tag_editor 改用 useFiltered（同頁搜尋／篩選可篩、標籤陣列可被搜尋）；巡檢兩個誤報修正（navbar 品牌連結、舊版無 aria-pressed 的「全部」鈕），並修真 bug（欄位檢查後未清空搜尋框造成後續誤判 error）。test4 v3 46/50。PM 複跑 20 passed；Dev B 報全量 206 passed。UIUX prompt 已同步（64 passed） | PM |
| 2026-12-19 | ✅ AI 工程師：research/smoke.py（每輪驗收跑巡檢，SMOKE-n 含 works 以算 N/M；no_effect／error／dead_link→dev，nav_only_action 與 fake_page 依規格是否有對應元件判 dev／uiux；options.smoke=false 可關）；pm/scope.py（右鍵選單／擴充功能、推播、硬體、真登入、地圖等列 [範圍] 問題，MVP 選項改不推薦並標加分，simulated 新增 3 項）；simulated 拍照／語音文字更新。好 POC／brief 0 誤報；test4 46/50、test3 36/39。報預設 205、slow 213 全過。PM 複跑 test_ai_agents 通過，帳本今日 lite 51 次、最後 19:54:44（皆使用者實測）。發現 Reports.tsx 會把幾十條 SMOKE 與 AC 混列 → Dev A 分區收合。交架構師最後整合（6 項檢查） | PM |
| 2026-12-19 | ✅ Dev A 驗收報告分區：需求 AC 在上（頂部數字只算需求 AC，修正原本把 SMOKE 一起算的問題），下方「功能巡檢：可用功能 N/M」（N＝works，M＝SMOKE 扣掉 fake_page），有問題的、空殼頁面排前，works 收合。PM 看截圖並跑 tsc 通過，已轉告架構師整合時確認三處 N/M 一致 | PM |
| 2026-12-19 | ✅ 架構師最後整合：預設 206 passed、slow 7 passed（PM 也自己跑預設全套 206 passed）；教科書 mock e2e 巡檢 31/31、只跑 1 輪；注入問題的情境路由正確（fake_page→uiux、no_effect→dev，滿 3 輪進 trial），trial_notes 不重複；README 通過數只算 AC；巡檢每輪約 12 秒、內部上限 60 秒，不會逼近 verify timeout；瀏覽器確認試用卡、報告、ZIP 三處 N/M 一致。PM 看截圖後追加兩個小修：報告頂部整體判定（含巡檢）跟 AC 計數看起來矛盾 → Dev A 加說明；fakes 語音文字對齊 simulated.py → 架構師 | PM |
| 2026-12-19 | ✅ 架構師小修：fakes／trial_notes 的語音、拍照說明與 simulated.py 一致；README 和驗收報告.md 的結論旁加說明（需求條件 x/y 通過、巡檢 n 項有問題，兩者一起決定結論）。PM 複跑 11 passed。剩 Dev A 報告頂部說明 | PM |
| 2026-12-19 | 📝 使用者授權：Dev A 回報並驗收後 commit＋push。PM 先做 commit 前檢查（59 個改動，沒有 .env／.db／金鑰／.team／.vscode，內容掃描 0），並更新文件：README（功能巡檢、誠實標示、匯出／複製、iframe 權限）、TESTER_GUIDE（已知限制、想知道的事）、生產流程與技術說明（3.3、5.6 兩列、第 6 章、FR-27～30、7.7 測試 206 項、8.7 決策、9.4 元件、新增 9.5c 功能元件、9.6 點擊落到內層、新增 9.6b 功能巡檢、API 補 deliverable.zip、9.8、9.9） | PM |
| 2026-12-19 | ✅ Dev A 報告頂部整體判定說明（判定與需求 AC 不一致且原因是巡檢時加一行白話說明）驗收通過。commit 前重跑預設全套 206 passed、tsc／vite build 通過、62 檔無敏感檔、金鑰掃描 0 → commit b00f9f3 並 push（使用者授權）。下一步：使用者用真模型重測（建議用藥點子，可同時測預覽框麥克風／相機與品質加強） | PM |
| 2026-12-19 | 🔍 第四次實測（test5.db prj_145f3f7bde，獨居長輩 AI 陪伴）：lite 120（research 89）／Flash 0，使用者回饋 3 次、驗收 12 輪，還沒交付。✅ PM 範圍收斂有效（智慧手環標加分不推薦，模擬說明有列）；使用者確認預覽框內真語音辨識成功。❌ ①brief 必要功能變成元件名稱（語音輸入／AI 結果／匯出下載／表單），頁名「AI 結果頁」「表單頁」，核心的「AI 陪伴對話」被拆成兩個不相連的頁面（疑似今天 PM prompt 加入元件清單所致）②缺能力：語音填進 AI 輸入框、AI 回覆朗讀（TTS）；trial「尚未實作」0 項，回饋空轉；v7 dev 自寫 AiVoiceOutput，之後版本遺失；第 3 次回饋「麥克風不見了」③每一回合都是 AC-3（ai_result 空輸入擋住，共用元件 dev 改不了）、AC-4（緊急求助做成必填表單，應歸 uiux）、AC-6（填值後變空，待查）一直 fail(dev)，dev 修 11 次都報 ok ④巡檢誤報：返回鈕（history back）在直接開頁時判 dead_link ⑤trial 把模擬的智慧手環列為「可以試用」 | PM |
| 2026-12-19 | 派工（使用者核准 4 項，目標 12/21 彩排前；系統已關）：Dev B（ai_result 加 voice 麥克風直填／speak 朗讀（speechSynthesis）／chat 模式，空輸入用範例；一鍵動作寫法；巡檢 history back 誤報；查 AC-6 欄位變空）；AI 工程師（必要功能用使用者語言、不准用元件名稱，核心價值要成為必要功能；共用元件行為或規格結構造成的失敗判 uiux，並標「修正無效」；驗收用量分析與節省；認得 AI 對話）；UIUX（陪伴／聊天要用 ai_result＋voice／speak，不拆頁；一鍵動作不能卡必填欄位；修改要有效，否則加 custom；revise 也要跑覆蓋檢查）；架構師（硬體／模擬類不列「可以試用」；trial 卡加「上次回饋的處理結果」，Dev A 做畫面；重複要求或修改後規格沒變列「尚未實作」；route_verify 沒有進展就先改派、再交給使用者） | 使用者 |
| 2026-12-19 | ✅ Dev B test5 四項：ai_result 加 voice（共用 useRecognizer）、speak（speechSynthesis 朗讀、重新播放／停止、window.__spoken 讓驗收看得到）、mode:"chat"，空輸入用範例；新增 action_button（一鍵建立紀錄＋提示）；巡檢返回鍵改為先從首頁進入；AC-6 根因：電話欄 type=tel 不被 VoiceInput 認得，電話麥克風退回填姓名欄（已修：認 tel／email／url／number，多個麥克風各填各的）。PM 複跑 41 passed、看截圖。PM 決定：patch 護欄加「AC 引號字串與規格文案不可被改」（v9 dev 改掉按鈕文案）；麥克風「按住說話」要支援按住，或讓文字跟行為一致 → Dev B | PM |
| 2026-12-19 | ✅ 架構師 test5 三項：①trial_notes 把硬體／推播／擴充功能等機制，或 MVP 標「加分：做不到」的功能改列模擬 ②state.feedback_log（原話、分流、各 Agent 步驟，UIUX 規格沒變記 changed=false、dev 沒 patch 記「修正沒有套用」），trial_notes 加 feedback 區塊與 unmet_request ③沒有進展偵測：同一組失敗連續兩輪且修正有套用（或 ineffective_fixes）→ 改派一次，仍沒進展就進 trial 並說明；修正沒套用不算沒進展。PM 複跑 39 passed；決定提早停止維持現狀（MAX_ROUNDS 3） | PM |
| 2026-12-19 | ✅ Dev A 試用卡：「上次回饋的處理結果」（原話可收合、PM 判斷與交給誰、各步驟已套用或沒有改到東西，沒改到時加紅字警示、重複要求的提示）、unmet_request 紅框排最前面、mvp_flag／mechanism 放模擬區、no_progress 紅框列出卡住的 AC。PM 看截圖、tsc 通過 | PM |
| 2026-12-19 | ✅ Dev B：文案護欄（fixer check_copy_preserved：規格文案與驗收引號字串修正後不得刪改，違反就整個 patch 拒絕並把原因回饋給下一次嘗試，記 fix_rejections）；麥克風支援按住說話／點一下切換（模擬模式維持點一下填入）。PM 複跑 38 passed；Dev B 報全量 234 passed | PM |
| 2026-12-19 | ✅ UIUX test5：AI 對話須同一個 ai_result（voice＋speak，可 chat），不可拆頁；一鍵 AC 不可卡必填表單（建議 action_button）、AC 要新增的資料不可預先存在；revise 有回饋時，相關頁面前後相同就退回；AC 輸入值不可寫進說明文字。PM 複跑 78 passed。✅ AI 工程師 test5：BRIEF／MVP prompt 改用使用者說法，新增 [功能名] 檢查（元件名、元件頁名、核心沒成為功能、AI 對話被拆）；共用元件訊息、一鍵 vs 必填判 uiux；AC-6 根因是說明文字預先含「王大明」，改成比對出現次數；ineffective_fixes；判讀快取（估計省約 43 次，約驗收的 54%）。PM 複跑通過，帳本無新呼叫。PM 決定：規則 b 維持（失敗的 AC 每輪重新規劃，test4 教訓）。交架構師整合 | PM |
| 2026-12-19 | Dev B 新增 ai_result voice.auto_send（講完直接送出，預設關閉）；UIUX 同步：AC 寫「點麥克風後就顯示 AI 回覆」時要設 auto_send:true（79 passed）。已通知架構師把它納入整合，整合期間其他人凍結程式碼 | PM |
| 2026-12-19 | ✅ test5 修正批整合（架構師）：預設 239 passed、slow 7 passed 連跑 3 次都穩定；教科書 mock e2e 照舊通過；沒有進展情境：ineffective → 改派 uiux → 第 3 輪進 trial（no_progress），混合歸屬第 2 輪就直接進 trial；fake_hardware 的智慧手環、推播列在模擬區；文案護欄沒有擋到 mock 修正。PM 自己跑預設全套 239 passed、tsc 通過。待真模型觀察：判讀快取、文案護欄、PM 功能名重寫 | PM |
| 2026-12-19 | ✅ 使用者授權 commit＋push：文件同步（README、TESTER_GUIDE、生產流程與技術說明：5.6 第四次實測列、FR-31～34、8.7 文案護欄與判讀快取、9.5 手勢與欄位、9.5c AI 對話與 action_button、9.9），52 檔無敏感檔、金鑰掃描 0 → e408f9d。啟動第五次實測（MODE=live，test6.db），全員暫停 | PM |
| 2026-12-19 | 🔍 第五次實測（test6.db prj_0cc1abfc6f，瀏覽器擴充功能：選取文字 AI 查詢翻譯＋紀錄）：專案在開發階段 failed。✅ 必要功能改用使用者說法（「用AI查詢選取文字並翻譯」「手動分類與加標籤筆記」「檢視歷史查詢紀錄列表」），擴充功能／AI 都標了模擬。❌ ①codegen 當機：codegen.py:142 篩選選項用 set 收集欄位值，tags 是陣列 → unhashable list；使用者按了 16 次重試（dev build 不呼叫模型，沒有耗額度）②UIUX 自我檢查連 2 次失敗（各 3 次重寫），使用者按重試第 3 次才過；其中 AC-8 篩選「職場英文」被要求是按鈕 label，疑似覆蓋檢查誤判（篩選選項來自資料）。額度：本專案 lite 35，今日 206 | PM |
| 2026-12-19 | 派工（使用者核准）：Dev B 修 codegen 篩選陣列欄位當機、執行期篩選陣列用 includes、filter 的 collection 為 null 時的推斷；UIUX 修覆蓋檢查（篩選值來自資料就算可點），並檢查功能與頁面對應常卡住的問題。修好後由 PM 重啟後端，使用者在同一個專案按重試接續 | 使用者 |
| 2026-12-19 | ✅ Dev B 修 codegen 陣列篩選當機（_distinct 攤平去重、執行期陣列用包含判斷、filter 沒有 collection 時自動推斷或發 warning、陣列顯示用「、」分隔）。PM 用 spec6 複跑 codegen 正常、test_array_filter 7 passed。追加：FilterBar 選項改成執行期動態（固定選項 ∪ store 值），否則 tag_editor 新增的標籤不會出現在篩選選單（AC-2→AC-8） | PM |
| 2026-12-19 | ✅ UIUX test6：篩選、下拉、標籤裡的點選值，只要出現在 filter options 或資料值（陣列攤平）就算可點；AC-2 加標籤與 AC-8 篩選同一個值的規則衝突已修（只有被點名的那筆或每一筆都已有才退回）；maps_to_feature 本地自動修正（雙字組相似度），修不了時給具體訊息；prompt 第 22 條。PM 複跑 82 passed | PM |
| 2026-12-19 | 📌 待辦（解凍後）：UIUX 配合動態篩選選項：同一條 AC 先「新增標籤 X」再「在篩選點 X」時，資料沒有 X 也算可點 | PM |
| 2026-12-19 | ✅ Dev B FilterBar 執行期選項（規格固定選項 ∪ store 欄位值，tag_editor 新增後立即出現），codegen 會傳 collection；全量 250 passed。PM 複跑 test_array_filter 8 passed。重啟系統（test6.db），請使用者在 prj_0cc1abfc6f 按重試接續 | PM |
| 2026-12-20 | 🔍 第五次實測續（prj_0cc1abfc6f 按重試）：✅ 約 3.5 分鐘到試用、使用者交付；codegen 不再當機；判讀快取生效（v2 沿用 v1 判讀）；沒有進展偵測生效（AC-8 連 2 輪 fail(dev) → 改派 UIUX revise）；巡檢 42/42；本專案 lite 59（research 37，比 test5 的 89 少很多）；今日 230。❌ ①UIUX revise 為了 AC-8 把資料「Machine Learning」改成「Artificial Intelligence（職場英文）」，但 AC-3 沿用舊驗收計畫（資料變了，頁面結構沒變），仍找「Machine Learning」→ 假失敗 ②revise 後 AC-5（卡片多日期欄）、AC-9（標籤不是膠囊）退步 ③AC-7 刪除有確認框，驗收計畫沒按確認 ④3 輪未過進 trial 時，試用卡「尚未實作」是空的，沒有列出 5 條未通過的 AC，使用者可能不知道就交付了 | PM |
| 2026-12-20 | 派工（使用者核准，系統已關）：AI 工程師（資料變了不沿用計畫、刪除確認框自動按確認）；UIUX（revise 不能改壞上一輪已通過的 AC、先加標籤再篩選算可點）；Dev B（陣列欄位用膠囊顯示）；架構師＋Dev A（試用卡列出還沒通過的驗收條件、ZIP README 也列）。使用者另要求把語音輸出換成 MediaTek Breeze-ASR-26；PM 查證：它是台語語音「辨識」模型（Whisper large-v2 微調，約 6 GB，輸出中文字，CER 約 30%），不是語音輸出；聯發科的 TTS 是 BreezyVoice（台灣華語、約 3 GB、聲音複製、CosyVoice 衍生）。待使用者確認要解決的是哪個環節 | PM |
| 2026-12-20 | 🎙️ 使用者決定：問題是「AI 念回覆聽不清楚」，改用聯發科 BreezyVoice 朗讀。風險：官方以 Linux＋CUDA 為主（ttsfrd、onnxruntime-gpu、deepspeed 只支援 Linux），Mac 沒有說明、沒有 MPS、速度未公布、需要參考音檔（用 repo 附的示範聲音，不用真人）。做法：①架構師限時約 2 小時試裝（獨立 Python 3.10 venv、量測大小和每句秒數、產出樣本給使用者聽），不可行就停 ②可行的話 build 時預先把 ai_result 回覆合成 WAV 打包進 POC（同源、零等待、ZIP 可用、雜湊快取），失敗時退回瀏覽器朗讀 ③Dev B 先修瀏覽器朗讀一定選中文（台灣）聲音，找不到就不念，並預留音檔播放介面 | 使用者 |
| 2026-12-20 | ✅ 架構師：trial_notes v3 新增 unmet_criteria（verdict 不是 pass 時帶，先列 fail 再列 unknown，不含 SMOKE），ZIP README 也列；feedback_for 加 keep_passing（最近一輪已通過的 AC），UIUX revise 可以直接用。default 254、slow 7 passed。PM 複跑 20 passed。tts/ 已列入 gitignore，接著做 BreezyVoice 試裝（Mac arm64 24GB，只用 CPU） | PM |
| 2026-12-20 | ✅ Dev A：試用卡最上面紅框列 unmet_criteria（fail 紅、unknown 琥珀「請你親自確認」，與 no_progress 去重），tsc 通過，PM 看截圖。✅ Dev B：陣列欄位用膠囊（chip）顯示；朗讀優先播音檔 manifest（__ttsManifest／meta tts-manifest），沒有才用 speechSynthesis，一定選 zh-TW→zh-Hant→zh-*，沒有中文聲音就不念並說明，rate 0.9；shot／audit 對原生 confirm、alert、prompt 自動按確定。PM 複跑 37 passed。小修：卡片 meta 欄位名不要換行（「AI 解釋」被擠成一字一行） | PM |
| 2026-12-20 | ✅ UIUX：revise 加 _keep_passing_problems（上一輪已通過的 AC 用到的資料、要找的字、卡片顯示欄位、元件種類不能被改掉或刪掉；新條件要的資料用新增或加值；失敗條件或回饋提到的部分可以改），prompt 列出「不能改壞」清單；「先新增標籤 X 再篩選 X」算可點。test6 v2→v3 只抓到 AC-3（Machine Learning 被換掉）；所有真實 revise 重放 0 誤判。uiux 89、預設 264 passed，PM 複跑 89。查證更正：AC-5（日期欄）是規格本來就有，AC-9（膠囊）卡片元件沒變，兩者都是 VLM 前後判讀不一致，已轉給 AI 工程師評估。⚠️ demo_bundle e2e 匯入後的預覽 4197 連不上，交給架構師整合時處理 | PM |
| 2026-12-20 | ✅ AI 工程師：plan_key 納入頁面用到的 data_model、plan_anchors（計畫用到的值已經不在規格裡就不沿用）、重新規劃時 prompt 提醒舊值、頁內確認框自動補按「確定」（依規格或畫面偵測）、原生對話框改按確定、覆蓋解析 2 條誤判修正、testid=chip 規劃規則。test6 重放：AC-7、AC-3 由程式判定 pass。預設 267、slow 274；PM 複跑 test_ai_agents（78 項）通過。PM 決定：AC-5「N 個欄位」規則不做（會誤判），判讀翻轉只在 note 標記。❌ 架構師 BreezyVoice 試裝結論：能裝能跑但太慢（Mac CPU 每句 50～150 秒，約為即時的 15～20 倍；多執行緒無效；記憶體峰值約 9GB；總大小 3.7GB；pynini 編不起來，所以數字和日期的讀法沒有正規化）→ 今晚不接線。樣本留著給使用者聽，早上 7 點由使用者三選一：①用 Dev B 修好的瀏覽器中文聲音 ②只對 3 個 demo bundle 離線預錄 ③限時評估更快的中文 TTS。使用者授權 PM 決定後續並要求告一段落後暫停：今晚只收尾（AI 工程師的翻轉標註、架構師整合與 demo_bundle e2e），其他人暫停 | PM |
| 2026-12-20 | 架構師補充：BreezyVoice 已無常駐程序；如果要接線，選用式預合成約 1.5 天＋demo bundle 離線預錄約 0.5 天（只適合離線）。demo_bundle e2e 單獨跑通過，UIUX 那次失敗推測是同時有其他 session 佔用 4197，最後整合時一併確認預覽埠啟動邏輯 | PM |
| 2026-12-20 | ✅ AI 工程師：判讀翻轉只標記（VLM pass↔fail 翻轉時 note 加「判讀與上一輪不同（上一輪 vN：…）」，加 state.acceptance.verdict_flips；判定、歸屬不變，也不多呼叫；沿用、程式判定、unknown 不標）。79 項、預設 267、slow 274；PM 複跑 79 通過。AI 工程師暫停；通知架構師做最後整合 | PM |
| 2026-12-20 | ✅ 架構師最後整合：預設 267、slow 7、test_real_agents 6 全過；tsc、vite build 通過；unmet_criteria 用真流程走到第 3 輪試用卡，紅框正確；三處 N/M 一致（3/6、3/4）。demo_bundle e2e 根因：測試寫死 4197，別的 session 同時佔用就撞；兩個 e2e 改成每次挑空埠（AI 工程師的 broken_poc fixture 仍寫死 4197，待辦）。PM 複跑預設 267 passed、tsc 通過，所有埠都已關。🛑 全員暫停，等使用者早上 7 點決定：TTS 三選一、commit+push、重錄 demo bundle | PM |
| 2026-12-20 | 使用者早上的決定：①朗讀用聯發科的模型（使用者以為包含台語；PM 查證後更正：BreezyVoice 只會念台灣華語，Breeze-ASR-26 是台語「辨識」；聯發科公開的模型裡沒有會念台語的 TTS，BreezyVoice 26 據稱是台語 TTS，但未公開）。BreezyVoice 太慢，PM 改採聯發科從 BreezyVoice 蒸餾的 Breeze2-VITS-onnx（約 124MB、sherpa-onnx、可在手機上跑；模型卡未標授權），交給 Dev B 限時 1 小時試裝並提出接法 ②commit+push，README 要標明技術選用 ③推送前由架構師快速驗證整個專案（demo_up.sh、mock 完整走到 delivered、ZIP、回放、1 次 lite 連線測試） ④PM 依 mattpocock/skills 的風格重寫 README（短句、三步安裝、進階內容收進 details、「問題／解法」說明為什麼、清單用「名稱：一句話」、技術選用寫用途和理由），並新增 docs/README_TEMPLATE.md 給其他新專案套用 | 使用者 |
| 2026-12-20 | ✅ Dev B 試裝 Breeze2-VITS：載入 0.3 秒，每句 0.45～1.8 秒（4 執行緒），記憶體約 0.5GB，比 BreezyVoice 快約 100 倍；限制是只有中文詞典，數字和英文字母會被跳過，原始音量偏小；權重沒有明載授權（同系列 Apache-2.0，Demo 風險低）。PM 核准方案 A：build 時預先合成，存成 hash 快取加 manifest，失敗或沒裝就退回瀏覽器朗讀，總時限約 60 秒。分兩段做，第一段只新增檔案，第二段等 push 後才改 build；即時 /tts 不做。UIUX：AI 回覆範例避免英文 | PM |
| 2026-12-20 | ✅ 架構師推送前實際啟動驗證：①demo_up.sh（live＋LLM_MOCK，臨時 db）8000/5173/4173 正常、匯入 3 個 bundle ②HTTP API 從輸入想法走到 delivered 只要 17 秒；試用卡、驗收報告、預覽、ZIP（README 含還沒通過的驗收條件和三份清單）都正常，前端 console 0 error ③回放模式：寫入回 403，3 個 bundle 的預覽和 ZIP 都是 200 ④lite 最小真模型呼叫一次 ok（0.5 秒）。全部通過，約 3 分鐘，埠都已關。PM commit＋push（Dev B 正在做的 TTS 新檔不包含在內） | PM |
| 2026-12-20 | ✅ Dev B：build 時用 Breeze2-VITS 預先合成 ai_result 的朗讀（pocrt/tts.py、tts_text.py 數字讀法、tts_tools/vits_cli.py、scripts/install_tts.sh 一鍵安裝到 .deps/tts）；有 hash 快取、音量正規化、總時限 60 秒；沒裝、失敗或含英文的那一則就退回瀏覽器朗讀，build 不會因此失敗；poc_meta.speech 記錄結果。預設 277 passed；PM 複跑 test_tts 10 項，並實際執行安裝腳本，合成一句約 1 秒。PM 修正：install_tts.sh 和 demo_up.sh 第 37 行的變數後面緊接全形括號，bash 會讀錯變數名（前者在 set -u 下 exit 1，後者印出亂碼），改成 ${VAR} | PM |
| 2026-12-20 | ✅ UIUX：ai_result 會被念出來的回覆不要用英文。做法：prompt 加規則；本地自動改寫常見英文（AI→人工智慧、App→應用程式、單位、3 PM→下午3點），不佔重寫次數、不讓規格失敗；驗收條件的原文、keep_passing、revise 時舊的回覆、語言學習或翻譯類一律不改。重放所有 DB，只改寫 1 處。uiux 96、預設 284 passed；PM 複跑 96。✅ claude doctor：沒有發現安裝問題（2.1.353，API 200）；今日自動更新失敗一次，已提醒使用者可以執行 claude update | PM |
| 2026-12-20 | 使用者要自己測試聯發科語音，並反映「聽起來還是原本的聲音」。PM 判斷：之前產生的 POC 沒有預錄音檔，只有新 build 的 POC 才會有；而且狀態文字分不出是哪個聲音。PM 在 ui.jsx 加上來源標示：「🔊 正在朗讀…（聯發科語音）」或「（瀏覽器語音）」，28 項測試通過。確認後端 python 偵測得到 TTS（--check ok）。claude update：已是最新版 2.1.353。系統以 test7.db 啟動（live），組員凍結 | PM |
| 2026-12-20 | 待辦：test_real_agents 的 reject_once 和其他 e2e 一起跑時失敗、單獨跑會過（昨晚也一樣），推測是平行干擾，使用者測完後交給架構師查；AI 工程師的 broken_poc fixture 寫死 4197，也要改成空埠 | PM |
| 2026-12-20 | 🔍 第六次實測（test7，prj_c19aad7072，長輩吃藥提醒＋語音）：✅ 聯發科語音生效：v3～v5 每版預錄 3 則回覆（Breeze2-VITS），manifest 和 meta 正確，build 只多約 2 秒；交付；本專案 lite 54 次，今日 285。❌ ①巡檢誤判：首頁連結「進入AI語音對話提醒」被歸為「分析／生成」，/remind 有 AiResult 而且能用（送出對話、按住說話都是 works），但按鈕文字沒有分析、生成、AI 這類字，就被判成假頁面 SMOKE-48；連 3 輪沒有進展，v4 的 dev 修正也被重建蓋掉；試用卡「尚未實作」誤列 ②UIUX 自我檢查誤擋 5 次（使用者按了 5 次重試）：首頁「前往拍照辨識」明明有 /photo 的 photo_capture 還是被擋、image_field 少了 emoji: 前綴、頁名有「語音」 ③確認需求時「核准＋補充文字」被丟掉（_apply_brief 只處理 revise），使用者第一次就要求聯發科朗讀，v1 卻沒有 ai_result ④回饋要求「首頁像 ChatGPT／Claude，用語音對話」，結果新增了 /remind 頁，首頁沒有改，也沒有列進 unmet_request | PM |
| 2026-12-20 | 使用者決定：①照 5 項派工修 bug ②commit＋push ③新需求：POC 一開始先選「台語／國語」，再進首頁；AI 回覆輸出文字後自動念出；「AI 對話」要當首頁，原本那種按鈕選單式首頁不需要；之後所有 POC 都依使用者的情境調整結構。README 改成白話解釋「金鑰」，並補上聯發科語音的技術選用與選用安裝步驟。PM 提醒：聯發科公開的模型裡沒有台語 TTS，台語朗讀先限時評估其他開源或公開方案，瀏覽器也不支援台語語音辨識 | 使用者 |
| 2026-12-20 | 已 push c5c02d9（聯發科朗讀、AI 回覆不用英文、白話 README），系統已關。派工 P1 修 bug（今天）：Dev B 巡檢用 data-component 判斷頁面有沒有提供功能；AI 工程師修 smoke 說明、broken_poc 改空埠；UIUX 自我檢查改成看全部頁面、emoji 自動補、能自己修就不讓設計失敗、回饋指定「首頁」就改首頁；架構師處理核准＋補充文字（視同 revise）、其他關卡的文字、reject_once 不穩；架構師＋AI 工程師做位置類 unmet_request；Dev A 預覽 iframe 加 autoplay。P2 新功能（目標 12/22）：Dev B 做語言選擇（國語／台語）、speak.auto、各語言回覆、自動化預設跳過語言選擇頁；UIUX 依情境決定首頁（核心功能就是首頁，AI 對話類直接把對話當首頁），長輩或在地情境加語言選擇，適合的情境自動朗讀；AI 工程師限時 2 小時評估台語 TTS（vits-mr-20250709、MMS nan、SuiSiann 系、意傳、教育部）。台語語音辨識瀏覽器不支援，先誠實提示 | PM |
| 2026-12-20 | ✅ Dev A：預覽 iframe 的 allow 加上 autoplay（microphone; camera; clipboard-write; autoplay），文件同步更新，tsc 通過，PM 確認過。自動朗讀等 speak.auto 完成後一起實測 | PM |
| 2026-12-20 | ✅ Dev B P1：runtime 元件根節點加 data-component，audit 優先用「頁面有沒有對應元件」判斷有沒有提供功能。test7 v5 不再誤判 /remind，test3、4、5 的數量不變；test_audit 12 項，PM 複跑通過（提醒：voice_input、tag_editor 要看標籤才算「分析／生成」）。✅ 架構師 P1：核准＋文字視同 revise，PM 改需求書後再確認一次（context.revision）；select_mvp 的文字變成 user-note 項目；trial 接受＋文字視同調整要求；_say 讓決定時說的話馬上存檔；回饋指定的頁面沒被改到就列進 unmet_request（用 changed_pages 比對）；6 個 e2e 全部改成空埠。預設 289、slow 7；PM 複跑 20 項通過。Dev A：確認卡顯示「你的補充」、試用卡文字框加提示 | PM |
| 2026-12-20 | ✅ Dev A：確認卡顯示「你的補充」（只有 confirm_brief 會帶 revision）、試用卡文字框加提示，tsc 通過。✅ UIUX P1：文案承諾改看整個 POC；image_field 前綴在本地補齊；最後一次嘗試先在本地補救（_salvage：加「（示範）」、假按鈕改成「前往…」、把元件複製到首頁等），只有真正的硬問題才會失敗，前 2 次不放寬；新增首頁檢查（回饋提到首頁要對話或某元件時，"/" 本身要有）。用 events 重建 test7 的 5 次失敗重放，都能通過；98 份規格 0 誤判。uiux 109、預設 303、mock e2e 6；PM 複跑 109 通過 | PM |
| 2026-12-20 | ✅ Dev B P2：speak 預設自動念（{auto:false} 才改成手動）；navbar 設 lang_switch:true 就啟用語言選擇（lang-gate 首次選擇＋navbar 切換，存 poc.lang）；ai_result 加 text_nan／default_reply_nan，選台語時顯示台語字但念國語版，並標示「台語語音尚未支援，先用國語念」，麥克風也提示台語辨識尚未支援；自動化預設 poc.lang=zh，跳過選擇頁（no_default_lang 可以關掉）；「分析／生成」中 voice_input、tag_editor 要看連結標籤才算。預設 312；PM 複跑 test_lang 9 項通過；請他補 4 組截圖 | PM |
| 2026-12-20 | ✅ PM 看過 Dev B P2 的截圖（桌機、手機）：語言選擇頁、navbar 國語／台語切換、台語字回覆＋「台語語音尚未支援，先用國語念」、台語模式麥克風提示都正確；手機 navbar 不換行（Dev B 順手修）。請他修兩處小文字：選擇頁副標重複、麥克風說明裡「模擬模式」出現兩次 | PM |
| 2026-12-20 | ✅ UIUX P2：核心是 AI 對話或陪伴時，"/" 就是對話頁（ai_result chat＋voice＋speak 放在最前面，最後一次嘗試在本地搬過去）；長輩或台語情境在本地加 navbar lang_switch；長輩、視障、雙手不方便的情境把 ai_result 設成 speak.auto；首頁頁名寫功能名，讓驗收條件對得到。schema 沒改，Dev B 確認元件寫法正確。uiux 118、預設 322；PM 複跑 118 通過。PM 追加：選單式首頁（沒有任何功能元件）改成真的問題，最後一次在本地把 must_have 第一項的核心元件複製到首頁；轉給 AI 工程師：核心是對話時驗收條件寫「首頁」 | PM |
| 2026-12-20 | ✅ AI 工程師 P1：smoke.py 以 DOM 元件為準（pages[].comps，舊 build 退回看 testid），test7 v3～v5 不再有 SMOKE-48，三輪都 pass、no_progress 不觸發，11 個 build 新舊一致；broken_poc 改空埠；triage 加 at（原話指定的頁面），新增 pm/placement.py 的 placement_gap，試用卡會列「你指定在首頁，但…目前只做在 /remind」；核心是對話時 AC 寫「首頁」（prompt 加程式保險），#1 規則把首頁對到 "/"。預設 325、slow 7；PM 複跑通過。PM 決定缺口 5 採用 (a)：回饋的新功能選進 MVP 後，由程式補 functional AC（原話＋位置，source:feedback），架構師做 graph。P2 初步：vits-mr 只有華語詞典，不能念台語；Meta MMS-TTS nan 可以本地 CPU 跑（112MB、約 5 倍即時、吃 POJ、CC-BY-NC 4.0），台羅可以轉 POJ；樣本在 tts/out/taigi_*.wav | PM |
| 2026-12-20 | ✅ UIUX 追加：選單式首頁（只有 hero／文字＋3 顆以上按鈕，沒有任何功能元件）算真的問題，前 2 次請模型重寫，最後一次在本地把第一項功能頁的功能元件複製到首頁（voice_input 和 form 一起複製）；核心是對話時改走 core_home 或 home_ask。重放 85 份規格，只多觸發 test3/40c95e 的 3 份，補救後沒有新增問題，好的規格不受影響。限制：本地補救只放第一項功能，「今日提醒＋語音」同時出現要靠模型重寫。uiux 120、預設 325；PM 複跑 | PM |
| 2026-12-20 | 🎙️ 使用者聽了 MMS nan 樣本，覺得「語音聽起來不錯」，核可台語朗讀用 Meta MMS-TTS nan。PM 請 AI 工程師把評估收斂成接法：優先用 sherpa-onnx 跑（共用 Dev B 的 venv），台語文字由 UIUX 寫 text_nan（漢字）、build 時用程式轉成 POJ（評估 taibun），模型由安裝腳本下載、不放進 repo（CC-BY-NC 4.0，README 註明），並提出分工 | 使用者 |
| 2026-12-20 | ✅ AI 工程師台語評估（tts/TAIGI_EVAL.md）：用 sherpa-onnx 版 MMS nan（csukuangfj/vits-mms-nan，109MB，共用現有 venv，約 6 倍即時）；文字由 text_nan（台語漢字）經 taibun（MIT）轉 POJ，10 句 102 個音節錯 4 個（都是破音字，用覆寫表修）；必須處理華語用字、數字、ⁿ（樣本 drop／nn 給使用者選）；CC BY-NC 4.0 由安裝腳本下載、不放進 repo、README 標出處。其他方案（vits-mr、外行、BlueMagpie、意傳、NYCU、教育部、BreezyVoice 26）都不採用。另外 5(a) 的 AC 產生（pm/feedback_acs）與語言選擇的驗收處理都接好了，86 項通過。派工（目標 12/22）：AI 工程師做轉換模組＋道地檢查；Dev B 做安裝、nan 引擎、manifest 依語言分開、前端播台語音檔；UIUX 寫 text_nan 用道地台語漢字＋檢查 | PM |
| 2026-12-20 | ✅ 架構師 5a：select_mvp 選到回饋的新功能（mvp-new-N）時，graph._feedback_acs 為每項補 1 條 AC（文字用 pm/feedback_acs.criterion_for，不花呼叫），存成新版 idea_brief，must_have 也加一筆；AcceptanceCriterion 新增選填欄位 source:"feedback"；端到端測試證明 AC 有被驗收涵蓋。預設 326；PM 複跑 test_text_decisions 5 項通過。真模型重放不授權，留到下一次使用者實測時觀察 | PM |
| 2026-12-20 | 🎙️ 使用者覺得 MMS 的 drop 和 nn 兩個台語樣本都不夠標準，要求直接跟聯發科的台語版比對。PM 查證：BreezyVoice 26（聯發科台語 TTS）沒有開源，只能在 Breeze AI 的 LINE 官方帳號試用，不能放進 POC。改成：①用聯發科已開源的 Breeze-ASR-26（int8 或 MLX 量化版）當裁判，算各候選的 CER ②候選包括 MMS、外行 Guā-hâng（SuiSiann 真人資料、直接吃台語漢字；執行它的程式要經使用者同意）③使用者可以用 LINE 的聯發科台語版當聽覺參考。Dev B 的台語引擎改成可插拔 | 使用者 |
| 2026-12-20 | 使用者同意 AI 工程師執行外行 Guā-hâng 的程式（條件：先讀完程式碼、網路只用來下載模型、寫檔只在 tts/、用獨立 venv），比對完再回報 | 使用者 |
| 2026-12-20 | ✅ Dev B：台語預錄＋可插拔引擎。TTS_NAN_ENGINE=mms（預設，內部用 AI 工程師的 taigi.to_poj）｜cmd（外部指令，直接吃台語漢字，給外行這類引擎用）｜none；快取檔名含引擎名；manifest 分成 {zh,nan}；沒通過道地檢查就不預錄並記錄原因；前端選台語時有檔就播，狀態顯示「（台語語音）」；install_tts.sh 會下載 vits-mms-nan 並裝 taibun。真引擎 fixture：build 3.5 秒，國語 4/4，台語 2 則有 1 則被擋（「您」是華語用字）。預設 341；PM 複跑 test_tts 16 項通過 | PM |
| 2026-12-20 | ✅ UIUX：台語版回覆。prompt 規則 25 加用字表（食、啉、真、今仔日、啥物…）和 5 組例句，例句都過道地檢查並有測試保護；_nan_problems 接 taigi.check／suggest，前 2 次請模型重寫，最後一次保留原樣（由 Dev B 對那一句退回誠實提示）；沒觸發台語的情境不要求 text_nan。重放 85 份規格，只有 7 份長輩舊規格被要求補台語版，最後 0 份失敗。uiux 128、預設 341、mock e2e 6/6；PM 複跑 128 通過 | PM |
| 2026-12-20 | 諮詢：使用者問主模型要不要從 Gemini Flash 換成 Meta Muse Glimmer 1.5（12/18 發布，30B 開源權重，Apache 2.0，可吃圖片、支援工具呼叫）。PM 判斷：現在不換。原因：沒有查到官方託管 API 或免費額度，只能本機跑；4-bit 檔案約 16～19GB，建議 32GB Mac，這台是 M5／24GB，還要同時跑後端、Chromium、TTS；官方數據 M5 Max 約 50 tok/s，基本款 M5 頻寬小很多，加上預設 xhigh 推理很長，一個專案估計會從約 10 分鐘變成幾十分鐘；剛發布兩天，繁中能力沒有公開數據；prompt 和驗收都是用 Gemini 調出來的，彩排從 12/21 開始、1/6 凍結。可行的替代：Demo 後再用 LiteLLM 接 Ollama 做離線 A/B 評估，或當 Gemini 額度用完時的備援 | PM |
| 2026-12-20 | ✅ AI 工程師：轉換模組 backend/agents/common/taigi.py（漢字轉 POJ、數字時間日期轉台語念法、破音字覆寫表、詞組先比對、ⁿ 可切換 nn／drop、標點轉停頓、check 和 suggest），65 項測試；taibun（純 Python、1.3MB、MIT）加進 backend 依賴，沒裝時自動跳過。PM 複跑 test_taigi 通過。ASR 比對（Breeze-ASR-26 int8 當裁判，CER 越低越好）：教育部真人錄音 B 組 19.6%（裁判的天花板）；MMS nn A 組 25.6%、B 組 27.0%；MMS drop A 組 19.1%、B 組 26.0%（兩者範圍重疊，看不出差別）；Breeze2 念華語當對照組 12.6%／10.1%。MMS 比真人多錯約 6～7 個百分點。外行的程式碼審閱沒問題（沒有網路、subprocess、eval），但 AI 工程師的 session 被 auto mode 擋下，需要使用者在那個 session 核准 | PM |
| 2026-12-20 | ⏸️ 外行 Guā-hâng 台語樣本卡在 AI 工程師 session 的 auto mode 權限確認：使用者透過 PM 轉達的同意不能代替那個 session 的確認，AI 工程師已直接在他的視窗問使用者，PM 也請使用者去那個視窗核准 | PM |
| 2026-12-20 | 使用者：「後續授權交由你來決定」。PM 之後自己決定專案內的事（派工、驗收、選台語引擎、本機評估），事後回報；其他 session 的權限確認仍要使用者在那個視窗按，commit／push 仍要使用者明說 | 使用者 |
| 2026-12-20 | 使用者：commit 和 push 要等台語模型念得清楚再做。c5c02d9 之後的變更先不推（台語管線、5a 的 AC、Dev B 的 P2 語言選擇、UIUX 等） | 使用者 |
| 2026-12-20 | AI 工程師的 session 一直沒收到核准（11:29～11:34 沒開始），PM 依使用者明確同意加上授權，在 PM 的 session 跑外行合成：執行前複查程式碼（沒有網路、沒有 subprocess，torch.load 有 weights_only），用 -I 執行。25 句全部完成，每句 0.13～0.36 秒，輸出到 tts/out/cmp_guahang_*.wav；交給 AI 工程師用 Breeze-ASR-26 評分 | PM |
| 2026-12-20 | 🎙️ 使用者聽 moe01（真人、MMS、外行）：「外行比較接近真人」。等 AI 工程師的 ASR 評分和授權確認，兩邊都支持的話就改用外行（Dev B 的 cmd 引擎） | 使用者 |
| 2026-12-20 | ✅ 決定：台語改用外行 Guā-hâng。ASR（Breeze-ASR-26，CER）：B 組外行 18.5%，跟真人 19.6% 一樣，MMS 26～27%；A 組外行 9.7%，MMS 19～26%；每句 0.18 秒，結果是確定性的；使用者聽感也是外行比較接近真人。授權：權重 CC BY-SA 4.0、程式 MIT、Suí-siann 逐字稿限語音合成用途（符合），可以自動下載，README 要標出處，預錄的台語音檔標 CC BY-SA 4.0。採用方法 A（torch 版約 890MB，可以指向既有的 venv）；ONNX 縮小（約 1～1.5 人天）留到 Demo 之後。MMS 改成選用，預設不下載。派工（目標 12/22）：Dev B 做 install、guahang_cli、引擎順序；AI 工程師做快取鍵和 README 出處；用真引擎驗收由 PM 在自己的 session 做（使用者在這裡同意過）。之後交架構師做最後整合，使用者聽過 POC 台語覺得清楚，才 commit／push | PM |
| 2026-12-20 | ✅ AI 工程師：taigi.cache_key（先 NFC 正規化文字，再跟引擎、版本一起 sha1；外行的版本建議用 commit:sandhi:seed）、taigi.leftover（不分引擎都用它判斷能不能預錄，數字不擋）、README 出處段落交給 Dev B、common/README 補上介面說明；67 項測試。PM 複跑 test_taigi 通過，手動驗證 cache_key 和 leftover 正確 | PM |
| 2026-12-20 | ✅ Dev B 外行接線（install_tts.sh 鎖 commit 並核對 sha256、145MB、可以用 TTS_GUAHANG_PYTHON 指向現成的 venv；guahang_cli；GuaHangEngine；預設順序 guahang → mms → 誠實提示；MMS 改成選用），預設 342。PM 在自己的 session 用真引擎驗收：synthesize 12 句錄好 11 句（「您／今天／嗎」那句被擋），7.8 秒，命中快取 0 秒；真的 build_poc 7.2 秒，manifest 有 zh 4、nan 2；瀏覽器選台語時狀態顯示「（台語語音）」，沒有「先用國語念」，console 沒有錯誤。test_tts 17 項通過。交架構師做最後整合 | PM |
| 2026-12-20 | 🎙️ 使用者覺得 POC「記得按時食藥」的「藥」念得不標準。PM 查：拼音正確（tsia̍h-io̍h），ASR 也聽得懂；問題是入聲字落在句尾，加上 wav 結尾只有約 0.05 秒空白。做了 5 個版本請使用者聽，使用者選「記得準時食藥仔喔」最標準。派工小改：UIUX 的 prompt 改用「藥仔」「準時」、句尾加「喔」、避免用入聲字收尾（只是寫作建議，不做成會擋下的檢查）；Dev B 的台語 wav 結尾補 0.3 秒靜音，快取版本加上 pad；AI 工程師的 suggest 表加 按時→準時、吃藥→食藥仔；架構師整合時補跑 | 使用者 |
| 2026-12-20 | ✅ UIUX 台語寫法小改：規則 25 加「藥仔」「準時」、句尾加「喔」、避免用入聲字收尾（只是建議，不會擋下）；例句換成「記得準時食藥仔喔」和「…愛量血壓喔」，都通過 leftover 和 check。PM 複跑 uiux 128 項通過 | PM |
| 2026-12-20 | ✅ Dev B 結尾補靜音：TAIL_PAD_MS=300，所有預錄檔在正規化之後補上，快取版本加 pad300，舊檔不再沿用。PM 複跑 test_tts 19 項通過；用真的外行錄「記得準時食藥仔喔。」2.34 秒，最後 0.3 秒全是 0，峰值約 0.9 | PM |
| 2026-12-20 | ✅ AI 工程師：新增 taigi.hints（風格建議，例如 按時→準時、食藥→食藥仔；查過教育部辭典，兩者都是台語詞，所以不擋預錄、也不觸發重寫）；suggest 會把「吃藥」整個詞建議成「食藥仔」；藥→藥仔只在語意正確時才建議（血壓藥、藥局不改）。PM 複跑 test_taigi 通過，手動驗證 hints 沒有誤判 | PM |
| 2026-12-20 | ✅ UIUX：hints 只在設計本來就要重寫時，附在清單最後當建議；單獨出現不會觸發重寫、不擋設計。PM 複跑 uiux 129 項通過 | PM |
| 2026-12-20 | 🖥️ 使用者：pen.dev 的「0→1 找方向」設計（~/Downloads/prodvigator-daybreak_v2.pen，品牌名 ProdVigator）是其他組員要套到這個專案的前端，也是 POC 產出的介面模板。PM 讀過 9 步：1 說出想法、2 反問補齊需求、3 社群痛點收集、4 Persona 辯論、5 競品缺口與專家問卷、6 真人證據與證言回查、7 概念書與方向決策、8 選視覺提案（3 個提案，每個 3 張關鍵畫面）、9 可互動原型（畫面清單、可點的地方、MVP 覆蓋表）；版面是上方 stepper、左導覽、中工作區、右對話欄加「等你回答／決定」卡片。匯出 PNG 到 design/prodvigator_0to1/（約 17MB，commit 時要決定是否放進 repo）。派評估（只評估、不改碼，因為使用者正在測）：Dev A 前端、UIUX 的 POC 模板和第 8、9 步、架構師的 graph 缺口、AI 工程師的 4～7 步 AI 成本。初步看法：1、2、3、8、9 是現有功能換新介面，可以在凍結前做；4～6 是新功能，模型呼叫多，有 Demo 風險。同時用 test8.db 啟動系統（LLM_USE_RESERVE=0）給使用者測 | 使用者 |
| 2026-12-20 | 📋 Dev A 評估 ProdVigator 前端：全部約 41～47 人天，Dev A 到 1/6 只有約 12 個工作天。外殼（stepper、左導覽、三欄、手機重排）3～4 天，現有元件（CheckpointCard、麥克風、試用、下載、api）大多能沿用；第 1 步 1.5（附件另 1.5，要上傳 API）；第 2 步 3（缺欄位和來源標記）；第 3 步 3（缺站名、日期、比例，加上 select_pain 關卡）；第 8 步 3；第 9 步 4（虛線框另 2，要座標資料；單一 HTML 檔和複製連結本機做不到）；第 4～7 步約 20（專家填答頁另 3）。待決：品牌、設計稿的「機敏資料留在地端」不實（我們用 Gemini 雲端）、模擬數字要標示「模擬」、1→100 做不做、附件上傳、Demo 主題是教科書不是藥。建議第一優先：外殼＋品牌、第 1、2、9 步（10～11 天） | PM |
| 2026-12-20 | 📋 AI 工程師評估 3～7 步：第 3 步可沿用約 80%（誰在抱怨放進 prompt，呼叫數不變）；第 4 步 Persona 約 12 次 lite（引用由程式回查）；第 5 步 AI +2～3 次，問卷收集要從零做；第 6 步 Breeze-ASR-26 只能用在台語（輸出華語意思），國語要用 Breeze-ASR-25（還沒測），30 分鐘約 3～6 分鐘，沒有分辨說話者；⚠️ 逐字稿送 Gemini 免費方案有隱私疑慮，Demo 用模擬訪談；第 7 步 3～7 次，標籤由程式算。合計每個專案多 50～60 次 lite，一天約夠 3～4 個專案；人天：AI 8～9、後端 4～5、前端 9～12（前端是瓶頸）。建議凍結前做：3 → 5（不做真的收集）→ 7 → 4 縮小版 → 6 只做逐字稿版 | PM |
| 2026-12-20 | 📋 UIUX 評估第 8、9 步（design/prodvigator_0to1/UIUX_評估_第8-9步.md）：對比、字級、步數都能用程式算（色票算出 12.7、13.0、18.9，跟設計一致）；設計裡 A、B 的主按鈕對比只有 3.0、4.1，未達 4.5，做成預設時要調深；DesignSpec 加選填 metrics、key_screens、main_task；長輩取向 3 套風格只在長輩或視障情境觸發，教科書 Demo 不受影響；POC 外觀凍結前只做根字級變數加 3 套顏色，手機版型留到凍結後；第 9 步的表格可以用 trial_notes 加 audit 組出 by_feature。凍結前約 4 人天，每人不超過 1 天 | PM |
| 2026-12-20 | ✅ 架構師最後整合：預設 345、slow 6、uiux＋tts＋lang＋taigi 158、tsc 和 vite build 都 OK。真後端加 LLM_MOCK 驗過：同意＋補充會出新卡片和橘框；accept＋文字會當成 revise，接著出現 mvp-new-1，選了以後多一條 AC-9（source=feedback）；三處 N/M 一致；ZIP 和 replay 正常；長輩＋台語：有語言選擇頁、聊天在首頁、自動朗讀、誠實標示。DEMO_RUNBOOK 補上 3.8 朗讀和台語安裝。⚠️ 發現：巡檢把導覽列的「台語」按鈕誤判成 no_effect（只比對文字和網址，沒看 aria-pressed），有語言選擇的 POC 都會因此不是「通過」。交給 AI 工程師，等使用者測完再改檔。另外 LLM_MOCK 下真 #2 通不過聊天自檢，一起請他看 | PM |
| 2026-12-20 | 📋 架構師評估 0→1 後端（docs/架構師_評估_0to1找方向.md）：建議凍結前做 ⑤ pending_action（0.25）→ ① select_pain 關卡（1.5，預設全選）→ ② 需求表格加 field_sources 和 assumptions（2）→ ③ 概念書用唯讀端點即時組（2.5，0 次呼叫，「還沒驗證的地方」最有價值），共約 7～8 人天，不新增模型呼叫。第 4～6 步要 18～20 人天：Persona 逐句呼叫做不起，專家問卷要對外服務，錄音要轉文字，建議放進 Roadmap 簡報，不畫假資料。⚠️ 設計圖上的「PTT 187、412 則、真人 10 位」我們拿不到真的數字，只能顯示「N 則引用（來源：搜尋 x／AI 推測 y）」。新關卡會讓預錄包要重錄（真模型，需要使用者核准）。PM 整合四份評估後，草擬排程給使用者決定 | PM |
| 2026-12-20 | 🔍 AI 工程師查清兩個問題（還沒寫入檔案，等使用者測完）：①台語按鈕誤判在 Dev B 的 audit.mjs：指紋只比對網址、文字、欄位和元素數量，沒看 aria-pressed。修法是加「切換狀態指紋」，先只套用在 lang-switch／lang-option，避免放寬後抓不到篩選按鈕沒作用的情況，並附對照組測試 ②LLM_MOCK 下 #2 聊天自檢失敗，問題在 UIUX 的 _mock 固定回教科書範例、沒有 ai_result。修法是在需要對話的情境插入聊天用的 ai_result，非聊天情境輸出不變。順序：使用者測完 → Dev B、UIUX 改檔加測試 → AI 工程師重跑 smoke 和 86 項 → 架構師跑 mock 端到端 | PM |
| 2026-12-20 | ✅ 核准 UIUX：mock 遇到聊天點子時插入聊天用的 ai_result（教科書 mock 輸出逐字不變）；另外也核准真模型最後一次的本地補救（需要 AI 對話卻沒有 ai_result 時，自動在 "/" 補一個聊天元件，並在 notes 寫明是系統補上的），跟 _salvage 同一套思路，不多花呼叫。等使用者測完再寫入 | PM |
| 2026-12-20 | ✅ 追加核准（等使用者測完）：①補上的元件標 added_by=system（schema 不收的話改記在 changes），架構師讓 trial_notes 在試用卡和 ZIP README 寫明「由系統補上」②已經有 ai_result、只是沒開 voice／speak 時，最後一次直接打開旗標 | PM |
| 2026-12-20 | 使用者：今天不測。PM 關閉系統（test8.db，埠 8000/5173/4173 已釋放；使用者未建測試專案）。派工：Dev B 修 audit.mjs 語言鈕誤判（只限 lang-switch-*/lang-option-* 比對 aria-pressed/class，另加對照測試）；UIUX 做 mock chat ai_result（教科書 mock 逐位元不變）、最後一次補救時由系統補 chat ai_result（added_by=system，長者情境帶 text_nan）、補開語音旗標（不加標記，只寫在 changes 與 #2 訊息）；架構師讓 trial_notes 讀 added_by=system 寫進 simulated（卡片與 ZIP README 一致，N/M 不變），三人修完後做整合重跑；AI 工程師等 Dev B 修完再重跑 33 項 smoke、86 個測試、預設 pytest。全程 LLM_MOCK、不做 git 寫入。commit/push 仍要等使用者確認台語清楚；ProdVigator 3 項決定待使用者回覆 | PM |
| 2026-12-20 | ✅ 驗收架構師 trial_notes 讀 added_by=system：元件 dict 帶 "added_by":"system" 時，simulated 加一項「AI 對話元件（由系統補上）／這個 AI 對話元件由系統補上（模型沒有產出）」，卡片與 ZIP README 用同一份資料；N/M、usable、not_implemented、unmet_criteria 都不變；schema 沒改，API.md 補一節。PM 重跑 test_trial_notes＋test_text_decisions 23 passed。架構師全量測試 347 passed，1 failed 是 Dev B 修改中的 test_audit（單獨重跑通過），最後整合時再確認。已轉告 UIUX：added_by 放在元件 dict 上，不要只寫在 changes | PM |
| 2026-12-20 | ✅ 驗收 Dev B 修 audit.mjs 語言鈕誤判：新增 SFP 指紋，只取 data-testid 開頭為 lang- 的元素的 testid、aria-pressed、class；lang-switch-*／lang-option-* 按下前後指紋不同就判 works（「切換語言（選取狀態改變…）」），其他按鈕規則不變。新增 2 項測試：tools fixture 判 works；靜態對照中 lang-* 鈕狀態沒變仍判 no_effect，非 lang 鈕只改 class 仍判 no_effect。PM 重跑 test_audit 15 passed（含 8 subtests），Dev B 全量 362 passed。已派 AI 工程師重跑 33 項 smoke、86 個測試、預設 pytest | PM |
| 2026-12-20 | ✅ 驗收 AI 工程師重跑：PM 自己跑 rerun_smoke33.py，用架構師的 POC prj_3a900f6dd2 v3、隨機埠，audit 結果 33/33 可用、0 跳過、頁面 0 問題；smoke 從修改前 32/33 變成 33/33 pass，項目集合相同。只有 /book/:id 的「台語」一項改變：從 fail no_effect 變成 pass works；「國語」仍是「已是目前選取的狀態」。AI 工程師的 pm、research、common 測試 PM 重跑 154 passed（多出的主要是台語轉換的 68 項）。AI 工程師回報 backend 預設 pytest 362 passed（7 deselected），和 Dev B 的數字一致；UIUX 修完後由架構師做最後整合時再全量確認 | PM |
| 2026-12-20 | ✅ 驗收 UIUX 聊天三項補救：①mock 補上 chat ai_result，教科書 mock 輸出 sha256 不變；②最後一次嘗試時，若整份設計完全沒有 ai_result，就在 "/" 的 navbar 後面補一個 chat，元件 dict 帶 added_by=system；③已有 ai_result 但沒開 voice／speak 時，原地打開旗標，不加標記，寫進 changes 和對話訊息。新增 test_mock_chat 6 項、test_salvage_chat 8 項；PM 重跑 uiux 全部 143 passed。PM 決定：別頁已有 ai_result 時不在 "/" 重複補（避免同一個 POC 有兩個 AI 對話元件）。UIUX 第一次全量跑有 1 項偶發失敗，重跑 362 全過，已請架構師在最後整合時寫出確切測試名稱與重現情況。已派架構師做最後整合 | PM |
| 2026-12-20 | ✅ 架構師最後整合 5 項全過（只用 LLM_MOCK，埠 8036／5196／4196／4194／4195 已關）：①預設 pytest 362 passed、0 failed，UIUX 那次偶發失敗沒有重現；AI 工程師也獨立跑出 362，共 3 人一致。②慢速 test_real_agents 6 passed。③真後端 mock：聊天點子全程走到 delivered，巡檢 33/33；因為 mock PM 一律回教科書需求書，另外把需求書換成長輩聊天加台語提醒吃藥再跑：#2 第 1 次就通過自我檢查，"/" 依序是 navbar、ai_result（chat、voice、speak.auto）、hero、card_grid，巡檢 36/36，瀏覽器選台語後首頁有「跟 AI 聊天」「按住說話」，console 0 錯誤，ZIP 正常；這次沒動回放，沿用上一輪驗證。④UIUX 補上帶 added_by=system 的 chat 後，試用卡、ZIP README、驗收報告都出現「AI 對話元件（由系統補上）」；拿掉標記重算，N/M 完全相同，simulated 只多 1 項。⑤tsc 和 vite build 都 OK。PM 決定：simulated 裡語意重疊的「AI 對話」「AI 對話（可說可聽）」「AI 產生的結果」（trial_notes 去重）列入待辦，Demo 前不做（真模型的需求書少見這麼多項）。下一步：使用者確認台語清楚後才 commit 和 push；ProdVigator 3 項決定待使用者回覆 | PM |
| 2026-12-20 | 🔴 使用者實測（prj_6f77be64a8，Chrome 擴充功能點子）：#2 design 連續 4 次「重試 5 次仍過載（503 UNAVAILABLE）」，gemini-3.5-flash-lite 失敗的呼叫平均 75 秒；PM、研究正常。原因是 Google 端容量不足，我們只重試同一個模型，沒有備援。PM 關閉系統，派 AI 工程師做急件：503 時同一模型短重試 1～2 次後換同 tier 備援模型（先用 models.list 找不同額度池的免費模型），Flash 只當最後備援並先過 can_use，llm_usage 記 fallback_from；真模型驗證只用 lite、≤10 次。修好後重開系統給使用者測台語 | PM |
| 2026-12-20 | 🧭 使用者拍板：前端和開專案後的 AI 問答各階段，要「完全照著 pen.dev 的 UI 呈現」（prodvigator-daybreak_v2.pen，頁面「競品超越版」，「0→1 找方向」9 步）；舊首頁和舊聊天頁不是使用者要的。PM 決定：①畫面品牌用 ProdVigator，repo 名稱不改；②新介面先在 #/next 開發，第 1～3 步驗收後設為預設 #/，舊介面移到 #/classic 當備援到 Demo；③1→100 pill 保留，按下去顯示「之後開放」，不做假流程；④第 4～6 步做縮小但真實的版本：AI 模擬的內容標「AI 模擬，不是真人」，沒有資料就顯示誠實空狀態，不得有假數字。分工：UIUX 交 tokens.css 和 SPEC.md（今天交第 1、2 步，12/22 前交 3～9 步）；Dev A 做外殼和第 1、2、3、7 步；Dev B 做第 8、9 步；架構師做 9 步對照表、pending_action、專案狀態小字、select_pain、field_sources、概念書端點；AI 工程師在過載修好後做第 4～6 步的 agent。時程：12/22 前完成外殼和第 1、2 步，12/29 前完成第 3、5、7、8、9 步，1/2 前完成第 4、6 步；1/3 決定要不要上；1/3～1/5 重錄 demo bundle（需使用者核准）；1/6 凍結。之前提的 3 個決定中，範圍和品牌已由這次拍板取代；Demo 主題仍待使用者決定 | PM |
| 2026-12-20 | 💬 使用者問：產品要不要換更強的模型？PM 回答：過載是 Google 端容量問題，換模型不能根治，先做免費的自動備援。品質要提升，建議開 Gemini 付費（按量計費），把 default tier（研究、設計等重的步驟）換成 Flash。估算：用這次專案的實際用量（79k 輸入、9.7k 輸出 token）乘 LiteLLM 價目表，lite 約 US$0.05、3.8-flash 約 US$0.10；一個完整專案估計 Flash 約 US$0.2～0.3，以 Google 帳單為準。免費 Flash 每天只有 20 次，連一個完整專案都跑不完。這是使用者要花錢的決定，待回覆；Muse Glimmer 與 Anthropic 照舊不採用 | PM |
| 2026-12-20 | ✅ 驗收架構師第一批 pen.dev 後端：①docs/ProdVigator_9步對照表.md（三條硬規則、9 步 × stage／gate／API、每個數字的來源表、第 4～6 步資料結構 persona_debate／gap_questionnaire／evidence_report，證據只收逐字稿文字檔，問卷不寄出只能複製或下載、新 graph 順序與人天）；②快照與清單新增 mode／status_label／pending_action，Dev A 外殼用；③「略過」語意：`__skip__` 視為還沒說，記進 pm.skipped，#0 可以假設但要標 ai_guess，不重問；④第 9 步 MVP→路由用 design_spec.pages[].maps_to_feature＋route，巡檢 route 待 Dev B 存進 poc_meta。PM 重跑 test_pending_action＋test_skip_answer 3 passed；全量測試等 select_pain 做完一起跑。Demo 是否預設開啟第 4～6 步（options.validation），等第 4～6 步做出來再決定 | PM |
| 2026-12-20 | ✅ 驗收 Dev A 新介面第一批（#/next，舊介面不動）：外殼（側邊欄、右上 pill、stepper、專案導覽、手機版）、第 1 步（與 pen.dev 幾乎一致）、第 2 步右欄（一次一題、略過送 __skip__）。PM 看過並排圖 cmp-1／cmp-2，重跑 tsc 和 vite build 都通過。同意的偏差：placeholder 不提檔案（還不能上傳）、標示「語音由瀏覽器（Google）辨識」、1→100 標「即將推出」。還沒對上的：第 2 步中間的需求草稿（等 field_sources）、選項第二行說明（options 改成 {label, desc}，#0 要產出）、專案短名稱 title；這三項已轉給架構師和 AI 工程師。PM 決定：Manrope 字型打包在本機，不用 CDN；第 2 步中間有真資料、第 3 步接上之後，才把預設 #/ 切到新介面 | PM |
| 2026-12-20 | ✅ 驗收 UIUX 第一批：design/prodvigator_0to1/tokens.css（--pv-*，數值用 pencil MCP 讀 .pen 節點，不是目測）＋SPEC.md 第 0～3 節。對比微調核准：text-tertiary #6B6A74、text-brand #9D5A23；第 8 步提案主色 A #BF5715、B #0E8385，三個提案的主要文字對比 12.67／12.99／18.88。PM 決定：①收合側邊欄在 Logo 左邊加展開鈕；②寬度 ≥1280 照設計，768～1279 側邊欄自動收合，<768 手機直排；③不另外發明 IdeaBrief.inferred，統一用架構師 §4.1 的 field_sources（ai_guess）和 meta.draft，選項說明與 questions[].field 的 schema 由架構師定；④略過送 "__skip__"，以架構師的實作為準；⑤第 1 步提示字以 SPEC 為準。Dev A 開始改用 tokens.css；Dev A 也改從 fake 資料先做第 2 步中間、第 3 步、第 7 步，目標 12/23、12/26、12/29；字型 Manrope 與 Noto Sans TC 都打包在本機 | PM |
| 2026-12-20 | PM 決定：字型維持本機打包 Noto Sans TC 500／700／800＋Manrope 700／800。#/next 首頁冷快取總傳輸約 1.4MB，其中字型 722KB，只下載用到的字塊；Demo 在本機跑，可以接受。舊介面也會用到 Noto Sans TC，沒關係；首次載入的字型閃動（swap）可以接受 | PM |
| 2026-12-20 | ✅ 驗收 AI 工程師 503 過載備援（llm.py）：備援鏈 gemini-3.5-flash-lite → 3.1-flash-lite → 3.1-flash-lite-preview → gemma-4-26b-a4b-it，最後才是 3.8-flash（要先過 can_use("strong")，保留額度不動）。同一個模型最多短重試 2 次，等待 ≤15 秒；剛過載的模型 60 秒內排到最後試；備援模型 404 或 429 就跳過；主模型 429 照舊丟 QuotaExceeded；全部失敗時錯誤訊息逐一列出每個模型的原因。可以用 LLM_FALLBACK_<TIER> 覆蓋，.env 沒動。排除的模型：2.5-flash-lite（404）、2.5-flash／flash-lite-latest（同一個額度池）、3.7-flash／3.5-flash（其實是 Flash）、gemma-4-31b（自己也 503）。真模型驗證 7 次，都是 lite 或 Gemma：3.1-flash-lite 3.6 秒、preview 4.4 秒，JSON 結構都正確；Gemma 31.7 秒，外面多包一層 []，已改成自動拆包。PM 重跑 test_fallback 17 passed、AI 工程師的三個資料夾 171 passed。備援模型的每日免費額度官方沒有公開，要使用者到 AI Studio 的 Rate limit 頁才看得到。DB 的 llm_usage 要加 fallback_from 欄位，已派架構師 | PM |
| 2026-12-20 | PM 決定：1→100 入口文字用「尚未開放」，不用「即將推出」，因為不暗示時程。已通知 UIUX、Dev A、架構師。UIUX 的 SPEC 已照 PM 的 4 項決定更新；UIUX 還有 4 點等架構師確認（confirm_brief 時草稿列的資料來源、判定條件、必要功能／限制兩列、「就照這樣開始」要送什麼），確認前先停用不畫 | PM |
| 2026-12-20 | ✅ 驗收 Dev B 第 8、9 步中間區：Step8Styles（3 個提案卡；字級與對比只顯示程式量得出來的值；手機框用真截圖，沒有截圖就寫「這個提案還沒有實際截圖」）、Step9Prototype（畫面清單、iframe 內嵌真 POC、試用卡 N/M、ZIP；92%／22 個可點／412 KB 這類數字一律不放）；後端 dev/style_previews.py（每個提案 build 真 POC 並截 3 張圖，不呼叫模型）、模板支援 tokens.font_size、save_audit 把巡檢 controls 存進 poc_meta.json。PM 重跑 test_style_tokens＋test_style_previews 9 passed；Dev B 全量 379 passed。PM 決定：「先 build 3 個 POC 再選風格」要做，測完後由架構師排在 select_pain、concept 之後接進 graph，demo bundle 在 1/3～1/5 一起重錄。UIUX 要補深色提案的 tokens（surface、muted、line、accent）、key_screens、font_size | PM |
| 2026-12-20 | 🧪 測試窗口規則（重開系統給使用者測台語前）：後端沒有 --reload，但部分模組是執行時才 import，POC build 會讀模板，前端是 vite 熱更新。所以 5 人要把改動收到可跑的狀態後暫停寫入 backend／frontend／poc-runtime／shared，docs 與 design 的文件可以寫。PM 等 5 人都回「已暫停」後跑一次正式全量 pytest，再開系統；使用者說「測完」後才恢復寫入。AI 工程師那次全量測試因為架構師 14:52 改了 db／usage／models 而不可靠，已請他停掉 | PM |
| 2026-12-20 | ✅ 5 人都已暫停，改動都在可跑的狀態。PM 跑正式全量 pytest：387 passed、7 deselected、0 failed（5 分 48 秒）。架構師這輪加了 select_pain 關卡（預設開），但舊介面還不能顯示這一關，所以 PM 用 IDEA2POC_PAIN_GATE=0 開系統給使用者測台語（test8.db，LLM_USE_RESERVE=0，已確認後端程序的環境變數）。架構師待寫入的 3 個小修：_questions_message 支援 {label,desc}、meta.draft、selected_pain_ids／pain_refs。PM 決定：新介面第 3 步驗收前，select_pain 應預設關閉，測完後請架構師改 | PM |
| 2026-12-20 | ✅ UIUX 交出第 1～9 步完整 SPEC（約 1,640 行）與 tokens.css，比 12/22 提早。設計裡的假數字和不實文案全部改掉或標「不畫」，例如 PTT 187／412、92%、「機敏資料留在地端」、「寄給 2 位藥師」；證據只收逐字稿，AI 模擬與 AI 估計都要標示。對比修正：提案 A 主色 #B65314、B #0E7D7F，白字與淺底上當文字兩種用法都 ≥4.5。PM 決定：第 8 步的「調整」要開（select_style allow_text=true），由 #2 依文字調整 tokens，不能低於 a11y 下限，做不到要誠實說；改完由 Dev B 重截預覽圖。測完後再做 | PM |
| 2026-12-20 | 使用者：「繼續更改，我先不測試」。PM 關閉系統，5 人恢復寫入。順序：架構師先做 3 個小修並通知 AI 工程師，把 select_pain 改成預設關閉（新介面第 3 步驗收後再改成預設開），之後依序做 /concept → by_feature → build_style_previews 接線 → select_style allow_text → 第 4～6 步；AI 工程師做 #0 新欄位，再做第 4～6 步的 agent；UIUX 照 SPEC 9.1 改 #2（3 套提案、打字調整）；Dev A 做第 2 步中間接真後端、第 3 步、第 7 步；Dev B 做第 8、9 步的整頁並排截圖、實測預覽秒數、補 SPEC 欄位。第 11 節第 7 項：Demo 只做 ZIP 下載，單一 HTML 等 1/3 之後再評估。台語清晰度還沒測，所以 commit／push 仍然暫緩；未 commit 的檔案已達 98 個 | PM |
| 2026-12-20 | ✅ 驗收 Dev A 第 1～3 步 1440 並排圖（fake 資料）：第 2 步需求草稿（AI 推測標籤、缺的列高亮、就照這樣開始）、第 3 步痛點分群（N 則引用、依引用則數排列且註明不代表聲量、不畫「誰在抱怨」、多選採納）都和 pen.dev 幾乎一致；差異都來自 SPEC 或資料誠實。還要補：右欄底部的對話輸入框與 Agent 狀態列（pen.dev 一直顯示）、頂列版本下拉（SPEC 3.2）。真後端驗證等架構師小修和 #0 完成後再做 | PM |
| 2026-12-20 | 🧭 使用者決定（取代 12/13 那列「3 個預錄須用真 LLM 重錄」）：預錄專案只留 1 個，等新介面定案後（約 1/3～1/5）用 lite 錄一次，當 Demo 當天的保險（約 50 次呼叫，約占一天免費額度 1 成，不花錢）。寵物、咖啡兩個佔位要刪，因為內容其實是教科書，Demo 會穿幫。已派架構師：rm 兩個檔、demo_check 改成需要 1 個、demo_record --all 只錄 Demo 主題、demo_up 提示文字、DEMO_RUNBOOK 改成 1 個。首頁 3 個範例點子保留。錄哪個主題，等使用者決定 Demo 主題（教科書或藥）；使用者已核准錄這 1 次，只用 lite | PM |
| 2026-12-20 | ✅ Dev A 第 7 步（fake）：研究中心的「產品方向」入口卡、select_mvp 改成「概念書裡有 1 題等你回答」→ 彈窗（7 段、來源標籤、沒有產生的段落寫「這一段這次沒有產生」、還沒驗證的列表）、決定卡（送建議功能，或修改複選＋補充）；另做了版本下拉（舊版只列出，不能切換）。右欄底部輸入框一直都在，之前是截圖裁掉的。PM 決定：Persona 人物卡等第 4 步 persona_debate 有真資料再接，不用假人物；第 7 步要補 pen.dev 並排圖 | PM |
| 2026-12-20 | ✅ 驗收 Dev A 第 7 步並排圖（fake）：入口卡（v1・5／7 段有內容、2／6 項 5W1H 有證據、3 個建議功能、4 處還沒驗證）和彈窗都和 pen.dev 一致；80% 驗收門檻這類數字不畫。PM 決定：彈窗右欄要做成和主畫面同一份完整聊天元件（照 SPEC 5.2(a)，兩邊狀態要一致）；入口卡補書本圖示和 chevron；競品數有研究報告才顯示 | PM |
| 2026-12-20 | ✅ 驗收 Dev A 第 7 步修正：入口卡補了書本圖示和 chevron；彈窗右欄改用和主畫面同一份 Flow，開彈窗時主畫面的聊天欄變空殼，只有一份 Flow 在跑，狀態一定一致（Playwright 驗過送出後 POST 正確並關窗）。PM 重跑 tsc 通過。Dev A 進度遠超時程，接著用 fake 做第 4～6 步前端（照 SPEC 和對照表 §4.3～4.5） | PM |
| 2026-12-20 | 🧭 使用者定案：Demo 主題用教科書（大學生二手教科書交換），不用 pen.dev 範例的「藥問就問」。預錄的那 1 個就是 textbook。已通知架構師（demo_record 預設 textbook，RUNBOOK 主秀與備援都以教科書為準）和 UIUX（#2 給教科書題的 3 套提案要能上台）。注意：台語語音只在長輩情境出現，教科書主秀不會用到 | PM |
| 2026-12-20 | 📦 使用者要求 commit 並推上 GitHub（取代「等台語念清楚才 commit」的條件；台語清晰度仍未實測）。5 人都暫停、改動在可跑狀態後，PM 跑正式全量 pytest：434 passed、7 deselected、0 failed（6 分 07 秒）；tsc 和 vite build 都通過。commit 內容：外行台語 TTS、503 過載自動換模型、新介面 #/next（第 1～9 步，其中 4～6 步只編譯過、還沒驗證）、select_pain／concept／by_feature／poc/controls、#0 的 0→1 欄位、#2 長輩提案與打字調整、Dev B 第 8、9 步與 style_previews、預錄檔改成 1 個（刪掉寵物、咖啡）、design/prodvigator_0to1（SPEC、tokens、匯出圖約 17MB）。commit 前檢查：沒有金鑰、.env、.db、錄音、模型、tts/ | PM |
| 2026-12-13 | ⚠️ `backend/demo_bundles/` 3 個檔是 LLM_MOCK 佔位（寵物、咖啡內容實為教科書），金鑰到位後須用真 LLM 重錄（預算 3 USD） | PM |
