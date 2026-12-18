# #2 UIUX Agent 評分表 v0.1

用來比較 #2 在 3 個 Demo 題目上的 DesignSpec 品質（換模型、改 prompt 前後也用同一份表）。
滿分 100：**自動 60 分**（`run_eval.py` 算）＋**人工 40 分**（看預覽和規格打分）。

> 硬門檻：schema 驗證不過 → 該題 0 分（#3 根本拿不到規格）。

## 自動評分（60）

| # | 項目 | 怎麼算 | 配分 |
| --- | --- | --- | --- |
| A1 | 自我檢查通過 | 最終輸出 `design_problems()`＝0 項得滿分；有問題每項扣 2 | 10 |
| A2 | 一次就過 | LLM 呼叫次數＝1 得 5、2 次得 3、3 次得 0（重試＝浪費成本與時間） | 5 |
| B1 | 必要功能覆蓋 | 被至少一頁對應到的功能數 ÷ 功能數 | 10 |
| B2 | 頁面可回查 | `maps_to_feature` 原文對得到功能清單的頁數 ÷ 頁數 | 5 |
| C1 | 三種狀態齊全 | states 有空白／載入中／錯誤，且 copy 有 empty／loading／error 的頁數 ÷ 頁數 | 10 |
| D1 | 主流程走得通 | 不靠導覽列，只靠頁面內連結（cta／卡片／按鈕／表單成功導向），從首頁能到達的頁數 ÷ 頁數 | 10 |
| E1 | 文案乾淨 | 沒有占位字（Lorem、TODO、按鈕1…）且沒有簡體字：0 處得滿分，每處扣 1 | 5 |
| E2 | #3 照做無警告 | Dev B `codegen.generate()` 的 warnings 數＝0 得滿分，每個扣 1 | 5 |

## 人工評分（40，8 項 × 每項 1～5 分）

看 `examples` 或 Dev B 的預覽網址（`?state=empty|loading|error` 可看各狀態）後打分。

| # | 項目 | 5 分長這樣 | 1 分長這樣 |
| --- | --- | --- | --- |
| H1 | 流程合理 | 第一次使用就知道下一步，主流程 ≤3 次點擊完成核心任務 | 找不到入口、繞路、死路 |
| H2 | 文案貼近客群 | 用詞、語氣像這個客群會用的；按鈕是動詞且具體 | 生硬、像系統訊息、看不懂 |
| H3 | 假資料可信 | 品項、名字、價格都像真的，能撐起 Demo | 重複、離題、明顯亂編 |
| H4 | 風格推薦合理 | 推薦理由有扣到客群與產品性質，另兩套的「不適合」也講得出原因 | 理由空泛或跟客群無關 |
| H5 | 驗收條件找得到 | IdeaBrief 每條 AC（含 visual）都能在畫面上指出對應元件／文案 | 有 AC 在畫面上找不到 |
| H6 | 範圍控制 | 只做 MVP，沒有塞 nice_to_have 或做不出來的元件（圖表、地圖、聊天） | 超出範圍、需要額外套件 |
| H7 | 資訊架構 | 頁面切分合理、沒有重複頁、命名一致 | 頁面混亂、同功能散落多頁 |
| H8 | 可直接交給 #3 | Dev B 看了不用問問題 | 需要來回確認 |

## 怎麼跑

```bash
cd "Final Project"
# 離線（只有主 Demo 有 mock 輸出，用來確認腳本與流程）
LLM_MOCK=1 backend/.venv/bin/python -m backend.agents.uiux.eval.run_eval
# 真模型（金鑰到位後）：3 題全跑
backend/.venv/bin/python -m backend.agents.uiux.eval.run_eval
# 只跑某幾題
backend/.venv/bin/python -m backend.agents.uiux.eval.run_eval coffee petsitting
```

結果寫到 `eval/results/<時間>-<mock|live>.md`（含自動分數＋空白的人工評分表）和每題的 DesignSpec JSON（可直接交給 Dev B build）。


## 用量欄位（不計分，給 PM／架構師）

- **升級 Flash**：#2 預設只用 Flash Lite、最多重寫 2 次、**不升級**（PM 12/18 決定；只有設 `UIUX_ALLOW_ESCALATE=1` 才會升級）。依 usage 紀錄的 model（含 lite 與否）或 tag 含 escalat 判定。目標：永遠「否」；出現「是」代表有人開了升級開關。
- **單次延遲 p50／最壞**：每次 LLM 呼叫的 latency，給架構師定逾時（目前 300s，demo 600s）。
- **429 重試**：限速重試次數合計。
