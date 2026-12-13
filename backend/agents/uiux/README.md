# #2 UIUX Agent

需求（IdeaBrief＋使用者選定的 MVP＋ResearchReport）→ **DesignSpec**（#3 開發 Agent 唯一的設計依據，#1 驗收時回查）。

| 檔案 | 內容 |
| --- | --- |
| `agent.py` | `run(state) -> state`，依 `state["task"]`＝`design`／`finalize`／`revise`；含 LLM 輸出自我檢查 |
| `prompts.py` | System prompt、元件詞彙表、design／revise 訊息 |
| `styles.py` | 3 套風格預設（tokens＋適合客群） |
| `examples/demo_llm_output.json` | Demo 題目的 LLM 輸出（`LLM_MOCK=1` 時使用） |
| `examples/demo_design_spec.json` | Demo 題目的完整 DesignSpec（已用 Dev B 的 codegen build 過）。**架構師的假 #2（`IDEA2POC_AGENTS=fake`）直接讀這份**：改了輸出格式就跑一次 `LLM_MOCK=1 … run_eval textbook`，再把 `eval/results/*textbook.design_spec.json` 複製過來覆蓋 |

## 怎麼跑

```bash
cd "Final Project"
# 離線（不呼叫模型）：
LLM_MOCK=1 backend/.venv/bin/python -c "
from backend.app.fakes import pm, research
from backend.agents.uiux.agent import run
s = {'project_id': 'demo'}
for _ in range(3): s = pm.clarify(s)
s = research.run(s); s = pm.mvp_options(s); s['selected_mvp'] = s['mvp_candidates']
s['task'] = 'design'; s = run(s); print(s['design_spec']['pages'][0])"
# 真模型：拿掉 LLM_MOCK，設定共用 llm.py 需要的金鑰（目前用 Gemini；模型由 tier 決定，#2 不寫死模型名稱）
```

## 三個 task

| task | 讀 | 寫 |
| --- | --- | --- |
| `design` | `idea_brief`、`selected_mvp`、`research_report`、`user_feedback` | `design_spec`（3 套 `style_options`，`chosen_style=null`）＋一則訊息（含推薦風格） |
| `finalize` | `chosen_style`（完整 StyleOption dict 或 id） | `design_spec.chosen_style`＝預設庫裡的完整 tokens（不信任外部傳入的色碼） |
| `revise` | `feedback_for.issues`（owner=uiux 的 CriterionResult）、`feedback_for.user_note` | 修正後的 `design_spec`（保留 `style_options`、`chosen_style`）＋變更清單訊息 |

LLM 只呼叫一次（`default` 級模型），輸出不合格時會把問題清單丟回去重寫，最多 2 次。

## 輸出範本（DesignSpec）

```jsonc
{
  "app_name": "書換書",
  "user_flow": "flowchart LR\n  A[首頁] -->|開始找書| B[找書] ...",   // Mermaid；節點＝頁面名稱
  "nav": [{"label": "首頁", "to": "/"}],                               // 全站導覽
  "data_model": {"books": {"rows": [{"id": 1, "title": "..."}]}},      // POC 假資料，每集合 ≥3 筆、都有 id
  "pages": [{
    "name": "找書",
    "route": "/browse",                     // 第一頁必為 "/"；詳情頁 /xxx/:id
    "purpose": "依課程名稱或書名快速找到想要的教科書",
    "maps_to_feature": "依課程／書名搜尋",   // 照抄 MVP／must_have 的功能名稱；多項用「／」連接
    "components": [{"type": "navbar"}, {"type": "search", "placeholder": "…"}, ...],
    "states": ["空白：…", "載入中：…", "錯誤：…"],   // 三種都必填
    "copy": {"empty": "…", "loading": "…", "error": "…", "其他按鈕/標題": "…"}
  }],
  "style_options": [{"id": "young", "name": "活潑年輕", "rationale": "…", "audience": "…", "recommended": true, "tokens": {...}}],
  "chosen_style": null                      // finalize 後填入
}
```

### 元件詞彙（與 `backend/agents/dev/codegen.py` 一致）

`navbar`、`hero`（可加 `secondary_cta`）、`button`、`section_title`、`text`、`search`、`filter`、`card_grid`、`list`、`detail`、`form`、`cart`、`custom`；不可用外部網址或圖片（POC 有 CSP），參數見 `prompts.py` 的 `COMPONENT_VOCAB`（欄位細節以 `poc-runtime/README.md` 為準）。

進階用法（Dev B P1／P2，2026-12 加入）：脈絡傳遞（`to:"/book?ref=:id"`＋form `ref_collection／ref_label／derive`）、購物車（detail `options`（可加 `when` 依品項顯示）`／quantity`＋`add_to_cart`＋`cart` 元件；`cart` 不進 data_model，`orders` 放 2～3 筆）、圖片 `image_field`（只收 `emoji:` 或 `color:`）、列表列動作 `row_actions`（set_field／navigate／delete／adjust＋confirm）、detail `record_id`。
`custom`（階段 0）：詞彙表放不下時才用，#3 渲染成占位；每份最多 2 個，`acceptance_ids` 必填。新元件一律等 Dev B 做完才加進 prompt。

### 自我檢查（`design_problems()`，不過就讓 LLM 重寫）

- 第一頁 route＝`/`，route 不重複、以 `/` 開頭
- 每頁有 `maps_to_feature`；states 三種齊全；copy 有 empty／loading／error
- 元件 type 在詞彙內；`collection` 存在於 `data_model`；引用欄位存在於 rows
- 每個集合至少 2 筆（只靠 `record_id`／adjust 存取的單筆集合可 1 筆）
- `cart` 不在 data_model、`checkout.collection` 在、有 `default_status`、`pickup.options`；`add_to_cart` 必須有頁面放 `cart`
- `image_field` 值只能 `emoji:`／`color:`／`data:image/`；`record_id` 找得到；`ref_collection` 存在
- `row_actions` kind 合法；`adjust` 的 target 那列與欄位存在、要有 `error`；navigate 的 `to` 也檢查
- `options.when.field` 是該集合欄位、`equals` 至少對到一筆
- `custom` 最多 2 個、要有 name／description／`acceptance_ids`（且 id 存在於驗收條件）
- 所有 `to`／`cta.to`／`success_to`／`actions[].to`／nav 連結都指到存在的 route
- `style_notes` 三套都有、`recommended_style` 合法

## 3 套風格預設

| id | 名稱 | 個性 | 適合客群 | 不適合 |
| --- | --- | --- | --- | --- |
| `clean` | 清爽專業 | 冷靜可信、留白、色彩克制、8px 圓角 | 上班族、研究生、工具型／預約／金融／資訊查詢 | 主打社群娛樂的年輕族群 |
| `young` | 活潑年輕 | 高彩紫＋亮黃、16px 大圓角、口語文案 | 18–24 歲學生、社群／交換／媒合／揪團，IG／Dcard 使用者 | 醫療、法律、金融等需要權威感 |
| `warm` | 溫暖生活 | 大地色、柔和背景、12px 圓角、標題襯線 | 社區、二手／手作、餐飲、親子、寵物 | 科技感、效率型工具 |

色碼固定在 `styles.py`（tokens 鍵名對齊 Dev B theme：`primary, primary_fg, accent, bg, surface, ink, muted, line, danger, success, radius, font`）；LLM 只針對客群寫推薦理由並選一套，因此色彩對比與 build 都可預期。

## 視覺驗收清單（給 #1 驗收 Agent，與 AI 工程師對齊）

#1 驗收 IdeaBrief 中 `type=visual` 的條件，以及在 `design_mismatch` 比對截圖與 DesignSpec 時，依照下表檢查。
**判定依據一律是 DesignSpec，不是「好不好看」**：好不好看由使用者在把關點 3、4 決定。

### 能確定的先用 DOM／原始碼查，查不到才交給 VLM 看圖

Dev B 的 codegen 會把每個元件包成 `data-testid="<page-slug>-<type>-<n>"`、`data-component="<type>"`，主題色寫在 `src/generated/theme.css`（`--c-primary` 等）。
V1～V5 大多可以用 `testid=`／`assert_text` 或讀原始碼確定，比 VLM 看圖可靠。

| # | 項目 | 檢查方式 | 通過標準 | 嚴重度 |
| --- | --- | --- | --- | --- |
| V1 | 版面結構 | 每頁 `goto` 其 route 後截圖；依序找 `data-component` | spec 裡該頁的每個元件都出現，且由上到下順序相同（navbar 在 App 外殼，各頁共用） | 會判 fail |
| V2 | 導覽 | 任一頁截圖 | navbar 顯示 `app_name`，連結文字與 `nav[].label` 一致 | 會判 fail |
| V3 | 主色與風格 | 讀 `theme.css`，再看截圖 | `--c-primary`／`--c-bg`／`--radius` 等於 `chosen_style.tokens`；截圖中主要按鈕、導覽列用主色，背景色一致；圓角大小看得出差異（8／12／16px） | 會判 fail |
| V4 | 主要元件樣貌 | 看截圖 | `card_grid` 是多欄卡片（有 `badge_field` 時有 badge）、`list` 是單欄列表、`form` 的欄位依 `fields` 順序與 label、`detail` 顯示 `fields` 的 label／值與 `actions` 按鈕 | 會判 fail |
| V5 | 文案 | `assert_text` | hero `title`／`subtitle`／`cta.label`、`section_title.text`、`submit_label`、`actions[].label`、`search.placeholder`、表單 label，都與 spec **一字不差** | 會判 fail |
| V6 | 三種狀態 | `goto "#/<route>?state=empty|loading|error"` | 畫面分別出現該頁 `copy.empty`／`copy.loading`／`copy.error` | 會判 fail |
| V7 | 成功回饋 | 走完表單或 action | 出現 `success_message`／`actions[].message`，並導向 `success_to`／`to` | 會判 fail |
| V8 | 可讀性 | VLM 看圖 | 文字沒被截斷或重疊、沒有破版、按鈕文字與底色對比清楚 | 只寫 note，除非 AC 有明講 |
| V9 | 手機版 | viewport `[375, 812]` 截首頁和一個列表頁 | 沒有橫向捲動，卡片變成單欄或雙欄、按鈕點得到 | 只寫 note，除非 AC 有明講 |

### visual 條件怎麼對應到 V1～V9

一條 visual AC 可能涵蓋多項，由 #1 規劃步驟時自行對應。例如：

- 「主要按鈕與標題風格一致，符合選定風格的主色與圓角」→ V3（必要時加 V4）
- 「菜單頁以圖片卡片呈現品項，價格清楚可見」→ V1＋V4（card_grid、meta 有價格）＋V8
- 「整體視覺給人安心、友善的感覺」→ 主觀條件：先查 V3（是否套用選定風格），其餘寫 note。**看不出就判 unknown**，不要硬判

### 問題歸屬（owner）

| 情況 | owner |
| --- | --- |
| spec 有寫，但 POC 沒做到或做錯（元件少了、文案不同、`theme.css` 色碼不等於 tokens） | `dev` |
| POC 照 spec 做了，但 spec 本身漏了：少頁、少元件、少狀態文案、AC 要求的東西 spec 沒有 | `uiux` |
| 風格選定了，但 AC 要求的感受與所選風格衝突（例如選了「清爽專業」但 AC 要「活潑」） | `uiux`，note 寫明衝突 |
| V8／V9 的問題 | 元件庫或樣式造成 → `dev`；spec 元件選錯（例如列表資訊塞太多）→ `uiux` |

`note` 請寫成 #2 能直接修改的形式：`頁面／route｜檢查項（V#）｜spec 寫什麼｜畫面看到什麼`。
例：`/browse｜V6｜copy.empty=「找不到符合的書…」｜?state=empty 時畫面顯示「沒有資料」`。
