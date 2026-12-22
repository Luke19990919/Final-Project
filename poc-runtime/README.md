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
**iframe 結論**：`sandbox` 不含 `allow-same-origin` 時 getUserMedia 一律 SecurityError（即使有 `allow="camera"`），元件會提示並改選檔（選檔在 `allow-scripts allow-forms` 下可用，已測）；要真相機／麥克風需 `sandbox="allow-scripts allow-forms allow-same-origin" allow="microphone; camera"`；Dev A 的預覽框實際為 `allow="microphone; camera; clipboard-write; autoplay"`（`autoplay` 讓 AI 回覆自動朗讀不被擋）。

**LLM 修正護欄**：fix patch 只能改 `src/generated/**`；`src/lib/**`（共用元件）唯讀，違規 patch 被拒、原因回饋給下一次嘗試。規格改變而重新產碼時，先前版本的 LLM 修正會記在 `known_limitations` 與 `poc_meta.json` 的 `fix_lost`／`fix_history`。

截圖工具新增：每步回傳 `controls`（可見按鈕／連結的 role、name、testid、scope）、`upload` 動作、`frame`（步驟可指定 iframe 選擇器）、`fake_media`（假相機麥克風，模擬真人瀏覽器）。

**click／fill／select 的實際目標**：生成頁的 `data-testid` 在外層 `<div data-component=…>`（整行寬）上，真正的 `<a>`／`<button>`／`<input>` 在裡面。截圖工具對 click 若選到的元素本身不可互動（a[href]、button、input、select、textarea、[role=button]、[role=link]、[tabindex]、summary），改操作它裡面第一個可見的可互動元素；fill 找第一個文字輸入／textarea，select 找 select；找不到才操作元素本身。每步結果的 `target` 欄位寫明實際操作的元素：`{tag, role, name, testid, redirected, candidates}`（`candidates`＝容器內可見的可互動元素數，>1 代表容器有多個，取的是第一個）。已是可互動元素或 `text=`／`role=` 選取器不受影響。

## 功能元件（匯出、複製、示範 AI、標籤）與誠實缺口

| 元件 | 規格寫法 | 無障礙名稱／testid | 行為 |
|---|---|---|---|
| `export_download` | `{type, collection, format:"md｜csv｜txt", filename?, label?(預設「匯出」), title?, fields?:[{field,label}], success_text?}` | 按鈕名稱＝`label`，`export-btn`；預覽 `export-preview`（textarea）；「複製內容」`export-copy`；狀態 `export-status` | 真的下載檔案（blob＋`<a download>`）。iframe 需 `sandbox` 含 `allow-downloads`；若下載被擋，頁面仍顯示完整內容＋「複製內容」鈕，不會是死按鈕。集合是空的會顯示「目前沒有資料可匯出」 |
| `copy_button` | `{type, label?(預設「複製」), text? ｜ collection+field ｜ target(表單欄位 name), success_text?, fail_text?}` | 按鈕名稱＝`label`，`copy-btn`；狀態 `copy-status` | 先 `navigator.clipboard.writeText`（iframe 需 `allow="clipboard-write"`），失敗退回 `execCommand('copy')`，再失敗顯示 `fail_text` 並把內容放在可選取的文字框；沒有內容顯示「沒有內容可複製」 |
| `ai_result` | `{type, label?, placeholder?, button_label?(預設「產生 AI 回覆」), samples?:[文字], replies?:[{keywords:[..], text}], default_reply?, save_to?(集合名), save_label?, save_fields?:{input,output}}` | 輸入框 `textarea[name=ai_input]`；按鈕名稱＝`button_label`，`ai-btn`；範例鈕名稱「使用範例：…」；回覆 `ai-reply`；標示 `ai-sim-badge`＝「模擬 AI：示範回覆，不是真的 AI 產生」；存檔鈕名稱＝`save_label`，`ai-save` | 輸入空白→「請先輸入或選取一段文字」；否則依 `replies` 的關鍵字（文字含任一關鍵字）挑回覆，沒命中用 `default_reply`；`save_to` 有設就可把「輸入／回覆」存進該集合（欄位名由 `save_fields`），可接 `list` 元件顯示 |
| `tag_editor` | `{type, collection, title_field?, tags_field?(預設 tags，陣列或逗號字串), subtitle_field?, filter?(預設 true), add_label?(預設「新增標籤」)}` | 標籤 `tag-chip`；移除鈕名稱「移除標籤 <標籤>」；輸入框 aria-label「<標題> 的新標籤」；新增鈕名稱「新增標籤：<標題>」`tag-add`；篩選鈕＝各標籤名與「全部」（`aria-pressed`）；列 `tag-row` | 每筆資料可新增／刪除標籤（Enter 也可新增）；上方依標籤篩選；列表同時受同頁 `search`／`filter` 元件影響（標籤陣列可被搜尋命中），所以「新增標籤後搜尋該標籤只剩該筆」一個 tag_editor＋一個 search 就能做到 |

**收藏／切換狀態**：不用新元件，用 `list`／`card_grid` 的 `row_actions` 的 `set_field` 搭配 `when` 成對寫：
`[{"kind":"set_field","field":"favorite","value":true,"label":"收藏","when":{"field":"favorite","equals":false}},{"kind":"set_field","field":"favorite","value":false,"label":"取消收藏","when":{"field":"favorite","equals":true}}]`，並在 `meta` 或 `badge_field` 顯示 `favorite` 欄位即可看到狀態。

**誠實缺口**：`custom`（詞彙表放不下的需求）現在會顯示紅色虛線框與「此功能尚未實作（POC 未包含）：<功能名>」（`data-testid="not-implemented"`），同時寫入 `vocabulary_gaps` 與 `known_limitations`；絕不會看起來像能用。

## 功能巡檢（pocrt.audit）

`python -m pocrt.audit <預覽網址> [<POC 原始碼目錄>]` 或 `audit_poc(url, routes|spec|source, time_limit=60, max_controls=80)`：build 後逐頁、逐一操作每個可互動元素（每個元素都重新載入頁面；只填「該元素所屬表單／列」的欄位，不動頁面的搜尋框），回傳：
`{usable, total, skipped, pages:[{route, visit, ok, issues:[str]}], controls:[{route, label, kind(link|button|field), testid, scope, outcome, detail, to_route}], elapsed_sec, truncated}`
- 元素結果 `outcome`：`works`（含：換到有效頁面、畫面／欄位／提示改變、下載、開檔案視窗、確認視窗、已選取的篩選鈕、數量已在下限）、`no_effect`（網址、畫面、提示都沒變）、`error`（console／page error 或點不了）、`dead_link`（連結目標不是任何路由，或導到不存在／空白頁）、`nav_only_action`（按鈕文字承諾「匯出／下載、分析／生成／辨識、儲存／新增／送出／設定／上傳、複製／分享、刪除」，卻只是換到沒有對應功能元件的頁面；目的頁有對應按鈕，或（儲存類）有表單欄位就算兌現）、`skipped`（超過數量或時間上限）。欄位只有 `works`／`error`。
- 頁面 `issues` 代碼開頭：`route_redirected`、`blank_page`、`placeholder_text`（含「占位／尚未實作／尚未支援…」）、`horizontal_overflow`、`console_error`、`not_audited`。頁面 `ok` = 沒有頁面問題且該頁沒有壞掉的元素。
- `usable`／`total` 只算 link／button 且實際檢查的；上限預設 60 秒、80 個元素（3 個頁面並行）。fixtures 全部 `usable==total`，test4 v3、test3 v6 這類假頁面會抓到 `nav_only_action`。
- **導覽連結 vs 承諾動作的按鈕**：標籤是導覽式（以「前往／查看／進入／回到／返回／開啟…」開頭、以「頁／視窗／列表／清單／庫…」結尾、或是 navbar 項目）的連結，導到沒有對應功能的假頁面時，連結本身算 `works`，改在**目的頁**的 `pages[].issues` 記一次 `fake_feature_page: …「<承諾的動作>」…`，並列在結果的 `fake_feature_pages`；只有真正承諾動作的按鈕（「立即匯出」「執行 AI 自動標籤」「複製 Markdown 格式」「開始分析文字」…）才記控制項層級的 `nav_only_action`。`usable`／`total` 規則不變（只算實際檢查的 link／button，`nav_only_action` 算不可用；假頁面另由 `fake_feature_pages` 計）。
- **輸入模式**：`audit_poc(url, spec=…)` 用設計規格的頁面清單；`audit_poc(url, source=…)` 從 `src/generated/App.jsx` 讀路由（沒有規格或看舊版本時用）。兩者都需要真的預覽網址 `url`。有規格就傳 spec；結果只會因頁面清單不同而略有差異。

## 版面客製化（design_spec.layout）

每個 POC 不再都套同一個版面。`design_spec.layout = {archetype, nav, variants, why}`（`why` 只給人看）；沒寫或值不認得時維持原樣（catalog／top／預設元件），並在 warnings 記一筆。

- **archetype**（外框與排列，不改 pages 結構）：`catalog`（預設，原本的樣子）、`chat_first`（窄欄置中）、`dashboard`（寬版、功能區塊卡片化、兩欄排列）、`feed`（單欄窄版動態牆）、`wizard`（窄欄＋頂部「步驟 n / N」進度條，表單預設分步）、`map_list`（卡片／清單預設為示意地圖＋清單）、`calendar`（清單預設為月曆；資料沒有日期欄位就退回時間軸）。每個 archetype 另有預設變體（見 `lib/layout.jsx` 的 DEFAULTS），spec 寫的 variants 優先。
- **nav**：`top`（預設）、`bottom_tabs`（頂部只留品牌／返回／語言，連結改成固定在底部的分頁列 `tabbar`）、`sidebar`（桌面左側固定欄，手機退回頂部橫列）、`none`（不顯示連結，仍保留返回與語言切換）。導覽元素一律是 `[data-testid=navbar]`，連結都在裡面。
- **variants**（元件 type → 值，也可在單一元件上寫 `variant`）：`card_grid`：grid／list／compact／feed／map；`list`：plain／timeline／compact／calendar／map；`hero`：banner／split／minimal；`form`：card／stepped（每 2 欄一步，下一步只檢查該步必填，最後一步才送出）。
- 地圖變體是**示意地圖**（畫面上標明「位置只是示意，不是真實地圖」），資料有 `lat`／`lng` 就依座標排，否則平均散開；按圖釘會選取下方對應的那一列。月曆變體用資料裡第一個日期欄位（`YYYY-MM-DD`），點日期看當天的資料。時間軸依 `HH:MM` 欄位（沒有就依日期欄位）排序。
- 巡檢：頁面內容在 `main > .arch-body` 裡（audit.mjs 已配合）。

## 首頁骨架與風格個性（design/poc_skeletons/SPEC.md 的 #3 端）
同一個 archetype 的首頁不只換外框，而是由 #2 排好元件順序，這裡負責畫。舊 spec 沒有這些鍵時行為不變；不認得的值退回預設並在 warnings 記一筆。
- **`placement:"drawer"`＋`drawer_label`**（任何元件，主要是 form）：平常收起，只顯示右下角浮動按鈕，點了從底部滑出。元件一直掛在 DOM 裡（chat／語音用 name 填欄位時抽屜自動打開）。自動化執行（`navigator.webdriver`）預設是打開的，讓驗收流程能直接填欄位；`?drawer=open|closed` 強制。
- **`lead:true`**：骨架主角。對話、表單、hero 類拿掉卡片外框；資料型元件（清單、卡片、kpi、圖表）保留自己的卡片。
- **chat_home `full:true`**：整頁對話串，輸入列固定底部，空對話問候語置中。archetype 是 chat_first 且沒寫 `full` 時預設為 true。
- **card_grid／list**：`limit`（取前 N 筆）、`date_field`（calendar）、`place_field`（map）；feed 變體另有 `avatar_field`／`body_field`／`time_field`（貼文：頭像加名稱加時間加內文加讚／留言列）；`tone:{field,map}`（值→success|danger|warning|primary|accent|muted，只收主題色）、`icon:{field,map?}`。
- **`kpi`**：`{items:[{label, collection, agg:count|sum|avg|net, field, where, by/plus/minus(net), prefix, suffix, tone}]}`。字串數字會轉成數字，金額類平均四捨五入成整數，數字帶千分位，一律標示「示範資料」。沒有 `label` 的項目不會畫。
- **`chart`**：`{kind:donut|bar|line, title, collection, group_by, agg, field, where}`，純 SVG／CSS。`group_by` 是 ISO 日期時依日期排序最多 14 根；其他欄依值分組，最多 8 塊（其餘併「其他」）。標示「示範資料」。
- **`threshold_alert`**：`{label, collection, sum, where, limit:數字|{collection,field}, over_text, under_text, tone_over, tone_under}`，變數 `{total}`／`{limit}`／`{over}`／`{left}`，即時重算。
- **chat_home／voice_input 欄位**：`takes_rest`、`item_keywords`、`derive:{from,map,default,editable}`（editable:false 為唯讀欄位並一律跟隨來源；derive 帶出的值也會進確認句的變數）。
- **主題個性 token**（`chosen_style.tokens`，皆選填）：`card_style`（outline／flat／raised／bold）、`density`（compact／cozy／roomy）、`header`（bar／solid／glass／minimal／centered）、`button_shape`（rounded／pill／square），再加 `font_heading`、`shadow`、`font_weight_heading`。沒寫 `card_style`／`button_shape` 時，會從 `radius`（≤4px 粗框方鈕、≥18px 膠囊鈕）和 `shadow`（有陰影則卡片無框線）推導。不認得的值只警告。
- 沒有新的 layout 欄位。測試：`test_skeletons.py`、`test_ledger.py`。

## 壓力矩陣（模板在任何點子下都要穩）
目的：不是一個點子出錯修一個，而是在「任何點子」的排版下都找不到版面缺陷。
- 工具：`backend/agents/dev/tests/stress_matrix.py`（產生器＋執行）和 `poc-runtime/screenshot/stress.mjs`（瀏覽器內偵測器）。不呼叫模型。
- 組合：7 archetype × 4 nav × 風格 × 手機 390／桌面 1280，每個組合 5～12 頁，內容用極端值（60 字標題、不斷行的長英文、千萬級數字、emoji、空欄位、空資料、30 筆資料）。
- 偵測：文字重疊、整頁橫向溢出、文字被切掉、文字超出卡片、被固定元素蓋住、頁首品牌重複、文字對比 <4.5、console error、沒有名稱的控制項、空白頁、同頁超過一個麥克風。
- 指令（完整集各約 20～30 分鐘；結果 JSON 與缺陷截圖在 `--out` 目錄）：
  - 我的合成集（112 組合）：`PYTHONPATH=. uv run --project backend python backend/agents/dev/tests/stress_matrix.py --out /tmp/stress_mine`
  - UIUX 的 84 份 spec：`PYTHONPATH=. uv run --project backend python backend/agents/dev/tests/stress_matrix.py --specs design/poc_skeletons/stress --out /tmp/stress_uiux`
  - 空資料／30 筆資料：加 `--quick --data empty` 或 `--quick --data many`；快速集（約 2～4 分鐘）：加 `--quick`。
- pytest 內有快速集（`test_stress_detector.QuickMatrix`）和偵測器的正反向對照測試：每一種放寬（捲動容器內的文字、浮動輸入列、省略號）都有「同類真缺陷仍抓得到」的案例。偵測器變鬆時，要同時補對照。
- 偵測器看不到的：兩片圖表顏色太像、文案語意、實機的字型差異、真正的瀏覽器語音。
- 同頁一支麥克風：`useMicSlot`（`lib/ui.jsx`）依優先序 chat_home > voice_input > ai_result 只畫一個；被隱藏的那個說的話走原本的 `poc:chat-input` 交給可見的對話。

## 文字對比自動調整
風格 token 不會被改（theme.css 照寫，#1 驗收要比對）。build 時 `codegen.contrast_css` 檢查「文字用途」：primary 當文字、muted、success、danger（對 bg 與 surface），以及主色按鈕上的字。**只有不到 4.5 才動**，且往黑或白移動「最小」的一步到剛好 4.5（二分搜尋），輸出成 `.text-primary{color:…!important}` 等覆寫放在 theme.css；通過的組合完全不動。pen.dev 三組（clean／young／warm）全部本來就過，所以不會被改色。調整了哪些 token 寫進 build_log（`風格色票…`），不進使用者看到的已知限制，供 UIUX 回頭從 token 源頭修。

## 誠實檢查（task=fix 的補丁）
LLM 修正（task=fix）產出的檔案會先過 `fixer.check_honest`，任何一個檔案違規就整份補丁拒收（記進 `poc_meta.json` 的 `fix_rejections`，`kind: "honesty"`，並把原因回給模型重試）：
- 宣稱 POC 沒有的能力：聯網、爬取／爬蟲、即時／自動更新、「自動從…取得／帶入」、「從衛福部／資料庫／官方網站取得」。同一行寫明「示範／模擬／假資料」時放行。
- 寫死醫療建議：禁忌、交互作用、藥物衝突、「避免…同時服用／食用」、「增加出血風險」「降低藥效」、劑量數字。不可用「示範」標籤豁免。
- 做不到的需求：`fix_summary` 以「沒做到：…，原因：…」開頭，`known_limitations` 寫「使用者要求的功能 POC 做不到，沒有做到：…」，`vocabulary_gaps` 多一筆 `kind:"capability"`（試用卡的「尚未實作」會列出），不會再出現「滿足使用者回饋」。
- **已知漏洞**：這是關鍵字和句型規則，不是語意判斷。換個說法（「同步最新資訊」「由系統彙整官方資料」）、英文以外的說法、圖片裡的字、組字拼出來的句子、寫在 JSON 資料檔以外的檔案都可能漏過；醫療規則也可能誤擋一般說明。它擋的是「最常見的偽裝」，不能取代人看過。
- 只管 fix 補丁；build 時由 spec 產生的文案不在這裡檢查（由 #2 負責）。

## 動態句語音（POST /_tts）

預錄只能涵蓋 build 時就知道的句子。執行期才組出來的句子（chat_home 的確認句、ai_result 的即時回覆…）由**預覽伺服器**現場合成：

`POST /_tts  {"text": "<=300 字", "lang": "zh"|"nan"}` → `200 audio/wav`；引擎沒裝／失敗／逾時 `200 application/json {"ok": false, "fallback": "browser"|"none", "why": ...}`（刻意不用 503：瀏覽器會把失敗的請求記成 console 錯誤，驗收會當成缺陷；頁面用 Content-Type 分辨）；格式不對 `400`。

- 國語＝Breeze2-VITS，台語＝Guā-hâng（和預錄同一組引擎，只支援 `TTS_NAN_ENGINE` 未設或 `guahang`）。台語句先過 `backend/agents/common/taigi.py::prepare`（時間寫成漢字讀法等），`as_is`（照原字唸的專有名詞）放在回應標頭 `X-Tts-As-Is`。
- 每個語言一個**暖機程序**（`tts_tools/*_cli.py --serve`，模型只載入一次，JSON 行協定），第一次請求才啟動，閒置 `TTS_IDLE_SECONDS`（預設 900）後結束以釋放記憶體；請求逾時（`TTS_REQUEST_TIMEOUT`，預設 40 秒）會砍掉卡住的程序，下一句重新啟動。同時只合成一句（排隊）。
- 快取：`<versions>/.tts-cache/<sha256(text|lang|engine)>.wav`（在版本目錄外、被 git 忽略；`engine` 含版本與尾端靜音設定，換引擎或設定不會用到舊檔）。音量和尾端 300 ms 靜音處理同預錄。
- 前端：`ttsUrl()` 先找預錄檔（manifest），沒有才呼叫 `/_tts`（成功的結果記在記憶體）。JSON 回覆（fallback）、網路錯誤、或離線 ZIP（沒有這個端點）→ 照原本的做法：國語用瀏覽器語音，台語改念國語並顯示「台語語音尚未支援，先用國語念」。頁面 CSP 為此加了 `media-src 'self' blob:`。
- 引擎沒裝、`TTS_ENGINE=browser`、測試環境（conftest 已設定）一律回 fallback，不會啟動任何程序。
- **暖機**：有開 `lang_switch` 的 POC 載入頁面（以及切換語言）時，頁面會在背景送一次 `POST /_tts {"warm": "zh"|"nan"}`：伺服器立刻回 `{ok:true, warming}`，同時在背景載入該語言的引擎，不發聲、不寫快取；引擎沒裝則回 fallback JSON。沒開 `lang_switch` 的 POC 完全不暖機。第一句台語實測約 4～5 秒（載入模型），暖機後每句不到 0.3 秒。
- **唸出來的確認句**：畫面上保留「藥名＝降血壓藥」，送給語音的是「藥名是降血壓藥」（`＝` 一律改念「是」）。
- **build 時間**：`poc_meta.json` 的 `speech.seconds` 記錄預錄（國語＋台語）總耗時，方便估算雙語預錄多花多少時間。

## chat_home（AI 對話首頁）

可取代 POC 首頁的對話式元件（置中問候、大輸入框、＋、🎤、語音對話鈕）。使用者打字或說話，**用固定規則（`template/src/lib/extract.js`，不用模型、不連網）**抓出時間／數字／日期／選項關鍵字／自由文字，填進表單欄位並回一句確認。

`{type:"chat_home", greeting?, greeting_nan?, placeholder?, samples?:[句], samples_nan?, sample_text?(模擬麥克風時「聽到」的句子，預設 samples[0]), fields?:[{id|name, label?, type?, options?, unit?(number 的單位，如「顆」), synonyms?:{選項:[同義詞]}, values?:[文字欄位已知值], required?}], form_route?, collection?, confirm?:{zh,nan}, missing?:{zh,nan}, voice?:false, speak?:false}`

- 欄位預設從「同頁的 form」推（沒有就找 `form_route`／`collection` 對應頁，再不然第一個 form）；`fields` 只需補充或覆蓋。文字欄位的 `values` 自動取自 data_model 的資料。
- 規則：時間（早上八點、下午3點半、8:30、凌晨12點）、日期（今天／明天／後天、週三、下週五、12月25日、12/25）、選項（選項字面、`synonyms`、「每天」→每日一次、「一天兩次」→每日兩次）、數字（有 `unit` 就抓該單位前的數字）、電話／信箱、「藥名是X」、其餘去掉贅詞後的文字。每週一這類頻率不會當日期。
- 確認句：「已幫你填好：藥名＝降血壓藥、時間＝08:00」；必填欄位沒抓到會加「還差：…」；完全沒抓到：「我沒有從這句話抓到可以填的欄位…」。`confirm`／`missing` 可用 `{欄位id}`／`{label}` 範本覆蓋。
- 表單在同頁：直接填入（`data-ai-filled="true"`、短暫外框）；表單在別頁：出現「打開表單確認」鈕，以 `?name=值` 帶過去（FormView 會預填）。
- 麥克風沿用 voice_input 的辨識／模擬機制（模擬時會標示「模擬模式」）；「語音對話」鈕＝聽一句、填欄位、把回覆唸出來（單輪）。
- testid（巡檢用）：`chat-home`、`chat-input`（textarea）、`chat-send`、`chat-msg-user`／`chat-msg-ai`、`chat-filled`／`chat-filled-<欄位id>`、`chat-plus`、`chat-samples`、`chat-mic`、`chat-voice-call`、`chat-open-form`；被填的表單欄位 `form [name=<id>]`。

## AI 對話（ai_result 升級）與一鍵動作（action_button）

`ai_result` 新增選用鍵（舊規格行為不變，除了「輸入是空的」不再報錯，見下）：
- `voice: true | {label?(預設「按住說話」), sample_text?, lang?, auto_send?(true＝辨識完直接送出並顯示回覆，預設 false＝只填入輸入框，再按送出)}`：輸入框旁出現麥克風（按鈕名稱＝label，`ai-voice-btn`），辨識結果直接填進 `textarea[name=ai_input]`；真辨識／模擬的判斷與 `voice_input` 共用 `useRecognizer`（automation、沒權限、沒麥克風→模擬並標示「模擬模式」）。
- `speak: true | {replay_label?(預設「重新播放」), stop_label?(預設「停止」), lang?}`：回覆出現時用 `speechSynthesis`（zh-TW，免費、不呼叫模型）念出；「重新播放」`ai-replay`、「停止」`ai-stop`；狀態文字 `ai-speak-status`：「🔊 正在朗讀…」「朗讀完成」「已停止朗讀」，環境沒有聲音輸出時「這個環境沒有聲音輸出，已顯示文字回覆」，瀏覽器不支援時「這個瀏覽器不支援語音朗讀，請直接閱讀文字回覆」。念過的文字記在 `window.__spoken`，回覆框有 `data-spoken`；截圖工具每步結果的 `spoken` 欄位就是念過的文字清單（含 iframe）。
- `mode: "chat"`（或 `chat: true`）：保留對話紀錄（你說的 `ai-me`、AI 回的 `ai-reply`，AI 標「AI（模擬）」），送出後輸入框清空；`replies`／`default_reply`／`samples` 用法不變（依最新一句挑回覆）；`save_to` 存最後一組。
- 輸入框是空的就按按鈕：不擋，自動使用第一段 `samples`（沒有就用 `default_reply`），並顯示「輸入是空的，已使用示範內容」（`ai-demo-note`）。`initial`（預填輸入）仍可用。
`action_button`：`{type:"action_button", label, create:{collection, values:{欄位:值}}, success_text?, success_to?, variant?}`，一鍵新增一筆（`values` 可用 `{now}`→HH:MM、`{today}`→YYYY-MM-DD）並顯示 `success_text`（`action-status`＋toast），不需要表單；按鈕名稱＝label，testid `action-btn`。
`voice_input` 可填入的欄位含 text／search／tel／email／url／number 與 textarea；同一頁有 2 個以上不同 target 的麥克風時，各自只填自己的 target（不跟「最後點的欄位」）。
巡檢：歷史返回鍵（無 `to`）會先從首頁進入該頁再測，不再被判 dead_link。

**麥克風手勢（voice_input、ai_result 的 voice）**：真辨識模式支援兩種操作——按住說話、放開就結束；或點一下開始、再點一下結束（鍵盤 Enter／Space 也是點一下切換）。畫面上有說明文字（`voice-hint`／`ai-voice-hint`），聆聽中按鈕有 `data-listening="true"` 與外框。模擬模式（自動化、沒權限、沒麥克風）則是點一下就填入示範文字。截圖工具新增 `hold` 動作（按住 value 毫秒再放開）。

**fixer 文案護欄**：fix patch 驗證時，規格給的文案（元件的 label／sample_text／success_text／標題等、頁面名稱與說明）與驗收報告裡「」引號內的字串，凡在修正前的原始碼中以「完整字串」出現（字串字面值或 JSX 文字），修正後該檔案不得刪除或改寫（搬到別的檔案可以；加行為如 onClick 不受影響）。違反就整個 patch 被拒、還原，原因（哪個字串、原本在哪個檔案）回饋給下一次嘗試，並記在 `poc_meta.json` 的 `fix_rejections` 與 `fix_attempts`。

**朗讀（ai_result 的 speak）**：優先播放預先合成的音檔——`window.__ttsManifest[回覆全文] = 音檔網址`，或 index.html 內 `<meta name="tts-manifest" content="assets/tts/manifest.json">` 指向的 `{全文: 網址}` JSON（build 時由合成步驟產生；沒宣告就不探測）。沒有音檔才用 speechSynthesis：等 `voiceschanged`（最多 1.5 秒）後明確挑聲音，優先 zh-TW，其次其他 zh-*，並設定 `utterance.voice`、`lang`、`rate=0.9`；找不到中文聲音就顯示「這台裝置沒有中文語音，無法朗讀，請直接閱讀文字回覆」，不用英文聲音念中文。「重新播放／停止／正在朗讀…」兩種模式都有，`window.__spoken` 照舊記錄。自動化瀏覽器（webdriver）不檢查聲音，維持原本行為。
**標籤膠囊**：陣列欄位（tags）在卡片、列表、詳情一律用圓角外框、有間距、套主題色的膠囊逐個顯示（`testid=chip`），樣式與 tag_editor 一致；非陣列欄位不變。

## 預錄語音（ai_result 的 speak）

dev build 時，會把規格裡 `ai_result`（有 `speak`）的所有回覆（`replies[].text` 與 `default_reply`）預先合成成繁體中文 WAV，放進 POC 的 `assets/tts/<sha1>.wav`，並產生 `assets/tts/manifest.json`（`{回覆全文: 相對網址}`）與 index.html 的 `<meta name="tts-manifest">`；POC 朗讀時優先播這些音檔，沒有才用瀏覽器語音（見上方「朗讀」）。合成結果記在 `poc_meta.json` 的 `speech`（`requested/synthesized/skipped/note`）與 `known_limitations`。

- **模型**：MediaTek-Research/Breeze2-VITS-onnx（由 BreezyVoice 蒸餾的輕量繁中 TTS，sherpa-onnx、純 CPU，每句約 0.5～3 秒）。**模型卡沒有明載授權**（同系列 BreezyVoice 為 Apache-2.0），**僅供 Demo 使用**，對外發佈前請向 MediaTek 確認。
- **安裝（一個指令）**：`bash poc-runtime/scripts/install_tts.sh`——建獨立 venv、安裝 sherpa-onnx、從 Hugging Face 下載模型（約 150MB），全部放在 `poc-runtime/.deps/tts/`（已 gitignore）；不碰後端依賴。驗證：`cd poc-runtime && python -m pocrt.tts --check`。
- **設定（都可省略，預設自動偵測）**：`TTS_ENGINE=browser` 停用預錄語音；`TTS_PYTHON`、`TTS_MODEL_DIR`、`TTS_CACHE_DIR`、`TTS_THREADS`（預設 4）。偵測順序：`poc-runtime/.deps/tts/…`，其次 repo 根目錄 `tts/vits-venv`、`tts/breeze2-vits`。
- **永遠不讓 build 失敗**：沒安裝、停用、合成失敗、超過總時限（60 秒）都只是略過——該則回覆退回瀏覽器朗讀，並在 `known_limitations` 說明；超時只使用已合成好的部分。
- **文字前處理**（`pocrt/tts_text.py`）：數字、日期（2027/1/10）、時間（3:05、3點）、百分比、金額（NT$1,250、100元）、小數、電話號碼轉成中文讀法；音量統一正規化（模型原始輸出很小聲，峰值 0.9）；以朗讀文字的 SHA1 快取在 `.deps/tts/cache`，同一句不重複合成。
- **英文字母念不出來**（詞典只有中文字，會被直接丟掉）：含英文字母的回覆**整則**不預錄、改用瀏覽器朗讀，避免念出斷掉的句子。所以 AI 回覆範例請避免英文。
- 測試一律用假合成器（`tests/test_tts.py`），不跑真模型；dev 測試目錄的 `conftest.py` 預設 `TTS_ENGINE=browser`。

## 國語／台語（navbar `lang_switch`）

任何一頁的 `navbar` 元件寫 `lang_switch: true`，整個 POC 就啟用語言功能（沒寫就完全沒有，現有規格不受影響）：
- 第一次打開先顯示選擇頁（`lang-gate`，按鈕 `lang-option-zh`「國語」、`lang-option-nan`「台語」），選了才進首頁；之後 navbar 右側常駐切換（`lang-switch`，按鈕 `lang-switch-zh`／`lang-switch-nan`，`aria-pressed`）。選擇存在 `localStorage['poc.lang']`（`zh`｜`nan`；iframe 沙箱不給 localStorage 時退回記憶體，重新整理會重選）。
- 文案各語言一份：`ai_result` 的 `replies[].text_nan`、`default_reply_nan`；沒寫就退回 `text`／`default_reply`。其他元件的靜態文案這版不分語言。
- **台語目前沒有語音引擎，所以誠實處理**：朗讀仍念「國語版」`text`（畫面顯示台語字，並標示「台語語音尚未支援，先用國語念」，`ai-nan-notice`）；麥克風說明加上「台語語音辨識尚未支援，請用國語說或直接打字」。預錄音檔因此只需合成國語那份。等有台語引擎再補每種語言各一份。
- `speak.auto`：預設 true＝回覆一出現就自動念（有預錄音檔先播）；`speak:{auto:false}` 只在按「重新播放」時才念。念的期間保留「重新播放」「停止」。預覽 iframe 要有 `allow="autoplay"`（Dev A）；ZIP 版直接開檔不受影響。
- **自動化**：`run_steps`／`audit_poc` 預設用 init script 把 `poc.lang` 設成 `zh`，所以驗收計畫看不到選擇頁。要測選擇頁本身時傳 `default_lang=None`（shot.mjs／audit.mjs 的 `no_default_lang`），這時第一次進入會出現 `lang-gate`。

### 台語預錄語音（預設：外行 Guā-hâng）

選台語時，`ai_result` 的台語回覆（`replies[].text_nan`、`default_reply_nan`）若有預錄音檔就播，狀態顯示「🔊 正在朗讀…（台語語音）」，不再顯示「先用國語念」；沒有音檔（沒安裝、用字不道地、超過時限、引擎失敗）才維持誠實提示，改念國語。

- **流程**：dev build 時對每則 `text_nan`：①道地檢查（`backend/agents/common/taigi.py` 的轉換模組，在有 taibun 的 TTS venv 內執行）：轉換後仍有漢字或華語用字（`leftover` 非空）→ **不預錄**，記進 `known_limitations` 與 `poc_meta.json` 的 `speech.nan.skipped`；②通過的把 **台語漢字原文**交給引擎合成（外行有自己的前端，不用 POJ）；③音量正規化到峰值 0.9，存成 `assets/tts/nan-guahang-<key>.wav`。快取鍵＝`cache_key(text_nan, "guahang", "<鎖定 commit>:learned:seed1")`（AI 工程師的函式：NFC、合併空白、含引擎與版本），外行每句固定亂數種子，同一句每次輸出相同。總時限與國語共用 60 秒；一個程序只載入一次模型（約 4 秒），之後每句約 0.2 秒。
- **manifest**：`assets/tts/manifest.json` 依語言分開：`{"zh": {國語全文: 網址}, "nan": {台語漢字全文: 網址}}`（舊的單層格式 runtime 仍讀得懂）。
- **安裝**：`bash poc-runtime/scripts/install_tts.sh`：①`.deps/tts/venv`（sherpa-onnx、taibun、huggingface_hub）＋國語模型；②`.deps/tts/guahang-venv`（鎖定版本 torch 2.11.0 CPU、numpy、soundfile、numba、safetensors）；③從 Hugging Face `Ryanjelly/gua-hang-taigi-tts` **鎖定 commit `c436620d4d06566b3d2cbef76ea152906dc3f34c`** 只下載需要的 30 個檔案（不含用不到的 c1 權重、範例、圖片，約 145MB），**逐檔核對 `scripts/guahang.lock.json` 裡的 sha256**，不符就中止。程式與模型都不放進 repo。已有 venv 時用 `TTS_GUAHANG_PYTHON=/path/to/python` 指過去就不會重裝 torch。**MMS 是選用**：預設不下載，`TTS_NAN_ENGINE=mms bash …/install_tts.sh` 才會裝（CC BY-NC 的模型不進預設流程）。更新外行版本前要重新審閱程式碼並更新 lock 檔與 `GUAHANG_VERSION`。
- **選引擎**（環境變數，可省略）：`TTS_NAN_ENGINE=guahang｜mms｜cmd｜none`；沒設＝依序用「外行（有裝才用）→ MMS（有裝才用）→ 都沒有就維持誠實提示、念國語」。其他：`TTS_GUAHANG_PYTHON`、`TTS_GUAHANG_DIR`、`TTS_NAN_CONVERTER`、`TTS_PYTHON`、`TTS_CACHE_DIR`、`TTS_THREADS`。`TTS_ENGINE=browser` 停用所有預錄語音。
- **引擎介面**（`pocrt/tts.py`，可插拔）：`name`、`plan(items, deadline) -> {id: {"key", "skip"}}`（快取鍵或略過原因）、`synthesize([(快取檔名, text_nan)], out_dir, deadline) -> {名稱: None | 錯誤}`；快取檔名含引擎名稱（`nan-<engine>-<key>.wav`），換引擎不會用到舊檔。`cmd`＝`TTS_NAN_CMD="<指令> {out}"`（shell 引號規則，路徑有空白要加引號；stdin 給 `[{"id","text"}]`，寫 `{out}/<id>.wav` 並輸出 `{"id","ok"}` 行）。外行／MMS 的 CLI 在 `tts_tools/guahang_cli.py`、`vits_cli.py`，同一套 JSON-lines 協定。
- 測試一律用假引擎（含用一個假的 `gua_hang_tts` 套件走完 `guahang_cli.py` 的完整流程），不跑真模型。

### 台語朗讀：出處與授權
- 台語語音（預設）：外行 Guā-hâng TTS（作者 Ryan Jelinek；Hugging Face：Ryanjelly/gua-hang-taigi-tts，固定使用 commit c436620d4d06566b3d2cbef76ea152906dc3f34c）。由 `poc-runtime/scripts/install_tts.sh` 下載，不放在 repo 裡。
  - 模型權重 CC BY-SA 4.0，程式 MIT。模型架構改寫自 Matcha-TTS（MIT）和 Vocos（charactr/vocos-mel-24khz，MIT）。
  - 聲音來源：台灣媠聲 Suí-siann Dataset 0.2.1（意傳科技；王秀容錄音），音檔授權 CC BY-SA 4.0，逐字稿只限語音合成用途。
  - 讀音資料：教育部《臺灣台語常用詞辭典》（CC BY-ND 3.0 TW，原檔不修改）、台華線頂對照典（CC BY-SA 4.0）、iTaigi（CC0）、Mozilla Common Voice 台語句子（CC0）。
- 本 repo 裡的台語預錄音檔（如果有）是用外行產生的，以 CC BY-SA 4.0 釋出。使用或改作時，請標示上面的出處，並用相同授權分享。
- 選用的台語語音（`TTS_NAN_ENGINE=mms`，預設不安裝、不使用）：Meta MMS-TTS 台語（nan）。論文 Pratap et al., 2023, "Scaling Speech Technology to 1,000+ Languages"；ONNX 版由 sherpa-onnx 專案轉換（csukuangfj/vits-mms-nan）。授權 CC BY-NC 4.0，只能非商業使用，用它產生的音檔也只能非商業使用。
- 台語用字檢查和白話字轉換：taibun（MIT，https://github.com/andreihar/taibun），辭典資料來自 ChhoeTaigi 找台語。數字念法、破音字修正和道地檢查是本專案自己的規則（backend/agents/common/taigi.py）。
- 國語語音：MediaTek Breeze2-VITS-onnx（模型卡未明載授權，同系列 Apache-2.0，僅供 Demo）。

**錄音結尾靜音**：每個預錄檔（國語、台語）在音量正規化**之後**補 300 毫秒靜音（`TAIL_PAD_MS`），避免最後一個字聽起來被切掉。補靜音的設定包含在快取鍵裡（國語鍵加 `pad300`、外行版本字串 `…:seed1:pad300`），所以舊的、沒補靜音的快取不會再被用到。

## AI 查詢填數字欄

`ai_lookup` 查到的文字要填進 number 欄時，規則在 `template/src/lib/lookupnum.js`（純函式 `numbersIn`）：

- 只有一個不重複的數字：自動填入。
- 有多個不同的數字：不自動挑，列出候選讓使用者點。範圍（150–165）算 2 個。
- 沒有數字：不填，照實寫「查到的資料沒有數字」。
- 「每 100 克」「/100g」「per 100g」是基準，不當候選，填入時註明在旁邊。年份、日期、電話不算數字。

**已知限制**：這是規則比對，不是語意判斷。例如「每天 3 次」的 3 還是會當成候選。原文和來源連結一直列在旁邊，使用者看得到。

## 沿用修正、表單到列表、功能矩陣

- **規格改了不再整份丟掉修正**：`agent.build_poc` 把 codegen 每個檔案產出的原始碼 hash 存在 `poc_meta.json` 的 `gen_sha`。規格改動後，產出原始碼逐字相同的檔案沿用上一版（含 LLM 修正），只重產真的有變的檔案；沿用後 build 失敗就整份重產並記錄。「沒有保留」只列真的丟掉的檔案。
- **表單 → 資料 → 列表**：行事曆檢視會跳到剛新增那筆的日期，沒有日期的列在「還沒排日期」，同月其他紀錄也列出來；`success_to` 寫成 `/x/1` 且 1 是同集合的範例資料時，送出後改去看剛新增的那筆。
- **衍生欄位**（card_grid / list 的 `meta` 項目）：`{"label":"已報名人數","count_of":{"collection":"registrations","match":{"event_title":"title"}}}` 數另一個集合有幾筆符合；`{"label":"狀態","compare":{"left":{"count_of":{...}},"right":"capacity","if_ge":"額滿","else":"可報名"}}` 比較兩個數字出文字。compact 也顯示所有 meta。
- **功能矩陣**：`stress_matrix.py --functional [--specs DIR] [--quick|--combo a/n/s]`：每個表單填範例值、送出，檢查成功文字和新值有出現在規格列出該集合的每個列表；輸出「總計：…」，K>0 時 exit 1。

## 語音直接存、數字依型別抽取、模擬語音入口（12/21）

使用者實測（語音記帳）：說「幫我填入11月薪水58000」，金額被填成 11，還要自己按「手動新增紀錄」。修的是「類別」，不是這句話：

- **數字欄依型別取數字**（`lib/extract.js`）：
  - 金額欄（單位元／塊／$、或標籤有金額／價／錢／費／薪…）：只拿靠近元、塊、$、NT、花了、買、領、薪水、收入、支出…的數字；沒有這些字時，拿「排除日期、月份、年份、時間、電話、帶數量單位的數字」之後最大的那個。
  - 數量欄（單位顆、個、次、本…，或標籤有數量／次數）：只拿帶這些單位的數字。
  - 月份（11月）、日期、時間、年份、電話一律先拿掉；只有月份時交給日期欄（當年最近的那個月 1 號，畫面上會顯示，使用者可以改）。
  - 緊貼數字的名詞（薪水、收入、金額…）留在項目名稱裡，只吃數字。
  - 欄位可寫 `default`：`"today"`、`"now"` 或字面值；順序是「講到的 ＞ derive ＞ default」，畫面上標成預設。
- **語音／對話講完直接存**（`chat_home`、有 `fields` 的 `voice_input`）：必填欄位都抽到（含 derive、default）就直接存進集合，顯示「已記下 ✓」，5 秒內有「復原」鈕，列表馬上出現。缺欄位時只問缺的那幾個，下一句只拿來補缺的欄位（單一缺的文字欄收整句）。`auto_save:false` 可關掉；表單需要 `?ref=`（針對別筆資料的表單）不會自動存。只有 `target`、沒有 `fields` 的單欄 `voice_input` 不會自動存。手動表單照舊（「手動填寫」）。含「手動」的歡迎詞會換成「直接說或打字，講完就會幫你記下來」；歡迎詞沒有「記下來」時模板會加一行「直接講就會記下來」（台語「記起來」）。
- **模擬語音入口（驗收用）**：`window.__i2pSimulateSpeech(text)`，走跟真辨識完成同一段程式（抽取 → 自動存）。只有頁面有顯示中的語音元件時才存在；回傳 true＝有元件收下。網址也可以帶 `?speech=…`（載入後自動送一次）。測試跑道（`pocrt.screenshot.run_steps`／`shot.mjs`）有 `{"action":"speak","value":"…"}` 步驟，後面接 `wait 800`（`assert_text` 不會重試）。找不到入口：「頁面沒有模擬語音入口（window.__i2pSimulateSpeech）」。
- 麥克風按鈕的 `aria-label` 以「麥克風」開頭（chat：「麥克風」；voice_input：「麥克風 按住說話」）。
- **自動化時手動表單抽屜不再蓋住整頁**：自動展開的抽屜改成頁尾的一般區塊、沒有暗色遮罩（真人手動打開仍是浮動抽屜）。之前自動展開的抽屜加遮罩會讓麥克風、送出、導覽的 click 全部逾時。
- 朗讀留下持久標記 `html[data-spoke-count]`（朗讀次數），測試不要再依賴短暫的「🔊 正在朗讀…」狀態（CI 沒有聲音輸出時會變成別的字）。
- 功能矩陣多一項「語音入口自動存」：每個會自動存的語音頁，講一句包含所有必填欄位的話，要出現「已記下 ✓」且新值出現在該集合的每個列表。

已知限制：沒測真麥克風與真實語音辨識（辨識文字可能有錯，所以才有「復原」）；「月份交給日期欄」取當年最近那個月的 1 號是推測，會顯示出來讓使用者改。

## 語音與對話先請 AI 理解，再填欄位（12/21）

- **流程**：`lib/aifill.js` 的 `understand()` 先 `POST /_fill`（同源，預覽伺服器 `pocrt/fillproxy.py` 轉給後端 `POST /api/poc/fill`，並依 Referer 補 `project_id`），最多等 8 秒，畫面顯示「AI 理解中…」。回應 `source:"ai"` 就**只用 AI 的值**（不和規則混合）；連不上、逾時、非 200、格式不對、`source:"off"`，或直接開 dist 檔（`file:`），才改用 `extract.js` 的規則。
- **填完**：必填齊了就自動存（「已記下 ✓」，5 秒內可復原）；缺必填欄位時用「我聽到：「…」。還差：…」開頭，只問缺的；AI 回 `records`（≥2 筆、每筆必填齊，最多 6 筆）且表單是新增清單型時一次存多筆，一個「復原」全部撤回；什麼都沒抓到時不開空白表單，說出聽到了什麼並問第一個必填欄位。
- **守門**：AI 回的值只收欄位表裡有的 id；選項要在 options 內、日期 `YYYY-MM-DD`、時間 `HH:MM`、數字要是數字，不合的整格丟掉；`missing` 由前端自己重算，不信任伺服器。`derive`、`default` 照規則路徑同一順序。
- **畫面誠實**：輸入框下方的說明會依「最近一句是誰理解的」顯示（AI／固定規則），不再寫死「不是 AI 模型」。
- **測試不花額度**：自動化瀏覽器（`navigator.webdriver`）預設不呼叫 `/_fill`，只有頁面設 `window.__I2P_FILL__ = true`（測試的 `init_script`）才會；預覽伺服器可用 `PreviewServer(fill_backend=假後端網址)`。`tests/fake_fill_api.py` 是假的 fill API。功能矩陣多一項「AI 填欄位（假 API）」。

## 12/22 模板整類修正：底列不蓋內容、同頁一個輸入框、貼圖、朗讀原因

- **底部固定列**（對話列、分頁列）不得蓋住內容：壓力矩陣的偵測器新增「頁面捲到底，最後一個內容在固定列上方」，並多掃一輪「真人瀏覽器」（`navigator.webdriver=false`，不走自動化的捷徑）；視窗 390×844／1280×800／1900×720。
- **同頁只有一個輸入框**：頁面有 `chat_home` 時，`ai_result`（chat 模式）不畫輸入卡和麥克風；抓不到欄位的句子交給它，回覆（含朗讀、「存起來」）顯示在對話裡。
- **送出後的回饋**：使用者的話是主色底氣泡；範例句 chip 點了是選取狀態（`aria-pressed`）。
- **朗讀**：長回覆依句尾分段（每段 ≤110 字）各自送 `/_tts`，依序播放；退回瀏覽器語音時狀態列寫「這次沒用聯發科語音：原因」。`html[data-tts-pieces]` 是自動化用的痕跡。
- **貼圖給 AI 看**（`lib/imgattach.js`、`lib/chat.jsx`）：Ctrl/Cmd+V、拖曳、＋裡選圖三條路；縮圖可按 ✕ 拿掉；瀏覽器先縮到長邊 ≤1280、轉 JPEG、≤1 MB；圖只在記憶體裡，不存 localStorage、不進 POC 資料。送出時隨 `/_fill` 的 `image`（data URL）一起走，`fillproxy.py` 原樣轉給後端，413/422 的白話 `detail` 直接顯示。AI 不能用時明講「這次沒辦法看圖（原因）」並保留圖和文字；看了但沒內容說「看不出可以填的內容」。測試用 `paste_image`／`drop_image` 動作（`screenshot/shot.mjs`）。

## 12/23 匯出：單檔 HTML 與 Figma SVG（`pocrt/export.py`）

- `build_html(store, project_id, version) -> bytes`：把 dist 的 JS／CSS／圖片／字型全部內嵌成一個 HTML（不裝新套件，自己的內嵌步驟）。雙擊 `file://` 開就能跑（HashRouter、種子資料、store 正常）。原本的 CSP 是 `script-src 'self'`，內嵌後改成只允許那一段 script 的 sha256，其他政策不放寬。程式被拆成多個 chunk 時 raise RuntimeError。
- 離線版沒有後端：AI 填欄位、語音合成都不能用，畫面會明講「離線版不能用 AI 理解這句話」「這個頁面是離線版，沒有語音服務」，不假裝成功。
- `build_figma_svg(...) -> bytes`：用 Playwright 從上面那份單檔 HTML 把每一頁截成 PNG（手機寬度 390px、2 倍解析度，長頁最高 6000px），並排放進一個 SVG（`<image>` base64），每張下面是頁名，頂端寫明「每頁是一張圖，不是可以編輯的圖層」。真正的 .fig 做不到，檔案裡也不會假裝。頁面清單來自該版本的 `App.jsx`（含參數路由，用 mock.json 的第一筆 id 當範例）。
- 找不到專案／版本／建置結果 → `FileNotFoundError`。結果快取在 `<version>/export/`（dist 或 App.jsx 變了就重做；`VersionStore.create` 複製版本時不帶 export）。
- 測試：`backend/agents/dev/tests/test_export.py`（9 條；file:// 切頁、console 無錯誤、SVG 能解析／頁數對／三頁圖不同）。
