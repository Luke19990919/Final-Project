# 提案：P1／P2 新元件的 spec 欄位形狀（待 UIUX 確認後才實作）

目標：只動 DesignSpec 的 `components[]` 內容（dict 寫法），不改 `shared/schemas`（`components` 本來就是 `str|dict`、其餘自由）。向後相容：沒用到新欄位的 spec 行為不變。全部只用假資料、不加 npm 套件、不連外。

## A. 脈絡傳遞（P1-5）：從詳情頁帶 id 進表單

| 位置 | 新欄位 | 行為 |
| --- | --- | --- |
| `detail.actions[]` 的 `to` | 可含 `:id` | 導向時換成目前這筆的 id。例：`"to": "/book?ref=:id"` |
| `form` | `ref_collection`（例 `"sitters"`）、`ref_label`（例 `"保母"`） | 讀網址的 `ref` 參數，在表單上方顯示「保母：小美阿姨」；新增的資料自動帶 `ref_id`、`ref_title`（取該筆的 `title`） |
| `form` | `derive: {"title": "預約：{ref_title}／{pet_name}"}` | 送出時由範本產生欄位值；可用 `{ref_title}` 與表單欄位名稱 `{name}`。這樣預約列表的 `title`、`subtitle_field:"ref_title"` 就會顯示關聯名稱 |

沒有 `ref` 參數（直接開 /book）：表單照常可填，只是不帶關聯，不報錯。

## B. 選項與購物車（P1-4，最小範圍）

不做優惠券、多店家、庫存。

1. `detail` 新增 `options` 與 `quantity`：
   ```json
   {"type":"detail","collection":"drinks","title_field":"title",
    "options":[{"name":"ice","label":"冰量","choices":["正常冰","少冰","去冰","熱"]},
               {"name":"sugar","label":"甜度","choices":["全糖","半糖","無糖"]}],
    "quantity":true,
    "actions":[{"label":"加入購物車","kind":"add_to_cart","cart":"cart","price_field":"price","message":"已加入購物車","to":"/cart"}]}
   ```
   畫面：每個 option 一個 select（預設第一項）、數量 −／＋（1–20）。`add_to_cart` 在 `cart` 集合新增一列：`title`（品名）、`options_text`（如「少冰／半糖」）、`qty`、`unit_price`、`subtotal`；品名＋選項相同則數量累加。
2. 新元件 `cart`（取代原本的 list＋form）：
   ```json
   {"type":"cart","collection":"cart","pickup":{"label":"取餐時間","options":["08:00","08:30","12:00"]},
    "checkout":{"collection":"orders","submit_label":"送出訂單","success_message":"訂單已送出","success_to":"/orders","default_status":"製作中"}}
   ```
   畫面：每列顯示品名、選項、數量 −／＋、小計、移除；下方總價；取餐時間 select（必填）；送出訂單。送出：在 `orders` 新增一列 `title`（自動帶入：「拿鐵×1、可頌×2」）、`items_text`、`total`、`pickup`、`status`，然後**清空購物車**並導向 `success_to`。購物車為空：顯示 `copy.empty`，送出鈕停用。
3. 資料欄位約定（UIUX 寫 `data_model`／列表 meta 時用）：`cart` 列＝`title, options_text, qty, unit_price, subtotal`；`orders` 列＝`title, items_text, total, pickup, status`。

## C. 圖片（P1-3）

- `card_grid`（及 `detail`）新增 `image_field`：指定哪個欄位放圖。
- 該欄位的值只接受三種（CSP 相容、不連外）：
  1. `data:image/...`（內嵌 SVG／PNG）
  2. `emoji:☕`：以大 emoji 當插圖
  3. `color:#c2410c`（可加文字 `color:#c2410c|拿鐵`）：色塊插圖
- 值是 `http(s)://` 或空：顯示以標題第一個字製作的色塊占位，並在 `known_limitations` 寫 warning（不報錯、不連外）。
- 建議 UIUX 的假資料用 `emoji:` 或 `color:`，最短也最穩。

## D. 列表列動作（P2-6）

`list` 與 `card_grid` 新增 `row_actions[]`，每列渲染成按鈕：

```json
"row_actions":[
  {"label":"取消預約","kind":"set_field","field":"status","value":"已取消","when":{"field":"status","equals":"待保母確認"},"message":"已取消"},
  {"label":"兌換","kind":"adjust","target":"member","target_id":1,"field":"points","delta_field":"cost","message":"兌換成功","error":"點數不足"},
  {"label":"查看","kind":"navigate","to":"/trade/:id"}
]
```
- `set_field`：改這一列的欄位。`navigate`：導向（`:id`＝這一列 id）。`delete`：移除這一列。
- `adjust`：把 `target` 集合中 `target_id` 那列的 `field` 減去「這一列的 `delta_field` 值」（例：兌換品的 `cost`＝10，點數就 −10）；結果會小於 0 就不執行並顯示 `error`。
- `when`（選填）：欄位等於某值才顯示按鈕。`message`：成功後的提示。

## 缺口 1、2 的變通寫法（不做元件，fixture 已照此改）

- 日期篩選：資料列放單值 `available_date`（如 `"12/20"`），用 `{"type":"filter","field":"available_date","label":"可托育日期"}`。已驗證選 12/20 後只剩該日可托育的保母。
- 評價：寫在 `detail.fields` 的多個欄位（如 `rating`、`review_1`、`review_2`）或一個文字欄位。

## 需要 UIUX 確認

1. 以上欄位能否寫進 #2 的詞彙表與 prompt（每個欄位的必填／選填、`data_model` 欄位命名約定、`emoji:`／`color:` 圖片值）。
2. 「購物車只有咖啡題用得到」的情況下，prompt 要怎麼判斷何時用 `cart`、`add_to_cart`（建議：只有 must_have 出現購物車／點餐才用）。
3. 有沒有你預期但我沒列的欄位。確認後我才動工，並在每項完成後同步更新兩份 fixture、用截圖工具重走主流程並檢查畫面文字。
