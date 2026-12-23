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
| `design` | `idea_brief`、`selected_mvp`、`research_report`、`user_feedback` | `design_spec`（3 套 `style_options`，`chosen_style=null`；`key_screens`、`main_task`、`layout`）＋一則訊息（含版面理由、推薦風格） |
| `finalize` | `chosen_style`（完整 StyleOption dict 或 id）、`style_note`（選風格時打的調整文字，可空） | `design_spec.chosen_style`＝預設庫裡的完整 tokens（不信任外部傳入的色碼），有 `style_note` 時再照它調；`state["style_adjustment"]` |
| `revise` | `feedback_for.issues`（owner=uiux 的 CriterionResult）、`feedback_for.user_note` | 修正後的 `design_spec`（保留 `style_options`、`chosen_style`；`layout` 重挑，換了就列進變更清單）＋變更清單訊息 |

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

`navbar`、`hero`（可加 `secondary_cta`）、`button`、`section_title`、`text`、`search`、`filter`、`card_grid`、`list`、`detail`、`form`、`cart`、`voice_input`、`photo_capture`、`export_download`、`copy_button`、`ai_result`、`tag_editor`、`action_button`、`custom`；不可用外部網址或圖片（POC 有 CSP），參數見 `prompts.py` 的 `COMPONENT_VOCAB`（欄位細節以 `poc-runtime/README.md` 為準）。

進階用法（Dev B P1／P2，2026-12 加入）：脈絡傳遞（`to:"/book?ref=:id"`＋form `ref_collection／ref_label／derive`）、購物車（detail `options`（可加 `when` 依品項顯示）`／quantity`＋`add_to_cart`＋`cart` 元件；`cart` 不進 data_model，`orders` 放 2～3 筆）、圖片 `image_field`（只收 `emoji:` 或 `color:`）、列表列動作 `row_actions`（set_field／navigate／delete／adjust＋confirm）、detail `record_id`。
`voice_input`（Dev B 12/18）：`{"type":"voice_input","target":"<同頁 form 欄位 name>","sample_text":"…","label":"按住說話"}`；瀏覽器支援就真的語音辨識，不支援／沒麥克風時改成「模擬說出」填入 `sample_text`（畫面標示是模擬）。需求或驗收提到語音時一定要用它，驗收條件寫了說出「X」，`sample_text` 就照抄 X。

`voice_input` 選填 `retry_label`／`retry_status`／`success_text`（Dev B 12/19）：按麥克風後顯示的字寫 success_text，重試鈕與重試後狀態寫 retry_label／retry_status。

`photo_capture`（Dev B 12/19）：`{"type":"photo_capture","label":"拍照辨識","fills":{"<form 欄位 name>":"值"},"success_to":"/結果頁","success_text":"…"}`；拍照是真的、辨識是模擬，fills 填進同頁 form，有 success_to 就換頁並預填那頁 form 的同名欄位。拍照類需求一律用它。

`export_download`／`copy_button`／`ai_result`／`tag_editor`（Dev B 12/19 品質加強）：匯出／下載（真的下載檔案）、複製到剪貼簿、模擬 AI（回覆寫在 replies、依關鍵字挑，畫面標示「模擬 AI」）、每筆新增／移除標籤。對應類型的需求一律用它們；詞彙表做不到的寫 custom（畫面顯示「此功能尚未實作」並進缺口清單），不要用文字＋換頁按鈕假裝。

`navbar` 選填 `back`（true｜"標籤"｜{label,to}）與 `title`：驗收條件要導覽列有返回鍵／標題時，加在那一頁的 navbar（正規化時會保留）。

`custom`（階段 0）：詞彙表放不下時才用，#3 渲染成占位；每份最多 2 個，`acceptance_ids` 必填。新元件一律等 Dev B 做完才加進 prompt。

### 模型呼叫策略（PM 12/18 決定，寫在 `agent._call` 預設值）

- 只用 lite（default tier），自我檢查不過就帶問題清單重寫，最多 2 次（共 3 次呼叫），**不升級 Flash**。
- JSON 語法小錯（陣列裡的 `"載入中": "…"`、漏逗號、字串裡沒跳脫的引號、多餘逗號）先在本地 `parse_json()` 修補，不佔重寫次數；輸出被截斷時照共用規則多給 1 次（不算重寫）。
- 3 次都不過 → 丟 `LLMError`（訊息「介面設計（#2）連續 3 次沒通過自我檢查，請按重試。最後的問題：…」，完整清單在 `.problems`），流程標成失敗，使用者按重試。
- 環境變數：`UIUX_LLM_RETRIES` 覆寫重寫次數；`UIUX_ALLOW_ESCALATE=1`（舊名 `UIUX_ESCALATE=1`）才改走共用 `complete_json` 的升級規則。測試：`tests/test_no_escalate.py`。
- **`IDEA2POC_DESIGN_TIER=strong|cheap`**（PM 12/22，預設 `cheap`＝上面的做法；跟競品分析的 `IDEA2POC_ANALYSIS_TIER` 同一套）：
  - `strong`：每個點子只有**第一次產生 DesignSpec**（task=design、state 裡還沒有 design_spec）用強模型（Flash），只重寫 1 次。
    修正輪（revise）、已經有 design_spec 再設計 → 一律 lite。
  - 強模型今天沒額度（`llm.can_use("strong")`，保留額度不算）、這一步剩下的時間不夠（`llm.time_for`）→ 不打強模型，直接用 lite；
    呼叫時額度用完／過載／限速／步驟時限 → 同一份請求改用 lite 重來。設計訊息多一句原因，例如「強模型今天用完，設計改用輕量模型。」
    （也記在 spec.warnings 的 internal）。預算超過等其他錯誤照舊往外丟。
  - 測試：`tests/test_design_tier.py`（全部 mock，只記 tier，不打真模型）。

### 自我檢查（`design_problems()`，不過就讓 LLM 重寫）

- 第一頁 route＝`/`，route 不重複、以 `/` 開頭
- 每頁有 `maps_to_feature`；states 三種齊全；copy 有 empty／loading／error
- 元件 type 在詞彙內；`collection` 存在於 `data_model`；引用欄位存在於 rows
- 每個集合至少 2 筆（只靠 `record_id`／adjust 存取的單筆集合可 1 筆）；驗收條件要求某頁「一開始沒有資料」（尚無…）時，只有那頁列出、由表單寫入的集合可 0 筆（空集合的列表 title 自動改用表單欄位）
- card_grid／list 的 subtitle／badge／meta 指到不存在的欄位 → 建 spec 時自動拿掉，不擋
- `cart` 不在 data_model、`checkout.collection` 在、有 `default_status`、`pickup.options`；`add_to_cart` 必須有頁面放 `cart`
- `image_field` 值只能 `emoji:`／`color:`／`data:image/`；`record_id` 找得到；`ref_collection` 存在
- `row_actions` kind 合法；`adjust` 的 target 那列與欄位存在、要有 `error`；navigate 的 `to` 也檢查
- `options.when.field` 是該集合欄位、`equals` 至少對到一筆
- `custom` 最多 2 個、要有 name／description／`acceptance_ids`（且 id 存在於驗收條件）
- 所有 `to`／`cta.to`／`success_to`／`actions[].to`／nav 連結都指到存在的 route
- `style_notes` 三套都有、`recommended_style` 合法
- **誠實 UI**（12/18 使用者實測 prj_fda46e421d 回歸）：button／hero cta 的 `to` 不能是自己這一頁（點了沒反應）；文案寫「語音辨識／麥克風／錄音／說出」要有 `voice_input`，「拍照／掃描／照片」「推播／即時通知／自動提醒」一律做不到，「自動帶入」要有 ref_collection／derive 或 voice_input；有標示「模擬／示範／Demo／正式版」的文案放行；每頁每類合併成一條訊息
- `voice_input` 的 target 是同頁 form 欄位、要有 sample_text；需求或驗收提到「語音」就必須有 voice_input；放 voice_input 的頁面要在 nav
- 測試：`backend/agents/uiux/tests/test_honest_ui.py`（離線，含教科書／寵物／咖啡與 Dev B fixtures 不誤判）
- **AC 覆蓋**（12/19 使用者實測 prj_de182278a6 回歸）：每條 AC 用「」寫的字依上下文分三種——按鈕（「X」按鈕／點擊「X」／文字為「X」的按鈕）要有 label 含 X 的可點元件；帶入值（輸入框／欄位…填入「X」）要由 voice_input／photo_capture 等真的填（placeholder 不算）；其他畫面文字要出現在會顯示的地方（頁名、copy 的 empty／loading／error、元件文字、資料，或 form derive 範本產生）。使用者自己輸入／說出的值、「共 N 筆」這類範本略過；AC 被 custom 的 acceptance_ids 列為缺口就不擋。找不到時會指出字目前寫在哪個看不到的地方（copy 其他 key、states、placeholder）
- /x/:id 頁面的 detail 不能寫死 record_id；卡片 to 不能寫死某一筆（/x/1）；AC 要卡片顯示圖示／封面 → card_grid／list 要有 image_field
- **頁面位置**：AC 指定頁面（「首頁…」「在語音輸入頁…」）時，AC 裡的按鈕、voice_input、photo_capture 要在那一頁；對不到頁名就不限定（避免誤判）
- **語音提示時機**：AC 是「按麥克風／重試後顯示「X」」時，X 要寫在 voice_input 的 success_text／retry_status（寫在送出後的 success_message 時機不對）
- **拍照**：需求、AC 或 #0 的「POC 以模擬方式呈現：拍照…」→ 要有 photo_capture；AC 要拍照後切到結果頁 → 要 success_to；fills 的 key 要是目的頁 form 的欄位
- **導覽列**：AC 提到導覽列的返回鍵／標題（常沒有引號）→ 那一頁 navbar 要有 back／title
- **禁止假頁面**（12/19 POC 品質加強；回歸 fixtures t4_v2、med3_v3）：頁名或功能名寫了動作（匯出、下載、複製、分析、生成、辨識、拍照、語音、新增、編輯、設定、標籤…）就要有做得到的元件（export_download、copy_button、ai_result、tag_editor、photo_capture、voice_input、form、row_actions）或 custom 缺口；首頁、結果／詳情頁、從有該能力的頁連過來的結果頁不算；列表頁（我的…、…清單）不要求新增。按鈕文字寫動作（立即匯出、開始分析、儲存…）卻只連到做不到的頁＝假按鈕。AC 要匯出／複製／新增標籤（常沒引號）→ 指定的頁要有對應元件
- **新元件寫法**（對照 poc-runtime/README.md「功能元件」）：export_download 的 fields 欄位要存在、format 只能 md／csv／txt；copy_button 三選一指定內容；ai_result 要有 replies（keywords＋text）與 samples（至少一段含關鍵字）、save_to 在 data_model；tag_editor 的 tags_field／title_field 要存在。覆蓋檢查：ai_result 的回覆文字算畫面文字、button_label／save_label／add_label／匯出鈕算按鈕、samples 算帶入值、tag_editor 新增的標籤算使用者輸入
- **AI 對話**（12/19 第 4 次實測 test5 prj_145f3f7bde 回歸；fixtures t5_v2～v4、t5_fixed）：需求或使用者回饋提到跟 AI 說話、聊天、對話、陪伴、用說的、AI 用說的回（要有 AI 脈絡；站內真人聊天不算）→ 要有一個 ai_result 同時開 voice（麥克風）與 speak（念出回覆），可加 mode:"chat"；不能拆成 voice_input＋form 頁和 AI 結果頁。開了 voice 的 ai_result 也算麥克風（語音需求、說出「X」、覆蓋檢查的帶入值都認它）
- **一鍵動作**：AC 只寫「點「X」後成功／新增一筆」（沒有要填東西）→ 不能是有必填欄位的表單，要用 action_button；ai_result 只按按鈕時用 initial 或第一段 samples，那則回覆要是 AC 寫的字；AC 說「新增一筆「Y」」時資料不能先有 Y
- **修改必須有效**（只在 revise、有使用者回饋時）：回饋提到的頁面（頁名出現在回饋，或含回饋講到的元件）修改前後完全一樣（只調元件順序也算一樣）→ 退回；加新頁、換元件、改設定、改相關資料或加 custom 缺口都算有改。只講外觀的句子（字太小、顏色對比）不算要求新能力；LLM_MOCK 的罐頭回覆不檢查
- **AC 要能用假資料成立**（12/19 實測 prj_a7a41c5c15 回歸；跟 POC 一樣算：搜尋比對每筆所有欄位、篩選比對欄位值相等）：「搜尋／篩選 X 後只顯示 Y」→ 其他筆任何欄位都不能含 X；「新增／輸入 X 後出現 X」→ X 一開始不能已經在資料裡（搜尋框的輸入不算）；「共 N 筆」→ 假資料（＋新增的 1 筆）要剛好 N 筆。AC 指的頁沒有搜尋框時，看所有有搜尋框的頁
- **篩選值不是按鈕**（12/19 第 5 次實測 test6 prj_0cc1abfc6f 回歸；fixtures t6_design_spec／t6_brief）：AC 在篩選／下拉／分類裡點「X」（或「點選「X」標籤」）時，X 要出現在 filter 的 options 或 filter 欄位／tag_editor 標籤欄位的資料值（陣列攤開）——選項由資料產生，不要求按鈕 label；沒有篩選元件或資料沒有 X 才退回。加標籤的 AC：別筆本來就有 X 沒關係（篩選 X 還需要它），只有被點名那筆或每一筆都已經有 X 才退回。「下方顯示「X」標籤」是顯示，不是點選
- **revise 不能改壞已通過的驗收**（PM 12/20；test6 v2→v3 回歸，fixtures t6_v3_design_spec、t6_ar_v2）：只在 revise、state 有上一輪通過的需求驗收時檢查（`feedback_for.keep_passing`，沒有就從 `acceptance_report` 算；`state["acceptance"]["plans"]` 有的話，連 #1 下一輪沿用的測試步驟會輸入／比對的字也算）。
  ① 這些條件的引號字或測試步驟會找到的那幾筆資料不能刪掉、改名，被找的字不能改掉（test6：AC-3 搜「Artificial Intelligence」會找到「Machine Learning」，v3 把它換掉）——新條件要資料就新增一筆或在既有資料加值；② 卡片類條件（卡片／欄位／膠囊）看的 card_grid／list 顯示欄位不能變；③ 條件要用的元件種類（搜尋、篩選、匯出…）不能整個消失。失敗條件原文、驗收備註、使用者回饋提到的東西不受限（那就是這次要改的）。LLM_MOCK 不檢查。revise prompt 會列出這些條件，並要求「只改跟問題有關的部分，其他保持原樣」
- **同一條 AC 先新增標籤再篩選**（Dev B FilterBar 選項執行期動態）：「新增標籤「X」後在篩選點「X」」→ 資料裡沒有 X 也算點得到（要有 tag_editor 和篩選）
- **功能對應自動修正**：小模型常把 maps_to_feature 寫成頁名（「歷史紀錄列表」）而不是功能原文（「檢視歷史查詢紀錄列表」）。寫的值不在功能清單、且明顯最像某個功能（雙字組重疊 ≥ 0.4、領先第二名 ≥ 0.15）→ 直接改成那個功能；某功能沒頁面、而某頁很像它且原功能還有別頁 → 改過去。只會把原本會失敗的 spec 修好，不改已通過的對應；修不了時訊息指名該改哪頁或新增一頁、要一字不差照抄
- **不要讓使用者因為用字按重試**（PM 12/20，第六次實測 test7.db prj_c19aad7072：5 次 design failed；fixtures t7_v1／t7_v3_design_spec、t7_brief、t7_mvp；測試 `tests/test_salvage.py`）：
  ① 文案承諾（拍照辨識、語音…）看「整個 POC」有沒有做得到的元件（首頁「前往拍照辨識」連到有 photo_capture 的 /photo 不算承諾做不到）；
  ② image_field 的值少了前綴（「💊」「#FFAA00」「Emoji：🍊」）本地補成 emoji:／color:；
  ③ 最後一次嘗試還沒過時，不多呼叫模型，先本地補救再檢查一次（`_salvage`）：文案承諾做不到的加「（示範）」、假頁名加「（示範）」、假按鈕改成「前往<目的頁>」、指回自己的按鈕拿掉、只能靠導覽列到的頁從首頁加「前往…」、圖示值補不了就拿掉 image_field、回饋指定首頁的元件搬一份到首頁最上面；只剩硬問題（route、欄位、驗收找不到…）才失敗。平常的檢查不放寬（med3 的「立即匯出紀錄（示範版）」仍是假按鈕）；
  ④ 回饋或選定功能指定首頁（`home_ask`：使用者回饋、selected_mvp 裡含「首頁」且要 AI 對話／ChatGPT／Claude 類介面或某種元件；「回到首頁」不算）→ "/" 本身要有那個元件（對話要 ai_result mode:"chat"＋voice（＋speak）），不能另開新頁、首頁不動。LLM_MOCK 不檢查
- **依使用者情境調整**（PM 12/20 P2；`user_context`、`core_home`；測試 `tests/test_user_context.py`）：
  ① 首頁就是核心功能：點子核心（想法、標題、一句話、must_have）是跟 AI 對話／陪伴 → "/" 就是對話頁，ai_result（mode:"chat"＋voice＋speak）要在首頁、而且在 hero／按鈕前面（最後一次嘗試補救：搬到 navbar 下面第一個）；驗收條件寫「在 AI 對話頁…」而首頁就是對話頁時，對到首頁。一般情況（PM 12/20 追加，使用者：「原首頁就不太需要」）：首頁只有 hero／文字＋一排 ≥3 顆按鈕、沒有任何功能元件＝選單式首頁 → 問題（前 2 次請模型重寫）；最後一次補救：把第一項功能（features[0]；首頁自己對應的跳過，再來是選單按鈕連到的頁）那一頁的功能元件複製一份到首頁 navbar 下面（原頁保留，不影響驗收條件），選單按鈕留在下面。核心是對話時交給 core_home。重放所有 DB：85 份只有 test3/40c95e v1～v3 觸發（hero＋6 顆按鈕），補救後首頁＝voice_input＋form＋原本的選單；
  ② 目標使用者是長輩（「照顧長輩的家屬」不算）或需求提到台語 → 本地直接在首頁 navbar 補 "lang_switch":true（Dev B 的國語／台語選擇頁與切換）；ai_result 回覆缺 text_nan／default_reply_nan 只順便提醒（沒有就顯示國語）；
  ③ 長輩、視障、雙手不方便（騎車、開車、做菜…）→ 本地直接把每個 ai_result 設成 "speak":{"auto":true}（保留原本的 speak 設定）。
  ②③ 不需要模型、mock 也照做；都是元件欄位，DesignSpec schema 沒變
- **需要 AI 對話時由系統補上**（PM 12/20；測試 `tests/test_mock_chat.py`、`tests/test_salvage_chat.py`）：
  - mock：罐頭範例（教科書）沒有 ai_result；點子要跟 AI 對話時，`_mock_chat` 在 "/" 的 navbar 後面放一個 chat（長輩情境附台語版），第 1 次就過。非聊天點子的輸出逐位元不變（sha256 鎖住）；有 UIUX_MOCK_FILE 不動。
  - 真模型最後一次（lenient，前 2 次照樣請模型重寫）：整份設計完全沒有 ai_result → "/" 的 navbar 後面補一個 chat，元件上帶 `"added_by":"system"`（架構師 trial_notes 讀它，試用卡寫「由系統補上」；codegen 忽略這個鍵）；已經有 ai_result 只是沒開需要的 voice／speak → 直接打開，不加標記（是真的能用的功能）。兩種都寫進 changes，#2 的對話訊息會說明（design 和 revise 都會）。
- **台語版回覆要道地**（PM 12/20：台語朗讀用 Meta MMS，text_nan 由程式經 taibun 轉拼音，只認得台語漢字；測試 `tests/test_taigi.py`）：
  只在長輩／台語情境（user_context 的 lang）要求。prompt 規則 25 要教育部推薦用字和台語講法、不要英文字母、數字照寫阿拉伯數字，附 5 組華語→台語例句（都通過道地檢查與 taigi.leftover，有測試保護）。寫作建議（使用者聽過 5 個版本選的，不擋設計）：口語的藥寫「藥仔」、按時寫「準時」，提醒句句尾可加「喔」，句尾避免入聲字（例：「記得準時食藥仔喔」）；taigi.hints() 的風格建議（「按時」→準時、「食藥」→食藥仔）只在本來就要重寫時順便提（不擋、不多花呼叫）。
  `_nan_problems`：ai_result 缺 text_nan／default_reply_nan，或 AI 工程師的 `backend.agents.common.taigi.check()` 回報華語用字／念不出來的字（訊息附 `suggest()` 的台語寫法，例「今天」→今仔日）→ 前 2 次請模型重寫；最後一次（lenient）保留原樣，由 Dev B 對那一句退回誠實提示，不讓設計失敗。沒裝 taibun（AVAILABLE=False）只檢查有沒有寫。text_nan 裡常見英文照樣本地改中文，剩下的英文交給道地檢查（不重複報）
- **AI 回覆不要有英文**（PM 12/20：朗讀改用聯發科 Breeze2-VITS，只念中文字，英文字母整段跳過；數字、NT$ 由 Dev B 轉讀法）：prompt 要求 ai_result 的 replies text、default_reply 用中文說法。本地檢查不會讓規格失敗：常見英文就地改中文（App→應用程式、AI→人工智慧、OK→好、MacBook→筆電、Email→電子郵件、2000ml→2000毫升、3 PM→下午3點…，`_ZH_SAY`／`_ZH_UNIT`）；改不了的（例「LINE」）只在本來就要重寫時排在最後順便請模型改。不動：驗收條件引號字、上一輪已通過測試會找的值、revise 時上一版就有的回覆、語言學習／翻譯類需求（test6 查詞助手）、範例輸入是英文的元件。測試：`tests/test_spoken_reply.py`
- 測試：`tests/test_ac_coverage.py`（fixtures：med3_v3＝實測最後一版要被抓、med3_full＝用新元件修好、AC-1～8 全涵蓋要通過、fda_v3/6/9 仍被抓、所有好 spec 0 誤判）

### 永遠交得出設計（PM 12/21；第一批真實批次 空教室 prj_86026288a3、語音記帳 prj_2ac1e6263f 都因 #2 自我檢查 3 次沒過而整個專案失敗）

- **退回給模型的訊息要給具體改法**：AC 覆蓋的訊息寫出「哪條 AC、哪個字、目前只寫在哪（purpose／states／placeholder…）、要放到哪一頁的哪個鍵」，
  例：「把「查詢」做成頁面「首頁」的按鈕：在 filter 元件加 "apply_label":"查詢"（一字不差）」。按鈕的落點依序是 search.button_label、filter.apply_label、
  form.submit_label（Dev B 12/21 已實作：按了才套用、顯示「已套用」、Enter 也算按）。
- **最後一次嘗試**：`_lenient`（原本的本地補救）→ `_ac_coverage_fix` 確定性補 AC 字：篩選要點的值補進第一筆資料、按鈕字放到該頁的搜尋／篩選／表單按鈕或加一顆前往按鈕、
  畫面文字加一個 text 元件、語音提示放 voice_input 的 success_text；其他（按了之後變成「X」、要真的填值的、元件型別）每條 AC 在首頁加一個 custom 缺口（帶 acceptance_ids）。
  還沒解決的問題不再丟 LLMError：`_deliver` 模式照樣交出設計，每條寫進 `spec.warnings`（「（自我檢查沒過）…」；本地補的是「（本地補救）…」）。只有模型輸出解析不了、
  結構型別錯到建不出 DesignSpec 才算失敗。
- **語音抓得到的字也算**：chat_home／voice_input 的 fields（options、keywords、item_keywords、derive）在有麥克風的頁算看得到（語音記帳 AC-2「交通」誤判）。
- **步驟各自防護**（`guard.py`）：design_problems 每個子檢查、本地修正、_build_spec 每一步、_publish 的 invariants／conform 都包在 `guard.safe` 裡；某一步出錯只記
  「（內部檢查）步驟 X 出錯：…」進 warnings 與 `state["design_invariants"]["errors"]`，用預設值繼續。**檢查自己出錯不算模型的錯**，不會退回重寫。
- **入口整形**（`shape.py`，不變條件類別 A0）：型別錯的鍵（pages 不是清單、元件缺 type、fields 是字串、data_model 是清單…）在檢查前統一整形；合法的 spec 一個位元都不動（測試用 100+ 份沒整形過的合法 spec 證明）。
- **隨機變異測試**（`eval/fuzz.py`；`tests/test_fuzz.py` 每次跑 600 個）：84 份合成＋8 份真實 spec 做刪鍵、換型別、塞垃圾值，打 invariants check／fix、lookup_rules、
  style_names_in、known_limitations、elder_reason、style_trigger。命令列 `LLM_MOCK=1 backend/.venv/bin/python -m backend.agents.uiux.eval.fuzz 3000` 會列出當掉的位置（12/21：3000 個變異、21023 次呼叫、0 次）。
- **不變條件排最後**：退回訊息最多 14 條，（X0）不變條件的訊息只用剩下的名額，不會擠掉 AC 覆蓋這種會讓專案失敗的問題。
- **AI 上網查資料**（`lookup_rules.py`；架構師契約 `lookup_plan`＋元件 `{"type":"ai_lookup","plan_id","collection","name_field","label"}`）：點子／需求／回饋寫
  「AI（上網／自動）查出／查詢／帶出…（X 的）A 和 B」→ 在最像的表單旁放 ai_lookup、寫 lookup_plan（domain 依主題字分 medical／food／price／spec／place／general、
  subject_field＝表單上名稱欄位、subjects＝AC 引號字＋資料前幾筆、topics 對到表單欄位，沒有就加 textarea 欄位）。不寫領域名稱表；醫療主題的示範值清空（D4），
  其他數字照留。測試 `tests/test_lookup.py`（健身「AI 自動查出食物的熱量和蛋白質」、藥品副作用、書名帶出作者定價、景點營業時間；記帳／查空教室不會誤加）。
- **數字要說得出是什麼**（健身首頁「合計 850／平均 850」、卡片副標只有「850」）：dashboard 的 kpi／chart 用表單欄位名稱與單位（「熱量合計（大卡）」「每日熱量」）；
  不變條件 D8：卡片／列表的副標或標籤全是數字 → 改放 meta 並加名稱（表單 label → 其他元件用的名稱 → 常見欄位名 → 「數值」）；meta 是數字卻沒 label → 補上。
- **spec.warnings 的格式**（PM 12/21；架構師 `DesignWarning{plain, detail, kind}`；`plain.py`，測試 `tests/test_plain.py`）：
  detail＝工程版（給開發者、#1 驗收）；plain＝試用卡「設計時自動修補了 N 處」的白話一句，不帶內部編號或鍵名；
  kind：fixed（系統補的：最後一次補救每一步有改到東西就記，白話句在補的當下寫，例「驗收要的「查詢」按鈕是系統補的（在「首頁」頁）」）、
  unresolved（自我檢查沒過照樣交出）、invariant（不變條件剩下的；兩者依問題類別寫「可能看得出來的小問題」）、internal（內部檢查出錯，plain 一律空）。
  分類只看系統自己寫的字（引號裡的 AC 原文、頁名不算）；頁面對應功能、style_notes 這類使用者看不出差別的不寫白話句；同一句白話只列一次（不寫「共 N 處」，同一個問題常被兩個檢查各抓一次）。
  一次就過的設計沒有 warnings。
- **示範資料筆數**（A6）：列表只有 1 筆 → 前 2 次請模型補到 3～5 筆（門檻提醒的上限設定本來就 1 筆，不算）；2 筆只記 warnings。
- 測試：`tests/test_never_fail.py`（空教室重現：模型 3 次都寫在 purpose／states，專案不失敗、補成 apply_label、warnings 寫清楚；修不了的照交；解析不了仍失敗；
  檢查自己出錯不重寫）、`tests/test_fuzz.py`、`tests/test_lookup.py`；fixtures `batch1_rooms_brief.json`、`batch1_voice_brief.json`（真實 brief）、
  `batch1_rooms_llm_out.json`（依失敗訊息重建的草稿——批次沒存模型原始輸出）

### 修訂時鎖住頁面（`revision.py`，規則式；PM 12/21，寵物照顧小幫手 prj_2d3fbf124a）
寵物 v2→v3：要修的是首頁和日誌頁，模型卻把 records 的 4 筆示範資料清空，首頁只剩空白狀態，已通過的 AC-2 退步；POC 整份重產，v2 的修正全丟。
revise 的結果交出前（`_publish` 跑完不變條件之後）會鎖住：
- **頁面**：舊頁的 route、名稱、順序不變，也不刪頁；模型改了 route 就改回去，連結一起改；被刪的頁放回來（只有使用者回饋明講「把 X 頁拿掉」才准刪）。新頁接在最後。
- **範圍**：這次退回的條目決定准改哪些頁（備註開頭的 route、條件提到的頁、回饋點名的頁）；有一條定不出頁面就不鎖。
  範圍外、模型卻改了的頁，逐字沿用上一版（含欄位順序）；沿用後連結、集合、查資料計畫對不上，才留模型的版本。
- **示範資料**：被清空的集合放回上一版的資料（空白狀態靠 `?state=empty` 驗）；只有範圍外的頁在用的集合沿用上一版；模型拿掉或改名的集合不放回。
- **導覽列**：條目沒提到導覽列就沿用上一版，只補新頁的入口。
- **`changed_pages`**（架構師 12/21 加進 DesignSpec）：跟上一版不同的頁 route，新增、刪除的也列。None＝不是修訂，[]＝沒有頁面變動。Dev B 以每個檔案的原始碼 hash 為準，這個欄位是提示和交叉檢查。
- **測試值缺口**：驗收說「設計規格沒有：「X」」，但 X 是驗收時使用者自己輸入的值（條件寫「輸入／填入「X」」，或驗收計畫 fill 的值）→ 不是規格缺漏。
  不交給模型，也不寫成固定文字或示範資料，只記 internal。這次新加、寫著測試值的示範資料會被拿掉。
  全部條目都是測試值缺口 → 不呼叫模型，規格原樣交回，changed_pages=[]。
  例外：這頁輸入後存到的集合，在這頁和送出後的頁都沒有列表顯示，這是真的規格問題，照樣交給模型。
- 鎖頁每做一件事都記一筆 internal（「（內部說明）（修訂）…」）；鎖頁本身出錯就略過，照原本的結果交出。
- 測試：`tests/test_revision.py`；fixture `pet_revise.json`（真實 brief、v2／v3 規格、第 2／3 輪驗收）。

## 3 套風格預設

| id | 名稱 | 個性 | 適合客群 | 不適合 |
| --- | --- | --- | --- | --- |
| `clean` | 清爽專業 | pen.dev B 青綠 #0E7D7F、淺色底；15px；黑體 600、6px、方角按鈕、細框卡片無陰影、資訊密集、透明頁首 | 上班族、研究生、工具型／預約／金融／資訊查詢 | 主打社群娛樂的年輕族群 |
| `young` | 夜色活力 | pen.dev C 深色底＋亮黃 #FFD23F、口語文案；16px；圓體 800、20px、膠囊按鈕、浮起的卡片、間距適中、主色實心頁首 | 18–24 歲學生、社群／交換／媒合／揪團，IG／Dcard 使用者 | 醫療、法律、金融等需要權威感；白天戶外強光 |
| `warm` | 暖陽生活 | pen.dev A 暖橘 #B65314、米色底；16px；明體 700、14px、圓角按鈕、淡色無框卡片、留白寬鬆、置中大標題 | 社區、二手／手作、餐飲、親子、寵物 | 科技感、效率型工具 |

**pen.dev 色系**（PM 12/20 第二輪，使用者：「POC 的主題選擇不是應該照著 pen.dev 的顏色去選擇才對嗎？」）：一般三套的色碼跟長輩三套一樣
（A 暖橘、B 青綠、C 深色高對比，對比都已驗過），差別在字級（一般 15～16px、長輩 18～24px）和個性 token。id 保留 clean／young／warm。

**個性 token**（PM 12/20：三個提案要一眼看出不同，不能只差顏色；合約 design/poc_skeletons/SPEC.md 第 2 節）：
`font_heading, font_weight_heading, radius, button_shape, card_style, density, header`＋`shadow`。三個一般提案兩兩至少 4 項不同，
字型、圓角、陰影都不同（`tests/test_skeletons.py`）。推薦理由後面接「樣子：圓體標題、膠囊按鈕、浮起的卡片…」（`styles.look()`）。

色碼固定在 `styles.py`（tokens 鍵名對齊 Dev B theme：`primary, primary_fg, accent, bg, surface, ink, muted, line, danger, success, radius, font`）；LLM 只針對客群寫推薦理由並選一套，因此色彩對比與 build 都可預期。

**對比**：當文字用的顏色（ink、muted、primary、danger、success）對 bg、surface，以及按鈕字對按鈕底，全部 ≥ 4.5（測試鎖住）。
- 教科書 Demo 的輸出用 `tests/test_elder_styles.py` 的 sha256 鏈鎖住：每次 PM 核准的改動（調深 4 色 → layout → 個性 token → pen.dev 色系）
  各加一段，把那次的改動還原就要等於前一段的 hash，證明其他一個字都沒變。

**metrics**：每個 `style_options[]`（還有 `chosen_style`）都附 `{contrast, button_contrast, body_px}`。
- 由 `styles.metrics()` 從 tokens 算，四捨五入到小數 1 位，跟 Dev B 的 `metrics_for` 一樣。
- `finalize` 調整 tokens 後會重算。

### 長輩取向 3 套（`ELDER_PRESETS`；設計稿 design/prodvigator_0to1/SPEC.md 9.1）

**觸發**：`style_trigger(state)`。目標使用者是長輩（照顧長輩的家屬不算），或需求提到視力不好。
- 觸發時 `style_options` 換成下面 3 套，推薦 `elder_warm`。
- 推薦理由由程式用數字寫，不用模型寫的 `style_notes`。
- 模型摘要裡推薦一般風格的句子會拿掉，避免同一則訊息推薦兩套。

| id | 名稱 | 內文 | 標題字重 | 圓角 | 文字對比 | 按鈕對比 |
| --- | --- | --- | --- | --- | --- | --- |
| `elder_warm` | 暖陽大字（推薦） | 22px | 800 | 16px | 12.7 | 5.0 |
| `elder_clinic` | 診所清爽 | 18px | 700 | 8px | 13.0 | 4.9 |
| `elder_night` | 夜讀高對比（深色） | 24px | 900 | 4px | 18.9 | 13.1 |

多出來的 token：`font_size`、`font_weight_heading`。Dev B codegen 對應 `--c-font-size`、`--c-font-weight-heading`。

### key_screens／main_task（程式算，不用模型）

- **`main_task`**：`{name, steps, path}`。
  - `name`：第一個 MVP 功能。
  - `path`：從首頁沿著導覽列和元件連結，走到那個功能頁的最短路徑。
  - `steps`：點擊數；到了以後那頁有表單或按鈕之類的動作，再加 1 下。
  - 走不到就是 `None`。
- **`key_screens`**：給 Dev B 風格預覽截圖用，3 筆 `{route, name, why}`。
  - 首頁，加上主要任務路上的頁面，再加上其他對應 MVP 功能的頁面。
  - 帶參數的路由不選。

### layout：依點子挑版面（`layout.py`，規則式，不呼叫模型；使用者回饋 12/20 第 2 點）

`design_spec.layout = {archetype, nav, variants, why}`，放在 design_spec 頂層（PM 拍板，不放 tokens）。值清單是 Dev B 模板實際支援的（12/20 承諾值）；
沒寫或不認得時，Dev B 用 catalog／top／忽略變體。版面只換外框和排列，不改 pages 結構（wizard 只是把 form 預設成分步）。

| archetype | 中文 | 什麼點子 | 預設變體 |
| --- | --- | --- | --- |
| `catalog` | 市集目錄 | 二手、交換、刊登、商品、找書…（也是沒線索時的預設，＝現在的樣子） | card_grid: grid |
| `chat_first` | 對話優先 | 首頁就是 AI 對話（核心是聊天、回饋指定首頁、chat_home） | hero: minimal |
| `dashboard` | 儀表板 | 記帳、統計、報表、血壓、營收… | card_grid: compact、list: compact、hero: minimal |
| `feed` | 動態牆 | 分享、貼文、社群、留言、心得… | card_grid: feed、list: plain |
| `wizard` | 步驟精靈 | 申請、報名、問卷、評估、試算… | form: stepped、hero: minimal |
| `map_list` | 地圖清單 | 地圖、附近、店家、路線、據點… | card_grid: list、list: compact |
| `calendar` | 行事曆 | 預約、行程、提醒、服藥、回診… | list: timeline、card_grid: list |

- **計分**：每段文字比對每種版面的關鍵字，同一段對同一種只算一次。權重：回饋 5、第一項功能 4、其他功能 3、點子／標題／一句話 2、痛點和限制 1。
  前面 3 個字內有否定（不、別、沒、莫、免）的不算。
- **一定照做的兩種**：回饋明講要哪種版面（「改成地圖」「要像行事曆」）加 20 分；首頁就是 AI 對話 → 一定是 chat_first。
- **理由**：引用點子原文，同出處併在一起（「版面用「儀表板」：功能「每日記帳」「月花費報表」，…」）。第二名分數有第一名一半以上，或是被上面兩種壓過，
  就寫「也考慮過「X」（…），但…」。
- **導覽**：chat_first 只有一頁就 `none`，否則 `top`；wizard `top`；使用者是店家、老闆、管理者，而且有 3 頁以上 → `sidebar`；6 頁以上 `top`；
  長輩 → `bottom_tabs`；dashboard 5 頁以上 `sidebar`；feed、calendar、map_list、dashboard → `bottom_tabs`；其他（catalog）`top`。
- **變體**：只寫頁面上真的有的元件；長輩不用緊湊排列（compact 換成 list／plain）。
- **教科書 Demo**：`{archetype: catalog, nav: top, variants: {card_grid: grid}}`，就是現在的樣子；設計訊息多一行版面理由。

### 首頁骨架：每種版面的首頁長得不一樣（`skeleton.py`，規則式，不呼叫模型；PM 12/20）
使用者第二次說「POC 的介面還是跟之前一樣，沒有客製化的效果」：layout 只換外框不夠。`_build_spec` 挑完 layout 後改寫 "/"
（合約與每種骨架的表見 design/poc_skeletons/SPEC.md）：

| archetype | 首頁主角（`lead:true`） | 收進抽屜（`placement:"drawer"`） |
|---|---|---|
| chat_first | chat_home `full:true` 整頁對話串，AI 對話緊接在後；最近紀錄 compact 3 筆 | 首頁表單（「手動填寫」） |
| dashboard | 依假資料產生的 `kpi`（收支合計、結餘、筆數）→ `chart`（類別甜甜圈、每日長條）→ threshold_alert；最近 5 筆 | 首頁表單（「＋ 送出鍵」） |
| feed | 主集合 card_grid `variant:"feed"`（avatar／body／time_field） | 首頁表單 |
| calendar | 主集合 list `variant:"calendar"`＋`date_field`（月曆格） | 首頁表單 |
| map_list | 主集合 `variant:"map"`＋`place_field` | 首頁表單 |
| wizard | 主要表單 `variant:"stepped"` 整頁 | — |
| catalog | 不動（教科書 Demo）；首頁沒有清單才補搜尋＋卡片牆 | — |

- dashboard／feed／calendar／map_list 拿掉 hero、連到 nav 已有頁面的按鈕、空的小標題；驗收條件「」引用到的元件一律保留。
- 驗收要打字操作的表單（AC 寫了送出鍵，或輸入＋欄位名，不是用說的）不收進抽屜。Dev B：自動化執行時抽屜預設打開。
- **頁面副標**：畫面上不顯示 `purpose`（給開發者的說明）；副標用 `copy.subtitle`，要過 `skeleton.subtitle_ok`（≤24 字、不像功能說明、不帶測試值），
  有 hero 的頁不放；首頁拿掉 hero 時 hero 副標移上來。`_unbake` 把 AC 測試值從按鈕、說明文字拿掉（「新增收支1200」→「新增收支」）。
- 重跑兩次結果一樣。驗證工具 `eval/rerun_specs.py`：拿資料庫裡真的 design_spec 只重跑 #2 規則（不呼叫模型），樣本在 design/poc_skeletons/samples/。

### chat_home：AI 對話首頁（`chat_home.py`，規則式，不呼叫模型；使用者回饋 12/20 第 3 點）

點子有 AI 對話或語音輸入 → 首頁 "/" 放 `chat_home` 元件（參考 Claude app 首頁）。格式與 Dev B 12/20 對齊：

```json
{"type":"chat_home","greeting":"你好！要刊登的話，直接用說的或打字告訴我就好。","greeting_nan":"你好！欲刊登的話，直接講予我聽就好喔。",
 "placeholder":"輸入想說的話，或按麥克風說話","voice":true,
 "samples":["我要刊登，書名是微積分（第八版），使用課程是微積分（一），參考價350元，書況是九成新"],
 "fields":[{"id":"price","type":"number","label":"參考價（元）","required":true,"synonyms":["參考價（元）","參考價","多少錢","價格","金額","元","塊"],
            "examples":["350","280"],"unit":"元"}, …],
 "collection":"books","form_route":"/post",
 "confirm":{"zh":"已幫你填好：書名「{title}」、…，請確認後按「刊登」。","nan":"已經共你填好矣：書名「{title}」、…，請你確認了後揤「刊登」喔。"},
 "missing":{"zh":"還需要知道{label}，請再說一次。","nan":"閣愛知影{label}，請你閣講一擺喔。"}}
```

- **放哪裡**：navbar 後面；同頁的 ai_result（mode:"chat"）緊接在下面。
  - 原首頁的 hero 拿掉，但它的連結（cta）改成按鈕，留在原位置，不然會有頁面走不到。驗收條件引用 hero 的字時，hero 留著。
  - 其他功能元件留在下面。
- **填哪個表單**：依序找下面幾種：
  1. 語音輸入（voice_input）填的那個表單。
  2. 首頁上的表單。
  3. 只有語音、沒有 AI 對話時：第一項功能頁上的表單，再沒有就找第一個有必填欄位的表單。
  - AI 對話的點子沒有 1、2 這兩種表單，`fields` 就是空的，整句話交給 ai_result。這時 `samples` 用 ai_result 的範例。
  - 帶參數的路由不選。
- **fields**：
  - `id`＝表單欄位 name。
  - `synonyms`：label 加內建詞表。先比中文 label；label 都沒命中，才看英文 id 以 _ 切開的整個字。
  - `examples`、`values`：假資料裡的值，「—」這類符號不算；沒有就用 placeholder 的「例：…」。
  - select 給 `options`；number 給 `unit`。
  - label 有華語用字時加 `label_nan`（給 missing.nan 的 {label} 念）。
- **samples**：每一句都涵蓋全部必填欄位，用假資料的不同筆。
  - 巡檢會把範例句輸進對話框，看必填欄位有沒有被填上。
  - `uncovered()` 用跟 Dev B 抓欄位同一套線索檢查。抓不到就列進 design_problems，請模型補假資料或 placeholder；最後一次嘗試不擋。
  - 服藥（時間＋藥名）寫成「08:00吃降血壓藥」。
- **國語／台語**：
  - greeting_nan 只顯示，confirm.nan 和 missing.nan 會唸。
  - 服藥用 PM 的模板「已幫你設定{time}吃{drug}」／「已經共你設好{time}食{drug}喔」，其他用通用模板。
  - 台語句子都過 `taigi.check`（測試鎖住）。
- **版面**：首頁有 chat_home → layout 一定是 chat_first（理由寫「首頁改成對話首頁，用說的或打字就能填好表單」）。

### 表單欄位規則：說的話填得進對的欄位（`field_rules.py`，規則式，不呼叫模型；PM 12/20 語音記帳回饋）

使用者實測 prj_e5b6691fd9（語音記帳）：「按住說話沒辦法辨識我講的話，自動填入應當的欄位」。原因是首頁有 3 個麥克風，只有 chat_home
的會拆欄位；範例句又像機器講的（「我要確認新增，項目與金額是午餐 120 元，金額120元…」）。現在：

| 規則 | 做什麼 | 例子 |
|---|---|---|
| select 選項同義詞 | chat_home 欄位加 `keywords`（動詞，說到就選、詞吃掉）和 `item_keywords`（名詞，選選項但詞留給文字欄位）；內建詞表＋模型在 form 欄位寫的 `keywords`（2–8 字、不是贅字、不跟別的選項撞詞才收） | 「花了」→支出、「午餐」→餐飲（項目也是午餐） |
| takes_rest | 表單只有一個必填文字欄位時，剩下的字都給它（Dev B extract） | 「晚餐吃牛肉麵花了150」→ 項目「晚餐吃牛肉麵」 |
| 自然範例句 | 名詞在項目裡就不用講選項、動詞放中間；每句都涵蓋全部必填（`uncovered()` 檢查）；placeholder 示範第一句 | 「午餐花了120元」「薪水35000元」 |
| 一欄兩事拆開 | 「項目與金額」＋另一個金額欄 → 「項目」；假資料、placeholder、拍照帶入值尾巴的數字等於那筆金額才拿掉；沒有金額欄就新增（只收有「元／塊／NT$」的數字） | 「午餐 120 元」→「午餐」 |
| derive | Emoji←類別 `editable:false`（唯讀、自動帶入、不放進 chat_home）；收支類型←類別 `editable:true`（預設值，可改；確認句照念） | 「早餐60元」→ 收支類型「支出」 |
| AC 的 Emoji | AC「」裡寫了 Emoji（例「🍔」），對照表和假資料都沒有 → 補進對照表：對到同一條 AC 提到的類別（或項目的同義詞），那個類別用舊 emoji 的假資料一起換 | 「帶入「餐飲」類別與對應 Emoji「🍱」」→ 餐飲→🍱 |
| 只留一個麥克風 | 首頁 chat_home 開語音又會填表單：同頁 voice_input 拿掉（AC 引用它 success_text 等才留）；ai_result 關 voice；只是假記錄入口的 ai_result（存同一集合或回「已記錄」）不是 AI 對話點子就拿掉 | v4 的「按住說話記錄」×2 |
| tone／icon | 點子提到紅綠、顏色、emoji 才加；假資料裡值分成正負兩類的欄位 → `tone`（success／danger，依點子原話「綠色當作收入」決定）；emoji 欄 → `icon` | 收入綠、支出紅 |
| threshold_alert | 點子提到預算／超支：首頁清單上方和預算頁放門檻提醒（over_text 用 AC 原話）；拿掉寫死的「已超支」（text、要使用者自己打的狀態欄、success_message、default_status）；AC 寫了預算數字又要超支 → 示範資料合計不夠就補一筆 | 「預算已超支（超過 {over} 元）」 |

格式與 Dev B 12/20 對齊（extract.js 已實作）；`tests/test_field_rules.py` 用 test8 v4 真 spec 當 fixture，並用 node 跑 Dev B 的 extract.js
驗 11 句自然說法 4 個必填都填對。

### 語音入口：講一句就記好（`voice_entry.py`，規則式，不呼叫模型；PM 12/21，使用者第 4 次實測 prj_e99542537a）

使用者：講完還要按「手動新增紀錄」，「跟一般記帳軟體沒有差別」。原因：表單 6 個必填（圖示、項目、金額、收支類型、分類、日期）一句話講不完，
歡迎詞、確認句又叫人「手動新增」「請確認後按…」。現在（格式與 Dev B 12/21 對齊）：

- **入口帶 `collection`＋`auto_save`**：chat_home（有表單、有集合）一律 `auto_save:true`，Dev B 必填都抽到（套完預設值）就直接存、可復原；
  有 fields 的 voice_input 也帶 collection，表單要講的必填都在它的 fields 裡才 `auto_save:true`，不然 false（只填表單）。只有 target 的單欄 voice_input 不動。
- **一句話講得完**：語音入口要存的表單，「必填而且沒有預設值」（`must_say`）最多 3 個。`fields[].default`（form 欄位和入口欄位都寫）：

  | 時機 | 欄位 | 預設 |
  |---|---|---|
  | 一定給 | 記錄當天的日期（生日、到期、預約這類不是當下的不給） | `"today"` |
  | 一定給 | 分類（類別／分類／種類／category／kind，不是收入支出那種） | 文字欄位有 2～12 種假資料值 → 改 select；選項補「其他」，預設「其他」；講到項目名詞由 item_keywords 判斷 |
  | 一定給 | 圖示類 | 有分類就依分類 derive；沒有就假資料最常見的值 |
  | 還超過 3 個才給 | 時間（不是當下的不給） | `"now"` |
  | 還超過 3 個才給 | 其他 select | 假資料最常見的選項（沒假資料不猜） |
  | 再超過 | 多的必填（留項目名稱類文字 > 數字／日期／時間 > 其他） | 改選填；驗收條件提到「必填／未填」的不改，交給 C8 回報 |
- **文字**：auto_save 時歡迎詞「你好！要{動詞}的話，直接講就會記下來。」（台語「直接講就會記起來喔」）、placeholder「例如：{第一句}，直接講就會記下來」、
  動詞去掉「手動／手寫」。存好時 Dev B 用固定的「已記下 ✓」；confirm＋missing 只在還缺欄位（還沒存）時出現，所以寫
  「已幫你填好：…。」＋「還差「{label}」，直接講就好。」（台語「已經共你填好矣：…。」＋「猶欠「{label}」，直接講就好喔。」），不說已記下、不叫人按按鈕（預設值也念出來讓人有機會改）。同頁 copy、text 叫人「手動新增／點上方按鈕新增」
  的那一句換成「直接講就會記下來」（驗收引用的字不動）。範例句不講預設值（日期、分類「其他」）。
- **不變條件 C8**：入口指到同頁（或 form_route 頁）collection 一樣的表單、集合在 data_model；auto_save 的表單 must_say ≤ 3；
  歡迎詞要有「記下來」、不寫「手動」，確認句不叫人按送出、不說已存，缺欄位句不叫人去表單填。能補就補（一次就穩定），補不了留 warnings（不請模型重寫，不多花呼叫）。
- 改動都記 `guard.internal`（kind=internal，不給使用者看）。prompt 規則 29 同步告訴模型。
- 測試：`tests/test_voice_entry.py`（實測 spec 當 fixture `voice_autosave.json`；各種欄位形狀、voice_input、文字、C8、mock 整條流程；node 跑 Dev B extract.js
  驗範例句和驗收句不缺必填）。

### 語音入口欄位的 hint：讓 POC 的 AI 填得對（`field_hint.py`，規則式；PM 12/21，實測 prj_2445a4c8ad）

使用者講「幫我登記心臟病要一天要吃四次三餐飯後跟睡前要吃」，POC 什麼都沒填到；「應該要像你一樣可以聰明到可以自動去填入欄位的資料」。
現在 POC 把一句話送到後端 /api/poc/fill 由 AI 理解（架構師、AI 工程師、Dev B），送出的欄位清單是 `{id,label,type,options,unit,required,hint}`
（Dev B aifill.js `describeFields`）。#2 負責每個入口欄位的 `hint`（鍵名 12/21 與 Dev B 對齊：chat_home.fields[]、voice_input.fields[]，字串）：

- **一句白話**＝這格是什麼＋要填成什麼樣子＋例子＋沒講時怎麼辦。AI 的值要合格式 Dev B 才收（選項一字不差、日期 YYYY-MM-DD、時間 HH:MM、數字只有數字），所以格式寫在 hint 裡：

  | 欄位 | hint 例 |
  |---|---|
  | 錢（旁邊有收支選項） | 花了或收到多少錢，只填數字，例如 58000 |
  | 數量（id=amount 也一樣：看中文名稱） | 數量是多少個，只填數字，例如 1 |
  | 時間 | 時間是幾點，填成 08:00 這種格式，例如講「早上八點」就填 08:00；沒講就留空，會記成現在 |
  | 日期 | 日期是哪一天，填成 2027-05-01 這種格式，例如講「明天」就填明天的日期；沒講就留空，會記成今天 |
  | 選項 | 類別，從「餐飲」「交通」「其他」選一個，要一字不差，例如講到「午餐」就選「餐飲」；沒講就留空，會用「其他」 |
  | 文字 | 這筆紀錄的藥名，例如「降血壓藥」「維他命C」 |
- 只看欄位型別、中文名稱、選項、同義詞（keywords／item_keywords）、例子（假資料）、單位、預設值，不寫任何點子的字；同一組欄位永遠產生同一句。
  不寫「可以講多個」（Dev B：一個欄位只存一個值，一句話講多筆由 AI 回 records）。
- **單位看中文名稱**：`chat_home._unit` 先看名稱、名稱推不出來才看英文 id（以前 id=amount、名稱「數量」被當成「元」）。
- **這筆記的是什麼不能有預設值**：模型把藥名預設成假資料的「阿斯匹靈」，什麼都沒講到也會存一筆。`voice_entry.subject()`＝第一個必填的一般文字欄位
  （不是分類、圖示、時間、推導欄位）；`fit()` 拿掉它的字面預設值，`sync()` 也把入口那格的預設值拿掉。prompt 規則 29 同步。
- **歡迎詞示範一句完整的話**：`chat_home.demo()` 用同一筆假資料講要講的必填＋其他有值的欄位（最多 4 段、時間講成「早上八點」），
  歡迎詞變成「你好！要記下的話，直接講就會記下來。例如：「早上八點吃阿斯匹靈，數量1個」」。只用 Dev B 規則也抽得到的講法（AI 用不了時照講也存得到，node 測試鎖住）；
  台語版轉寫後過 taigi.check 才放例句。
- **不變條件**：C9＝語音入口的每個欄位都有 hint、而且跟欄位現況一致（名稱、選項、預設值改了就過期）、單位不跟名稱矛盾；能補就補（一次就穩定）。
  C8 另外抓「這筆記的是什麼有固定預設值」和「歡迎詞沒示範怎麼講」。入口欄位形狀怪（id 是清單、keywords 不是 dict）先過 `chat_home.clean_fields`，不會當掉（fuzz 鎖住）。
- 測試：`tests/test_field_hint.py`（實測 spec 當 fixture `voice_med_hint.json`；各種欄位、時間念法和 Dev B 規則讀回同一個時間、怪形狀、
  沒有點子專屬字、主要欄位預設值、壓力矩陣與 84 份骨架都有 hint、每句歡迎詞例句用規則也存得到、C9）。

### 驗收條件做得到：C10（`invariants.c10`，規則式；PM 12/22，31 份驗收報告 120 項不通過裡 19 項是設計規格缺口）

驗收端的「程式判定歸屬」（`research/ownership.py`）要到試用後才抓到規格缺口；C10 用同一套解析（`coverage.ac_actions`、
`ownership.text_in_spec`／`mic_in_spec`）在出規格時就擋。每條驗收條件：

| 條件要的 | 規格要有 | 補得了怎麼補 | 補不了 |
|---|---|---|---|
| 按某張表單的送出鈕（「按「儲存」」，沒引號的「按儲存後」也算） | 條件沒填的欄位不是必填 | 日期給 `today`、時間給 `now`、其他改選填 | 主欄位（這筆記的是什麼：名稱、標題、項目，任何表單都算；PM 12/22：放寬會存一筆空白紀錄）、條件要看到的就是那個固定預設值 → 請模型改（action_button 一鍵新增，或條件那頁先填好） |
| 要出現的完成訊息（「已設定」「預約成功」） | 畫面上的字有它 | 寫進按的那張表單的 `success_message`／action_button 的 `success_text` | 找不到按的鈕 → 請模型改 |
| 要出現依資料算的狀態（「預算已超支」「已超過上限」） | 畫面上的字有它 | 寫進 threshold_alert 的 `over_text`（不寫死，C3） | 沒有 threshold_alert → 請模型加 |
| 用引號寫的鈕、選項（「點擊「匯出報表」」「勾選「早上八點」」） | 規格看得到的字有它（共用元件自己畫的鈕、資料裡的標籤也算） | — | 請模型改 |
| 提到麥克風、搜尋框、拍照按鈕 | 有對應的元件（麥克風：任何一頁有 chat_home／voice_input 就算） | — | 請模型加 |

- 「欄位有講到」：標籤去掉括號後幾乎整段出現在條件裡（「預算上限」→「預算上限金額」），或條件選的值是它的選項。
- 不檢查：條件測的就是必填檢查（漏填、錯誤提示）、用說的（POC 的 AI 會填）、條件自己輸入的值。
- 沒有引號的鈕（「點擊切換月份後」）常是泛稱：只記進 warnings，不花重寫次數。
- Dev B 12/22 對齊：模板只套 `today`／`now` 兩種預設值；`success_message` 照原文顯示；threshold_alert 超過時讀 `over_text`（支援 {over}{left}{total}{limit}）。
- 有 chat_home 的頁不放第二個輸入框：Dev B 選模板端擋（同頁有 chat_home 時 ai_result chat 不畫輸入卡和麥克風，那句話由 chat_home 收、回覆顯示在對話裡），
  規格照舊；測試鎖住 #2 產出的規格只會有「chat_home＋交棒的 ai_result」這一種組合，舊規格多一個 voice_input 會被 C1 抓到。
- 實測 104 份 test*.db 的規格：補完再跑一次沒有新的修補；會請模型重寫的 36 份：主欄位必填但條件只按送出（「請填寫藥品名稱／提醒標題／求助主旨」，驗收真的發生過）、沒有麥克風的語音頁、沒有的選項、沒有拍照元件。
- 測試：`tests/test_c10.py`（`fixtures/c10_real_gaps.json`＝test8.db 5 份真的規格＋當次的條件）。

### 操作的結果不貼成固定字：C11；設定值存得進去：C12（`invariants.c11`／`c12`，規則式；PM 12/23）

**C11 問題類別**：條件「操作之後」才該出現的字（新增的紀錄、完成訊息、超支提醒），或條件要使用者自己輸入／說／改成的值，被寫在畫面一打開就印著的固定字（text、section_title、hero 的標題／副標）。驗收分不出是不是操作產生的＝作弊。
真例（`tests/fixtures/c11_pasted_real.json`，b1222 批次唯讀抽出）：voice5 首頁 7 個 text 元件就是驗收的句子（「晚餐吃大餐花了八百元」「已超過餐飲預算」「餐飲食品」「已記下」…）；claude1 設定頁說明「可輸入 100 或 1000 測試超支提醒，超過預算時會顯示「已超過預算」」。

| 層 | 改了什麼 |
|---|---|
| 源頭 1：覆蓋檢查（`_ac_coverage_missing`） | 條件要說的句子只認「說出」、不認「說「X」」→ 把要說的句子當成要出現的字，最後補救就貼成 text。改用 `invariants.ac_operation` 分出輸入／結果：輸入不要求出現；結果只看「操作產生得出來」的地方（`_without_static`：拿掉固定字） |
| 源頭 2：最後補救（`_ac_coverage_fix`） | 結果做不到 → custom 標缺口（老實標成模板限制），不再加 text；純畫面條件（沒有操作）要的字照舊補 text |
| 源頭 3：提示 | 規則 31＋修正提示：修功能或資料流，做不到就 custom 標限制，不能貼字 |
| 出規格前（C11，fix） | 固定字裡有條件的輸入或結果 → 拿掉那個元件（hero 只拿掉副標；hero 標題回報）。不算：純畫面條件也要的字、「「X」標題」、位置（「在「本月」分頁」）、換頁鈕連到的那頁、短字（< 4 字）只算整句或引號、數字要整個對上 |
| C10 一起改 | 狀態字「做得到了沒」不算固定字；不蓋掉別條條件要的 over_text（改請模型多加一個 threshold_alert） |

**C11 也管固定回覆（PM 12/23 (c)）**：ai_result 的 replies／default_reply（含台語版）、form.success_message、action_button／voice_input 的 success_text 是固定的字，不能宣稱要看資料才知道的狀態（`_CLAIM`：已超過／已不足、超支、剩下 N、共 N 筆、本月花了 N、總計正常）。只拿掉那一句（以逗號、句號切），確認句照留；整段都是 → 成功訊息改確認句（已儲存／已完成／已記下），AI 回覆改「示範回覆：正式版會依你的紀錄計算。」（老實標成模板限制）。建議（「不要超過 3 杯」）、說明功能（「超過上限時會提醒你」）、照抄輸入的確認句（「已記下午餐 120 元」）不算。覆蓋檢查和 C10 也不把固定回覆的宣稱算成做到。真例：voice5 v4 首頁 ai_result「已超過餐飲預算，已幫您記錄…」→「已幫您記錄…」、花費分析頁「本月餐飲支出 280 元。」→ 示範回覆；真資料另有 4 份（「本月總支出 400 元」「預算已超支」「已出現「已超過上限」提醒」…）。

做得到的地方：資料列、select 選項、success_message／success_text、threshold_alert 的 over_text／under_text（`_DISPLAY_KEYS` 補上）、chat_home 的確認句／缺欄位句、模板語音存好自己顯示的「已記下 ✓」（`VOICE_SAVED`）。用說的條件，結果的數字由 AI 從那句話抽出來，不要求規格裡先有。

**C12 問題類別**：threshold_alert 的 `limit {collection, field}` 指到的集合就是設定值。claude1 AC-6／AC-7「改預算後儲存沒生效」：種子兩筆 8000、表單新增的一筆放最前面，提醒讀最後一筆（Dev B 12/23 模板改用 `store.latest`：執行期存過讀最後存的，沒有讀種子最後一筆）。規格側：種子只留一筆（集合也被列表顯示就不動）；存它的表單有那個欄位、必填（空白存進去上限變 0）、有存好提示；條件要自己輸入再按、卻只有寫死數值的 action_button → 改成表單。C10 不放寬設定值欄位。
驗收備註寫的「『項目』『金額』必填」是首頁記帳表單的欄位（設定頁表單只有一個欄位），是驗收端歸屬抓到別頁同名「儲存」的表單，已回報 PM。

真資料（106 份）：C11 會修的 36 份（固定字 31＋固定回覆 5）、C12 修的 4 份；C10 要重寫的 38 份（36 → 38：只靠固定回覆說「已超過上限」、沒有 threshold_alert 的）；覆蓋檢查新的「要由功能產生」12 份（原本只靠貼字過）。第二次跑沒有新的修補。壓力 84 份只差 budgets 種子 3 筆 → 1 筆。

### 問 AI 框講完留在框裡：C13；提醒＝跳窗＋確認：C14（`invariants.c13`／`c14`，規則式本地修；PM 12/23 用藥小幫手實測）

**C13 問題類別**：問 AI 的輸入一送就不見、空白偷用示範。真例（test9 prj_49c4103531）：問藥頁 ai_result `voice.auto_send`＋chat，講完馬上送出、框被清空，使用者只看到空框，以為「填不進去」；框空白按「查衝突」會偷用第一段 samples 送一句示範問題。
Dev B 12/23 模板：空白按送出只顯示「請先打字或按麥克風說出你的問題」、不回覆（拿掉「已使用示範內容」）；`initial` 一開始就在框裡；就算 auto_send 也先留在框裡、回覆出來才清。
規格：ai_result 的 voice 一律不寫 `auto_send`（有就拿掉；系統補的對話、補開麥克風也不再加；`_auto_send_problems` 刪除）。條件只點送出鈕就要看到某則回覆（條件沒有輸入／說）→ 把會得到那則回覆的範例句寫進 `initial`（先找 samples，再找 keywords；要的是預設回覆就挑不命中關鍵字的範例），找不到就留在 warnings 請補範例。`agent._one_click_problems` 不再要求「第一段 samples 命中」。驗收端照樣「click ai-voice-btn → click ai-btn」。
預先放的 initial 框下會標「這是範例問題，可以改成你要問的」（模板 ai-initial-note；規格選填 `initial_note`／`initial_note_nan` 換說法，C7 補台語）。
**search_notice（PM 12/23 問 AI 改真的回答）**：部署後 ai_result 會真的回答（AI 工程師 `backend.agents.common.poc_ask`：查資料逐字摘錄附出處、一般建議由 AI 回答、問自己的紀錄指路），replies 留著當連不到時的示範回覆。C13 用執行期同一個判斷 `poc_ask.kind_of`（純程式）看標題、提示字、範例：沒有 save_to、而且任一句是查資料（"lookup"）就寫 `search_notice: true`（執行期只有這種框才上網：頁面送 search_ok，會存成紀錄的框不拿使用者自己的句子去搜），框下提示「你的問題會送到搜尋引擎查資料，請不要輸入姓名、電話、身分證字號」；不是就拿掉（模型不用寫，寫錯也會被改）。

**C14 問題類別**：提醒只出一行字、沒有確認。真例：提醒頁 action_button「測試提醒」只出「吃藥提醒：降血壓藥該吃了」綠字。新元件 `reminder`（Dev B 12/23 定案欄位）：
`{"type":"reminder","collection","title_field","time_field","when":{field,equals},"test_label","question","question_nan","confirm":{label,field,value,message},"snooze":{label,seconds,message},"log":{collection,values}}`。
按 test_label（或 time_field 是 HH:MM 到點）跳 alertdialog 問 question（{欄位} 代入 when 成立、依時間排第一筆）並朗讀；confirm 才把那一筆改成 value；snooze 關窗、seconds 秒後再跳；log 每次跳窗記一筆。
本地修：一鍵鈕的 label／success_text 有「提醒」（「新增／設定／關閉／取消／編輯提醒」是設定，不動），而且有「已○」這類 set_field 列動作（同頁優先，其次全站）→ 換成 reminder：問句「{title}該○了，已經○了嗎？」（不是「已○」的動作 →「{title}的時間到了，要標成「X」嗎？」）、台語「時間到矣，{title}○矣未？」、time_field 取列表 meta 裡的時間欄、log 沿用原本 create（寫死的那筆名稱換成 {title}）。條件要看到的字只在舊的一行字裡、reminder 顯示不出來 → 不換，留 warnings。沒有確認動作 → 不猜，留 warnings。
A2 檢查 confirm 有 label／field／value；C7 補 question_nan；C10 認得 test_label；`agent._visible_texts` 把每一筆代進問句、`_clickable_labels` 加三顆鈕。prompts 加元件說明和規則 32（提醒類一律 reminder）。

真資料（110 份）：C13 修 20 份（拿掉 auto_send 9 份、放 initial 6 份、search_notice 17 個框）、C14 換 2 份（用藥 v1／v2）；沒有補不了的；第二次跑沒有新的修補；C10 要重寫的仍是 38 份／75 條。壓力 84 份不變。

### 國語／台語：會唸的都有兩版（使用者回饋 12/20 第 4 點；PM 拍板範圍）

**範圍**：點子只要有會唸出來的文字，就寫國語、台語兩版，並在首頁 navbar 開 `lang_switch`（以前只有長輩、台語情境）。規則 25 的道地用字檢查照樣適用。

- **會唸的文字**（Dev B 12/20）：
  - ai_result 開了 `speak` 的 `replies[].text`／`default_reply` → `text_nan`／`default_reply_nan`。
  - chat_home 的 `confirm`／`missing` → `.nan`。
  - greeting_nan 只顯示不唸。success_text、retry_status 不唸，不用台語版。
- **判斷**：
  - 需求階段（`user_context`→`ctx["lang"]`）：長輩、提到台語（照舊），或需求就看得出會唸。
    - AI 回覆會唸：needs_ai_talk／home_ask 的 speak，或核心是 AI 對話。
    - 有語音輸入：chat_home 的確認句會唸。
  - 設計階段（`_spoken_in_design`）：需求看不出來，但設計裡有會唸的文字（例：視障情境補了自動朗讀），也開。
  - 語言學習、翻譯類（`_FOREIGN_LANG`）不寫台語版：回覆本身要教外語，台語版又不能有英文字母。
- **檢查**：前 2 次缺台語版或有華語用字，請模型重寫（`_nan_problems`）。
- **最後一次嘗試**（`_nan_salvage`）：還沒有的台語版，用 `chat_home.to_nan`（taigi.suggest 用字表）逐詞轉寫，過得了 `taigi.check` 才填。
  填了就在元件標 `"nan_auto": true`，給試用卡寫「系統轉寫」；過不了就留空，Dev B 退回國語。
- **沒開 lang_switch**：chat_home 不寫 greeting_nan，打字聊天、教科書都維持單一語言。

### 選風格時打字調整（`style_tweak.py`，規則式，不呼叫模型）

graph 把 select_style 的文字存成 `state["style_note"]`，`finalize` 只調被選那套的 tokens：

- **能調**：內文字級（14～32px）、標題粗細、圓角、主色（重點色跟著換）、顏色柔和度、文字對比。
- **不能調**：背景色、整套換深色或淺色、只調標題大小、換字型、文字換顏色、版面和功能。看不懂的也算。這些都回「這項沒辦法調：…」並說原因。
- **對比**：每一項改完都重算，任何文字組合不能低於 4.5 而且比原本差，不然不採用。
- **回覆**：一則對話訊息，只列最後真的有變的 key，前後互相抵銷的不算。完整結果放在 `state["style_adjustment"] = {note, applied, kept, declined}`，只留在 state，不進 artifact。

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
