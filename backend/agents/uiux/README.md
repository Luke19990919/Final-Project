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
