# POC 首頁骨架＋風格個性（#2 → #3 合約 v3，UIUX 12/20；Dev B 已同意 v1 鍵名，v2 補上 Dev B 的約定，v3 加頁面副標 copy.subtitle）

PM 12/20：使用者第二次說「POC 的介面還是跟之前一樣，沒有客製化的效果」。原因是 archetype 只改了外框寬度和排列，首頁內容還是
「上面一個對話框，下面同一套 form、卡片、按鈕」；三個風格提案也只差在顏色。
驗收標準：拿 3 個不同點子的真 spec（只重跑 #2 的規則、不呼叫模型），並排截圖要一眼看出是 3 個不同的 App。

分工：
- #2（UIUX）決定「首頁放什麼、放哪裡、哪些收起來」，直接改寫 "/" 頁的元件順序，並在元件上加下面的鍵；資料型元件（kpi、chart）由規則依 data_model 產生。
- #3（Dev B）負責畫：骨架的外觀、抽屜、新元件、個性 token 的 CSS。
- 舊 spec 沒有這些鍵時行為不變。不認得的值退回預設並在 warnings 記一筆（跟 layout 一樣）。

---

## 1. 首頁骨架（只改 "/"；其他頁只套外框）

### 1.1 新的元件鍵

| 鍵 | 放在 | 意思 |
|---|---|---|
| `"placement":"drawer"`＋`"drawer_label":"＋ 記一筆"` | 任何元件（主要是 form） | 平常收起來，只顯示右下角浮動按鈕（FAB，名稱＝drawer_label）；按了從底部滑出抽屜。**元件要一直掛在 DOM 上**（chat_home 要能用 name 填欄位）。chat_home 填了抽屜裡的表單 → 抽屜自動打開，使用者看到填好的欄位再按送出。 |
| `"lead":true` | 首頁第一個主元件 | 骨架的主角：拿掉卡片外框、佔滿寬度、放在 navbar 正下方（每種骨架的畫法見 1.2）。 |
| chat_home `"full":true` | chat_home | 整頁就是對話串：泡泡往上長、輸入框固定在畫面底部（不是卡片中間）；問候語在空對話時置中。 |
| card_grid `"avatar_field"`、`"body_field"`、`"time_field"` | feed 變體 | 頭像（欄位值取第一個字畫圓形頭像；沒寫就用 title 第一個字）、內文、時間（右上角灰字）。 |
| list／card_grid `"date_field"` | calendar 變體 | 指定月曆用哪個日期欄位（沒寫照舊用第一個日期欄位）。 |
| list／card_grid `"place_field"` | map 變體 | 圖釘下方的地點字（沒寫照舊）。 |
| 頁面 `copy.subtitle`（v3，PM 12/20） | 每一頁（不是元件） | 頁面標題下的副標，給使用者看的一句話（≤24 字）。**畫面上不再顯示 `purpose`**（那是給開發者和驗收看的說明，常帶 AC 測試值，例「…支援點擊新增收支1200」）。沒有 copy.subtitle 就不放副標。 |

### 1.2 每種骨架的首頁（#2 依這張表改寫 "/"）

| archetype | 第一屏看到的（lead） | 收進抽屜（placement:drawer） | 往下捲才看到 |
|---|---|---|---|
| catalog（預設） | 原樣不動；首頁沒有清單時，#2 在 hero 後面補 search＋主集合的 card_grid 卡片牆 | — | 其他按鈕 |
| chat_first | chat_home `full:true`（lead；整頁對話串） | 首頁的 form（FAB「手動填寫」） | 最近紀錄 list `variant:"compact"`, `"limit":3`、其他按鈕 |
| dashboard | `kpi`（3～4 張數字卡）→ `chart`（1～2 張）→ threshold_alert | 首頁的 form（FAB「＋ {submit_label}」） | 最近紀錄 list `compact`、`limit:5`、其他按鈕 |
| feed | 主集合 card_grid `variant:"feed"`（lead；有頭像的貼文串） | 首頁的 form（FAB「＋ 發佈」或 submit_label） | search／filter 移到貼文串上方的一行、其他按鈕 |
| calendar | search／filter 一行 → 主集合 list `variant:"calendar"`＋`date_field`（lead；一進來就是月曆格，點日期看當天）；資料沒有日期 → `timeline` | 首頁的 form（FAB「＋ 新增」） | 其他按鈕 |
| map_list | search／filter 一行 → 主集合 `variant:"map"`＋`place_field`（lead；上半是示意地圖、下半清單） | 首頁的 form | 其他按鈕 |
| wizard | 主要 form `variant:"stepped"`（lead；整頁就是步驟） | — | 我的紀錄 list `compact`、其他按鈕 |

- 主集合＝首頁第一個 card_grid／list 的 collection；首頁沒有就用 data_model 筆數最多的集合（#2 會把它的 card_grid／list 搬到首頁）。
- dashboard／feed／calendar／map_list 的主角已經佔滿首頁：#2 拿掉 hero（hero 的按鈕若連到 nav 沒有的頁，改成一般按鈕留下）、
  拿掉連到 nav 已有頁面的按鈕、拿掉變空的小標題。驗收條件「」引用到的字（兩字以上、不是純數字）所在的元件一律保留。
- chat_first：同頁的 AI 對話（ai_result chat）緊接在 chat_home 後面（接 chat_home 抓不到欄位的話）。
- 表單的小標題跟著收進抽屜（放到 form 的 `section`），畫面上不留空標題。
- 驗收要直接操作的表單（AC 寫了它的送出鍵，或「輸入／填寫／選擇」＋它的欄位名，且不是用說的、講的不是別頁）留在主角下面，不收。
- 抽屜（Dev B 12/20 確認）：一直掛在 DOM（`hidden` 收起），chat_home 依 name 填值照樣有效、填完自動打開。
  自動化執行（navigator.webdriver）時抽屜預設打開，讓驗收的「新增一筆」流程能直接填欄位；截圖要看收起的樣子，網址加 `?drawer=closed`。
  使用者的真瀏覽器預設收起。spec 有 `placement`／`lead` 時，Dev B 原本 feed／calendar 的自動收表單（composer）停用，只留給舊 spec。
- chat_home `full:true`（Dev B 確認）：元件順序完全照 spec，不重排；全頁對話串、輸入框固定底部，後面的元件在對話串下面往下捲，底部留白不被輸入列蓋住。
- `limit`（list／card_grid 取前 N 筆）、`lead:true`（拿掉卡片外框、佔滿寬）由 Dev B 實作。

### 1.3 新元件（資料型，#2 依假資料自動產生）

**kpi**（一排數字卡）
```json
{"type":"kpi","items":[
  {"label":"本月支出","collection":"records","agg":"sum","field":"amount","where":{"type":"支出"},"prefix":"NT$ ","tone":"danger"},
  {"label":"本月收入","collection":"records","agg":"sum","field":"amount","where":{"type":"收入"},"prefix":"NT$ ","tone":"success"},
  {"label":"結餘","collection":"records","agg":"net","field":"amount","by":"type","plus":["收入"],"minus":["支出"],"prefix":"NT$ "},
  {"label":"筆數","collection":"records","agg":"count"}]}
```
- agg：`count`｜`sum`｜`avg`｜`net`（by 欄位值在 plus 的加、在 minus 的減；不在 plus／minus 的列忽略）。where 只做相等比對（AND），跟 threshold_alert 一樣。
- 依資料即時重算，數字帶千分位；`prefix` 原樣顯示（含空格）；tone 同 tone 白名單。
- **`label` 一定要給**（Dev B 不顯示欄位英文名）。數字欄的值是字串數字（"500"）也算，#2 照樣產 sum。

**chart**（圖表，不用外部套件也可以：SVG 長條／甜甜圈）
```json
{"type":"chart","kind":"donut","title":"各類別支出","collection":"records","group_by":"category","agg":"sum","field":"amount","where":{"type":"支出"}}
{"type":"chart","kind":"bar","title":"每日支出","collection":"records","group_by":"date","agg":"sum","field":"amount","where":{"type":"支出"}}
```
- kind：`donut`｜`bar`｜`line`。group_by 是日期（ISO 字串）時依日期排序（bar／line 最多 14 根）；其他欄位依值分組（donut 最多 8 塊，其餘併「其他」）。
- **`title` 一定要給**。
- agg 同 kpi（沒有 field 就 count）。顏色用主題的 primary／accent／success／danger 輪流。

產生規則（#2）：
1. 主集合有「正負兩類」欄位（收入／支出、完成／未完成）和金額欄 → kpi：負的合計、正的合計、net、筆數；chart：依類別的甜甜圈（只算負的）＋依日期的長條。
2. 只有金額欄 → kpi：合計、平均、筆數；chart：依類別（2～8 種值的短字串欄）甜甜圈＋有日期欄就加依日期長條。
3. 沒有數字欄 → kpi：筆數＋每個狀態值的筆數（最多 3 個）；chart：依 select 欄的筆數甜甜圈。

---

## 2. 風格個性 token（第 8 步的三個提案不能只差顏色）

放在 `chosen_style.tokens`／`style_options[].tokens`，鍵名用 codegen 現有的 `PERSONALITY`，**只新增 `header:"centered"`**：

| 鍵 | 值 | 現況 |
|---|---|---|
| `font`／`font_heading` | 字型堆疊（見下） | 已有 |
| `font_weight_heading` | 100～900 | 已有 |
| `radius`（卡片）＋`button_shape` | px；`rounded`｜`pill`｜`square` | 已有 |
| `card_style` | `outline`｜`flat`｜`raised`｜`bold` | 已有 |
| `shadow` | CSS box-shadow 或 `none` | 已有 |
| `density` | `compact`｜`cozy`｜`roomy` | 已有 |
| `header` | `bar`｜`solid`｜`glass`｜`minimal`｜**`centered`（新）** | 新增 centered：頁首透明、App 名稱置中放大（約 1.5 倍、用 font_heading），連結排在名稱下一行 |

字型堆疊（這台 Mac 都有，其他電腦退回 Noto／系統字）：
- 黑體 `'PingFang TC','Noto Sans TC','Microsoft JhengHei',system-ui,sans-serif`
- 圓體 `'Yuanti TC','Yuppy TC','PingFang TC','Noto Sans TC',sans-serif`
- 明體 `'Songti TC','Noto Serif TC','PMingLiU',serif`

**顏色（PM 12/20 第二輪）**：一般三套也用 pen.dev 第 8 步的三組色系，色碼跟長輩三套一樣：清爽專業＝B 青綠 #0E7D7F、
young（改名「夜色活力」）＝C 深色底＋亮黃 #FFD23F、warm（改名「暖陽生活」）＝A 暖橘 #B65314；字級一般 15～16px（`font_size`）。id 不變。

三個提案（每兩個之間至少 5 項不同；測試鎖住「至少 4 項」）：

| | 清爽專業 clean | 夜色活力 young | 暖陽生活 warm |
|---|---|---|---|
| 字型（標題／內文） | 黑體／黑體，600 | 圓體／黑體，800 | 明體／黑體，700 |
| 圓角／按鈕 | 6px／`square` | 20px／`pill` | 14px／`rounded` |
| 卡片 | `outline`，`shadow:none` | `raised`（浮起） | `flat`（淡色底、無框） |
| 密度 | `compact` | `cozy` | `roomy` |
| 頁首 | `minimal`（透明、細字） | `solid`（主色實心色條） | `centered`（置中大標） |

長輩三套也拉開（字級照舊 18～24px）：暖陽大字＝圓體 800／pill／flat／roomy／centered；診所清爽＝黑體 700／rounded／outline／cozy／solid；
夜讀高對比＝黑體 900／square／bold／roomy／bar。

#2 的選擇理由（style_notes 與畫面上的推薦理由）會說到個性，不只顏色：例「記帳天天用、數字要一眼看清 → 清爽專業：黑體、細框卡片、
資訊密度高」；「大學生二手書社群 → 活潑年輕：圓體標題、膠囊按鈕、卡片浮起」。

---

### 1.4 頁面副標（v3）

- #2 規則：模型寫的 `copy.subtitle` 要過檢查才留（≤24 字；不含「提供／展示／支援／入口／功能／頁面／使用者…」這類說明字；不含 3 位以上數字或驗收的測試值），
  頁面有 hero 就不放（hero 已經有標題和副標）。dashboard／feed／calendar／map_list 首頁拿掉 hero 時，hero 的副標移成頁面副標。
- 驗收的測試值（AC「輸入「1200」」）不能出現在按鈕、hero 按鈕、說明文字：#2 本地拿掉（「新增收支1200」→「新增收支」；「(說出：降血壓藥和維他命C)」整段拿掉），
  拿不掉的退回給模型重寫。`purpose` 不算畫面上的字（AC 引用的字只寫在 purpose → 會被要求放到看得到的地方）。

### 1.5 按鈕字、查資料、warnings（v4，PM 12/21）

- `search.button_label`、`filter.apply_label`：AC 寫「按「查詢」」「點「套用篩選」」時，#2 把字放在這兩個鍵（Dev B 已實作：按了才套用、顯示「已套用」、Enter 也算按）。
- `lookup_plan`＋`ai_lookup` 元件：點子要 AI 上網查資料時才有（見 backend/agents/uiux/README.md「AI 上網查資料」）。
- `spec.warnings`：#2 自我檢查沒過但照樣交出的問題（「（自我檢查沒過）」）、本地補的（「（本地補救）」）、內部步驟出錯（「（內部檢查）」）。#3 照常 build；試用卡可以列出來。
- 數字不單獨出現：卡片副標／標籤是數字 → 改放 meta 加名稱；dashboard 的 kpi 寫「熱量合計（大卡）」，不寫「合計」。

## 3. 驗收方式

- #2 工具：`backend/.venv/bin/python -m backend.agents.uiux.eval.rerun_specs data/test8.db:prj_e5b6691fd9 … --out design/poc_skeletons/samples`
  拿資料庫裡模型當時輸出的 design_spec＋idea_brief，只重跑 #2 的本地規則（design_problems 修正＋_build_spec），**不呼叫模型**，資料庫唯讀。
- 樣本（`design/poc_skeletons/samples/`，3 個不同點子的真 spec＋1 個 catalog 對照）：

| 檔案 | 點子（來源） | 骨架／導覽 | 推薦風格 | 首頁（* = lead，⇣ = 抽屜） |
|---|---|---|---|---|
| prj_e5b6691fd9 | 聲速記帳（test8.db） | chat_first／top | 清爽專業 | navbar, chat_home*, card_grid（最近 3 筆）, form⇣, search, threshold_alert, button×4 |
| prj_63f96dddcc | 全家記帳本（test8.db） | dashboard／top | 溫暖生活 | navbar, kpi*, chart（各類別甜甜圈）, chart（每日長條）, list（最近 5 筆） |
| prj_fda46e421d | 安心長者用藥寶（test.db） | calendar／bottom_tabs | 溫暖生活 | navbar, filter, list*（月曆格，date_field=date）, button×3 |
| prj_a7a41c5c15 | AI 閱讀小幫手（test4.db，對照） | catalog／top | 清爽專業 | navbar, hero, search, card_grid（補上的卡片牆）, section_title, button×2 |

- #3：照 spec build，並排截圖（手機寬 390 與桌面 1280 各一張；抽屜收起的樣子加 `?drawer=closed`）。
- 測試（#2，`backend/agents/uiux/tests/test_skeletons.py`）：3 個真 spec 的骨架與主角；chat_first 表單進抽屜、最近 3 筆；dashboard kpi／chart 欄位
  （字串數字也算金額）、拿掉 hero 和重複按鈕；calendar 月曆格在篩選列下；feed／map／wizard／catalog 小例子；AC 要打字的表單不收、用說的照收；
  每種骨架重跑兩次結果一樣；三個提案個性 token 兩兩至少 4 項不同，且字型、圓角、陰影都不同；理由有「樣子：」。
- 教科書 Demo（catalog）首頁不變（tests/test_elder_styles.py 的 hash 鏈鎖住）。
