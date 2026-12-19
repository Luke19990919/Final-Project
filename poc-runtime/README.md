# poc-runtime（Dev B）

DesignSpec → 可點 POC。包含：模板、沙盒 build、靜態預覽、版本目錄、截圖工具。

## 跑法

```bash
# 1) 預覽伺服器（獨立長駐行程；網址 http://127.0.0.1:4173/preview/<project_id>/<vN>/）
cd poc-runtime && python3 -m pocrt.preview

# 2) 用手寫 Demo DesignSpec 產出 POC（第一次會 npm install 到 poc-runtime/.deps，約 10 秒）
PYTHONPATH=. python3 -c "
import json; from backend.agents.dev import run
spec=json.load(open('poc-runtime/fixtures/demo_design_spec.json'))
print(run({'task':'build','project_id':'demo-textbook','design_spec':spec})['poc_build'])"
```

需求：Node ≥ 18、Python ≥ 3.10。Agent 與 runtime 只用標準庫；LLM 修正一律走共用層 `backend/agents/common/llm`（有可用模型才啟用；`DEV_AGENT_NO_LLM=1` 可強制關閉）。

## 結構

| 路徑 | 說明 |
| --- | --- |
| `template/` | React＋Vite＋Tailwind 模板；`src/lib/ui.jsx` 是元件庫，`src/generated/` 由 agent 產生 |
| `pocrt/versions.py` | `versions/<project_id>/v<N>/` 每版獨立（原始碼＋`dist/`＋`poc_meta.json`） |
| `pocrt/sandbox.py` | 依賴只裝一次（`.deps/`）、build 用乾淨環境變數（無 API key）、逾時 180s |
| `pocrt/preview.py` | 靜態預覽，只服務 `versions/*/*/dist`，擋路徑穿越 |
| `pocrt/screenshot.py`＋`screenshot/shot.mjs` | 截圖／步驟執行器（Playwright） |
| `fixtures/demo_design_spec.json` | 手寫 Demo DesignSpec（二手教科書交換平台，5 頁） |

沙盒等級：生成碼只被 vite 打包、不在主機上執行；build 子行程環境變數已清、cwd 限制在版本目錄。**不是容器隔離**，之後要上線再加。

## 給 #2 UIUX：元件詞彙（DesignSpec.pages[].components 的 dict 寫法）

| type | 參數 |
| --- | --- |
| `navbar` | 無（品牌取 `app_name`，連結取 `nav`） |
| `hero` | `title, subtitle, cta{label,to}, secondary_cta{label,to}` |
| `button` | `label, to, variant: primary｜secondary`（站內連結按鈕） |
| `search` | `placeholder` |
| `filter` | `field, label, [options]`（沒給 options 從 data_model 取值） |
| `card_grid` / `list` | `collection, title_field, subtitle_field, badge_field(僅 grid), image_field(僅 grid), meta[{field,label,prefix}], to("/trade/:id"), section(區塊標題), row_actions[…]`（見下方「列表列動作」） |
| `detail` | `collection, title_field, fields[{field,label,prefix}], image_field, record_id(固定顯示某一筆，無 :id 的頁面用), options[{name,label,choices[],when:{field,equals:值或[值…]}}](when＝只有這筆資料符合時才顯示該選項), quantity(true＝數量加減), actions[…]`；action：`{label, to(可含 :id), message, kind: create｜add_to_cart, target, status, price_field}`。`create`＝在 target 新增一列（**要顯示狀態請明確給 `status`**）；`add_to_cart`＝加入購物車（`target` 預設 `cart`，也接受 `cart` 別名） |
| `form` | `collection, fields[{name,label,type:text｜number｜date｜time｜email｜tel｜select｜textarea,required,options,placeholder}], submit_label, success_message, success_to, default_status, ref_collection, ref_label, derive{欄位:"範本"}`（見下方「脈絡傳遞」） |
| `cart` | `collection(預設 cart), pickup{label,options[]}, checkout{collection,submit_label,success_message,success_to,default_status}`（見下方「購物車」） |
| `text` | `text` |

- 只給字串（如 `"搜尋列"`）也能 build：依關鍵字猜類型，猜不到變文字區塊，並寫進 `known_limitations`。**參數越完整，POC 越接近設計。**
- `data_model` 要給 `{collection: {rows:[...]}}`，每列要有 `id`。
### 脈絡傳遞（詳情頁 → 表單）
- detail action 的 `to` 可含 `:id`：`"to":"/book?ref=:id"`。
- form 加 `ref_collection`（例 `"sitters"`）＋`ref_label`（例 `"保母"`）：表單上方顯示「保母：王奶奶」，新增的資料自動帶 `ref_id`、`ref_title`。
- `derive`：送出時由範本產生欄位，可用 `{ref_title}` 與表單欄位名，例 `{"title":"預約：{ref_title}／{pet_name}"}`。沒有 `ref` 參數時表單照常可用，不報錯。

### 購物車（最小範圍）
- 品項頁：detail 加 `options`（每個一個 select，預設第一項）與 `quantity`；action `{"kind":"add_to_cart","target":"cart","price_field":"price","to":"/cart"}`。同品項＋同選項再加入會累加數量。
- 購物車頁：`{"type":"cart","pickup":{…},"checkout":{…}}`：數量加減、小計、移除、總價、取餐時間（必填）、送出後**清空購物車**並在 `checkout.collection` 新增訂單。購物車空時只顯示 `copy.empty`。
- 資料欄位約定：`cart` 列＝`title, options_text, qty, unit_price, subtotal`（執行時產生，**不要寫進 data_model**）；`orders` 列＝`title, items_text, total, pickup, status`（data_model 放 2～3 筆歷史訂單）。
- 導覽列件數：`nav` 項目加 `"badge_collection":"cart"`，顯示購物車內總件數。

### 圖片
- `image_field` 指向的欄位值只接受：`data:image/…`、`emoji:☕`、`color:#c2410c|文字`。`http(s)://` 或空值 → 以標題第一字的色塊占位，且 build 時在 `known_limitations` 記 warning（CSP 禁止連外）。

### 列表列動作（`row_actions`）
`{label, kind, when:{field,equals}, confirm, message, error, …}`：
- `set_field`：`field`、`value`，改這一列。`navigate`：`to`（可含 `:id`）。`delete`：移除這一列。
- `adjust`：`target`、`target_id`、`field`、`delta_field`：把 target 那列的 `field` 減去「這一列的 `delta_field` 值」；結果會小於 0 就不執行並顯示 `error`（例：兌換）。
- `confirm`（選填）：有給就先跳確認視窗（頁內對話框，按「確定」才執行）。`when`：欄位等於某值才顯示按鈕。不支援的 `kind` 會記 warning。

- 狀態預覽：任何頁加 `?state=empty|loading|error`（例 `#/browse?state=empty`）。

## 給 #1 驗收：截圖工具

```python
from pocrt.screenshot import run_steps   # sys.path 加 poc-runtime/
res = run_steps(poc_build["preview_url"], steps, out_dir)
```

- Step：`{"action": goto|click|fill|select|wait|screenshot|assert_text, "selector", "value", "note"}`
- 另有斷言與量測（給 V1／V9 程式判定，不用送圖）：
  - `{"action":"assert_visible","selector":"testid=home-card_grid-3"}`：存在且看得見才 ok，否則 `ok=false`＋`error:"not visible: …"`。
  - `{"action":"assert_count","selector":"[data-testid=card]","value":"3"}`：`value` 可寫 `"3"`（剛好）、`">=3"`、`"<=3"`、`">3"`、`"<3"`；**成功失敗都回 `count`**（實際數量）。
  - `boxes`：上面兩個 action 的結果帶 `boxes:[{x,y,w,h,visible}]`（**文件座標**，y 已含捲動量，最多 50 個；可用 y 比較元件順序）。
  - Step 可帶 `"viewport":[375,812]`，**從這一步起**改變視窗大小並一直保留到下次改；每步結果都帶 `viewport`、`scroll_width`、`client_width`（`scroll_width > client_width` ＝有橫向捲動）。已驗證：三份 fixture 的所有主要頁面在 375px 都沒有橫向捲動，且有正向對照測試證明量得到溢出。
- selector：`text=申請交換`｜`role=button[name=刊登]`｜`testid=browse-search-1`｜CSS；可加後綴 `@N` 取第 N 個符合者（0 起算，預設第一個），例 `role=button[name=兌換]@1`
- `goto` 的 value：`""`＝首頁、`"#/browse"`＝hash 路由、或完整網址
- 回傳：`{ok, steps[{index, action, note, ok, error, screenshot(絕對路徑), url, visible_text(前2000字)}], console_errors[]}`
- 某步失敗：記 `ok=false`＋`error`，**後面步驟繼續跑**；第一步自動補一個 `goto ""`，所以 `steps[0]` 是開啟首頁。
- Node CLI：`echo '{"url","steps","out_dir","viewport"}' | node poc-runtime/screenshot/shot.mjs` → stdout JSON（格式同上）。
- 產碼會替每個元件加 `data-testid="<頁面路徑>-<type>-<序號>"`（例 `browse-card_grid-3`），並有 `data-page`、`data-feature`（＝maps_to_feature）。

## 安全規則（POC 只用假資料，不連外）

1. **不准新增 npm 依賴**：每次 build 前 `check_dependencies` 檢查 (a) 版本目錄 `package.json` 與模板完全一致、(b) 所有原始碼的裸 import 都在模板 dependencies 內；違規為致命錯誤、不重試（build log：`DEPENDENCY CHECK FAILED`）。
2. **CSP**（`template/index.html` 的 meta）：`connect-src 'self'`、`img-src 'self' data:`、`script-src 'self'`、`font-src 'self' data:`、`object-src 'none'`；`style-src` 另放寬 `'unsafe-inline'`（React inline style 需要）。佔位圖請用本地檔或 data URI。
3. 驗證結果（`tests/test_csp.py`）：寫了 `fetch('https://example.com')` 與外部 `<img>` 的 POC，瀏覽器實際擋下（console：`violates ... "connect-src 'self'"`、`"img-src 'self' data:"`），同源 fetch 正常；Demo 正常主流程 0 個 console error。限制：CSP 是瀏覽器端防護，無法限制 build 階段，也無法阻止 `<a href>` 這類使用者主動導航。
4. LLM 修正只能改 `src/**`（不含 `src/main.jsx`）；不能動 `index.html`（CSP 在裡面）、`package.json`、設定檔。

## task=fix：依驗收問題改碼

流程（`backend/agents/dev/fixer.py`）：取 `feedback_for.issues` 中 `owner=dev`（或未標 owner）且未通過的項目 → 把問題＋DesignSpec 頁面摘要＋目前原始碼（src/generated、ui.jsx）組成 prompt → LLM 回 JSON `{summary, files:[{path, content}]}`（最多 8 檔、整檔內容）→ 驗證路徑 → 寫入新版本 → build。
- DesignSpec 沒變：以上一版原始碼為底套 patch（保留先前修正）；DesignSpec 變了（UIUX 退回改過）：依新規格重新產碼再套 patch。
- patch 讓 build 失敗（含新增依賴、語法錯誤）：**還原該 patch 後重新 build**，並在 `known_limitations` 寫明「修正未解決」，不會出貨壞版本，也不會用占位頁蓋掉。
- LLM 回覆不是合法 JSON／路徑不允許：不套用，原樣重新 build 並寫入 `known_limitations`。
- 沒有 LLM（無 API key）：只重新 build、未改碼，並在 `known_limitations` 寫明。
- `LLM_MOCK=1`：LLM 回罐頭 patch（只寫 `src/generated/FIXLOG.md`），只能測流程，**無法測改碼品質**；真實品質待 API key。

## task=fix 品質評估（金鑰到位後直接跑）

```bash
LLM_MOCK=1 PYTHONPATH=. uv run --project backend python -m backend.agents.dev.eval.fix_eval   # 只驗流程與檢查（不代表品質）
PYTHONPATH=. uv run --project backend python -m backend.agents.dev.eval.fix_eval              # 真實模型（走共用 LLM 層；會消耗免費額度，請等 PM 通知再跑）
```
- 輸入：AI 工程師的 `research/fixtures/broken_poc.py`（直接重用，不另做一份；缺「刊登書籍」路由與導覽、主色改紅）＋手寫的 AcceptanceReport 片段（AC-1／4／5 fail、owner=dev，措辭仿 #1）。
- 流程：複製有缺陷的 v1 到暫存目錄 → 跑 fix → build 新版 → 用截圖工具與斷言檢查 **4 個缺陷**（D1a 導覽列、D1b 刊登流程走完、D2 主色、D3 找書頁卡片上方顯示「共 N 筆」且 N 隨搜尋變動）與 **4 個回歸**（R1 搜尋、R2 申請交換、R3 首頁、R4 無 console error）。
- 三道有效性關卡（任一未過，整份結果標示不可信、腳本以非 0 結束）：**正向對照**（同一批檢查先跑在有缺陷的 v1，D 類必須全失敗、R 類必須全通過）、**可通過性**（`golden` 手寫參考解必須 4/4 修好且 0 回歸，證明每個檢查都能通過，不會把模型判死）、**鑑別力**（重新產碼基準必須在 D3 失敗，否則 D3 看不出 LLM 的價值）。
- D3（AC-7）是詞彙表做不到的缺陷：規格要求「共 N 筆」但 codegen 不會產生，只能靠 LLM 改碼。N 由資料算出並用三個互異的值（全部、搜尋「微積分」、搜尋「學」）驗證，寫死數字會失敗；並用 `boxes` 驗證它在卡片上方。
- 三組：`llm`（正式路徑）、`regenerate`（無 LLM、依 DesignSpec 重新產碼的基準，修得好 D1／D2 這類「偏離規格」的缺陷，修不好 D3）、`golden`（參考解）。合格標準：llm 組缺陷 4/4 修好、0 回歸。
- 輸出 `backend/agents/dev/eval/results/<時間>-<mock|live>.md／.json`：修好幾個、有沒有改壞、patch 改幾個檔、LLM 呼叫／tokens／花費、耗時、build 嘗試次數。
- LLM 呼叫一律走共用層 `backend/agents/common/llm.complete`（default tier），模型選擇、重試、用量記錄、預算都由它處理；`LLM_MOCK` 的罐頭 patch 由 dev agent 這端提供（只寫 `src/generated/FIXLOG.md`）。

## 測試

```bash
PYTHONPATH=. python3 -m unittest backend.agents.dev.tests.test_fix_flow backend.agents.dev.tests.test_csp backend.agents.dev.tests.test_generalization backend.agents.dev.tests.test_flows -v
```
（fix 流程 8 項、CSP 2 項；用暫存目錄與 stub LLM，不需 API key；CSP 測試自起 :4999 預覽伺服器。）

## custom 元件：階段 0（已做）與階段 1 前置條件

**階段 0（目前）**：詞彙表放不下的需求，#2 可輸出 `{"type":"custom","name":"寵物體重計算機","description":"輸入體重算每日價格","acceptance_ids":["AC-9"]}`。#3 不產碼，只渲染成一個文字占位區塊（`data-testid="custom-placeholder"`），不影響 build，並且：
- 在 `known_limitations` 寫 `[詞彙表缺口] 頁面「…」自訂元件「…」超出詞彙表，暫以文字占位呈現：…`；
- 在版本目錄 `poc_meta.json` 的 `vocabulary_gaps` 記結構化紀錄：`{page, kind, name, description, acceptance_ids}`（`kind`＝自訂元件｜未知元件類型｜字串元件，後兩種是 #2 寫了詞彙表以外的 type 或猜不出類型的字串）；
- 彙整：`cd poc-runtime && python3 -m pocrt.gaps`，列出各缺口出現次數（每個專案只算最新版），用來決定下一批要補進詞彙表的元件。
- 給 #1：custom 占位是**已知的詞彙表缺口，不是 dev 的錯**，對應的驗收條件請判 `unknown`（附註「詞彙表缺口」），不要判 fail owner=dev。**占位頁降級**（known_limitations 含「占位頁」或「還原」）則是 dev 問題，判 fail、owner=dev。

**階段 1（LLM 產碼）前置條件**——期末 Demo 之後才做，**以下全部滿足才可上線**：
1. patch 套用前的靜態檢查，禁用：`window.open`、`location`／`location.href` 賦值、`eval`、`new Function`、`dangerouslySetInnerHTML`、`document.write`、動態 `import()`、`fetch`、`XMLHttpRequest`、`WebSocket`、`EventSource`、`navigator.sendBeacon`、`localStorage`／`sessionStorage`（改用記憶體）；另外禁止寫死色碼，必須用 design token 對應的 class。
2. 預覽 iframe 加 `sandbox="allow-scripts"`（**不含** `allow-same-origin`），讓 POC 碰不到主產品的儲存資料（Dev A 負責；模板已不使用 localStorage／sessionStorage）。
3. 每份 spec 最多 2 個 custom、每個只呼叫一次 LLM、依 spec hash 快取；失敗一律降級成階段 0 的占位並記在 `known_limitations`。
4. custom 必填 `acceptance_ids` 與互動描述，產碼時強制加 `data-testid`。
5. 沿用既有保護：只能改 `src/**`、依賴白名單、CSP、patch 讓 build 失敗就還原。
6. 有真實模型與金鑰後，先用 eval 量品質（可驗收性、穩定度）再開。

## Agent 介面

`backend/agents/dev/agent.py: run(state)`：`task=build|fix`，讀 `design_spec`；`fix` 以最新版為底建新版。寫 `state["poc_build"]`（只有內容欄位）；build 失敗（修正 3 次後）**拋 RuntimeError**，讓調度器標記節點失敗。

已知限制：`fix` 的真實 LLM 改碼品質尚未驗證（流程已用 stub／`LLM_MOCK` 測過，等 API key）。

## 選項加價

`detail.options` 的選項文字若含 `(+N元)`（半形或全形括號、`元` 可省略，例如「大杯 (+10元)」「加珍珠（+10）」），加入購物車時單價會加上 N；購物車的小計、總計與送出的訂單金額都反映加價。同品項但選項不同會分成不同列。

## voice_input（語音輸入）

`{"type":"voice_input","target":"<form 欄位 name>","sample_text":"降血壓藥和維他命C","label":"按住說話","lang":"zh-TW"}`
- 瀏覽器支援 `SpeechRecognition`/`webkitSpeechRecognition` 時嘗試真的語音辨識（點一下開始，辨識結果填進 target 欄位）。
- **後備（保證有反應）**：不支援、麥克風被拒（not-allowed／service-not-allowed／audio-capture／network）、或 6 秒內沒有 audiostart（例如被 sandbox 擋住而不回應）→ 按鈕變成「模擬說出」，把 `sample_text` 填進欄位，並標示「模擬：…（不是真的語音辨識）」與「模擬模式」。no-speech 只提示再試一次。
- 填值用原生 setter＋input 事件，React 受控欄位會收到；驗收用 `assert_value`（截圖工具新動作）或每步結果的 `inputs[].value` 驗證。
- 不新增 npm 依賴、不發出任何網路請求（Chrome 的語音辨識由瀏覽器自己處理）。
- 截圖工具每步新增唯讀欄位：`inputs`（可見 input/textarea/select，最多 20 個：testid、label、value、placeholder、type；判讀內容一律讀 value）與 `dom_hash`（body.innerHTML 的長度＋djb2，用來判斷點擊前後 DOM 有沒有變）。

## 語音、拍照、導覽列（規格寫法與無障礙名稱）

| 元件 | 規格寫法 | 按鈕無障礙名稱／testid | 行為 |
|---|---|---|---|
| `voice_input` | `{type, target, sample_text, label, lang?, retry_label?, retry_status?, success_text?}` | 主鈕名稱＝`label`（預設「按住說話」），`voice-btn`；重試鈕名稱＝`retry_label`，`voice-retry` | 填入 `target`（或使用者最後點過的同表單文字欄）；`success_text` 填完後顯示（`voice-success`）；重試＝清空剛填的欄位並顯示 `retry_status`。**元件絕不導頁**。「模擬模式」是按鈕旁的獨立標示（`voice-mode`），不在按鈕名稱裡 |
| `photo_capture` | `{type, label?, fills:{欄位名:值}, success_to?, success_text?, file_label?, shutter_label?, retake_label?}` | 主鈕＝`label`（預設「拍照辨識」）`photo-btn`；「從相簿或檔案選擇照片」`photo-pick`（可由 `file_label` 改）；快門「拍下照片」`photo-shutter`；「重拍」`photo-retake`；縮圖 `photo-thumb`；「辨識結果為模擬…」`photo-sim-note` | 拍照是真的、辨識是模擬：把 `fills` 填進同頁表單（欄位 `name`）；有 `success_to` 則 1.5 秒後導到該頁並帶 `?name=值&…`，該頁的 form 會自動預填同名欄位 |
| `navbar`（頁面內） | `{type:"navbar", back?: true｜"標籤"｜{label,to?}, title?}` | 返回鍵名稱＝label（預設「返回」）`nav-back`；標題 `nav-title` | 該頁導覽列左側顯示返回鍵（無 `to` 則回上一頁）與標題 |

環境判斷：`navigator.webdriver`（自動化／驗收）→ 立刻用內建示範圖／示範文字模擬。其餘依 `document.permissionsPolicy ?? document.featurePolicy` 判斷父頁是否授權 microphone／camera；有授權且瀏覽器支援→真的（相機即時畫面＋快門；語音辨識）；被拒、沒裝置、6 秒沒聲音→退回示範文字／選檔並顯示原因。選檔用 `<input type=file accept=image/* capture=environment>`（手機直接開相機）。
**iframe 結論**：`sandbox` 不含 `allow-same-origin` 時 getUserMedia 一律 SecurityError（即使有 `allow="camera"`），元件會提示並改選檔（選檔在 `allow-scripts allow-forms` 下可用，已測）；要真相機／麥克風需 `sandbox="allow-scripts allow-forms allow-same-origin" allow="microphone; camera"`。

**LLM 修正護欄**：fix patch 只能改 `src/generated/**`；`src/lib/**`（共用元件）唯讀，違規 patch 被拒、原因回饋給下一次嘗試。規格改變而重新產碼時，先前版本的 LLM 修正會記在 `known_limitations` 與 `poc_meta.json` 的 `fix_lost`／`fix_history`。

截圖工具新增：每步回傳 `controls`（可見按鈕／連結的 role、name、testid、scope）、`upload` 動作、`frame`（步驟可指定 iframe 選擇器）、`fake_media`（假相機麥克風，模擬真人瀏覽器）。
