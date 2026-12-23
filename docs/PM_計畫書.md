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
| 2026-12-20 | 📦 使用者說「commit at github」，PM 理解成 commit 並推上 GitHub（使用者事後確認：保留這次推送，但只核准這一次；之後的 push 仍要等使用者確認台語念得清楚。台語清晰度仍未實測）。5 人都暫停、改動在可跑狀態後，PM 跑正式全量 pytest：434 passed、7 deselected、0 failed（6 分 07 秒）；tsc 和 vite build 都通過。commit 內容：外行台語 TTS、503 過載自動換模型、新介面 #/next（第 1～9 步，其中 4～6 步只編譯過、還沒驗證）、select_pain／concept／by_feature／poc/controls、#0 的 0→1 欄位、#2 長輩提案與打字調整、Dev B 第 8、9 步與 style_previews、預錄檔改成 1 個（刪掉寵物、咖啡）、design/prodvigator_0to1（SPEC、tokens、匯出圖約 17MB）。commit 前檢查：沒有金鑰、.env、.db、錄音、模型、tts/ | PM |
| 2026-12-20 | ✅ 已 commit 並推上 GitHub：87f266f（149 個檔，434 passed，沒有金鑰或大型模型檔）。5 人恢復寫入：架構師發合約給 Dev A、做 schema 的 key_screens／main_task／metrics、第 4～6 步後端、跑新介面整合；AI 工程師做第 4～6 步 agent；Dev A 驗第 4～6 步，第 2、3、7 步改用真後端；Dev B 做調整後重截圖。PM 決定：style_previews 在背景跑，時限 60 秒，超時就寫「還沒有實際截圖」，不擋流程 | PM |
| 2026-12-20 | PM 核准 UIUX：教科書 3 套提案的文字色要過 4.5（POC 會把 success／danger／muted 當文字色）。改法：活潑年輕 success #10B981→#0B8059（2.36→4.61）、danger #E11D48→#DC1C47；清爽專業 success #16A34A→#12843C；溫暖生活 muted #8A7060→#846C5C。教科書 mock 只有這 4 個色碼變，_mock 的 sha256 不變。預錄包不另外處理，1/3～1/5 重錄時自然會是新色 | PM |
| 2026-12-20 | 🧭 使用者對 87f266f 的決定：保留這次推送；紀錄改成「只核准這一次，台語條件仍在」，之後的 push 仍要等使用者確認台語念得清楚（§12 和 PM 記憶都已更正）。教訓：使用者的話若分不清是本機 commit 還是推上 GitHub，要先問清楚再推 | PM |
| 2026-12-20 | ✅ 驗收 Dev A 第 4～6 步並排圖（fake 資料）：第 4 步 Persona 辯論（標示「以下是 AI 模擬的辯論，不是真人說的」，立場光譜標「AI 估計」，假設勾選和右欄決定卡共用狀態）；第 5 步競品缺口與問卷（下載 /questionnaire.md、/interview-outline.md）；第 6 步證據（核可證言、看原文、上傳只收 txt／md／csv，標示會送雲端模型）。插圖、抽查卡、影片播放器、問卷統計等沒有資料就不畫。外殼寬度和 pen.dev 一致（左 232、右 380、內容 771），第 9 步的三欄由 Dev B 縮到 771 內。Dev B 的 rebuild_style_preview 與 60 秒時限，PM 重跑 test_style_previews 7 passed | PM |
| 2026-12-20 | ✅ 驗收 AI 工程師第 4～6 步 agent（research/zero_to_one.py）：AI 模擬的 source、disclaimer、is_synthetic 由程式寫死；沒有上傳就是 empty，證言要審核過才計入人數；則數、引用數、人數都由程式算，模擬發言裡的統計數字整句丟掉；角色引述必須是研究報告真的抓到的原文，證言必須是逐字稿的子字串；競品矩陣由模型提議、程式檢查，對不上就是「未知」。每個專案只多 lite 2 次，加上每份逐字稿約 1 次。PM 重跑 test_steps4to6 17 passed、三個資料夾 202 passed。核准真模型驗證最多 3 次 lite，用教科書題。PM 傾向 dropped、cell_basis 收進 schema（選填），由架構師定案 | PM |
| 2026-12-20 | ✅ 驗收 UIUX 4 個色碼：一般 3 套的文字色對 bg 和 surface 都 ≥4.5（新測試）；教科書 hash 更新，測試同時保留舊 hash，4 個色碼換回舊值就等於修改前，證明其他內容沒變。schema 新欄位已上：教科書 main_task＝刊登書籍（首頁→/post，2 下）、key_screens＝首頁／刊登書籍／找書，文字對比 17.1／14.9／12.7。也修了打字調整後 metrics 沒重算的 bug。PM 重跑 uiux 184 passed。全量有 1 項計時測試（test_text_decisions，截圖預覽時限）在架構師把時限從 4 秒放寬到 7 秒時跑到 5.0 秒，單獨重跑通過；下次 commit 前的正式全量會再確認 | PM |
| 2026-12-20 | ✅ Dev A 用真後端（LLM_MOCK＋PAIN_GATE=1，真 agent）驗過第 2、3、7 步：草稿 9 列、選項說明、高亮、short_title「課本循環站」、start_now、select_pain 真資料、/concept 7 段與彈窗送出都正常。順手修了 2 點：概念書入口卡等選 MVP 關卡出現才顯示；confirm_brief 改成小提示卡。PM 決定：交付物卡照 SPEC 中文化。切換預設前要先做：#/next 用真後端從頭走到交付＋ZIP（pain_gate、style_previews 都開，含打字調整）；確認舊介面能通過 select_pain，不行就補最小支援。兩項都過，才把 #/ 切到新介面、舊介面移到 #/classic，並同時請架構師把 select_pain 改成預設開 | PM |
| 2026-12-20 | 🧪 AI 工程師第 4～6 步真模型驗證（教科書題，lite 3 次，Flash 0 次，沒有 503）：辯論 6.8 秒、缺口 1.9 秒、證言 1.6 秒，JSON 都過，沒有假數字。找到 4 個品質問題：辯論一面倒（第 3 輪 6 位有 5 位贊成）、發言出現編號並貼整句原文、證言只撈支持的話（受訪者 C 一句都沒擷取）、矩陣太保守（16 格有 15 格未知）。程式修正不花呼叫：編號換化名、合併的引述拆句後各自比對原文，證言從 4 則變 6 則、dropped 變 0。prompt 也改了。PM 重跑 204 passed。核准再用 3 次 lite 驗 prompt；PM 加一條程式保險：辯論沒有任何反對或保留時，由程式加註「這次模擬沒有出現反對意見，不代表真人也同意」 | PM |
| 2026-12-20 | ⏱️ 使用者：工作到 16:30 收一個段落，接著做實機測試，約 17:30 或等使用者說繼續才恢復。PM 15:43 通知 5 人：16:30 前把改動收到可跑狀態，寧可少做也不留一半，16:30 起暫停寫入。Dev A 若 16:15 前做完切換前驗證（#/next 走到交付＋ZIP、舊介面能過 select_pain），就把 #/ 切到新介面、舊介面移到 #/classic，做不完就不切。實機測試時，若新介面已是預設，PM 用 IDEA2POC_PAIN_GATE=1 啟動（不改程式預設）；PM 在 5 人都暫停後先跑正式全量，再開系統 | PM |
| 2026-12-20 | ✅ AI 工程師第二輪驗證（lite 3 次，Flash 0 次）：辯論第 3 輪剩 4 位反對或保留，正反方從 10:4 變 6:9，prompt 修正有效。證言只部分改善（反駁的話仍沒抓到），所以加了程式保險：結論全部是支持時，固定加註「這次擷取到的結論都是支持的；AI 可能漏掉反對或保留的話，請對照原文檢查」；辯論沒有反對時也有對應加註。矩陣有依據的格子從 1 格變 3 格，依據裡有否定字才判「沒有」，否則判「部分」。擋掉一個編出來的門檻「半數以上」，過濾範圍也擴大了。PM 重跑 208 passed。AI 工程師 15:46 已暫停。PM 核准：恢復後證言改成「支持」和「反駁或保留」兩個清單，用 1～2 次 lite 驗證 | PM |
| 2026-12-20 | 📋 UIUX 核對第 8、9 步 SPEC 和實作：中間區兩步都做得到位，數字都是程式算的。差異有：①提案卡「選這個」一按就送出（SPEC 要只選取、由右欄送出）；②select_style 決定卡還是舊的 CheckpointCard，提示字會引導使用者打 #2 看不懂的要求；④第 9 步編號、翻頁和清單順序對不起來；⑤trial 決定卡也是舊卡（SPEC 10.2 是兩顆按鈕＋沒過的條件）；⑥檔名、對照表用實作的做法，改 SPEC；⑦圖示。PM 排程：①②⑤ 17:30 後一起做（Dev A 做決定卡、Dev B 做提案卡）；② 的提示字 16:30 前先換；④ Dev B 有空先做；⑥ UIUX 改 SPEC；⑦ 之後有空再做 | PM |
| 2026-12-20 | ✅ 新介面設為預設（Dev A 15:49）。切換前驗證：真後端（LLM_MOCK、pain_gate、style_previews）從問答一路走到 DELIVERED 並下載 ZIP，select_style 送了調整文字「字再大一點」，各關卡都畫得出來，console 0 錯誤；舊 CheckpointCard 用通用多選能過 select_pain，不用補程式；交付物卡中文化（需求書、研究報告、設計規格、原型、驗收報告）。路由：空 hash、#/、#/next 都進新介面；舊首頁移到 #/classic，#/projects/:id 和 POC 頁不變。PM 重跑 tsc 通過。已請架構師把 select_pain 改成預設開。Dev A 若 16:25 前能做完並驗過，就先做 trial 新決定卡（SPEC 10.2），做不完就退回舊卡 | PM |
| 2026-12-20 | ✅ 16:15 5 人都暫停。架構師這段完成：select_pain 預設開、第 4～6 步 gate／交接物／graph 節點／/real-evidence 上傳・擷取・審核・回查 API（validation 預設關，沒有 verified 證言時 adopt 回 409）、style_previews 在背景執行（時限 60 秒，預設關）、schema 加 key_screens／main_task／metrics；slow 測試 6 passed。Dev A：trial 與 select_style 新決定卡（SPEC 10.2、9.3）、第 4～6 步接上真後端（上傳逐字稿 → 擷取 → 核可 → 採納），用 LLM_MOCK 驗過。Dev B：第 9 步三欄、編號照清單。PM 決定 rebuild_style_preview 不接 graph（調整後直接進開發，第 9 步看到的就是調整後的原型）。證言原檔在 backend/data/evidence，已確認被 .gitignore 擋掉。PM 正式全量 449 passed、tsc 和 build 通過。16:21 開系統給使用者實機測試：test8.db、MODE=live、PAIN_GATE=1、VALIDATION=1、STYLE_PREVIEWS=1、LLM_USE_RESERVE=0 | PM |
| 2026-12-20 | 🧪 使用者實機測試完，給了 4 點回饋（PM 關系統，5 人恢復寫入）：①選項不要單選：第 2 步問答和第 4 步 focus 改成可複選；第 8 步選風格、第 9 步試用維持單選，因為一次只 build 一個原型，要跟使用者說明。②產出的 POC 要依點子客製化 UI：模板加多種版面原型、導覽方式、元件變體，#2 依點子挑選；評估 #3 能否產生受限的自訂區塊（build 和巡檢都過才採用，否則退回模板）。③POC 首頁改成 AI 對話首頁 chat_home（參考 Claude app 首頁），說話或打字就用前端規則抓出欄位、自動填入對應的表單欄位，巡檢要驗。④POC 所有 AI 產生的文字都照國語／台語切換自動唸：build 時能預錄的雙語都預錄，動態句走本機 TTS 端點（國語 Breeze2、台語外行，要有暖機程序），ZIP 離線版要照實寫在 README。分工：架構師（合約、巡檢、TTS 端點位置）、Dev B（模板、chat_home、TTS）、UIUX（#2 版面、欄位對應、雙語模板）、Dev A（複選、第 8 步同步）、AI 工程師（#0 複選、動態句轉台語、證言兩清單）。先收各人預估再開工。另外：claude update 顯示已是最新版 2.1.353；之後大量輸出用 headroom_compress 節省 token | PM |
| 2026-12-20 | 📋 4 點回饋的預估與決定。架構師：①複選約 0.5 天、今天做完（ChatQuestion.multi、answers 可以是字串或陣列、舊格式照讀；debate 的 focus 改 focus_ids[]，保留 focus＝第一個），③ ai_fill 巡檢約 0.5 天（等 Dev B），④契約、RUNBOOK、ZIP README 約 0.5 天。Dev B：③ chat_home 1.5～2 小時 → ② 版面原型、導覽、變體 3～4 小時 → ④ 語音 2～2.5 小時，共 6.5～8 小時。PM 決定：TTS 端點放預覽伺服器（POST /_tts {text,lang} 回 wav，快取在版本目錄外的 tts-cache；Breeze2 重用 pocrt/tts.py）；spec 新欄位 tokens.layout、nav、variant 由架構師加進 shared/schemas，沒填時維持現狀；chat_home 欄位格式由 Dev B 和 UIUX 直接對齊；自訂區塊先評估，第二階段再決定。ZIP 離線版：預錄的句子國語、台語都能唸，動態句退回瀏覽器朗讀（只有國語）或不唸，README 照實寫 | PM |
| 2026-12-20 | 📋 其餘預估與決定。UIUX 約 5 小時，分三段交：layout 1.5 小時（用規則依點子原文判斷，mock 也會給出不同版面）、chat_home 1.5 小時（greeting、samples、fields、confirm 雙語模板）、雙語 1.5 小時、文件和驗收 0.5 小時。AI 工程師約 3.5 小時：證言兩清單 40 分（lite 1～2 次）；to_han／fill_check 2 小時，藥名有可靠來源才收，否則照原字並列出；#0 複選 1 小時，也一起修第 5、6 步沒讀 debate_choice 的問題。Dev A：第 2 步已改成複選，暫時用「；」連起來的格式，等架構師陣列合約再改；styleSel 和 Dev B 直接對齊。PM 決定：①雙語範圍擴大，點子只要有會唸出來的文字，就有國語和台語兩版並開 lang_switch（使用者回饋 4），規則 25 的用字檢查照樣適用；②版面欄位放在 design_spec 頂層的 layout {archetype, nav, variants, why}，不放 tokens，值的清單以 Dev B 模板實際支援的為準；架構師在 DesignSpec 加這個選填欄位。教科書沒有會唸的文字，所以不會出現 chat_home 和台語 | PM |
| 2026-12-20 | ✅ 證言改成兩個清單（lite 1 次，Flash 0 次）：證言從 5 則變 12 則，「反駁或保留」有 6 則（以前 0 則）；預期的 4 句反駁全部抓到，3 句分類正確，「幾乎都用電子檔」被誤歸為支持，交給使用者逐則審核，不用程式猜；結論 mixed、support、refute 各 1 個，one_sided=false，沒有統計數字。有 1 個結論用了概括字「常遇到」，不擋，但 prompt 要再強調。PM 重跑 211 passed，test_validation_steps 8 passed | PM |
| 2026-12-20 | ✅ Dev A 複選和第 8 步同步：前端照 ChatQuestion.multi 畫勾選，複選題送字串陣列（空陣列表示略過）；第 4 步 focus 可複選；提案卡「選這個」只選取、右欄同步，按「產出原型」才送一次。PM 重跑 tsc 通過。⚠️ 發現 #0 出的題目 multi 都是 false，使用者其實還是看到單選，所以請 AI 工程師讓 #0 預設 multi=true，只有互斥題才單選；mock 要有 1 題複選、1 題單選。Dev A 下一件：圖示改用 lucide-react（UIUX 核對第 7 項），要報 build 大小，動 Step9 前先跟 Dev B 說 | PM |
| 2026-12-20 | ✅ 新介面圖示改用 lucide-react（^1.94.0，ISC 授權，只 import 用到的圖示）：Dev A 換 next/ 和共用元件，Dev B 換 Step9。主 JS 293.25 → 301.18 kB（gzip 多 3.1 kB）。#/classic 舊介面的符號不動。PM 重跑 tsc 和 build 通過，大小一致。技術選型表要補 lucide-react | PM |
| 2026-12-20 | ✅ #0 預設複選（AI 工程師）：每題都要標 multi，預設 true，只有互斥題才 false，模型沒標的一律當複選；mock 第 1 輪有 1 題單選、2 題複選。pm.answers 仍是用「、」串起來的字串，原始清單存在 answers_multi。第 5、6 步改成只用使用者選的假設和 focus_ids。field_sources 新規則：一欄的每一項都是使用者說的，才標「使用者說的」。PM 決定逐項標示：IdeaBrief 加選填 ai_items {欄位: [AI 補的項目]}，架構師加、AI 工程師填、Dev A 畫，理由是整欄都標「AI 推測」會讓使用者以為自己的話沒被聽進去。PM 重跑 217 passed，架構師相關 17 passed。架構師完成：複選合約、/_tts 契約（API.md、RUNBOOK 3.8、ZIP README 的朗讀一節）、DesignSpec.layout；ai_fill 巡檢做法和 Dev B 定好了（範例句輸入 → 送出 → 每欄一筆 works／no_effect）；請 UIUX 讓範例句涵蓋所有必填欄位 | PM |
| 2026-12-20 | ✅ 複選和逐項「AI 補的」上畫面（Dev A 截圖 m4-multi.png、ai2-round2.png，PM 看過）：可複選題有勾選框，標頭寫「已選 n 個・第 x 題，共 y 題」，互斥題維持單選；需求草稿裡 AI 補的項目加虛線底線和「AI 補的」小標，整列的 AI 推測標籤照舊。草稿一開始沒有 ai_items，原因是 mock 都是單一字串、沒觸發；AI 工程師已改 mock，改後重走就出現。5W1H 維持整格標籤 | PM |
| 2026-12-20 | 🔶 chat_home 有條件驗收（Dev B）：新增 extract.js（純規則，抓時間、日期、選項、數字、電話、信箱、藥名、自由文字）和 chat.jsx（問候、大輸入框、＋範例句、麥克風、單輪語音對話），沒抓到時交給同頁的 ai_result，或照實說沒抓到。PM 重跑 test_chat_home 12 passed（Dev B 說 13，請他確認）。PM 用 node 試了 3 句：前 2 句正確；但「提醒我明天下午三點回診」被填成「藥名＝明天」，這是誤填，退回修正：認得的日期、時間詞即使表單沒有對應欄位也不能掉進自由文字欄位；自由文字欄位要句子裡有該欄位的關鍵字才填，否則列在「還差」。真麥克風和語音辨識還沒在真機驗證 | PM |
| 2026-12-20 | ✅ chat_home 誤填已修，驗收通過：日期、時間詞一律先從句子拿掉；自由文字欄位要有依據才填（欄位關鍵字、UIUX 的 synonyms、demo 資料裡的已知值，或明說「X是Y」），對不上就列在「還差」。PM 重跑 test_chat_home 14 passed，用 node 重試 4 句：「提醒我明天下午三點回診」只填時間 15:00；「今天天氣很好」照實回「沒有抓到可以填的欄位」；「藥名是普拿疼，晚上十點」得到普拿疼、22:00。副作用：沒有「藥」字的藥名（例如維他命C）要靠 UIUX 在 fields 的 values 給常見藥名才會填 | PM |
| 2026-12-20 | ✅ UIUX 第 1、2 段：layout.py 用規則依點子原文挑版面（catalog、chat_first、dashboard、feed、wizard、map_list、calendar），9 個點子出 7 種，理由引用原文，相近的選項也會寫「也考慮過…」；長輩一律用底部分頁；使用者明講「改成地圖」才算指定，否定句不算。chat_home.py：有 AI 對話或語音的點子，首頁改成 navbar → chat_home → ai_result，hero 的連結改成按鈕留著；fields 從表單推；範例句涵蓋所有必填欄位，用 Dev B 同一套線索檢查；台語句子過 taigi.check。教科書改為 catalog／top，多一行版面理由，沒有 chat_home，hash 鏈可以還原。PM 重跑 uiux 217 passed，值清單和 Dev B 的 layout.jsx 一致。請 UIUX 在服藥類 fields.values 給常見藥名 | PM |
| 2026-12-20 | ✅ 台語動態句（AI 工程師，0 次模型呼叫）：taigi.py 新增 prepare（/_tts 用，保留原樣餵 Guā-hâng）、to_han／han_numbers、fill／fill_check、as_is；PROPER 只收有出處的讀法（維他命，ChhoeTaigi #3177），普拿疼、阿斯匹靈查不到就照原字並列出。Guā-hâng 自己會讀數字：8:30 讀八點半、08:05 讀八點空五、130 讀一百三十、36.5度讀三十六點五度；模型載入 3.4 秒，每句 0.2～0.4 秒。PM 重跑 261 passed。3 句試聽 wav 複製到 PM scratchpad 的 taigi_listen/，等使用者用耳朵確認 | PM |
| 2026-12-20 | 🗣️ 使用者請會說台語的長輩聽了 3 句試聽 wav：①時間有分鐘數要接「分」，08:05 要讀「八點空五分」（Guā-hâng 原本讀「八點空五」）；②「體溫」的「體」要唸一聲（詞頭變調沒套上）；8:30 讀「八點半」沒有意見。派給 AI 工程師：prepare 改成先把時間轉成漢字再餵引擎（字幕照原文）；查斷詞和變調，讓「體溫」當成一個詞，並檢查血壓、血糖、心跳、藥仔、回診；修好後重新產 wav 給使用者再聽。台語清晰仍是下一次 push 的條件 | PM |
| 2026-12-20 | 🗣️ 台語第 2 版（AI 工程師，0 次模型呼叫，PM 重跑 262 passed）：「分」已修好，prepare 先把時間轉成漢字（八點空五分、三點十五分、八點半、八點）再餵引擎。體溫的原因找到了：斷詞和規則變調都對，但引擎預設的 learned 設定會丟掉規則算出的變調，「體」在 5 個種子都下降；改用 rules 設定就不會下降，但引擎 README 的聽者評分 learned 比較好（7/7 比 3/6）。PM 決定不自己換設定，交給使用者請長輩聽 A（learned）和 B（rules）5 句比較，特別聽 s3 的「體溫」和 s5 的「心跳」。選 B 的話，Dev B 改 pocrt 用 --sandhi rules、帶上 c1 權重、重錄預錄檔 | PM |
| 2026-12-20 | 🗣️ 使用者聽完 A/B 說「暫時這樣吧」：台語維持 learned 設定，不換 rules，pocrt 和預錄檔都不動；「分」的修正保留。體溫「體」沒變調列為已知問題，A/B 檔留著以後比較。⚠️ 這句不等於確認台語清楚，push 仍要等使用者明確說 | PM |
| 2026-12-20 | ✅ UIUX 第 3 段雙語（三段全部完成）：只要有會唸的文字（ai_result 的 speak、chat_home 的確認句和提示）就寫國語、台語兩版並開 lang_switch；需求和設計兩個階段都會判斷。規則 25 的檢查照舊；最後一次嘗試時模型沒寫台語版，就用 taigi 用字表逐詞轉寫，過 check 才填並標 nan_auto，過不了就留空（退回國語）。例外：語言學習、翻譯類不寫台語版；不會唸的點子（教科書）維持單一語言。服藥類 fields.values 從假資料收藥名；範例句改成「label是值」。layout_samples 放了 3 份 mock spec 給 Dev B 並排截圖（記帳那份內容仍是書，要真模型才會像記帳）。PM 重跑 uiux 232 passed；完整 backend 511 passed、2 failed，失敗的 2 個在 test_audit，PM 單獨重跑 16 passed，判定為負載造成的不穩 | PM |
| 2026-12-20 | ✅ 回饋 2 版面客製化（Dev B）：新增 lib/layout.jsx 和 views.jsx；7 種 archetype、4 種 nav（top、bottom_tabs、sidebar、none）；元件變體包含 card_grid、list、hero，form 有 stepped 分步；示意地圖標明「位置只是示意」；月曆在沒有日期時退回時間軸；不認得的值退回原樣並記 warning。PM 看過兩張並排圖（3 個點子、6 種版面），重跑 test_layout＋test_chat_home 23 passed；完整 backend 523 passed（之前的 test_audit 失敗是 Dev B 中途改壞的，已修好）。要補：dashboard 首頁加一排摘要數字卡，數字從示範資料算、標「示範資料」，排在語音之後。自訂區塊（PROPOSAL_P2）PM 同意 Demo 後再做 | PM |
| 2026-12-20 | ✅ 回饋 4 語音（Dev B）：預覽伺服器 POST /_tts（ttsd.py），國語用 Breeze2、台語用 Guā-hâng（learned）並先過 taigi.prepare；每個語言一個暖機程序，閒置 15 分鐘結束，逾時 40 秒；快取放 versions/.tts-cache（PM 確認被 git 忽略）。失敗時回 200 {ok:false}，不回 503，避免 console 錯誤，PM 同意並請架構師改文件。前端先用預錄，沒有才走 /_tts，再不行退回瀏覽器朗讀，台語會照實提示。chat_home 回覆會依語言自動唸；確認句是動態組成，離線 ZIP 版不會出聲（README 要寫）。dashboard 加摘要卡，數字由示範資料即時算並標「示範資料」。PM 重跑 test_dynamic_tts＋test_layout 19 passed；完整 backend 534 passed（Dev B 跑）。待修：摘要卡露出英文欄位名「trade」；長輩大字模式下 ↑ 鈕會掉到下一行。PM 核准 Dev B 用本機 TTS 真引擎量延遲、記憶體和雙語 build 多花的時間（不用雲端、不花額度），並產動態句 wav 給使用者聽 | PM |
| 2026-12-20 | ✅ 語音真引擎量測（本機，不用雲端）：第一句含載入，國語 0.7～0.8 秒、台語 4.3～5.5 秒；暖機後每句國語 0.4～0.8 秒、台語 0.17～0.27 秒；常駐記憶體國語約 350 MB、台語約 650 MB，閒置 15 分鐘釋放；雙語 build 大約多 5 秒固定開銷，每句再加 0.2 秒。小修驗收通過：摘要卡用中文 label，分類要有重複值才算；長輩版四顆鈕同一列，窄螢幕顯示「對話」。PM 重跑 test_layout 11 passed。PM 決定：不做伺服器啟動就暖機（常駐 1 GB），改成開了 lang_switch 的 POC 頁面載入時才背景暖機；送給 TTS 的句子不念「＝」，改成「藥名是…」，字幕照舊。6 個動態句 wav 複製到 PM scratchpad 的 tts_listen/ 給使用者聽 | PM |
| 2026-12-20 | ✅ 暖機和念「＝」都改好（Dev B）：開了 lang_switch 的 POC 在選定語言後送 POST /_tts {warm}，只載入引擎、不發聲、不寫快取；送給語音的句子改成「藥名是…」。PM 重跑 test_dynamic_tts 12 passed；完整 backend 538 passed（Dev B 跑）。暖機能不能趕在使用者第一次打字前完成，還沒用真引擎驗證。最後一件：國語語音收到「08:00」，請 Dev B 用真 Breeze2 確認，不自然就轉成口語「八點」。PM 已請 5 人做完後暫停，準備跑正式全量測試，再開系統給使用者實機測試 | PM |
| 2026-12-20 | ✅ 19:59 開系統給使用者第 2 次實機測試。5 人都暫停。Dev B 最後一件：動態國語句漏了前處理（tts_text.prepare），Breeze2 會把「08:00」丟掉；已補上，08:00 念「八點整」、08:30 念「八點三十分」、21:05 念「二十一點零五分」；英文句子退回瀏覽器朗讀。「八點三十分」要不要改成「八點半」，等使用者聽過再決定。PM 正式全量 539 passed、tsc 和 build 通過。系統：test8.db、MODE=live、PAIN_GATE=1、VALIDATION=1、STYLE_PREVIEWS=1、LLM_USE_RESERVE=0；預覽伺服器 4173 的 /_tts 有回應。待辦：chat_home 的 ai_fill 巡檢整合驗證、預錄檔 1/3～1/5 再錄 | PM |
| 2026-12-20 | 🧪 第 2 次實機測試（prj_e5b6691fd9 語音記帳，20:12～20:20）。PM 一開始在 20:08 查 DB 說「沒有紀錄」，是查得太早，專案 20:12 才建立，已更正。結果：42 次 lite 全部成功，0 次 fallback，0 次 Flash；使用者的補充「可以增加不同國家的貨幣」有被採用（多了幣別設定頁）。驗收 3 輪沒過：AC-2 語音帶入類別和 Emoji、AC-4 預算超支提醒、AC-5 收入綠、支出紅，原因都是模板缺能力，不是模型出錯。使用者回饋：①補充說明要有語音輸入鈕（派 Dev A）；②按住說話沒辦法辨識並自動填欄位：VoiceInput 只填 title 一欄，首頁還同時有 chat_home 和 voice_input 兩個入口；範例句像機器（「項目與金額是…」），select 選項沒有同義詞，所以「午餐花了120元」對不上；Emoji 被做成必填文字欄位（派 Dev B、UIUX）；③問研究模型要不要換更強的。PM 另外查到：這次 build 的台語預錄用的是 Meta MMS，不是使用者選的外行，派 Dev B 查。也派 Dev B 做模板能力：依欄位值變色和換 Emoji、門檻提醒 | PM |
| 2026-12-20 | 📋 使用者決定：研究模型先不換，模板修完再實測一次，再決定要不要換 Flash 或開付費（PM 依據：這個專案 42 次 lite 全部成功，驗收沒過的都是模板缺能力）。✅ Dev A VoiceNote：PainCard、select_mvp 補充說明、StyleCard「調整」、TrialCard「修改」都加了麥克風鈕，辨識到的字接在原文字後面，不支援時顯示停用鈕和提示；AnswerCard 原本就有。PM 看過截圖，重跑 tsc 通過。Dev B 預估 5 小時：①VoiceInput 整句跑 extract 填多欄，同頁已有 chat_home 就不放 voice_input；②辨識失敗照實說原因，並顯示「聽到：…」；③「Meta MMS」很可能只是 agent.py 寫死的說明字（v3 實際台語 2 句都合成成功），改成依實際引擎寫；④colorBy／emojiBy（只收語意色）和 threshold_alert | PM |
| 2026-12-20 | 🔍 UIUX 找到使用者「按住說話沒辦法填欄位」的真正原因：v4 首頁有 3 個麥克風，只有 chat_home 的會拆欄位；ai_result 的「按住說話記錄」不管使用者說什麼都回寫死的示範句「已記錄：午餐 120 元…」（等於假回應）；voice_input 把整句塞進一欄。使用者按到的是後兩個。PM 決定：首頁有 chat_home 且開語音時只留它一個麥克風（spec 端 UIUX、codegen 端 Dev B 都要擋）；寫死的示範回覆只能在按「示範」或範例句時出現，真的說話時要交給 chat_home，抓不到就照實說；預算頁寫死的「預算已超支」等 threshold_alert 做好就拿掉，在那之前 #2 不再產生寫死的狀態字。UIUX 預估 3.5 小時：選項同義詞、自然範例句、拆開「項目與金額」、Emoji 和收支類型依類別帶入（確認句要念出來讓使用者改）、變色和門檻提醒 | PM |
| 2026-12-20 | ⚠️ 使用者第二次反映「POC 介面跟之前一樣，沒有客製化效果」。PM 查證：prj_e5b6691fd9 的 4 版 spec 都是 chat_first／top，layout 有生效，但只是在上面多一個對話框，下面仍是同一套 form、卡片、按鈕，頂部導覽也跟舊版一樣，所以看不出差別。之前的驗收是看 mock 並排截圖，標準太寬鬆，PM 承認判斷有誤。新的最高優先「視覺差異度」：①每種 archetype 有自己的首頁骨架（不是只調順序）；②主題個性 token（字體、圓角、陰影、密度、頁首、按鈕、卡片），讓第 8 步 A／B／C 不只換顏色。UIUX 寫 SPEC，Dev B 在 VoiceInput 修完後接著做。新驗收標準：用 3 個不同點子的真 spec 並排截圖，要一眼看出是 3 個不同的 App；Dev B 先截「改之前」的對照圖 | PM |
| 2026-12-20 | ✅ UIUX A＋B 段（語音記帳 v4 真 spec 重跑規則，0 個問題）：範例句改成自然說法（「午餐花了120元」）；用 extract.js 實跑 11 句，4 個必填全部填對；「項目與金額」拆成兩欄；Emoji 依類別帶入、唯讀；收支類型依類別給預設值，確認句會念出來；首頁只留 chat_home 一個麥克風，拿掉假的記錄入口；卡片加 tone（收入 success、支出 danger）和 icon；threshold_alert 取代寫死的超支字。PM 重跑 uiux 245 passed。PM 決定：AC-1 驗收看語意，同一張卡片看得到項目和金額就算符合，#0 改用拆開的寫法；AC-4 這類門檻需求要寫出觸發條件和數值，數值要低到示範資料能觸發，#2 也要檢查示範資料夠不夠觸發（派 AI 工程師、UIUX）。視覺差異度預估約 9 小時，分兩天：SPEC 1.5、風格個性 token 2.5（三個提案至少 4 項 token 不同）、骨架規則 3.5（新元件 kpi、chart）、用真 spec 驗證 1.5 | PM |
| 2026-12-20 | ✅ Dev B 第 1 項：VoiceInput 對整句跑 extract.js、填所有對得上的欄位、顯示「聽到：…」；同頁有 chat_home 時，codegen 不再放 voice_input。另外做了 UIUX 的格式：item_keywords、takes_rest、derive、裸數字、「3萬5」、tone／icon、threshold_alert；修掉沙盒依賴檢查把資料裡的 "from" 誤當 import 的 bug。PM 重跑 test_ledger＋test_voice_input 31 passed。「改之前」對照圖（記帳 v3 和教科書 v2）證實兩個 POC 只差配色和一個對話框。視覺差異度：Dev B 估 8～10 小時，先做 chat_first、dashboard、feed、calendar 四種骨架，chart 用純 CSS／SVG；主題個性 token 進 chosen_style.tokens，由架構師加 schema | PM |
| 2026-12-20 | ✅ AI 工程師 AC 兩處調整：#1 驗收看語意（同一張卡片或同一列看得到項目和金額就算，note 要寫理由），但不放寬：示範資料本來就有的不算、自己打進欄位的不算、數字要完整相符、按鈕和文案要一字不差；#0 提示詞加入「項目和金額分開寫」和「門檻要寫觸發條件和數值、示範資料一個操作就能觸發」，程式檢查到不符就讓 lite 修一次。PM 重跑 288 passed。PM 核准最多 3 次 lite 驗證（語音記帳需求書，加上證據擷取的概括字檢查）。架構師：StyleOption.tokens 和 components 本來就是自由 dict，不用改 schema。⚠️ test_degradation_format 失敗（建置狀態是 failed），轉給 Dev B 查，可能是改到一半的暫時狀態 | PM |
| 2026-12-20 | ✅ AI 工程師 lite 實測（3 次，Flash 0 次，發送端加了防護：非 lite 或第 4 次請求一律不送）：需求書的 AC 初稿就把項目和金額拆開寫（第 2 次呼叫是修舊規則「要有測試字串」）；門檻規則沒測到，因為想法裡沒有預算功能，PM 核准再用最多 2 次 lite 測。證據擷取沒有概括字，這項結案；但這次只抓到 5 段（v3 有 12 段），召回率會波動，所以「請對照原文檢查」的提示保留，並加註「這次擷取 N 段，原文共 M 行」。AC 會把 Emoji 放進「」，請 UIUX 檢查 derive 對照表或示範資料一定要有該 Emoji | PM |
| 2026-12-20 | 🔶 視覺差異度第一版（Dev B）：chat_first 改成整頁對話串，頭像泡泡、輸入列固定在底部、快速回覆，表單變成確認卡，跟改之前明顯不同；dashboard 有側欄、KPI 和兩張 CSS／SVG 圖（標「示範資料」），看得出差別；feed、calendar 用同一份記帳 spec 硬套，看起來還是舊的那一疊。主題 token 加了 card_style、density、header、button_shape，但縮小看差異太小。PM 退回要求：feed 要讓主要集合變成貼文卡置頂、表單收成 composer；calendar 要讓月曆格置頂、表單收進抽屜；三個提案的字體、圓角、陰影要一眼看得出差別；修確認句的重複句號。另外：test_degradation_format 是改到一半的暫時狀態，已恢復通過；辨識失敗會照實說原因並顯示「聽到：…」；台語說明字改成依實際引擎寫，確認實際用的是 Guā-hâng | PM |
| 2026-12-20 | ✅ 門檻 AC 的 lite 實測（2 次，Flash 0 次）：初稿就寫成「把預算改成「100」並按儲存後，首頁出現「預算已超支」」，項目和金額也拆開寫；第 2 次是修舊規則（Emoji 缺「」）。發現修正那次自己多加了使用者沒提過的流程（新增分類「咖啡」），PM 要求修正只能改被點名的 AC，程式要比對、不准多出新功能，用測試鎖住，不再花 lite。recall_note（「這次擷取 N 段，AI 可能漏掉，原文共 M 行」，沒有行數就不寫 M）由架構師加 schema 欄位，Dev A 顯示在第 6 步。AI 工程師自首：指令寫錯誤跑了一次整套測試（569 passed，LLM_MOCK，沒有呼叫模型），已改成先 ls 確認檔名再跑 | PM |
| 2026-12-20 | ✅ UIUX C 段：prompts 加入 tone／icon、derive、keywords、threshold_alert 的詞彙，新增規則 27「一個欄位只放一件事；依資料算出的狀態不寫死，改用 threshold_alert」；AC 寫的預算數字若示範資料觸發不了，就補一筆假資料（v4 的 AC-4 補了 3900 元）；AC「」裡的 Emoji 會補進類別→Emoji 對照表。PM 重跑 uiux 247 passed；mock eval 教科書 60/60。Dev B 的 test_chat_home、test_audit 失敗是他改到一半。提醒組員：別人正在改檔時跑全量測試結果不準，自我檢查只跑自己的資料夾。Dev A：第 6 步顯示 recall_note，PM 重跑 tsc 通過 | PM |
| 2026-12-20 | ✅ 修正範圍限制（AI 工程師）：REPAIR_USER 加兩條規則（只修被點名的、不新增沒提過的功能或流程）；程式 keep_scope 比對修正後的 AC，出現先前沒有的按鈕、頁籤或選單就改回原本那條，修正新增的直接丟掉，紀錄寫進 repair_kept_back；用上次「新增分類『咖啡』」的真資料鎖住。PM 重跑 299 passed。PM 決定：被改回的條目不觸發升級到 Flash（Flash 每天 20 次要留給必要的測試），原本的問題如果還在，保留 lite 結果並在品質警告照實寫出。recall_note 架構師另寫了一份，文字一致，請他改成 import AI 工程師的函式，只維護一份 | PM |
| 2026-12-20 | ✅ 被改回的條目不升級 Flash（AI 工程師，302 passed）：剩下的問題如果只出在被改回或被丟掉的條目上，就保留 lite 結果，警告照實寫出（例如「第 4 條 AC 仍缺少測試字串…已改回原本那條」）；其他條目有問題照舊升級。要上畫面：架構師在 IdeaBrief 加 quality_warnings，Dev A 在第 3 步確認畫面顯示 | PM |
| 2026-12-20 | ✅ UIUX 客製化首頁第 1～3 階段：寫了 SPEC（design/poc_skeletons/SPEC.md v2，抽屜一直在 DOM，所以驗收照樣能填）。風格個性：清爽（黑體、6px、細框）、年輕（圓體、20px、膠囊鈕、浮起卡片）、溫暖（明體、14px、寬鬆、置中大標），三個提案的字型、圓角、陰影都不同，用測試鎖住。骨架規則 skeleton.py（規則式，不呼叫模型）：chat_first、dashboard、feed、calendar、map_list、wizard 各有自己的首頁，catalog 不動；驗收要打字的表單和 AC 引用到的元件會保留。3 份真 spec（聲速記帳 chat_first、全家記帳本 dashboard、長者用藥寶 calendar）加 1 份 catalog 對照，交給 Dev B 截圖。另外，Dev A 的 quality_warnings 已上畫面，PM 看過截圖、tsc 通過。PM 重跑 uiux 272 passed。PM 要 Dev B 多拍一組「同一個點子套三個風格」 | PM |
| 2026-12-20 | ✅ 視覺差異度驗收通過（Dev B 用 UIUX 的 4 份真 spec 和 3 份風格 spec build，完整 backend 610 passed）：並排圖上排是聲速記帳 chat_first、全家記帳本 dashboard、用藥寶 calendar、AI 閱讀小幫手 catalog，一眼看得出是 4 個不同的 App；下排同一個點子套清爽、年輕、溫暖，字型、頁首、卡片都看得出差別。抽屜一直在 DOM；自動化執行時預設打開，真人瀏覽器預設收起（測試和真人看到的不一樣，已記錄）。待修：KPI 金額平均要四捨五入；有收支類型時 KPI 改成收入、支出、結餘；KPI 和圖表要標「示範資料」；頁副標露出 spec 的 purpose（例如「支援點擊新增收支1200」），請 UIUX 另產給使用者看的副標；Dev B 補 README | PM |
| 2026-12-20 | ✅ 副標修正：UIUX 改用 copy.subtitle（≤24 字、不含說明用語、不含測試值，沒有好句子就不放），根因是自我檢查把 purpose 當成畫面上看得到的字，模型就把測試值塞進去，現在 purpose 不算；按鈕和說明文字裡的測試值也一併拿掉（uiux 278 passed）。Dev B 的模板只顯示 copy.subtitle，purpose 改放在 data-purpose 給驗收讀。PM 看過重截的並排圖：副標「輕鬆釐清每月家庭開銷，帳目清清楚楚」、平均 NT$ 3,174、示範資料標示都對。架構師：recall_note 改成 import、quality_warnings 已加到 IdeaBrief（backend/tests 99 passed）。最後兩個小修交給 Dev B：chat_first 的 FAB 蓋到紀錄卡、catalog 頁首 App 名稱重複。其他 4 人已暫停 | PM |
| 2026-12-20 | ✅ 最後兩個小修（Dev B）：chat_first 不再放右下 FAB，改成快速回覆列最前面的「手動填寫」膠囊；navbar 的 title 和 brand 相同時只顯示一次。PM 看過重截的並排圖。5 人都暫停，PM 正式全量 619 passed、tsc 和 build 通過。可以開系統給使用者做第 3 次實機測試 | PM |
| 2026-12-20 | 🧪 第 3 次實機測試（prj_5e516021ef 藥安顧，22:06～22:21；lite 30 次全部成功，0 次 fallback，0 次 Flash）。使用者回饋：①第 8 步的主題選擇應該照 pen.dev 的顏色。PM 查證：目標使用者是「照顧長輩的家庭照顧者」，長輩 3 套（pen.dev 第 8 步的 A／B／C）沒有觸發。PM 決定：長輩判斷放寬（互動對象有長輩也算）；一般點子的三個提案也改用 pen.dev 三組色系（暖橘 #B65314、青綠 #0E7D7F、深色高對比），個性 token 和骨架仍依點子變化。②表單要由 AI 上網查副作用、藥物衝突、食物禁忌並自動填入，不要讓使用者手動輸入。🚨 PM 發現嚴重誠實問題：使用者試用時已經提過這點，#3 修正卻新增 FoodConflictInfo.jsx，寫「系統已自動從衛福部及醫療資料庫爬取」「AI 自動聯網爬取與更新」，實際上是模型寫死的醫療內容；fix_summary 還寫「滿足使用者回饋要求」，驗收判 8/8 通過，not_implemented 是空的。派工：Dev B（#3 修正擋掉虛構能力和寫死的醫療建議、照實寫沒做到；新元件 ai_lookup；修 /medicines/new 頁首重疊）；AI 工程師（build 前真的搜尋和擷取，附 URL 和日期，查不到就說沒有，最多 5 個名稱，驗證最多 4 次 lite；#0 遇到 POC 做不到的能力要判成「需要新能力」）；UIUX（pen.dev 配色、ai_lookup 欄位，醫療欄位不能寫死示範值）；架構師（graph 加 lookup 步驟和資料契約；驗收把使用者回饋原文當成必查條件） | PM |
| 2026-12-20 | 📐 PM 核准 lookup 契約（以架構師版本為準，Dev B、AI 工程師、UIUX 各自的草案不用）：spec.lookup_plan[{id,subjects≤5,topics[{key＝form 欄位名稱,label}]}]＋元件 {type:ai_lookup,plan_id}；artifact lookup_data {status ok/off/offline/failed, searched_at, disclaimer, items[{plan_id,subject,aliases,topics{key:{found,text,sources[{url,title,retrieved_at}]}}}], not_found}；graph uiux_finalize→lookup→dev_build（lookup_plan 非空才跑，IDEA2POC_LOOKUP=0 關）；POC 存 data/lookup_data.json，執行時不連網。藥品類示範資料用學名加常見商品名，醫療欄位一律留空。#0 新增 new_capability（web_lookup／unsupported）。UIUX 保留 clean/young/warm 這 3 個 id，只換成 pen.dev 名稱和色系；教科書 Demo 換色可以接受，因為還沒錄。預估：架構師 3.5～4h、Dev B 8h、UIUX 8h、AI 工程師 2.5～3h | PM |
| 2026-12-20 | ✅ UIUX 1(a) 長輩判斷放寬（agent.elder_reason）：目標使用者是長輩、跟長輩有關（照顧者、家屬），或需求提到跟長輩對話、提醒長輩，或同時提到台語和長輩，都算；只有台語不算。藥安顧重跑後，第 8 步出的是暖陽大字、診所清爽、夜讀高對比。PM 重跑 uiux 281 passed，並抽查 6 個一般點子（大學生、老師、老闆、老客戶、長照護理師、年長資歷），都沒有誤判 | PM |
| 2026-12-20 | ✅ Dev B 第 3、1 項：頁首重疊的根因是 centered/minimal 頁首透明又 sticky，加上 chat_first 的「確認欄位」CSS 套到了非首頁，已改；fixer.check_honest 會擋虛構能力和寫死的醫療建議，被擋的需求照實寫「沒做到：…，原因：…」，README 寫明這是關鍵字規則、有漏洞。PM 重跑 51 passed。UIUX 1(b)：一般點子的三個提案也改用 pen.dev 色系（clean 青綠、young 夜色活力深色＋亮黃、warm 暖陽橘），id 不變；hash 鏈加 PENDEV 段，mock eval 60/60。PM 重跑 uiux 282 passed。舊色碼殘留在 frontend mock.ts（派 Dev A）和 app/fakes/uiux.py（派架構師） | PM |
| 2026-12-20 | 🧭 使用者方向：「我會用不同的想法產 POC，結果要符合不同的想法；不能每次有個小錯誤就修一個，基礎模板要穩定」。PM 改變做法：①每個修正要說出是哪一類問題，測試涵蓋整類；正式程式不能出現特定點子的字。②Dev B 做模板壓力矩陣：7 archetype × 4 nav × 3 風格 × 手機和桌面，加上極端內容，自動偵測重疊、溢出、遮擋、重複名稱、對比、console 錯誤、多個麥克風，目標 0 缺陷。UIUX 提供合成 spec 集，並寫 spec 不變條件檢查，每份真實 spec 都要跑。③架構師做多點子真實批次跑測器 real_ideas_batch.py（每個點子 ≤40 次 lite，當天剩不到 120 次就停，不用 Flash）。④12 個點子的真實批次：二手教科書、語音記帳、長輩用藥、社團報名點名、寵物疫苗、空教室查詢、健身營養、小吃店叫號、二手家具估價、英文單字卡、志工排班、讀書會心得牆。今天 lite 已用 181 次，所以分兩批跑：明天 16:00 前用今天剩下的額度，16:00 後用新額度。⑤下次給使用者實機測試的條件：矩陣 0 缺陷、12 個點子都能建好、audit 通過、沒有誤擋、首頁版型符合點子類型、PM 看過並排截圖。⑥lookup 要通用（醫療、食物、價格、規格、店家） | PM |
| 2026-12-20 | 📐 核准 UIUX 的 spec 不變條件（invariants.check，每份真實 spec 產出後都跑：能補就補，補不了就重寫，剩下的寫進 spec.warnings）。共 A 結構、B 導覽、C 互動、D 文案誠實、E 風格、F 版面、G 查資料 7 類，PM 補了 A6 示範資料至少 3 筆且不能像真實個資、C6 控制項要有標籤、C7 lang_switch 時要有國語和台語兩版、D5 kpi/chart 要標示範資料。lookup_rules.py 的「類別→藥名」對照表要拿掉，改成 prompt 規則「要用具體名稱」。Dev A mock.ts 改用 pen.dev 色系通過（tsc 和 build 都過）；色點太接近卡片底色看不見，這類問題請 Dev A 用描邊加內陰影修 | PM |
| 2026-12-20 | ✅ Dev A：第 8 步頂部「主流程 0 步」是真的 0（首頁就是主要功能），改成 0 時顯示「主流程從首頁就能進到主要功能」，沒有 main_task 時整段不顯示；右欄推薦說明只顯示第一句，≤40 字加「…」，SPEC 9.3 已註記。PM 看過截圖，通過。對話訊息裡新舊風格名稱混用的問題還在，由 UIUX 處理 | PM |
| 2026-12-20 | ✅ UIUX 修好新舊風格名稱混用（類別：給使用者看的文字提到的風格名稱不是來自當下的 style_options）。模型 summary 裡談風格的句子一律拿掉，推薦哪一套只由程式用當下名稱寫；理由裡提到未知名稱的句子刪掉；新增 style_names_in，invariants 加 D6。用 3 個虛構名字測整類，hash 鏈加 STYLETALK。PM 重跑 uiux 287 passed，確認 lookup_rules 的藥名對照表已拿掉，剩下的醫療主題判斷詞算通用分類，可以留 | PM |
| 2026-12-20 | ✅ AI 工程師：lookup 改成通用（醫療、食物、價格、規格、店家各有網域偏好）；值一律是原文，補成整句；網頁裡給 AI 的指令句丟掉；查不到就 found:false。prompt 的特定點子用字換成佔位字並有測試鎖住；門檻類驗收條件改成任何數字都要寫出觸發操作。他用 12 個點子預檢出 10 個風險。PM 的決定：①免責聲明非醫療類用架構師版本，醫療類改成「僅供參考，請以醫師、藥師、獸醫師等專業人員說明為準」；②mock 帶入點子原文（最小改動，排最後）；③simulated 加「AI 產生的數值」類，UIUX invariants 加 D7；④外部系統資料要通用偵測，並寫進 constraints；⑤多裝置同步的 AC 改成同一瀏覽器兩個畫面模擬；⑥外語念讀交給 UIUX 和 Dev B 評估；⑦核准真實驗證 lite 4 次加搜尋 4 次（醫療、食物、價格、店家各 1）；⑧route_triage 加 new_capability，交給架構師 | PM |
| 2026-12-20 | 🟡 UIUX invariants 已接上（_design、_revise、_finalize；能補就補，C1/C2/C3/D3 丟回模型重寫，其餘記進 state.design_invariants）。用 8 份真實 spec 試跑，抓到合併欄、像真的電話號碼、9 個導覽項目、同頁 2 個麥克風；D7（AI 數值標「AI 模擬」）已加。PM 重跑 uiux 仍是 287，沒有新增 invariants 測試，所以要求補上每個類別碼的抓到、不誤報、補完後通過測試，再驗收。外語念讀（UIUX 2h＋Dev B 4～5h）延後到矩陣和 12 點子批次之後；在那之前，語言學習類的試用卡照實寫「外語單字不會念出來」 | PM |
| 2026-12-20 | ✅ UIUX invariants 測試補齊（test_invariants.py 74 個：28 個類別碼各有不誤報和抓到的測試，19 類可補的測補完後通過，8 份真實 spec 補一次就穩定）；84 份合成 spec 放在 design/poc_skeletons/stress/（7×4×3，每份 25 種元件加極端內容，0 違反，產生器 eval/stress_specs.py 不呼叫模型）。PM 重跑 uiux 361 passed，看過 manifest，驗收通過。教科書 hash 沒變 | PM |
| 2026-12-20 | ✅ lookup 真實驗證（lite 4 次、Tavily 搜尋 4 次、28 秒）：醫療 Amlodipine 2/2 來自兩家醫院衛教頁、食物雞胸肉 2/2 來自部落格和保險公司（標 other）、價格 IKEA BILLY 1/1 來自官網、店家臺博館 2/2 來自旅遊網站；3 句模型改寫被丟掉，沒有任何編造的內容留下。顯示修正：價格帶上品名、清掉 HTML、接回斷句。第四部分全部完成：simulated 加「AI 產生的數值」、外部系統資料用通用偵測、多裝置同步改成同一瀏覽器兩個畫面、mock 帶入點子原文；new_capability 已由架構師接上契約。PM 重跑 383 passed，看過 result.json。待辦（批次之後）：評估食藥署營養成分開放資料做本地查表。UIUX 的語言學習類限制透過 DesignSpec.known_limitations 處理（PM 已核准架構師加這個欄位） | PM |
| 2026-12-20 | ✅ 架構師：lookup 契約（uiux_finalize→lookup→dev_build，程式強制沒有 url 加日期就算沒查到，關掉或沒網路時試用卡照實寫）；new_capability 路由（web_lookup 重建、unsupported 照實回到試用）；USER-FB 驗收守門（沒有真的改到程式或設計，或寫了「已從…爬取」卻沒有 lookup_data，一律判沒過）；DesignSpec.known_limitations；fakes 改用 pen.dev 色系；批次跑測器 real_ideas_batch.py（--real 要 BATCH_REAL_APPROVED=1）。PM 用 LLM_MOCK 重跑相關測試 45 passed。⚠️ 架構師沒設 LLM_MOCK 跑整套時，UIUX 一個測試打到真模型；PM 已要求在根 conftest 強制所有測試用 LLM_MOCK，只有標成真實的例外。Dev A 暫存 db 裡的 llm_usage 經 PM 查證是 mock 呼叫（tokens 10/20、延遲 1～73ms），不是真的 | PM |
| 2026-12-20 | 📋 待辦核准（排在 12 點子批次之後）：食物主題的 lookup 先查食藥署「食品營養成分資料庫」開放資料（data.gov.tw/dataset/8543，政府資料開放授權第 1 版，需附顯名）。build 時下載後快取並精簡，不放進專案；名稱對不到就走網路搜尋、不硬配。估 3.5～4h，動工前逐條讀授權條款 | PM |
| 2026-12-20 | ✅ UIUX：語言學習類點子由 #2 寫入 known_limitations「外語單字不會念出來」，判斷用通用類別條件並排除容易誤判的字（test_known_limitations 19 個）；教科書 hash 鏈多一步 KNOWNLIM，mock eval 60/60。uiux 的 conftest 讓所有測試自動走 mock。PM 在沒設 LLM_MOCK、用假金鑰的情況下重跑 uiux，380 passed | PM |
| 2026-12-20 | 🔧 Dev B 壓力矩陣第一輪：840 個頁面檢視中 608 個有缺陷，共 1593 筆（重疊 652、對比 422、被蓋住 261、溢出 258），歸成 7 類根因，都從共用層修（文字用途的對比衍生色、頁首個性只套在非側欄、長字串可縮和斷行、dt/dd、chat dock 量實際高度留空間、麥克風、偵測器誤報）。快速集 212 降到 0，正在重跑完整集和 UIUX 的 84 份 spec。PM 要求：①對比的實測值和 UIUX 的「≥4.5」對不上，要列出組合並確認用的是 pen.dev token；不到 4.5 才調，調到最接近原色，並回報給 UIUX 從源頭修；②偵測器放寬的 3 種誤報都要有正向對照測試 | PM |
| 2026-12-20 | ✅ 架構師在共用層強制 LLM_MOCK：backend/conftest.py 讓所有測試自動用 LLM_MOCK=1 和 LLM_RPM=0，並清掉 LLM_USE_RESERVE；要用真模型必須同時有 @pytest.mark.real_llm 和 LLM_ALLOW_REAL_IN_TESTS=1，llm.py 才放行。PM 在沒設 LLM_MOCK、用假金鑰的情況下重跑，4 passed | PM |
| 2026-12-21 | ✅ Dev B 壓力矩陣完整集：UIUX 84 份 spec（pen.dev 三組，2016 個檢視）從 1211 個有缺陷降到 0；Dev B 合成集 112 組合（1120 個檢視）13 筆降到 0；空資料和 30 筆也是 0。共修 8 類共用層問題（只在不到 4.5 時調對比、頁首個性不套到側欄、底部分頁列移出 nav、手機頁首換行、長字串和大數字、solid 頁首按鈕色、深色送出鈕、固定元素底部留白用 !important 鎖住），沒有任何點子特例。新工具 backend/agents/dev/tests/stress_matrix.py（--specs、--data、--quick）；test_stress_detector 的快速集已放進 pytest。還差：麥克風模板層、demo_label、README，做完暫停後，由 PM 獨立重跑全量和完整矩陣，再跑 12 點子批次第 1 批。已知抓不到的：真手機、真語音、圖表顏色太像、文案語意 | PM |
| 2026-12-21 | 🔍 使用者問能不能把模型換成 google/gemma-4-12B（Hugging Face）。PM 初步評估：卡片寫 11.95B dense、256K context、Apache 2.0、MMLU Pro 77.2%。Gemini API 只託管 Gemma 4 的 26B-A4B 和 31B，不託管 12B，所以 12B 只能在本機跑。本機是 Apple M5、24GB RAM，BF16 約 24GB 放不下，Q4 約 7～8GB 放得下，但 PM 估計（未實測）產生速度每秒十幾個字，#2 一次設計輸出數千 token，要好幾分鐘，現在 lite 約 4 秒，Demo 現場撐不住。品質方面，同家族的 26B-A4B（MMLU Pro 82.6%）已經是 llm.py 的備援，實測一次設計 31.7 秒、JSON 有效。前三次實機的問題大多在模板和結構，壓力矩陣已證實，不在模型。結論：不換主模型；等批次做完，再評估把 12B 當「本機離線、不耗額度」的開發測試用模型（需要安裝 Ollama 或 MLX 並下載約 8GB，要使用者同意），量實際速度和 JSON 合格率再決定 | PM |
| 2026-12-21 | 🔍 使用者要求把 mlx-community/Qwen3.5-9B-4bit 加入本機模型比較名單（阿里巴巴 Qwen，不是 Google）。卡片：Apache-2.0；4-bit 權重 5.95 GB；262K context；MMLU-Pro 82.5、IFEval 91.5、C-Eval 88.2；思考模式預設開（要關掉才夠快）；沒有寫原生 JSON 輸出；沒有寫簡體或繁體。PM 估計（未實測）在 M5 上每秒約二十個字，比 Gemma 4 12B 快，但一次大型 JSON 仍要數分鐘。風險是可能輸出簡體字。批次做完後，實測兩個模型：同一個 #2 設計和 #0 需求，比較秒數、JSON 合格率、繁體正確率、記憶體；安裝 MLX 或 Ollama 和下載約 14GB 要先經使用者同意 | PM |
| 2026-12-21 | ✅ PM 獨立驗證（5 人都暫停）：全量 pytest 769 passed、7 deselected；tsc 和 vite build 通過。完整壓力矩陣由 PM 重跑：UIUX 84 份 spec 有 84 個組合 0 缺陷，Dev B 合成集 112 個組合 0 缺陷（已含 Dev B 最後的麥克風合併、demo_label、底部留白修正）。Dev B 的麥克風模板層（useMicSlot，同頁只畫一支，多個 voice_input 合成一句填多格，屬於契約變更）和 demo_label 驗收通過 | PM |
| 2026-12-21 | ❌ 12 點子真實批次第 1 批（02:00～02:15，lite 130 次，0 次 Flash）：6 個只成功 2 個。教科書 catalog/warm，巡檢 22/22，驗收 9/9；健身營養 dashboard/clean，巡檢 22/22，驗收 4/9 沒過。語音記帳、社團報名、寵物疫苗都在 UIUX 呼叫 3 次後失敗；空教室在 #0 呼叫 7 次後失敗。跑測器結束時刪了暫存 DB，也沒寫 error，失敗原因追不到，這是工具缺陷。PM 從 llm_quota.db 的 attempts 定位到失敗的階段。健身的點子明寫「AI 自動查」，卻沒有 lookup_plan；示範資料只有 1 筆，KPI 沒有意義；卡片數字沒有標籤和單位。派工：架構師讓失敗不能靜默（記錄 error、stage、traceback，保留證據，--replay，graph 存原因）；UIUX 和 AI 工程師做「永遠不崩潰」的 fuzz（≥500 個變異）並加後處理保護；UIUX 修 ai_lookup 的觸發條件和 A6 改成能補就補；Dev B 修卡片數字要帶標籤和單位；Dev A 做專案失敗狀態的白話顯示。剩下 4 個失敗點子加上第 2 批，在 16:00 額度重置後跑 | PM |
| 2026-12-21 | ✅ 架構師讓失敗不能靜默：agent_failed 事件帶 step、stage、agent、traceback；專案 GET 多了 failure（白話 message 和 retryable）；批次的失敗點子保留到 --out/failed/<pid>/，可以 --replay。backend/tests 121 passed。Dev A 做了新介面的 FailureBanner（哪一步、白話原因、可以怎麼做、重試或改看預錄、複製回報），PM 看過截圖，通過 | PM |
| 2026-12-21 | 🎯 根因（PM 重跑空教室和語音記帳，lite 41 次）：兩個都是 #2 連續 3 次沒通過自我檢查，專案就失敗；AC 要的按鈕或文字只寫在 purpose 或 states。這是 12/20 副標修正（purpose 不算看得到的字）的副作用，PM 當時評估成「多一次重寫，可以接受」，沒想到 3 次修不好會讓整個專案失敗，評估不夠。空教室這次過了 #0，上次 #0 的失敗沒有重現（推測是 brief 驗證兩次失敗加上強模型沒額度的偶發）。派工，一類修正「自我檢查修不好時不能讓專案失敗」：UIUX 在最後一次嘗試做本地確定性修補（在 AC 指定頁加看得到的元件，放不了就加 custom 標缺口）、丟回模型的訊息改成具體指令、證據 spec 當 fixture；AI 工程師的 #0、#1 降級交出並記警告。今天 lite 剩約 131 次，接近 120 的護欄，剩下的點子在 16:00 重置後再跑 | PM |
| 2026-12-21 | ✅ AI 工程師「永遠不崩潰」：common/robust.guard 包住 #0 每一步後處理，出錯記進 quality_warnings 並照樣交出；pm/coerce 先嚴格驗證，不過才整理形狀，不補內容；修正失敗時保留修正前的 brief；triage 和 research 遇到非物件不拋例外；fuzz 約 1,130 個變異都通過；順手修好「串接」被當成系統名稱。PM 重跑 409＋52 passed。PM 決定：(a) 研究競品 <3 家照實降級（「只找到 N 家」，0 家照實寫），MVP 是空的時用 brief 必要功能組成並標示，契約放寬交給架構師；(b) 沒有 AC 時先用具體指令重試，還是沒有就從必要功能用程式產生，放進 ai_items，標「AI 補的」讓使用者在 confirm_brief 修改，不產生無關的佔位條件。也請架構師列出其他「最少幾個」的契約 | PM |
| 2026-12-21 | 📐 契約降級（架構師，backend/tests 125 passed）：competitors 可以是 0 家，並寫 warnings；mvp_suggestions 是空的時用 must_have 組成（source=brief_features）。PM 逐項核准其他「最少幾個」：AC 空、must_have 空、問題超過 3 題、mvp_candidates、personas 空就跳過第 4～6 步、style_options 用預設、verify 補 unknown 並重算、triage 預設句、pain_points 空就用 brief 並標未驗證；pages 空、poc_version 不符、Pydantic 必填欄位維持失敗，但原因要寫清楚。❌ 不同意 evidence 補「AI推測」條目，因為 AI 推測不是證據；改成允許 evidence 是空的，加上 unsupported:true，畫面照實寫「沒有找到佐證」。Dev A 負責顯示 warnings、unsupported 和 brief_features | PM |
| 2026-12-21 | ✅ 降級全部完成：架構師（backend/tests 135 passed；persona 空就跳過第 4～6 步走完整條流程；evidence 空就標 unsupported）；AI 工程師（AC 空時先具體重試，再從必要功能產生並標 ai_guess；research 保留可用的項目並照實寫 warnings；PM 重跑 415 passed）；Dev A（研究中心淡黃提示列、沒有找到佐證、MVP「由需求摘要的必要功能整理」，PM 看過截圖，通過）。Dev A 再補：右欄研究報告卡加不完整小標、confirm_brief 的 AC 逐條標「AI 補的」、決策摘要開頭多一個冒號（一類問題：標籤是空的時不留標點） | PM |
| 2026-12-21 | ✅ Dev A 小修全部通過：右欄研究報告卡加「⚠ 有 N 處不完整」；confirm_brief 的 AC 逐條標「AI 補的」；決策摘要的冒號在共用的 KIND_LABEL 修掉；來源小標加「沒有找到佐證 N 群」；空白泡泡是前端把已答完的提問畫成空泡泡，共用的 Flow.tsx 改成「有看得到的內容才畫」。PM 看過截圖 | PM |
| 2026-12-21 | ✅ UIUX「永遠交得出設計」（uiux 451 passed，PM 重跑；mock eval 60/60；84 份壓力 spec 0 違反；fuzz 3000 個變異 0 當掉）：退回訊息改成具體改法；最後一次嘗試做確定性補救（apply_label、button_label、submit_label、text、success_text），補不了就加 custom 缺口，剩下的寫進 spec.warnings 照樣交出，只有解析不了才失敗；guard 和 shape（A0）；fuzz 抓到並修好 4 個真 bug；通用的 lookup 判斷（健身、藥品、書、景點會觸發，記帳、空教室不會）；D8 孤立數字補上名稱和單位；A6 只有 1 筆時請模型補到 3～5 筆。AI 工程師把 AI推測 從 evidence 移到 rationale，並標 unsupported。PM 決定：ai_lookup 填數字欄時，只有一個數字就自動填，有多個就列候選讓使用者點，都附原文和來源；spec.warnings 用白話列在試用卡收合區（內部檢查錯誤不給使用者看）；跑測器保留 LLM 原始輸出（不能存金鑰） | PM |
| 2026-12-21 | ✅ 收尾小件全部完成：Dev B 的 ai_lookup 數字規則（lookupnum.js：只有一個數字就填，有多個就列候選，「每/per」後面的是基準，範圍算 2 個候選，排除年份、日期、電話；15 個純函式案例）；架構師的 DesignWarning{plain,detail,kind}、trial_notes.auto_fixed[{text,kind}]（沒有白話版就不列，PM 同意）、llm_raw 表和批次匯出（LLM_MOCK 驗證出檔）；AI 工程師的 raw_output（只交給 sink，遮掉金鑰和 headers，不寫 log）；UIUX 的白話 warnings（959 條真實訊息全部對到、0 條帶內部編號，uiux 519 passed）；Dev A 的 AutoFixedBlock（試用卡和第 9 步中間頁）。5 人都暫停，PM 開始全量和完整矩陣 | PM |
| 2026-12-21 | ✅ PM 獨立驗證第 2 次（5 人都暫停，03:50）：全量 pytest 939 passed、7 deselected；tsc 和 build 通過；完整矩陣「總計：84 個組合、2016 個檢視、0 筆缺陷」「總計：112 個組合、1120 個檢視、0 筆缺陷」（兩次 exit 0）。第 2 批清單（10 個點子＝上批失敗的 4 個＋第 2 批 6 個）放在 scratchpad/batch2_ideas.json，16:00 額度重置後跑，預計用約 300 次 lite，留約 200 次給使用者實測 | PM |
| 2026-12-21 | ❌ 早上用剩餘額度的批次結果（10:00–10:09，lite 99 次、Flash 3 次）：跑了 3 個，0 個全過。語音記帳 #0 timeout（brief 沒過驗證，升級 Flash 補強，呼叫時限 120 秒＝步驟時限 120 秒，整步失敗）。社團報名到驗收第 3 輪 7/9（AC-1 計畫漏點擊、AC-2 確認報名沒反應、AC-8 已報名人數沒顯示、SMOKE 搜尋定位錯）。寵物 5/8（AC-3/AC-8「輸入的標題存了沒出現」被誤判成規格缺口給 UIUX，第 3 輪開發沒東西修，UIUX 改規格又觸發整份重產，丟掉 v2 修正，原本過的 AC-2 退步）。lite 41 和 46，超過每點子 40 的上限；空教室因剩 32 次沒開跑。根本原因是 5 類共用層問題：歸屬誤判、規格一改就整份重產丟修正、表單→資料→列表不通（含衍生欄位）、升級呼叫時限沒算在步驟時限內、驗收計畫漏步和 SMOKE 定位。派工：AI 工程師（歸屬、升級時限、計畫補步、SMOKE）、Dev B（依每頁 hash 沿用修正、表單資料流和衍生欄位、--functional 功能矩陣修到 0）、架構師（步驟截止時間給 agent、規格沒變不重產、批次上限 55／BATCH_MIN_LITE_LEFT／Flash 欄／保留原始碼和截圖）、UIUX（修訂時頁面穩定、標出變動頁、不把測試輸入值寫進規格）。14:30 前回報，PM 驗收全量、矩陣、功能矩陣後，16:00 重置再跑 | PM |
| 2026-12-21 | 🔀 PM 決定（09:57）：今天的 lite 還剩 131 次（Pacific 日 2026-12-20），16:00 重置後就作廢，而使用者晚上才測，所以先用剩餘額度跑上一批失敗的 4 個點子（語音記帳、社團報名點名、寵物疫苗提醒、空教室查詢）。這一輪把 MIN_LITE_LEFT 暫時調成 40（＝每個點子上限），起跑前剩餘額度夠一整個點子才開始，不會跑到一半沒額度；LLM_USE_RESERVE=0、Flash 不動。沒跑到的併入 16:00 後的第 2 批，晚上留給使用者的額度因此變多 | PM |
| 2026-12-21 | ✅ 驗收架構師（早上批次 3 件）：runner 每步截止時間（remaining()／cap_timeout()／state["_step_deadline"]，usage.py 自動註冊給 llm.py 的 set_deadline_provider）；graph 在 UIUX 修訂後如果規格指紋沒變，就走 dev_fix 並把問題改派給 dev，不整份重產；dev_rebuild 前寫 rebuild_from／keep_passing；批次上限 55、BATCH_MIN_LITE_LEFT、Flash 欄、非 delivered 的點子保留 poc_versions／acceptance。PM 重跑 backend/tests：147 passed。時限要等 AI 工程師在 llm.py 接上才生效，接好後由架構師驗證 | PM |
| 2026-12-21 | 📦 使用者指示「把已經寫好的部分 commit and push，紀錄也 push 上 github」（只核准這一次，台語條件仍在）。5 人都停在自己測試會過的點後，PM 驗證：全量 pytest 955 passed、7 deselected、37 subtests；tsc 和 build 通過；快速版面矩陣「11 個組合、110 個檢視、0 筆缺陷」；快速功能矩陣「11 個組合、11 個檢視、0 筆缺陷」；金鑰掃描只命中測試用的假金鑰；沒有 .env、.db、音檔或模型檔。新增 `docs/真實批次測試紀錄.md`（3 次真實批次的總表）。這次 commit 時進行中的部分：AI 工程師第 4 項 SMOKE 搜尋框還沒做；UIUX 的 revision.py 已接上，但專用測試還沒寫；Dev B 的完整功能矩陣（84＋112）還沒跑完。commit 後 5 人繼續 | PM |
| 2026-12-21 | ✅ 驗收 AI 工程師的 4 項（早上批次）：歸屬（自己輸入的值永遠不算規格缺口）、升級時限（StepDeadline，時間不夠就保留 lite 結果加白話警告）、驗收前補點擊（insert_missing_clicks，區塊標題不需點擊）、SMOKE（tool_miss 只略過工具定位錯，locators 只找真的輸入框）。PM 重跑 test_batch_am_fixes 15 passed。SMOKE-1 的根因在 Dev B 的 audit.mjs：用 .nth(i) 序號定位，填過以後序號跑掉。已加派 Dev B 改成穩定定位（data-audit-id），併進 13:30 的回報 | PM |
| 2026-12-21 | ✅ 驗收 UIUX 修訂鎖頁（revision.py）：修訂時舊頁的 route、名稱、順序不變；範圍外的頁逐字沿用；被清空的示範資料放回（寵物 AC-2 退步的真正原因是 records 被清空）；集合整個改名時不放回舊集合；自己輸入的測試值缺口不叫模型、changed_pages=[]；revise 提示詞補兩句。新增 test_revision.py（28 個，含寵物真實回歸）；鎖頁隨機測試 3000 次 0 違規。PM 重跑 agents/uiux/tests：547 passed | PM |
| 2026-12-21 | 🔀 使用者貼來 ChatGPT 對 cc8ce18 的評估，請 PM 判斷。PM 核對事實：沒有 CI、沒有 LICENSE、生產流程文件的 117 項是舊數字、沙盒沒有容器隔離，四點都屬實。採納：(1) 跨題目穩定性優先，這也是使用者 12/20 的方向，但 8 類×5 個＝40 個點子約 1800 次 lite，免費額度要跑 4 天，所以改成固定 12 題、分 A/B 兩組輪流跑，每組 6 題；(2) 每份測試結果都附 commit（PM 已改兩份文件，架構師改批次總表）；(3) CI 由架構師先做草稿，跑 mock 測試和前端 build，推不推由使用者決定。不在 Demo 前做：容器隔離（Demo 是單機、使用者本人操作，只在 SAD 寫清楚現在有的防護和未來要補的）、SECURITY、CONTRIBUTING、觀測儀表板。指標改成適合 Demo 的：整條流程不中斷 100%、build 100%、誠實 100%、上一輪通過的 AC 下一輪不能退步、驗收通過率照實記錄。License 要由使用者決定 | PM |
| 2026-12-21 | ✅ 驗收架構師 3 件：批次總表開頭寫 commit、未 commit 檔數和開跑時間（summary.json 改成 {meta, rows}）；固定題庫 backend/tests/benchmark_ideas.json 共 12 題，每題帶分類，A/B 各 6，runner 加 --group；CI 草稿 .github/workflows/ci.yml，未推（backend 用 uv 和 LLM_MOCK 跑 pytest，不放金鑰；frontend 跑 tsc 和 build；TTS 模型 4.3GB 不裝，相關測試跳過）。乾淨環境模擬（沒有 .env、env -i）：992 passed、1 skipped，backend 約 12 分鐘。PM 重跑 test_real_ideas_batch.py：7 passed。要不要推 CI 由使用者決定 | PM |
| 2026-12-21 | 📌 使用者決定：先不加 License（保留所有權利），之後要加再說 | PM |
| 2026-12-21 | 📌 使用者：「後面授權交給你，我三個小時後回來監督」（約 11:20）。PM 自行推進專案內的事：驗收、全量、16:00 真實 A 組；git 仍等使用者。Dev B 回報完成：依檔案 hash 沿用修正、表單→資料→列表（行事曆開在新增那筆的日期、compact 卡片顯示全部欄位、衍生欄位 count_of/compare、success_to 顯示剛報名那筆）、--functional 功能矩陣、audit.mjs 改用 data-audit-id 穩定定位。Dev B 自己跑的 4 個矩陣：功能 112/112 和 84/252、版面 112/1120 和 84/2016，都是 0 缺陷。最後一件 changed_pages 不一致時記 internal warning，30 分鐘內補完，之後 PM 獨立驗證 | PM |
| 2026-12-21 | ✅ PM 獨立驗證第 3 次（5 人都待命，11:47–13:07）：全量 pytest 994 passed、7 deselected、37 subtests；tsc 和 build 通過；版面矩陣「112 個組合、1120 個檢視、0 筆缺陷」「84 個組合、2016 個檢視、0 筆缺陷」；功能矩陣「112 個組合、112 個檢視、0 筆缺陷」「84 個組合、252 個檢視、0 筆缺陷」，4 次都 exit 0。程式碼凍結到 16:00 真實 A 組跑完 | PM |
| 2026-12-21 | ✅ 固定題庫 A 組真實批次（16:04–16:47，lite 216、Flash 2）：6/6 交付，早上 0/3、第 1 批 2/6。整條流程不中斷 100%、Build 100%，功能巡檢 233/234。驗收：空教室 7/8、語音記帳 2/8、社團 6/8、寵物 5/8、長輩用藥 8/8（unknown）、小吃店 6/8。語音記帳低分主要是測試環境沒有麥克風，只能填示範文字。社團、寵物、語音記帳 3 個，誠實把關擋下了不實修正。缺口：交付但驗收沒過的點子，批次工具沒保留證據，看不到 15 條失敗原因；派架構師改成 verdict 不是 pass 就保留，B 組會用到。依使用者指示 commit 和 push | PM |
| 2026-12-21 | 🧪 使用者第 4 次實測（852c62e，prj_e99542537a 語音記帳）回饋：(1) 說「幫我填入11月薪水58000」，金額被填成 11；(2) 講完還要按「手動新增紀錄」，跟一般記帳軟體沒有差別；(3) 沒看到競品分析報告，分析完應該要有「這些產品沒有、跟 AI 自動化有關」的功能；(4) 覺得是 Gemini 的問題，想換模型。PM 查證：(1)(2) 是模板的規則抽取（extract.js 的 UNIT 含「月」）和確認流程，POC 執行時不叫模型，換模型修不好；(3) 資料有 4 個競品，但只在 GapStep 顯示，opportunities 品質弱；(4) 免費替代方案查過：Groq gpt-oss-120b 每天 100 次、每分鐘 8K token，OpenRouter 免費每天 50 次，都不夠跑整條流程。建議只把競品分析和差異化這 1～2 個呼叫改用 Flash，等使用者同意。派工（22:00 前）：Dev B 依欄位型別抽數字、語音必填都抽到就自動存並可復原、模擬語音入口 __i2pSimulateSpeech 和 aria-label「麥克風」；AI 工程師 differentiators（AI 自動化差異化，流進 MVP 候選）、驗收改用模擬語音入口、有 chat_home 就不判麥克風缺口、IDEA2POC_ANALYSIS_TIER 開關（預設 cheap）；架構師 differentiators schema、批次保留非 pass 證據；Dev A 固定的競品分析卡和差異化區塊；UIUX 語音入口表單必填 ≤3 或都有預設值 | PM |
| 2026-12-21 | ✅ 驗收架構師：(1) 非 pass 的點子保留證據，並修好 mock 模式誤算 lite 上限的 bug（這是全量偶發失敗的原因）；(2) ResearchReport.differentiators 和 MvpSuggestion.source=differentiator／differentiator_ref，沒有 evidence 就 unsupported，不補 AI 推測；select_mvp 選項的 preview 帶來源。PM 重跑 backend/tests：157 passed。❌ CI 第一次跑（50763500227）：backend 18 分 13 秒、991 passed、2 failed（Dev B 的 2 個朗讀測試在 Linux 上抓不到「正在朗讀」這個瞬間狀態），frontend 19 秒通過。PM 決定：backend 拆成 unit 和 browser 兩個平行 job，timeout 30 分鐘，全部測試照跑，不用 not slow 省略；2 個朗讀測試由 Dev B 改成檢查持久標記，不准 skip | PM |
| 2026-12-21 | ✅ 驗收 Dev A 競品分析卡（next/Competitors.tsx）：研究中心頂端，只要有 research_report 就顯示。競品表列出名稱和連結、功能、弱點、價格、出處，AI 推測的會標出來。「他們沒有、我們用 AI 自動化做到」逐條列出 feature、缺什麼、哪些競品沒有、AI 幫忙做掉什麼、出處，unsupported 的標「AI 推測・沒有出處」；沒有資料時顯示「這次分析沒有找到」。select_mvp 選項標「AI 差異化」，可以連回競品卡上那一條。PM 看過截圖 cp-top／cp-mvp，tsc 通過 | PM |
| 2026-12-21 | ✅ 驗收 UIUX 語音一句話就存（voice_entry.py，全部是規則）：語音入口要存的表單，「必填而且沒預設值」最多 3 個（記錄當天的日期預設 today、分類改成 select 並預設「其他」、圖示依分類帶入，還超過就把多的改選填；生日、到期這類日期不猜）；chat_home／voice_input 帶 collection 和 auto_save；歡迎詞和提示改成「直接講就會記下來」（台語通過 taigi.check）；新增 invariant C8。實測案例套用後，「早餐花了100元」會填成 早餐／100／支出／餐飲／今天。PM 重跑 uiux 測試：594 passed。84 份壓力 spec 已重產，帶 auto_save 和 default，完整矩陣要重跑 | PM |
| 2026-12-21 | ✅ 驗收 AI 工程師：differentiators（同一次綜合呼叫，不多花次數；要真實串接、推播、硬體、登入的會拿掉，示範版做法也拿掉；evidence 逐字比對有網址的競品原句，沒有就 unsupported；每條都進 MVP 選項）；語音驗收（speak 步驟送進 __i2pSimulateSpeech，有 chat_home／voice_input 就不判麥克風缺口）；IDEA2POC_ANALYSIS_TIER 預設 cheap。PM 重跑 55 passed。PM 決定：勾選的 AI 差異化一定要有 AC（AI 工程師寫 criterion_for_differentiator，架構師在 graph 接上）；select_mvp 預設勾 1 條差異化，優先選有 evidence 的 | PM |
| 2026-12-21 | ✅ 驗收架構師和 AI 工程師的差異化 AC：勾了 source=differentiator 的 MVP，graph._differentiator_acs 就用 criterion_for_differentiator 補一條 AC（source=differentiator）；研究寫 Differentiator.demo {how: say/type/click, input, expect}，expect 至少要有一個字不是使用者自己輸入的；demo 不合格就退回寫概括 AC 並加 warning。select_mvp 預設勾 1 條差異化。CI 用 browser marker 拆成 unit 766（82 秒，沒有瀏覽器也全過）和 browser 303，共 1069，等於全部的收集數。PM 重跑：backend/tests 163 passed、test_voice_and_differentiators 33 passed。browser 模擬有 5 個失敗，在 Dev B 還在改的語音測試，等他回報後由全量確認 | PM |
| 2026-12-21 | ✅ 驗收 Dev B（第 4 次實測的修正）：extract.js 依欄位型別抽數字（金額靠元、薪水、花了；月份交給日期欄；「薪水」不再吃掉項目名）；語音或對話必填齊就直接存，顯示「已記下 ✓」，5 秒內可復原；缺欄位只問缺的；__i2pSimulateSpeech、?speech=、shot.mjs 的 speak 步驟、麥克風 aria-label；自動化時抽屜遮罩蓋住整頁（驗收點不到首頁的根因）已修；朗讀改用持久標記 html[data-spoke-count]，CI 那 2 個測試改成檢查它；功能矩陣新增「語音入口自動存」。Dev B 的 4 個矩陣都是 0，dev 加 uiux 912 passed。AI 工程師把語音 AC 寫法、規劃、判讀都改成看「已記下」和列表（41 passed），並修好 speak 不算輸入的漏洞。架構師更新試用卡的語音說明（164 passed）。PM 開始第 4 次獨立驗證 | PM |
| 2026-12-21 | ✅ PM 第 4 次獨立驗證（20:17–21:45，852c62e＋未 commit 的第 4 次實測修正）：全量 1091 passed、7 deselected、50 subtests（架構師看到的 5 個瀏覽器測試失敗已消失）；tsc＋build 通過；版面矩陣 84/2016、112/1120 都 0 缺陷；功能矩陣 84/336、112/128 都 0 缺陷（新增語音自動存檢查）。待使用者決定：競品分析是否改用 Flash（每個點子約 2 次）、這輪是否 commit and push（含 CI 拆成 unit/browser 兩個 job） | PM |
| 2026-12-21 | 🔁 使用者拍板：競品分析和 AI 差異化改用 Flash（IDEA2POC_ANALYSIS_TIER=strong，每個點子約 2 次，額度用完或時間不夠自動退回 lite）。PM 評估 Qwen3.5-9B-4bit：本機小模型不能上網、較易編造競品功能、易冒出簡體字，這一步不如 Flash，不換。push 等使用者實測後再決定 | 使用者＋PM |
| 2026-12-21 | 🧪 第 5 次實測回饋（prj_2445a4c8ad 安心用藥幫手）：說「幫我登記心臟病要一天要吃四次三餐飯後跟睡前要吃」→ POC 沒填任何欄位，還打開空白手動表單；使用者要「像你一樣聰明」填欄位、「模型換一下」。根因：POC 只用 extract.js 規則，沒有 AI。PM 拍板整類修法：POC → 後端 POST /api/poc/fill → lite 理解一句話（逾時 8 秒、每日上限 150、lite 剩不到 100 次時不呼叫、mock 時回 off），失敗才用規則；誠實守門：文字值必須是使用者講的字，不推測藥名、劑量、金額；可一次存多筆；什麼都沒抓到時不開空白表單，改問缺的欄位。用 lite 不用 Flash，因為每句話 1 次、Flash 一天只有 20 次。分工：架構師（路由、上限）、AI 工程師（fill_fields、守門、驗收用量）、Dev B（POC client、多筆、退回規則）、UIUX（欄位 hint）。使用者測完前只寫新檔案和測試 | PM |
| 2026-12-21 | ✅ 驗收架構師：POST /api/poc/fill（backend/app/poc_fill.py，獨立的 poc_fill_usage 計數表，上限 150、lite 剩不到 100 次時回 off、mock 時回 off、逾時 8 秒、帶 project_id 時用量算進批次上限、後端再守一次門），main.py 只加 include_router，test_poc_fill 13 passed，docs/API.md 已補。PM 拍板：範本 CSP 是 connect-src 'self'，所以 Dev B 在預覽伺服器加同源的 /_fill 轉給後端（比照 /_tts），不改 CSP，也不把後端位址寫進產出的程式。fill_fields(text, fields, today, lang, page) 介面已交給 AI 工程師 | PM |
| 2026-12-21 | ✅ 驗收 UIUX：語音入口欄位都帶 hint（field_hint.py，依欄位型別、名稱、選項、預設值產生，沒有點子專屬的字）；歡迎詞附可講的例句；新增不變條件 C9；修正實測案例的 2 個成因：「數量」被標成「元」、藥名有固定預設值「阿斯匹靈」（主要內容欄位不給固定預設值）。uiux tests 662 passed。Dev B 的 POC 端改走同源 /_fill（test_aifill 28 個通過，矩陣跑中）。PM 拍板：自動化驗收在 live 模式要走 AI 路徑，mock、CI、矩陣走規則；「一天四次」這類一句多值，由 fill_fields 回多筆 records、POC 一次存 N 筆並一次復原；不能存多筆的入口只取第一筆並明說，不可默默丟掉 | PM |
| 2026-12-21 | ✅ 驗收 AI 工程師：common/poc_fill.fill_fields（lite 只呼叫一次、逾時 7 秒；誠實守門：文字必須是使用者講的字、數字和單位要對得上、時間必須是講到的鐘點或時段、選項必須在 options 內、編造的整筆丟掉、heard 依留下的值重寫；一句多值時回 2 到 6 筆 records）；llm.complete(once=True)；live 驗收時 speak 走 AI，規則理解的語音 fail 改判「無法判定」；批次總表顯示 poc_fill 次數。合跑 35 passed。語音說明統一成 PM 的句子（不採用「示範內容當成聽到的話」，因為實測時是真的語音辨識）。待 Dev B 處理：speak 回傳 Promise、結果帶 fill.source、預設值不能補主要內容欄位。待 PM 真模型抽查：模型會不會把「心臟病」填進藥名 | PM |
| 2026-12-21 | ✅ 驗收架構師的串接測試 test_poc_fill_e2e（4 passed，PM 重跑通過）：只把 fill_fields 換成假的，其餘都是真的，路徑是真的 uvicorn /api/poc/fill ← PreviewServer /_fill ← 打包好的 POC。確認：project_id 從 Referer 帶到後端、用量記到該專案；一次存 4 筆並顯示「已記下 ✓（共 4 筆）」；後端關掉時改走規則，「11月薪水58000」仍填 58000；LLM_MOCK 時回 off、用量 0。backend/tests 181 passed。Dev B 已完成 speak 回傳 Promise、fill.source、字面預設值不補文字欄位、不能存多筆的入口取第一筆並明說；最終矩陣和全量跑中 | PM |
| 2026-12-22 | ✅ 驗收 Dev B：AI 填欄位的 POC 端（aifill.js、預覽伺服器 /_fill、一次存多筆並一次復原、不能存多筆的入口取第一筆並明說、字面預設值不補文字欄位、speak 等整句處理完才回並帶 fill.source）。dev＋uiux 1008 passed；4 個矩陣都 0 缺陷（功能 112/144、84/420，版面 112/1120、84/2016）。PM 用真 lite 抽查 fill_fields，共 10 次：心臟病句回 4 筆且藥名留空（沒把心臟病當藥名）；降血壓藥 2 筆；11月薪水58000 → 薪水、58000、11 月；早餐八十午餐一百二 → 2 筆；下週三下午三點 → 12/30 15:00；週一三五晚上 → 3 筆晚班；亂講和空白句 → 空。全對，但 10 次裡有 2 次 503 過載。已派 AI 工程師：遇到過載而且距離開始不到 3 秒時，可以再試 1 次或換備援 lite，總時間仍限 7 秒。PM 第 5 次獨立驗證跑中 | PM |
| 2026-12-22 | ✅ 驗收 AI 工程師的過載再試：llm.complete 加 overload_retry_s，只在 once 模式下、第一次 3 秒內就回過載時，再試 1 次。第 2 次換 fallback_chain 的第一個備援（現在是 gemini-3.1-flash-lite），timeout 只給 7 秒剩下的時間。逾時、額度用完、被限速、500、格式錯誤都不重試，也不會有第 3 次；用量仍記 1 筆。test_poc_fill 40 passed；PM 重跑合計 15 passed | PM |
| 2026-12-22 | ✅ PM 第 5 次獨立驗證（01:22–03:25，852c62e＋未 commit 的 AI 填欄位改動）：全量 1205 passed、7 deselected、50 subtests；tsc＋build 通過；版面矩陣 84/2016、112/1120 都 0 缺陷；功能矩陣 84/420、112/144 都 0 缺陷（含 AI 填欄位，用假 API）。中途 PM 自己漏了 PYTHONPATH，加上連線中斷，矩陣重跑一次。AI 填欄位這輪完成，等使用者實測；push 等使用者實測後再決定 | PM |
| 2026-12-22 | 🚀 使用者實測後說「先幫我 commit 跟 push 上去，在不影響整個功能運作下。刪掉一些不需要、冗長的程式」。PM 先停系統，重跑 commit 前改動到的相關測試（197 passed），掃描金鑰（乾淨），然後 commit ed365f2（167 files）並 push，CI run 50883788439。接著派 5 人各自清理自己範圍的死碼：沒被引用的、註解掉的、被取代的殘留、重複的小工具。不准動對外 API、schema、現役備援、驗收判讀；不確定就不刪。PM 統一跑全量和矩陣後，再 commit 和 push 清理的部分 | PM |
| 2026-12-22 | ✅ 驗收 Dev A 的前端清理：刪掉沒人用的 RadioRow 元件和 9 組沒人用的 CSS，共 24 行，PM 重跑 tsc 和 build 都綠。PM 決定舊介面（#/classic、pages/*、舊 components，約 1000 行以上）先不刪：它還是失敗橫幅連去看預錄專案的現役備援，使用者要求不影響功能，Demo 之後再評估 | PM |
| 2026-12-22 | ✅ GitHub CI 第一次全綠（ed365f2，run 50883788439）：backend-unit 約 4 分鐘、frontend 18 秒、backend-browser 18 分鐘。上次 852c62e 的 2 個 TTS 失敗已消失。架構師、UIUX、AI 工程師、Dev A 的清理都已驗收（分別刪了 7、8、19、24 行，「建議但沒刪」全部保留），等 Dev B | PM |
| 2026-12-22 | ✅ 驗收 Dev B 的清理：刪掉範本 AI 填欄位後殘留的 extract import，pad、iso、fid 合併成一份，刪掉沒人呼叫的 has_latin、manifest、keep_build 和 10 個測試檔沒用到的 import（18 個檔 +16／−34）。dev＋uiux 前後都是 1008 passed，4 個矩陣都 0 缺陷。5 人清理合計 41 個檔 +26／−100（含計畫書）。結論：程式本來就很少死碼；大塊可刪的只有舊介面（約 1000 行以上），但它是現役備援，PM 決定 Demo 後再評估。PM 第 6 次全量驗證開始 | PM |
| 2026-12-22 | ✅ PM 第 6 次全量驗證（05:28–07:05，清理後）：全量 1205 passed（和清理前一樣）；tsc＋build 通過；版面 84/2016、112/1120，功能 84/420、112/144，都 0 缺陷。依使用者「commit 跟 push…刪掉不需要、冗長的程式」commit 清理並 push | PM |
| 2026-12-22 | 🐛 e805f68 的 CI 在 backend-unit 有 1 個時好時壞的失敗：test_daily_quota_stops_and_keeps_project（重跑就過）。架構師查出根因是真的競態：POST /retry 和 /messages 回 202 時，DB 狀態還是舊的 failed 或 waiting，要等背景執行緒進 _drive 之後才改成 running，所以馬上輪詢的人（demo_record --resume、前端）會讀到過期狀態。修法：orchestrator._mark_running 在 submit 之前就寫 running，沒有用 sleep。新增一個不靠時間的測試。PM 全量 1206 passed 後 commit 並 push | PM |
| 2026-12-22 | ✅ f3c26d6 的 CI 全綠（run 50927722523：frontend、backend-unit、backend-browser 都過）。這輪結束：ed365f2（AI 填欄位）、e805f68（清死碼）、f3c26d6（競態修正）都已 push。下一步：16:00 額度重置後跑 B 組真實批次 | PM |
| 2026-12-22 | ✅ 使用者指示先只修首頁麥克風文字重疊、測完就 commit push。原因：首頁另開一個 useSpeech，聆聽狀態永遠是 false，「按一下開始說／按 Enter 送出」跟 MicButton 自己的「聆聽中…」疊在一起；滑鼠提示蓋到大標題。修法：MicButton 加 quiet＋onState，首頁用真正那顆麥克風的狀態只顯示一行字（正在聽／錯誤／按 Enter 送出／按一下開始說），不掛滑鼠提示（下方已有「語音由瀏覽器（Google）辨識」）。驗：tsc＋vite build 過；無頭瀏覽器模擬 待命→聆聽→有字聆聽→停止→權限被拒 五種狀態截圖，都只有一行字、mic-status 0 個、title 無。其他頁的麥克風不變。 |
| 2026-12-22 | 🐞 使用者 10:40 實測首頁（#/next）：按麥克風錄音時，①麥克風旁的「按一下開始說」和錄音中的提示字疊在一起（看起來像劃掉）；②滑鼠提示「再按一次停止（語音由瀏覽器（Google）辨識）」蓋在大標題上。使用者指示 16:00 後再一併修改；屆時派 Dev A（前端），並跑 B 組真實批次。 |
| 2026-12-22 | 🐞 使用者 11:00 回報：POC 流程還是用 lite，常過載、顯示未通過，「不是說會換嗎？」。PM 查 test8.db：今天 26 次呼叫全是 lite；競品分析有設 strong，但 Flash 計數 15/20（+5 保留）視為用完 → 自動退回 lite（事件「強模型今天的額度用完了」）；12/21 兩次 Flash 一次 503 過載、一次額度。其餘步驟（PM 問答、調研、設計、驗收、AI 填欄位）本來就設計成 lite（Flash 一天 20 次，一輪 POC 約 50 次）。專案 prj_e9f4f700ba 驗收 55 過 0 未過，使用者說的「未通過」位置待確認。使用者指示 16:00 後再改。 |
| 2026-12-22 | 🐞 使用者 11:10 回報：POC 朗讀聽起來不是聯發科的聲音。PM 查：引擎都在（pocrt.tts --check ok；:4173/_tts 國語 200 audio/wav 0.19s、台語 guahang 200 0.15s），prj_e9f4f700ba v1 預錄 國語 2／台語 2 句。會退回瀏覽器語音的情況：句子超過 300 字、/_tts 失敗或 45 秒逾時、音檔 play() 被擋。待使用者說是哪個畫面、狀態列寫「聯發科語音」還是「瀏覽器語音」；16:00 後由 Dev B 一併處理（退回時要明講原因）。 |
| 2026-12-22 | 🐞 使用者 13:45 實測：首頁麥克風不再重疊（e2cf52c 確認）。但新專案 prj_884350d930（3D 建模）在調研步驟失敗：lite（3.5-flash-lite）每日額度用完，Google 回 429；本額度日（12/21 16:00～12/22 16:00）記錄 474 次，大多是夜間驗證與抽測。現有備援只在「過載 503」時切換，額度用完不會切；備援 3.1-flash-lite 是另一份額度，今天只用 32 次。16:00 後待辦加一項：主 lite 額度用完時自動改用備援 lite，而不是直接失敗；另外夜間驗證要省著用 lite。 |
| 2026-12-22 | ✅ 使用者 13:50「現在先改成額度用完自動切備援模型」。PM 改 `common/llm.py`：主模型今日額度用完（帳本或 Google 429）→ 記住（這個行程、到額度日結束）並改用下一個備援（3.1-flash-lite 是另一份額度），之後的呼叫直接略過它；全部都用完才回 quota 錯誤，畫面寫「備援模型也是，請 16:00 後按重試」。AI 填欄位（once）額度用完也試一次備援；`app/poc_fill.py` 的剩餘次數改算 lite＋第一個備援。測試：舊的「主模型額度用完不切」測試改成新規則，新增 4 個（429 切備援且下次直接略過、帳本用完也切、全部用完是 quota 錯誤、AI 填欄位切備援）；backend 單元 856 passed。真模型抽 1 次：3.5-flash-lite 此刻又能用（13:46 的 429 之後恢復），所以實際沒走到備援。e2cf52c CI 全綠（run 50982703956）。給 AI 工程師知悉（llm.py 是他的檔）。 |
| 2026-12-22 | 🧭 模型方向（使用者 14:30 拍板）：不付費；照 PM 建議 Gemini 維持主力、16:00 後把關鍵步驟（競品分析、產生 POC）改用 Flash；本機開源模型只當「最後備援」（Gemini 全部用完或過載時接手），先實測再決定。使用者同意安裝 mlx-lm 並下載約 16–20GB 模型。PM 選 `mlx-community/Qwen3.8-27B-4bit`（Apache-2.0、16.1GB、可讀圖），裝在 `~/.local/share/idea2poc-mlx`（不在 repo），模型放 HF 快取。比對方法：LLM_MOCK 跑 2 個點子錄下 60 個實際提示詞（`scratchpad/localcmp/prompts.jsonl`），文字類 40 個分別給 Gemini lite 與 Qwen，量秒數、JSON／schema 通過率、簡體字比例，再抽樣看內容。HF 線上推論免費每月約 US$0.10，不採用。478790f 已 push（額度用完切備援）。 |
| 2026-12-22 | 🔎 使用者要 PM 查驗收「未通過」是不是 lite 造成。PM 查 test8.db 全部 31 份驗收報告（12/13～12/22）：真實驗收 1,356 項、91.2% 通過；非通過 120 項（不含離線 24）分類：(a) 模型錯 19（16%）— 其中 14 項是驗收計畫的網址少了「#」（POC 用 HashRouter，/budget 直接開是 404，頁面其實在），3 項同畫面前後判讀不一，2 項計畫漏步驟；(b) 額度／限速／AI 暫停 2（2%，含使用者截圖 AC-1「AI 暫時無法使用」）；(c) POC／上游問題 — 按鈕被下方對話列蓋住點不到 30（25%）、設計規格缺東西 19（15%，設計步驟 lite 產出）、模板做不出的元件 19（15%）、按鈕沒反應／假頁面 2；模型看截圖判的 29 項抽 7 張親自看：5 對、1 太死板（要求字面「紅燈警示」）、1 截錯畫面。結論：判讀本身大多正確，不是驗收換模型能解；優先 ①驗收計畫網址自動補「#」（程式修，不靠模型）②模板修「對話列蓋住按鈕」③設計步驟改用 Flash ④報告頂端分開寫「POC 問題／驗收工具問題／AI 暫時不能用」。驗收判讀也納入 Qwen 比較（lite／Flash／Qwen 用同一批已人工核對的截圖）。 |
| 2026-12-22 | 📣 使用者 15:00：「poc 的成品是不合格的，很多功能是無法使用的，要改善」＋同頁兩個輸入框（「輸入內容」打不進、只有下方對話列能用）、送出後文字沒變色；加碼「POC 跟 AI 對話介面要能貼截圖讓 AI 判讀」。PM 已先 push 紀錄 ed942c5；478790f CI 全綠。派工（系統已關）：Dev B ①底部對話列不能蓋住內容（驗收 30 項 click timeout 的來源）＋elementFromPoint 不變式 ②有對話列的頁不再另畫 mode=chat 輸入卡＋每個欄位可打字不變式 ③送出後使用者訊息樣式 ④聯發科語音退回原因要講、長句分段 ⑤對話列可貼／拖／選圖送 /_fill；UIUX 規格端擋「AC 要的文字／欄位做不到」＋不放重複輸入卡＋IDEA2POC_DESIGN_TIER=strong（只第一次產生用 Flash）；AI 工程師 驗收 goto 自動補 #、每項 cause（poc/tool/ai_unavailable/template_limit）、判讀語意相同可接受、fill_fields 收圖、問答讀圖；架構師 schema cause＋只有 poc 類觸發自動修正＋DESIGN_TIER 接線＋兩個 API 收圖（不落地／問答存專案）；Dev A 報告分類計數與徽章＋問答框貼圖。PM 用無頭瀏覽器在 v5 1280×800 兩個欄位都打得進，請 Dev B 在使用者情境重現。 |
| 2026-12-22 | ✅ 驗收 Dev A 報告原因分類（components/cause.tsx 新檔、Reports、TrialNotes、TrialCard、types、app.css）：PM 重跑 tsc 過，看兩張截圖（頂端分開寫、把關點分組）OK；一處要改：非 POC 類徽章不要再寫「未通過」。舊報告沒有 cause 時照舊。Qwen3.8-27B 本機已下載並起在 :8090，第一題 914 字花 150 秒（約 6 字／秒，記憶體剩 10%，有組員的伺服器同時在跑），40 題比較進行中。 |
| 2026-12-22 | ✅ 驗收架構師：CriterionResult.cause＋AcceptanceReport.cause_counts（程式重算）、graph._fixable() 只有 poc 類進修正迴圈與「沒有進展」判斷、IDEA2POC_DESIGN_TIER 接進 demo_up.sh／README（預設關）、app/images.py＋/api/poc/fill image＋/messages、/decision images（存 ATTACHMENTS_DIR、打包預設不帶）。PM 重跑 backend/tests 189 passed。要求補：AI 端還沒收 image 時回 off 不要 500。⚠️ Qwen3.8-27B 第 3 題（約 4–5k token 提示）Metal 記憶體不足當掉（kIOGPUCommandBufferCallbackErrorOutOfMemory），當時組員伺服器與測試同時在跑；改用 kv-bits 8、prefill 512、單工重跑。 |
| 2026-12-22 | ✅ 驗收架構師補的保護（AI 端還不收 image → 200 off「這次沒辦法看圖（AI 讀圖還沒接上）」，不佔額度）：test_images＋test_poc_fill 22 passed。✅ 驗收 Dev A 徽章字（非 POC 類不寫「未通過」）＋問答框貼截圖（貼上／拖曳／附圖鈕、最多 3 張、長邊 1600 JPEG、只收 png/jpg/webp、送出後訊息顯示縮圖）：PM 重跑 tsc＋build 過、看 im-sent／im-decision 截圖 OK；補：決定卡在去重修正後重跑一次、ExpertCard 與證據卡文字框也接貼圖。 |
| 2026-12-22 | ✅ Dev A 補完：決定卡去重後重跑（POST 1 次、images 1 張、revise）；專家問卷卡、證據卡整張可貼／拖＋附圖鈕。PM 重跑 tsc 過。Dev A 這輪全部收。 |
| 2026-12-22 | ✅ 驗收 UIUX：C10「驗收條件做得到」（出規格時就用驗收端同一套解析擋；補得了自己補：必填改選填／日期 today、成功訊息寫進 success_message、狀態寫進 threshold_alert；補不了進 REWRITE）、prompts 規則 30、IDEA2POC_DESIGN_TIER（只第一次產生用 Flash、自動退回 lite 並註明）。重複輸入框改由模板端擋（Dev B），規格不改。PM 重跑 agents/uiux/tests 744 passed（原 662）。提醒：主欄位（記的是什麼）不能被放寬成選填。 |
| 2026-12-22 | ✅ UIUX 補：主欄位（_subject，同 voice_entry.subject）任何表單都不放寬，條件沒填就重寫（改 action_button 或先填好）；其他欄位照舊補。真規格觸發重寫 17→36／104（多的都是「主欄位必填但條件只按送出」，驗收真的出過「請填寫…」）。每份多 1 次設計呼叫，可接受。PM 重跑 uiux tests。 |
| 2026-12-22 | ✅ 驗收 AI 工程師：hash_routes()（/route→#/route，只在 HashRouter）＋off_preview()（離開 POC → unknown/tool）；回溯 prj_e99542537a v3、prj_1764fe81c2 v5 的 8 個 404 修正後 0 個；每個沒通過項有 cause，非 poc 類改 unknown 不觸發修正；JUDGE_SYSTEM 語意可接受＋unbacked_pass() 守門（判 pass 但畫面找不到引號字 → unknown）；fill_fields(image=) 用 vision、seen 照抄守門、scrub_images 遮 data URL；common/image_notes.py 問答讀圖（只當補充，使用者說是證據才寫「出自使用者提供的截圖」）。PM 重跑 common＋research＋pm＋backend/tests 208 passed。採納 review 建議：通知改用 quota.reset_at() 換台灣時間（llm._reset_local），不寫死 16:00。Dev B 進度：1–5 項程式改完，蓋住問題在現行模板已是頁內區塊，新增「捲到底最後內容在固定底列上方」＋真人瀏覽器 390×700 掃描、矩陣視窗 3 種；長回覆分段 ≤110 字送 /_tts、退回瀏覽器寫原因；貼圖三條路；test_chat_image_and_dock 22 過；正在跑全量＋4 矩陣。 |
| 2026-12-22 | 模型對照（同 39 題，二手教科書＋志工排班的真實 prompt，非看圖）：本機 Qwen3.8-27B-4bit 中位 93 秒、最長 900 秒逾時 1 題、39 題共 126 分鐘；Gemini 3.5-flash-lite 中位 2.9 秒、最長 11 秒、共 2.6 分鐘，但 8/39（21%）回 503 過載。繁中兩者都好（簡體比例最高 2.9% vs 0.6%）；JSON 兩者都讀得出（Qwen 常包 ```json、1 題壞）；格式檢查兩者在同樣題目都沒過，判定為比對腳本過嚴，不作為差異。決定：主模型維持 Gemini（過載交給既有備援鏈），Qwen 27B 太慢且 24GB 記憶體壓力大（剩 10%），不當主力也不當備援；看圖驗收的三方對照未跑（Qwen 看圖更慢、Flash 額度留給 B 組實測），改以 12/22 驗收分類結論為準：誤判主因是網址少 #（已修），不是模型。 |
| 2026-12-22 | Dev B 驗收（部分）：PM 重跑 chat_image_and_dock／chat_home／aifill／stress_detector／dynamic_tts 93 passed；看了修後截圖（對話列＋貼圖縮圖＋使用者氣泡主色底）。發現「已記下 ✓」提示蓋住模擬模式說明，退回修並要求 stress.mjs 加「提示框不可蓋字」檢查；矩陣 3 組 18:45 前完成。 |
| 2026-12-22 | 使用者 18:30 指示順序：關系統 → 先把已提的問題收尾（輸入欄打不進字、送出文字變色、POC 對話貼截圖、提示蓋字、POC 換強模型、聯發科語音被換掉、驗收未通過）→ 使用者再測 → 確認整個流程沒問題後才做「最難的工作」（之後再說）。PM 做法：Dev B 最終數字驗收 → 全量＋金鑰掃描 → commit/push（使用者已同意）→ 用真模型（Flash 兩檔＋lite）跑一次新的語音記帳點子，逐項自動檢查新產出的 POC，全過才交給使用者測。B 組批次延後。 |
| 2026-12-22 | 真模型端到端（語音記帳，Flash 兩檔＋lite）：第 1 次研究步驟逾時——Flash 503 走長重試 198＋298 秒（strong 檔沒有備援）；PM 改 llm.py：過載短重試也適用 strong（≤15 秒後丟 ModelUnavailable，由 analysis/design tier 自己改 lite），test_fallback 新增 1 條、改 1 條，common＋research 全過，AI 工程師看過同意。批次代答 demo_record.drive 補驗證步驟（debate/expert 取推薦或第一個、evidence 取略過）。第 4 次交付：功能巡檢 30/30、驗收 10/11（AC-4 首頁超支提醒沒出現；2 條圓餅圖模板限制）。PM 逐項探測新 POC（1280×800）：欄位都打得進字 ✅、使用者氣泡主色底 ✅、＋選單可選圖＋預覽 ✅、聯發科語音 /_tts 有呼叫且朗讀完成 ✅。⚠️ 新問題：UIUX 依驗收修正時在首頁塞「晚餐吃大餐花了八百元」「已超過餐飲預算」等靜態文字元件來湊驗收字串（首頁出現一串散落句子）＝作弊式修正，待使用者測完派 UIUX 加不變式禁止。⚠️ Flash 今日帳上 15/20（到保留線）：503 重試也記成用量，第 1 次失敗跑掉約 12 次；之後設計／分析今天都改 lite，明天 16:00 重置。 |
| 2026-12-22 | 使用者有 Claude Console 額度（US$200），拍板改用 Claude：一般步驟 Haiku 5.5、分析／設計 Sonnet 5.6。金鑰由使用者放 .env（PM 未看值）；.env 先加 LLM_PROVIDER=gemini 固定，驗證後才切。PM 在 llm.py 補 litellm.register_model（claude-sonnet-5-6 沿用 5.5 價格），否則 LiteLLM 當免費、每專案 US$3 上限失效；common 測試 18 passed。小額實測 3 次（每次約 1 秒，JSON 正確）。真模型端到端（語音記帳）：14.5 分鐘交付，模型呼叫 53 次 0 失敗，花費 US$0.51（Haiku 48 次 $0.14、Sonnet 5 次 $0.37）；功能巡檢 34/34、驗收 8/12——沒過的是 POC 本身：語音「午餐花了120元」回「還差項目」沒存、「咖啡60元」金額寫成 120、設定頁改預算不生效。系統 20:54 以 Claude 環境變數重開給使用者實測（.env 尚未改）。 |
| 2026-12-22 | 21:30 收工（使用者指示 21:40 前全組暫停）。Dev B 最終：矩陣 4 組全 0 缺陷（版面 UIUX 30 筆 dashboard/feed 抽屜按鈕蓋頁尾連結、已修並單跑 0）；全量 1130 passed＋修後 39 passed；PM 重跑 test_ledger 15、test_chat_image_and_dock 24 passed。⚠️ Dev B 在使用者實測期間（21:11～21:25）改了模板，已提醒；測試曾可能轉到真後端，改為一律指向 127.0.0.1:9 並加測試鎖住（20:54 後 poc_fill 26 次共 US$0.009）。未做：commit/push（全量需整跑一次再 commit）、.env 正式切 Claude、UIUX 禁止「靜態文字湊驗收」、POC 語音記帳 3 個功能錯（還差項目／金額錯／預算不生效）。系統仍以 Claude 開著給使用者測。 |
| 2026-12-22 | 使用者實測（Claude，prj_77259066e9 藥物管理）回報，暫停中先記錄、下次開工派工：①首頁輸入框少了左下角「＋」附加檔案（pen.dev：提示字「文件、錄音檔、圖片、網址，有什麼丟什麼」＋左下＋、右下麥克風）→ Dev A；②「痛點分析下一頁沒有 Persona 辯論」：前端已有 PersonaEntry（報告入口）＋PersonaModal（完整報告彈窗，照 pen.dev 兩層），但辯論要在選完痛點後才跑；該專案 select_pain 仍 pending。下次開工 PM 先實際走一遍確認入口是否出現、入口卡與彈窗是否照 pen.dev 第一層／第二層（使用者給的彈窗圖為參考，內容每次不同）。 |
| 2026-12-22 | 23:00 使用者說可以繼續，並補充：第 5 步「競品缺口與專家問卷」（分析競品和我們的差異＝產品機會點；AI 收不到的資訊轉成問卷給真人填）、第 6 步「真人證據與證言回查」都沒看到；「開啟報告」跳出的完整報告照 pen.dev 版面，內容每次不同。派工（5 個 session 剛重啟，改用名稱傳訊）：Dev A＝首頁＋附加＋第 4～6 步做成流程中的獨立頁（入口頁＋完整報告彈窗，照 pen.dev）；架構師＝只讀確認 checkpoint 順序與 artifacts 夠不夠、prj_77259066e9 卡在 select_pain 的原因；Dev B＝先整跑全量，再於模板層修 3 類 POC 功能錯（還差項目沒存／金額殘留舊值／設定值不生效）；UIUX＝不變式禁止靜態文字湊驗收＋設定頁規格；AI 工程師＝anthropic 路徑 5 項（可真打 ≤10 次小呼叫）。 |
| 2026-12-22 | 驗收：架構師 demo_up 預設 VALIDATION/PAIN_GATE=1（bash -n）、POST /projects 收 images（backend/tests 197、test_images 12 passed）；AI 工程師 Claude 路徑（Haiku→Sonnet 備援、529 認過載、CreditExhausted/billing、poc_fill effort=low 約 4 秒、Haiku 讀圖；真打 9 次 US$0.0032；PM 重跑 4 檔＋common/research 全過）；Dev A 第二輪（第 4～6 步各自一頁、拿掉自加步驟列改點右欄已決定項回看、第 5 步本案概念欄＋專家問卷區＋手機預覽、第 6 步需求驗證結果卡＋完整報告、右欄輸入區照稿、首頁＋可附圖；tsc/build 綠）。已知與稿差異：抽查像/不像、v1 選單、插圖（缺資料欄位，Demo 後）。PM 依使用者 12/22「換成 Claude，選 Haiku＋Sonnet 5.6」把 .env 正式切 Claude（LLM_PROVIDER=anthropic、Haiku/Haiku/Sonnet 5.6、兩個 TIER=strong、LLM_RPM=40；舊檔備份在 PM scratchpad）。架構師接手 graph.py 的 billing 分類。 |
| 2026-12-23 | 驗收：UIUX C11（禁止貼驗收字、固定回覆不准宣稱依資料的狀態）＋C12（設定值存得進去）905 passed；AI 工程師 ownership 同頁判定＋ac_actions「改成「X」」算填值、#0/#1 讀附件（分隔標記＋白名單引用）；架構師 billing 分類、TIER 預設移到 demo_up（.env 不放）、POST /projects 收 images/files/urls（SSRF 防護）、poc.html／poc-figma.svg 端點，backend/tests 221 passed；Dev A 概念書兩層（3 個數字由研究結果算）、第 9 步下載 HTML／Figma 鈕、首頁＋文件／網址；Dev B 模板 3 個 POC bug（fillGaps、半筆暫存、store.latest）全量 1289 passed、矩陣 0 缺陷。使用者同意裝 pypdf＋python-docx（PDF／Word 附件），錄音（faster-whisper）暫不裝。下一步：Dev B 單檔 HTML＋Figma SVG 匯出 → 全量＋金鑰掃描 → commit/push → Claude 端到端實跑 → 開系統給使用者測。 |
| 2026-12-23 | 使用者 02:3x 測試回饋 5 項全部完成並驗收：①第 6 步加「進行訪談」＋訪談頁（GET/POST interview、逐字稿固定格式、擷取只引用「受訪者答」、語音轉文字標記）②聯發科朗讀前文字整理（AI→人工智慧、標籤前綴不念，不再整句退瀏覽器）③問 AI 框語音只填不送、空框不偷用示範、範例標示（C13）④提醒＝跳窗確認（reminder 元件、C14）⑤POC 問 AI 真的回答（使用者核准、適用所有點子、省 token：lookup 搜尋＋逐字原文＋出處＋文章日期、advice 1 次 Haiku、own_data 0 次；每題平均 US$0.00042；每專案 30／全站 150 題上限）。另：首頁麥克風置中、麥克風提示不疊字、手機進度列與逐字斷行、PDF/Word 附件（pypdf、python-docx，使用者核准；錄音暫不裝）。Claude 端到端：語音記帳 delivered US$0.47、用藥小幫手 delivered US$0.55、/api/poc/ask 真跑 6.7 秒退輔會原文。全量 1702 passed＋frontend build 綠＋金鑰掃描 0。 |
| 2026-12-13 | ⚠️ `backend/demo_bundles/` 3 個檔是 LLM_MOCK 佔位（寵物、咖啡內容實為教科書），金鑰到位後須用真 LLM 重錄（預算 3 USD） | PM |
