# ProdVigator 前端設計規格：0→1 找方向

UIUX 撰寫。Dev A（前端外殼與流程畫面）、Dev B（POC 預覽）照這份刻。

- **來源**：`~/Downloads/prodvigator-daybreak_v2.pen` → 頁面「競品超越版」→ frame「0→1 找方向」（id `NedFE`）。
  - 數值都是用 pencil MCP 讀節點取得的實際值，不是從截圖目測。
  - 匯出圖在本資料夾（`1_說出想法.png`…`9_產出原型_可互動HTML.png`）。
  - 每個區塊附 pen.dev 節點 id，有疑問可以直接在 pen.dev 對照。
- **Token**：`tokens.css`（本資料夾）。元件只用 `--pv-*` 變數，不寫死色碼。
- **進度**：第 0～10 節（總則、共用元件、第 1～9 步）12/20 全部交齊。
  - 第 2 步已照架構師 12/20 定案改寫。
  - 還要對齊的欄位在第 11 節「待確認清單」。

---

## 0. 總則

### 0.1 畫面與單位

- pen.dev 只畫了 **1440 寬的桌機版**（第 1 步 1440×900，第 2 步主畫面 1440×837）。數值都是 CSS px。
- 不同寬度（PM 12/20 決定）：
  - **≥1280**：照設計。
  - **768～1279**：左側欄自動收合（第 1 步的側邊欄、第 2 步起的專案導覽都收），右欄保留。
  - **<768**：用 Dev A 已經做好的手機直排版（390px 驗過）。
- 品牌在畫面上一律寫 **ProdVigator**；repo、程式名稱不改。

### 0.2 pen.dev → CSS 對照

| pen.dev | CSS |
|---|---|
| `layout: vertical`／預設水平 | `display:flex; flex-direction: column / row` |
| `gap`、`padding:[上,右,下,左]` | 同名，順序相同；`[a,b]`＝上下 a、左右 b |
| `fill_container` | `flex:1`（主軸）或 `align-self:stretch`（交叉軸） |
| `strokeAlignment: inner` | `border`（`box-sizing:border-box`） |
| `strokeAlignment: outer` | `box-shadow: 0 0 0 Npx 顏色`（tokens 的 `--pv-ring-*`） |
| 只有一邊的 stroke（`{bottom:1}`） | `border-bottom: 1px solid` |
| `strokeDash:[4,3]` | `border-style: dashed`（瀏覽器虛線長度不同，可以接受） |
| 漸層 `rotation: θ` | CSS 角度 `360−θ`（已換算在 tokens） |
| `lineHeight: 1.5` | `line-height: 1.5` |
| `icon` 的 `library: lucide` | 用 lucide 同名圖示（`lucide-react`），尺寸照標示 |

### 0.3 資料誠實規則（PM 12/20：不得出現假數字或不實內容）

設計稿裡的示範內容（藥問就問、陳阿姨、PTT 187／412 則、5 位真人訪談…）**全部不能寫死**，只能顯示後端真的有的資料。沒有資料的元件逐項標成：

| 標記 | 意思 |
|---|---|
| **對應** | 有資料，寫明來自哪個 API 欄位 |
| **隱藏** | 我們沒有這個功能。整個元件不畫，版面照 flex 自動收合 |
| **誠實空狀態** | 元件照畫，內容換成實話，例如「還沒產生」「尚未開放」 |
| **待後端** | 要後端加欄位或 API 才能做。在後端做好前，先照「隱藏」或「誠實空狀態」處理（各項會寫明） |

明確禁止的文案（已知不實）：

- 「機敏資料留在地端」「只在你們的環境裡處理」：我們用雲端模型（Gemini），這兩句不實。
- 「N 位真人訪談」：除非第 6 步真的上傳了逐字稿，而且人數是程式算的。
- 規則以架構師的 `docs/ProdVigator_9步對照表.md` 第 0、5 節為準：AI 模擬的東西一律標「AI 模擬，不是真人」；模型估的數字一律標「AI 估計」。
- 任何貼文數、則數、百分比、把握度：除非 API 有這個欄位。
- 檔案分析結果：沒有上傳功能。

### 0.4 對比調整（PM 12/20 第 3 項）

- 照 pen.dev 的外觀，只把對比不到 WCAG AA 4.5:1 的文字色微調暗（保留色相）。
- 逐項列在 `tokens.css` 標 `[a11y]` 的地方：
  - 第 1、2 步用到的：`text-tertiary` #72717B → #6B6A74、`text-brand` #A55F25 → #9D5A23。
  - 第 8 步的視覺提案：A 主色 #E8742A → #B65314（白字 3.02 → 4.96）、B 主色 #0F8B8D → #0E7D7F（4.12 → 4.93），以及兩個次要字色。
    - 12/20 第一版寫的是 #BF5715／#0E8385。那兩個只顧了白字，主色當文字放在淺底上還不到 4.5，第 8 步一併改了。
- 停用按鈕的灰字（#AEADB8，1.94）照設計不改：WCAG 不要求停用元件的對比。
- pen.dev 沒畫的鍵盤焦點框：一律用 `--pv-focus-ring`。

### 0.5 Agent 名稱（畫面上的「大師」）

| 我們的 agent（SSE `agent`／`messages[].agent`） | 畫面名稱 |
|---|---|
| `pm`（含 #0 調度） | 管理大師 |
| `research` | 研究大師 |
| `research`，task 是驗收時 | 測試大師 |
| `uiux` | 設計大師 |
| `dev` | 開發大師 |

### 0.6 專案狀態文字（左欄、最近專案、「繼續」pill 共用）

**後端產生，前端不用自己對**（架構師對照表第 3 節）。快照（`GET /projects`、`GET /projects/{id}`）有：

- `status_label`：整句，例「0→1・等你選方案」。左欄、最近專案的狀態行直接顯示。
- `pending_action`：`null`，或 `{type:"answer"|"decide", kind, label:"等你回答"|"等你決定", short, question, checkpoint_id, index, total}`。
  - 「繼續」pill 用 `short`；問題卡、決定卡的卡頭用 `label`；「第 i 題，共 n 題」用 `index`／`total`。
- 對照（給畫面參考）：
  - 等你回覆、等你確認需求、等你確認痛點、等你決定先服務誰、等你決定要不要問專家、等你補真人資料、等你選方案、等你選視覺提案、原型做好了，等你確認；
  - 進行中（研究中…）、出了問題、已結案。
- `pending_action != null` 的專案畫**等待點**，其他畫閒置點；`status=failed` 的狀態文字用 `--pv-error`。

時間用 `updated_at` 換成相對時間：剛剛（1 分鐘內）、N 分鐘前、N 小時前、昨天、N 天前（7 天內）、上週，再早就寫 M/D。

---

## 1. 共用元件

### 1.1 Logo

- 28×28 圖形，加上文字「ProdVigator」（間距 10）。
- 圖形 SVG：
  ```html
  <svg width="28" height="28" viewBox="0 0 28 28"><path d="M5 15a9 9 0 0 1 18 0z" fill="SUN"/><rect x="1" y="15" width="26" height="2" rx="1" fill="LINE"/></svg>
  ```
  - 第 1 步：SUN＝`--pv-start-sun-core`、LINE＝`--pv-start-text`。
  - 其他步：SUN＝`--pv-brand-primary`、LINE＝`--pv-text-primary`。
- 文字：`--pv-type-wordmark`（Manrope 17/800），顏色同 LINE。

### 1.2 等待圓點／空心點／完成點

| 狀態 | 樣式 |
|---|---|
| 等待（第 2 步起） | 實心圓，填 `--pv-brand-primary`，外加 `--pv-ring-waiting`（4px 外圈）。階段軌用 18px，問題卡用 10px |
| 等待（第 1 步） | 8px 圓，填 `--pv-start-sun-core`，外加 `--pv-ring-start-waiting`（3px） |
| 未開始 | 18px 空心圓：`border:2px solid var(--pv-idle-ring)`，不填色 |
| 已完成 | 18px 圓，填 `--pv-done`，中間放 lucide `check`（11px，白色） |
| 最近專案的閒置點 | 6px 圓，填 `--pv-start-idle-dot` |

### 1.3 階段軌（Top Bar 中間，節點 `l5qBo`）

- 5 站：需求、研究、設計、開發、測試，對應快照 `stages[]` 的 `clarify`、`research`、`design`、`develop`、`verify`。
- 排法：站點、名稱、連接線（28×2）依序排，間距 8，水平置中。

| `stages[].status` | 站點 | 名稱 |
|---|---|---|
| `done` | 完成點 | 14/500 `--pv-text-muted` |
| `running` 或 `waiting` | 等待點，外包 `padding: 0 4px` | 14/800 `--pv-text-primary` |
| `pending` | 空心點 | 14/500 `--pv-text-muted` |
| `failed` | 等待點，但填色改成 `--pv-error`（設計沒畫，誠實狀態） | 14/800 `--pv-error` |

- 例外（架構師對照表第 1 節）：trial 把關點在等待時（`pending_action.kind="trial"`），把「開發」畫成已完成、「測試」畫成目前。

- 連接線顏色：
  - 完成→完成：`--pv-done`；
  - 完成→目前：`--pv-grad-connector-done`；
  - 其他：`--pv-connector`。

### 1.4 按鈕

| 種類 | 樣式 | 出處 |
|---|---|---|
| 主要 | 高 40，padding `0 20`，膠囊，底 `--pv-action-primary`，字 13/800 白 | 「下一題」 |
| 次要 | 高 40，padding `0 18`，膠囊，底 `--pv-bg-surface`，`1px solid --pv-border-strong`，字 13/700 `--pv-text-primary` | 「略過」 |
| 大型主要（停用） | 高 44，padding `0 20`，膠囊，底 `--pv-bg-muted`，字 14/700 `--pv-disabled-text` | 「就照這樣開始」 |
| 大型主要（可按） | 高 44，padding `0 20`，膠囊，底 `--pv-action-primary`，字 14/800 白 | 設計只畫了停用狀態，可按時比照主要按鈕 |
| 文字連結 | 14/700 `--pv-text-brand` | 「改」「補」 |

- hover：設計沒畫。統一做成：主要按鈕亮度 +8%；次要、列表列底色換成 `--pv-bg-muted`。
- focus：`--pv-focus-ring`。

---

## 2. 第 1 步：說出想法（收合／展開側邊欄）

pen.dev：收合版是 `CCx0L`（畫面 `APp94`），展開版是 `nRsgr`（畫面 `mkKri`）。
設計重點（設計稿副標）：麥克風是主角；兩條路可選可不選；沒有設定表單。

### 2.1 整頁（1440×900）

- 底：`--pv-grad-daybreak`，`overflow:hidden`，內容直向、水平置中。
- 三個裝飾（`position:absolute`，依下表順序疊，後面的蓋在前面上面）：
  - **都對齊「主內容欄」的水平中心**：收合版是畫面中心；展開版是右側主欄中心，等於畫面中心往右 132px。
  - **都以畫面底部為基準**，視窗變高時跟著底部。

| 裝飾 | 尺寸 | 位置（上緣） | 填色 | 節點 |
|---|---|---|---|---|
| 地平線光暈（橢圓） | 1520×700 | 底部往上 430 | `--pv-grad-horizon-glow` | `S5uzW` |
| 太陽（圓） | 232×232 | 底部往上 206 | `--pv-grad-sun`＋`--pv-shadow-sun` | `k9Oz8O` |
| 地面（橢圓） | 2840×560 | 底部往上 94 | `--pv-grad-horizon-ground` | `lbbGG` |

地面蓋住太陽下半，看起來就是太陽剛升起。

### 2.2 頂列（收合版 `D7q4oF`；展開版是主欄裡的 `v5q30`）

- 版面：全寬，padding `24px 40px`，兩端對齊、垂直置中。
  - 收合版：左邊 Logo，右邊「繼續」pill。
  - 展開版：Logo 移到側邊欄，頂列只剩右邊的「繼續」pill（`justify-content:flex-end`）。
- **「繼續」pill**（`ND7Ju`）：
  - 樣式：高 44，padding `0 18`，間距 10，膠囊，底 `--pv-start-glass`，`1px solid --pv-start-stroke`。
  - 內容依序：
    1. 8px 等待點（第 1 步版）；
    2. `繼續「<專案名>」`：14/700 `--pv-start-text`；
    3. `<狀態>`：13/500 `--pv-start-text-secondary`。
  - **對應**：`GET /projects`（新到舊）裡第一個 `pending_action != null` 的專案；專案名用 `short_title`，狀態用 `pending_action.short`。
    - 沒有這種專案：**隱藏** pill。
  - 點擊：進入該專案（第 2 步以後的畫面）。

### 2.3 中間內容（`fV9Ij`）

寬 760，直向，間距 28，`padding-top:72`，水平置中。

1. **標題組**（間距 14，置中）：
   - H1「想讓哪個點子接受現實的考驗？」：`--pv-type-display`、`letter-spacing:var(--pv-ls-display)`、`--pv-start-text`。
   - 副標「想法再亂、痛點再無解都可以丟進來，為你指點迷津是我的工作。」：`--pv-type-lead`、`--pv-start-text-secondary`。
   - 兩句都是固定文案，照用。
2. **大輸入框**（`rhCGQ`）：
   - 樣式：寬 100%，白底，圓角 `--pv-radius-hero`（28），padding `24px 24px 20px 26px`，直向，間距 44，陰影 `--pv-shadow-composer-hero`。
   - **文字區**：多行 textarea，無框，字 `--pv-type-lead`，顏色 `--pv-start-text`，提示字顏色 `--pv-start-placeholder`。
     - 設計的提示字是「文件、錄音檔、圖片、網址，有什麼丟什麼」，但**我們沒有上傳功能，這句不實**。
     - **誠實空狀態**：提示字改成「用講的或打字都可以，想到什麼就說什麼」。
   - **動作列**（間距 14，垂直置中），依序：
     - **＋附件鈕**（44×44 圓，底 `--pv-start-attach-bg`，`1px solid --pv-start-stroke-strong`，lucide `plus` 20 `--pv-start-text`）：**隱藏**（待後端：沒有上傳 API）。
     - 空白（`flex:1`）。
     - 提示「按一下開始說」：13/600 `--pv-start-text-secondary`。
     - **麥克風鈕**：64×64 圓，`--pv-grad-mic`，`--pv-shadow-mic`，lucide `mic` 26 白。
   - **對應**：
     - 送出：`POST /projects {idea: 文字}`，成功後進入第 2 步。
     - 麥克風：瀏覽器語音辨識（Web Speech API，`lang=zh-TW`），辨識出的字填進文字區。瀏覽器不支援時，**隱藏**麥克風和提示字。
   - **設計沒畫，要補的狀態**（不改外觀，只加行為）：
     - 打字送出：Enter 送出，Shift+Enter 換行。
     - 文字區有字時，「按一下開始說」換成「按 Enter 送出」（同字級）。
     - 錄音中：麥克風外圈的 7px 光環做呼吸動畫；提示字換成「正在聽…再按一下停止」。
     - 送出中：麥克風換成 lucide `loader`（旋轉），不能再送。
3. **兩顆入口 pill**（`HgurN`，間距 16）：
   - 樣式：每顆高 52，padding `0 22`，間距 10，膠囊，底 `--pv-start-glass-strong`，`1px solid --pv-start-stroke`。
   - 內容：`0→1`（Manrope 15/800 `--pv-start-brand`）＋「找方向」（15/700 `--pv-start-text`）＋「從一個想法開始」（15/500 `--pv-start-text-secondary`）。
   - 第二顆：`1→100`＋「做測試」＋「已經有原型或產品」。
   - **對應**：
     - 0→1：我們現在唯一的流程。點了把焦點移到大輸入框。設計沒有選中樣式，不另外畫。
     - 1→100：**誠實空狀態**。照畫，但第三段文字改成「尚未開放」，整顆 `opacity:.55`、`cursor:not-allowed`，不能點。我們沒有「已有產品做測試」的流程。

### 2.4 展開的側邊欄（`S5ZaR`，寬 264）

- 樣式：高度滿版，底 `--pv-start-sidebar-bg`（半透明，透出日出底），右邊線 `1px solid --pv-start-divider`，直向，間距 6，padding `24px 16px 20px 16px`。
- 由上而下：
  1. **頭**：高 44，padding `0 4 0 8`，兩端對齊。左邊 Logo；右邊收合鈕（32×32，圓角 8，lucide `panel-left-close` 17 `--pv-start-text-secondary`），按了切到收合版。
  2. 10px 空白。
  3. **新增專案**：
     - 樣式：高 46，白底，`1px solid --pv-start-stroke`，圓角 14，間距 10，padding `0 14`；lucide `plus` 17 `--pv-text-secondary`，加文字「新增專案」15/700 `--pv-start-text`。
     - 點了清空大輸入框並把焦點移過去。
  4. **「最近的專案」標題列**：padding `18 8 6 8`，兩端對齊。左「最近的專案」13/600 `--pv-start-text-secondary`；右邊數字 Manrope 12/700 同色，**對應**專案總數。
  5. **最近專案列**：
     - **對應**：`GET /projects`，依 `updated_at` 新到舊，最多 4 列。
     - 每列：圓角 12，間距 10，padding `10 10 10 8`，垂直置中。
       - 左：14×14 狀態格。有 `pending_action` 放 8px 等待點（第 1 步版），其他放 6px 閒置點。
       - 中：直向，間距 2。專案名（`short_title`）14px `--pv-start-text`（有 `pending_action` 用 800，其他 600）；狀態行 12/500 用 `status_label`（有 `pending_action` 用 `--pv-start-brand`，其他 `--pv-start-text-secondary`）。
       - 右：相對時間 11/500（有 `pending_action` 用 `--pv-text-muted`，其他 `--pv-start-text-secondary`）。
     - 一個專案都沒有：**誠實空狀態**。標題數字寫 0，下面一行 13/500 `--pv-start-text-secondary`「還沒有專案，從右邊說出第一個想法」。
     - 點列：進入該專案。
  6. 空白（`flex:1`）。
  7. **全部專案**：高 40，圓角 12，間距 8，padding `0 10`；lucide `folder` 15，加文字「全部專案」13/600，都是 `--pv-start-text-secondary`。**隱藏**：目前沒有專案列表頁。之後 Dev A 做了列表頁就恢復。

**收合版怎麼展開**：pen.dev 的收合版沒有畫展開鈕。PM 12/20 核准：Logo 左邊放 32×32 的 lucide `panel-left-open`，樣式同收合鈕（圓角 8、圖示 17 `--pv-start-text-secondary`）。
- 預設狀態：沒有任何專案時預設收合；有專案時預設展開。

---

## 3. 第 2 步：反問補齊需求

pen.dev：`XhTXg`（畫面 `S9bD7`，1440×837）。設計重點：一次只問一題；AI 的假設要標「AI 推測」。

> 設計稿副標寫「機敏資料留在地端」，**不實，禁止出現在任何文案**（見 0.3）。

### 3.1 整體

- 白底，直向：
  - 頂列（高 65）；
  - 主體三欄：左欄 232、中間自動填滿、右欄 380。
- **頂列和左欄從第 2 步到第 9 步都共用**。

### 3.2 頂列（`G7wLB`，高 65）

- 樣式：padding `0 24`，底 `--pv-bg-surface`，下邊線 `1px solid --pv-border-default`，垂直置中。三塊：
  1. **左**：寬 260，Logo（app 版配色）。點了回第 1 步首頁。
  2. **中**：階段軌（1.3 節），`flex:1` 置中。
     - **對應**：快照 `stages[]`。
     - 點完成的站：中間區切到那一階段的交接物（同左欄對應項）。
  3. **右**：寬 260，靠右，間距 16，兩段文字都是 13/600 `--pv-text-muted`：
     - 「已儲存」：**對應**後端每一步都存檔，固定顯示，是實話。
     - 「版本紀錄」：**對應**交接物版本（`GET /projects/{id}/artifacts` 的版本清單，架構師對照表第 1 節）。點了展開下拉，列出目前中間區那份交接物的各版本（v1、v2…加時間），選了就切換顯示。下拉樣式設計沒畫：白底、`1px solid --pv-border-card`、圓角 12、`--pv-shadow-float`，每列高 36、14/500。

### 3.3 左欄：專案導覽（`R8y1X`，寬 232）

- 樣式：底 `--pv-bg-surface`，右邊線 `1px solid --pv-border-default`，直向，間距 4，padding `16px 14px`。
- 由上而下：
  1. **標題列**：padding `0 0 6 4`，兩端對齊。
     - 左「目前專案」13/600 `--pv-text-tertiary`。
     - 右收合鈕 28×28，圓角 8，圖示用下面的 SVG（描邊 `--pv-text-secondary`、1.4、圓角端點）：
       ```html
       <svg width="16" height="16" viewBox="0 0 24 24" fill="none"><path d="M6 4h12a4 4 0 0 1 4 4v8a4 4 0 0 1-4 4h-12a4 4 0 0 1-4-4v-8a4 4 0 0 1 4-4z m1.5 5v6" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"/></svg>
       ```
     - 收合後：整欄隱藏，頂列 Logo 左邊出現展開鈕（同 2.4，PM 12/20 核准）。
  2. **新增專案**：高 44，底 `--pv-bg-muted`，圓角 12，間距 8，padding `0 12`；lucide `plus` 16，加文字「新增專案」15/600，都是 `--pv-text-secondary`。點了回第 1 步首頁。
  3. **目前專案列**：間距 4，padding `10 0 6 0`。
     - 返回鈕 32×44，lucide `arrow-left` 16 `--pv-text-secondary`，回第 1 步首頁。
     - 右邊直向，間距 2：
       - 專案名 16/700 `--pv-text-secondary`：**對應** `short_title`（後端已處理：需求書 title，沒有就退回使用者原句截斷）。
       - 狀態 12/500 `--pv-text-tertiary`：`status_label`。
  4. **8 個導覽項**：每項高 40，圓角 12，padding `0 12 0 36`（左邊縮 36），文字 14/500 `--pv-text-nav`。
     - **目前項**：14/800 `--pv-text-brand`，不加底色（設計如此）。
     - 對應如下：

| 導覽項 | 中間區顯示 | 對應 | 還沒有資料時 |
|---|---|---|---|
| 專案總覽 | 專案快照、各階段狀態 | `GET /projects/{id}` | 一定有 |
| 產品需求 | 第 2 步的需求草稿 | `artifacts.idea_brief`；還沒產生時用對話整理（見 3.4） | 一定有（草稿） |
| 研究中心 | 第 3～6 步 | `artifacts.research_report` | 誠實空狀態：「研究還沒開始，確認需求後會出現在這裡」 |
| 設計方案 | 第 7、8 步 | `artifacts.design_spec` | 同上：「設計還沒開始」 |
| 開發原型 | 第 9 步 | `artifacts.poc_build` | 同上：「原型還沒做」 |
| 測試驗證 | 驗收報告 | `artifacts.acceptance_report` | 同上：「還沒驗收」 |
| 決策紀錄 | 已決定的把關點列表 | `GET /projects/{id}/checkpoints`（`status=decided`） | 誠實空狀態：「還沒有做過決定」 |
| 交付文件 | 下載 ZIP／預覽網址 | `delivered` 事件的 `preview_url`，加上 ZIP 下載 | 誠實空狀態：「交付後才會有」 |

空狀態的文字用 14/500 `--pv-text-muted`，放在中間區標題下方。

### 3.4 中間區：產品需求（`NeHo4`）

- 版面：`flex:1`，底 `--pv-bg-page`，直向，間距 20，padding 28，可捲動。

**(a) 標題列**（`j94R3l`）：直向，間距 6。

- 「產品需求」：`--pv-type-page-title`、`letter-spacing:var(--pv-ls-page-title)`、`--pv-text-primary`。
- 副標 14/500 `--pv-text-muted`。設計是「管理大師從對話整理的草稿・還缺 1 項」，**對應**：
  - 還在問問題（`pending_action.type="answer"`）：「管理大師從對話整理的草稿・還缺 N 項」，N＝`meta.draft.missing`（0 就寫「資料齊了」）；
  - 需求書已產生（`idea_brief` 存在）：「管理大師整理好的需求書・等你確認」（`confirm_brief` 待決時），或「已確認」。

**(b) 需求草稿卡**（`QofSK`）：

- 樣式：白底，`1px solid --pv-border-card`，圓角 24，直向，padding `22px 0`。
- **卡頭**：padding `0 24 8 24`。「需求草稿」18/700 `--pv-text-primary`；靠右「草稿・已自動儲存」13/600 `--pv-text-muted`。
- **欄位列**：間距 16，padding `13px 24px`，下邊線 `1px solid --pv-border-default`，垂直置中。由左到右：
  - 欄名：寬 112，14/600 `--pv-text-muted`。
  - 內容：`flex:1`，14/500，行高 1.5，`--pv-text-primary`。
  - （可選）「AI 推測」標籤：`1.5px dashed --pv-brand-primary`，膠囊，padding `3px 9px`，12/700 `--pv-text-brand`。
  - 動作「改」：14/700 `--pv-text-brand`。
- **缺資料的列**：
  - 底改成 `--pv-bg-selected`，padding `14px 24px`，沒有下邊線；
  - 內容換成「還沒說」（14/700 `--pv-text-brand`）；
  - 動作換成「補」。

**欄位怎麼對應**（架構師 12/20 定案，已實作；`docs/API.md`「第 2 步：需求草稿、略過、就照這樣開始、選項說明」）：

- 草稿只有**一種格式**：`{"rows":[{field, label, value|null, source:"user"|"ai_guess"|null, editable}], "missing":n}`。
  - 問答期間：在最新一則提問訊息的 `meta.draft`。
  - 需求書產生後（`confirm_brief` 待決）：在 `checkpoint.context.draft`，由程式組好。
  - 前端不要自己從 `idea_brief` 組。
- 每列依序畫成欄位列：
  - 欄名＝`label`；內容＝`value`。
  - `value=null`：畫成缺資料列（「還沒說」＋「補」）。
  - `source="ai_guess"`：加「AI 推測」標籤。`source="user"` 或 `null`：不加（`null`＝不知道來源，**不要猜成 AI 推測**）。
  - `editable=false`：不畫「改」／「補」。
- 9 列固定順序（key 是 `field`）：

| 順序 | 欄名 | `field` | 設計稿 |
|---|---|---|---|
| 1 | 想解決的問題 | `pain_points` | 有 |
| 2 | 目標客群 | `target_users` | 有 |
| 3 | 現有替代方案 | `alternative` | 有 |
| 4 | 需求假設 | `demand` | 有 |
| 5 | 商業假設 | `business` | 有 |
| 6 | 研究方法 | `research_method` | 有。內容來自使用者或 AI 推測；設計的「5 位真人訪談」是示範，不能寫死 |
| 7 | 判定條件 | `decision_rule` | 有。用 `assumptions` 的 decision_rule，**不是** acceptance_criteria（AC 是 POC 驗收用） |
| 8 | 必要功能 | `must_have` | 設計沒有，架構師加的，同樣式 |
| 9 | 限制與假設 | `constraints` | 設計沒有，架構師加的，同樣式 |

- 沒有出現在 rows 裡的列，一律不畫，不能放示範內容。
- 「改」／「補」：
  - **對應**：點了把右側輸入框填入「改『<欄名>』：」並移入焦點，讓使用者打字。
  - 送出規則：等回答時用 `POST /messages`；`confirm_brief` 待決時當成 `revise` 決定的 `text`。
  - 我們沒有逐欄直接編輯的 API，所以不做 inline 編輯。
- 缺資料列的高亮（`--pv-bg-selected` 底）：
  - 題目有 `questions[].field`（選填，值是上表 9 個 `field` 之一）時，高亮問題卡目前那一題對應的列。
  - 沒帶就不高亮，只用「還沒說」樣式。
- **卡尾**：間距 16，padding `14 24 0 24`。
  - 左邊說明 13/500 `--pv-text-muted`：
    - 問答期間：照設計「回答右邊那一題，就能開始研究。跳過的話，我先假設並標成 AI 推測。」（略過真的會存成 `ai_guess`，這句是實話）。
    - `confirm_brief` 待決時：「看過沒問題就開始研究；要改的地方按『改』告訴我。」
  - 右邊「就照這樣開始」：大型主要按鈕。
    - `confirm_brief` 待決時可按，送 `POST /checkpoints/{cid}/decision {option_ids:["approve"]}`。
    - 問答期間也**可按**（架構師定案）：送 `POST /projects/{id}/messages {content:"", answers:{<這一輪每一題的 id>:"__skip__"}, start_now:true}`。
      - #0 不再追問，缺的先假設並標 `ai_guess`，直接出需求書。
      - 接著出現 `confirm_brief`，草稿卡換成 `checkpoint.context.draft`，使用者再按一次「就照這樣開始」才真的開始研究。
      - 送出後到需求書出來之前，按鈕停用，文字改「整理需求書中…」。

**(c) 已分析檔案卡**（`RclyO`）：**隱藏**，沒有上傳功能（待後端）。卡片樣式之後要用時：

- 白底，`1px solid --pv-border-card`，圓角 24，padding `22px 24px`，間距 14。
- 檔案 chip：圓角 16，padding `10 16 10 10`，40×40 圖示格（底 `--pv-bg-muted`，圓角 12）；檔名 14/600；說明 12/500 `--pv-text-muted`。

### 3.5 右欄：對話與問題面板（`WzYtF`，寬 380）

- 樣式：底 `--pv-bg-surface`，左邊線 `1px solid --pv-border-default`，直向，間距 16，padding 20。
- 上面是訊息區（`flex:1`，可捲動，新訊息自動捲到底），下面是輸入區。

**(a) 訊息**：**對應** `GET /projects/{id}/messages` 和 SSE `message`。訊息之間間距 14。

- `role=user`：靠右的泡泡。
  - 最寬 300，底 `--pv-bg-muted`，圓角 `--pv-radius-bubble`（18 18 6 18），padding `10px 14px`。
  - 字 14/500，行高 1.6，`--pv-text-primary`。
- `role=assistant`：不加框，滿寬文字，14/500，行高 1.6，`--pv-text-primary`。
  - agent 換人時，前面加一行 12/700 `--pv-text-tertiary` 的大師名（0.5 節）。設計沒畫，用來分清楚是誰在說話。

**(b) 問題卡**（`p5YrAh`）：只在 `waiting_for.type=message`、而且最後一則 assistant 訊息有 `meta.questions` 時出現，放在訊息最下面。

- 樣式：底 `--pv-bg-selected`，`1.5px solid --pv-brand-primary`，圓角 24，直向，間距 8，padding 18。
- **卡頭**：間距 10，`padding-left:4`。
  - 10px 等待點、「等你回答」13/800 `--pv-text-brand`；
  - 空白；
  - 「第 i 題，共 n 題」13/500 `--pv-text-tertiary`；
  - lucide `chevron-left`／`chevron-right`（14，`--pv-text-tertiary`）切換題目。到第一題／最後一題時，對應那顆 `opacity:.4` 不能按。
  - **對應**：`meta.questions` 的順序和數量（每輪最多 3 題）；目前第幾題也可以用快照 `pending_action.index`／`total`。
- **題目**：padding `4 0 6 0`，17/800 `--pv-text-primary`。**對應** `questions[i].text`。
- **選項**：**對應** `questions[i].options[]`，單選。每個選項：
  - 樣式：間距 12，padding `10px 12px`，圓角 12，白底。
  - 選中：`1.5px solid --pv-text-primary`；radio 20×20 實心 `--pv-text-primary`，中間 8px 白點。
  - 未選：沒有框；radio 是 20×20 空心圓（`1.5px solid --pv-border-strong`，白底）。
  - 文字：第一行 14/700 `--pv-text-primary`。
  - 第二行說明（12/500，行高 1.5，`--pv-text-secondary`）：**對應** `options[i].desc`。
    - `options[]` 每項可能是字串（舊格式）或 `{label, desc}`；字串就當 `label`，只畫第一行。
- **其他答案**：只在 `allow_free_text` 時顯示。
  - 樣式：高 44 的輸入框，`1px solid --pv-border-card`，圓角 12，padding `0 14`。
  - 提示字「其他答案…」14/500 `--pv-text-tertiary`。
  - 打了字就視為選這個答案，選項的選中狀態清掉。
- **按鈕列**：間距 8，`padding-top:6`，靠右。
  - 「略過」：次要按鈕。
  - 「下一題」：主要按鈕。
  - 最後一題時「下一題」換成「送出回答」，設計沒畫，同樣式。
  - **對應**：
    - 答案先存在前端；按「送出回答」時一次送 `POST /projects/{id}/messages {content:<答案摘要>, answers:{question_id: 答案文字}}`。
    - 略過的題目送 `"__skip__"`（不是空字串；架構師已實作）。
      - #0 會自己假設，存成 `field_sources=ai_guess`，草稿那一列就會出現「AI 推測」。
      - 同一題不會再問。

**(c) 輸入區**（`FgvBw`）：直向，間距 10。

- **輸入框**：
  - 樣式：高 52，白底，`1px solid --pv-input-stroke`，圓角 16，padding `0 16`，間距 10，陰影 `--pv-shadow-input`。
  - 提示字「說說要改什麼…」14/500 `--pv-text-tertiary`；右邊 lucide `corner-down-left` 16 `--pv-text-tertiary`。
  - **對應**：
    - `waiting_for.type=message`：`POST /messages {content}`。
    - `confirm_brief` 待決：當成 `revise` 的 `text`，送出前用一行小字提醒「送出會請管理大師重整需求」。
    - 其他時候：後端不收（409），**誠實空狀態**：輸入框停用，提示字改成「<大師名>正在<做什麼>，完成後就可以說話」。
- **工具列**：間距 12，padding `0 6`，依序：
  - lucide `plus` 18：**隱藏**（沒有上傳）。
  - 語音：lucide `mic` 18 `--pv-text-secondary`，加 `chevron-down` 12 `--pv-text-tertiary`。
    - 麥克風**對應**瀏覽器語音辨識（zh-TW），辨識結果填進輸入框；不支援時隱藏。
    - 下拉箭頭（設計可能是選語言）：需求釐清只支援國語，**隱藏**。
  - 空白（`flex:1`）。
  - **Agent 狀態**（間距 8）：大師名 13/600 `--pv-text-secondary`，加活動文字 13/500 `--pv-text-tertiary`，加 14px 轉圈。
    - 轉圈：外圈 `2px solid #18171C24`；弧線 `--pv-brand-primary`，約 100°，`animation: spin 1s linear infinite`。
    - **對應**：SSE 的 `agent_started`、`agent_progress`。大師名照 0.5 節；活動文字用 `agent_progress.message`，沒有時寫「處理中」。
    - 做完之後的樣子見 4.3（設計第 3 步畫了完成狀態：大師名＋最後一則訊息＋ `check-check`）。

---

## 4. 第 3 步：痛點收集

pen.dev：`oZMZd`（畫面 `JRes7`，1440×805）。外殼（頂列、左欄、右欄輸入區）同第 2 步；左欄目前項是「研究中心」；階段軌：需求完成、研究目前。

資料：架構師對照表 §4.2 的 **select_pain** 把關點（新 gate，stage=research，**多選、預設全選**、`allow_text=true`）。

- `checkpoint.options[]`：`id`＝`pain-1`…，`label`＝痛點摘要，`description`＝一行來源說明（例「3 則引用：搜尋 2、AI 推測 1」）。
- `checkpoint.context.pain_points[]`：`{id, summary, evidence_count, by_source:{"爬蟲","搜尋","AI推測"}, quotes:[{quote, url|null, source_type}], frequency_estimate, frequency_label}`。
- 決定之後再看這頁（左欄「研究中心」）：同樣的畫面，資料改用 `research_report.pain_points[]`（`summary`、`evidence[]`；引用則數＝`len(evidence)`），右欄不出決定卡。

> **數字規則**（對照表第 5 節）：痛點旁的數字一律是「**N 則引用**」＝`evidence_count`。設計稿的「128 則」「412 則貼文」「PTT 187 則」都是聲量，我們沒有，**不准畫**。`frequency_estimate` 是 AI 估的，這頁**不顯示**。

### 4.1 中間區（`hgERq`）

版面同第 2 步：`--pv-bg-page`，直向，間距 20，padding 28。

**(a) 標題列**（`w508ZO`）：間距 16，垂直置中。

- 左邊直向，間距 6：
  - 標題「目標使用者痛點」：`--pv-type-page-title`。
  - 副標 14/500 `--pv-text-muted`。設計寫「PTT、Dcard、Mobile01・近 12 個月・412 則貼文整理成 5 群」，**對應**改成「共 <Σevidence_count> 則引用，整理成 <N> 群」。
    - 我們沒有時間範圍，不寫「近 12 個月」。
    - 全部都是 AI 推測（每群都沒有外部引用）時，改成「沒找到外部資料，以下 <N> 群是 AI 依你的描述推測的」。
- 右邊匯出鈕（44×44 圓，透明底，lucide `share` 20）：**隱藏**。
  - 目前只有整包的 `deliverable.zip`，而且要有 POC 才能下載。
  - **待後端**：要的話需要單獨下載研究報告的端點。

**(b) 來源列**（`t2QBA`）：間距 8，垂直置中。

- 來源 tag：間距 4，padding `2px 8px`，膠囊，底 `--pv-bg-muted`，12/700 `--pv-text-primary`。
  - 設計是「PTT 187 則」「Dcard 142 則」「Mobile01 83 則」，**對應**改成依來源類型加總的引用則數：「爬蟲 N 則」「搜尋 N 則」「AI 推測 N 則」。
  - 加總所有群的 `by_source`；N 是 0 的不畫。
- 空白（`flex:1`）。
- 右邊說明 13/500 `--pv-text-muted`。設計寫「不排聲量，只整理大家在抱怨什麼」。我們是依引用則數排的，**誠實改寫**成「依引用則數排列，則數不代表聲量」。

**(c) 痛點卡**（`SYdi3`）：

- 卡片：白底，`1px solid --pv-border-card`，圓角 24，水平兩欄，`overflow:hidden`。
- **左欄：痛點群列表**（`lF5no`）：
  - 欄：寬 372，底 `--pv-bg-soft`（#F7F7F5），直向，`padding-bottom:12`。
  - **對應** `context.pain_points[]` 的順序（後端已依引用數排好）。
  - 每一群是一列：直向，間距 8；除了最後一列，都有下邊線 `1px solid --pv-border-default`。
    - 選中的群：白底，padding `20px 24px 16px 24px`。
    - 其他群：透明底，padding `14px 24px`。
  - **列頭**：間距 10，垂直置中，由左到右：
    - 序號：Manrope 14/800 `--pv-text-muted`。
    - 摘要：`flex:1`，15/700 `--pv-text-primary`。**對應** `summary`。
    - 數字：14/700 `--pv-text-primary`，「N 則引用」（`evidence_count`）。
      - 這一群全部是 AI 推測（`by_source` 只有 AI推測）：數字換成「AI 推測」虛線標籤（樣式同第 2 步）。
    - 選中的列才有：lucide `chevron-right` 16 `--pv-text-secondary`。
  - **長條**：高 6，膠囊。
    - 寬度＝`evidence_count ÷ 最大的 evidence_count × 100%`，以列內容寬為準（設計最長 324）。
    - 選中的群用 `--pv-evidence-human`，其他用 `--pv-disabled-text`（#AEADB8，裝飾用，不需要對比）。
    - 只算外部引用（爬蟲＋搜尋）；外部引用是 0 的群不畫長條。
  - **代表引用**：13/500，行高 1.5，`--pv-text-secondary`。
    - 內容＝`「<quotes[0].quote>」`，最多 2 行，超過用 `…`。
    - 第一則是 AI 推測時，改寫「（沒有外部引用）」。
  - 點一列：右欄詳情換成那一群。鍵盤上下鍵可以切換。
- **右欄：群詳情**（`Q59su`）：
  - 欄：`flex:1`，左邊線 `1px solid --pv-border-default`，直向，間距 14，padding `20px 24px`，可捲動。
  - 由上而下：
    1. 「痛點 i」12/700 `--pv-text-muted`。
    2. 摘要：17/700，行高 1.4，`--pv-text-primary`。
    3. **tag 列**（間距 8）：
       - 「N 則引用」tag：同來源 tag 樣式。設計寫「社群 128 則」，改成引用則數。
       - 「AI 分群」虛線標籤：**一律顯示**。分群確實是研究大師用模型整理的，是實話。
    4. 「原文引述」12/700 `--pv-text-muted`。
    5. **引用**：每則直向，間距 4。**對應** `quotes[]`，全部列出。
       - 引文：`「<quote>」`，14/600，行高 1.5，`--pv-text-primary`。
       - 來源行（間距 8）：
         - 左：12/500 `--pv-text-muted`。設計是「PTT・Drugs 板・2026/08」；我們沒有看板和日期，**對應**改成「<網址的網域>・<source_type>」，例「ptt.cc・爬蟲」，網域去掉 `www.`。
         - 右：「看原文」12/700 `--pv-text-brand`，連到 `url`，開新分頁。
         - `url` 是 null（AI 推測）：來源行寫「AI 推測・沒有外部來源」，不畫「看原文」。
    6. 「誰在抱怨」和三段比例條、「長輩本人 67・子女 46・藥師 15」：**隱藏**。我們沒有發文者身分的資料，不能估。

### 4.2 右欄：決定卡（`oELk0`）

只在 `pending_action.kind="select_pain"` 時出現，放在訊息區最下面。

- 樣式：同第 2 步問題卡（`--pv-bg-selected` 底，`1.5px solid --pv-brand-primary`，圓角 24，padding 18，間距 8）。
- **卡頭**：
  - 10px 等待點；
  - 「等你決定」13/800 `--pv-text-brand`，**對應** `pending_action.label`；
  - 空白；
  - 「已選 n / N 個」13/500 `--pv-text-tertiary`，前端算勾了幾個。
- **題目**：17/800，行高 1.4。**對應** `checkpoint.question`；沒有就用設計的「用哪些痛點往下做產品？」。
- **選項**：**對應** `checkpoint.options[]`，複選，預設勾選 `checkpoint.context.default_selected`（後端給的是全選）。
  - 每個選項：間距 12，padding `10px 12px`，圓角 12，白底。
  - 勾選：選項外框 `1.5px solid --pv-action-primary`；勾選框 20×20、圓角 6，填 `--pv-action-primary`，中間 lucide `check` 13 白。
  - 未勾：選項沒有外框；勾選框白底，`1.5px solid --pv-border-strong`。
  - 勾選框外包 `padding-top:1`，跟第一行文字對齊。
  - 文字直向，間距 3：
    - `label`：14/600，行高 1.45，`--pv-text-primary`。
    - `description`：12/500，行高 1.45，`--pv-text-muted`。設計寫「128 則貼文」，我們用後端給的來源說明，例「3 則引用：搜尋 2、AI 推測 1」。
  - 點整列切換勾選。
- **還沒驗證**（`C57yy3`）：直向，間距 6，padding `8 4 4 4`。
  - 標題列：「還沒驗證」12/700 `--pv-text-muted`，加「AI 推測」虛線標籤。
  - 說明：13/500，行高 1.6，`--pv-text-secondary`。照設計「分群是 AI 整理的，還需要用問卷和訪談來驗證。」，是實話，**一律顯示**。
- **按鈕列**：間距 8，`padding-top:4`，靠右。
  - 次要按鈕：設計寫「修改」。我們不能重新分群，按了只會把文字交給下一步，寫「修改」會讓人以為會重分，**誠實改名**為「補充說明」。
    - 按了在按鈕列上方展開一個多行輸入框：樣式同第 2 步「其他答案」，最小高度 44，提示字「想補充或修正什麼？例如：第 2 群其實是兩件事」。
    - 再按一次收起，已打的字保留。
  - 主要按鈕「採納 n 個痛點」，n＝勾選數。
    - 送出：`POST /checkpoints/{cid}/decision {option_ids:[勾選的 id], text:<補充說明>}`。`text` 是空的就不帶。
    - 一個都沒勾：停用，文字改「至少選 1 個」。後端把「沒選」當成全選，但畫面上讓人選 0 個再送出會誤會，所以前端擋下來。
- **卡尾**：靠右，12/500 `--pv-text-muted`「決定後會留在決策紀錄」。這是實話（左欄「決策紀錄」看得到）。

### 4.3 右欄輸入區的 Agent 狀態（第 3 步起通用，修正 3.5 (c)）

設計第 3 步畫的是**做完的狀態**：「研究大師」「整理好 5 群痛點」，加 lucide `check-check` 14 `--pv-text-tertiary`。所以 3.5 (c) 的「做完就隱藏」改成：

| 狀態 | 顯示 |
|---|---|
| 進行中（收到 `agent_started`，還沒收到 `agent_finished`） | 大師名＋最新一則 `agent_progress.message`（沒有就寫「處理中」）＋轉圈 |
| 做完、在等使用者 | 最後做事的大師名＋他最後一則 `agent_progress.message`（沒有就寫「完成」）＋ `check-check` 14 `--pv-text-tertiary` |
| 還沒有任何 agent 動過 | 整塊不畫 |

`agent_finished` 只有 `{agent, task, real?}`，沒有文字，所以完成時沿用最後一則進度訊息。

---

## 5. 第 4 步：Persona 辯論（兩層）

pen.dev：`P0Y78`。

- 第一層「報告入口」：畫面 `A2wRq`（1440×800）。
- 第二層「完整報告」：彈窗 `wbFho`，蓋在畫面 `d6Eexs` 上。

外殼同第 3 步（研究中心、研究目前）。

**資料**：架構師對照表 §4.3。

- 交接物 `persona_debate`（`created_by="research"`）：
  - `source="ai_simulated"`（固定）、`disclaimer`（程式寫死的一句）。
  - `personas[]`：`{id, name, role, age|null, background, is_synthetic:true, grounded_in:[{pain_index, quote, url|null}]}`，最多 6 個。
  - `questions[]`：`{id, text, pro_label, con_label, turns:[{round, persona_id, stance:"pro"|"con"|"neutral", text}], stance_before, stance_after, pro_turns, con_turns, common_ground[]}`。
  - `hypotheses[]`：`{id, text, from_persona_id, question_id, needs:"interview"|"questionnaire"|"evidence", status:"unverified"}`。
- 把關點 **debate_decide**（多選）：
  - `options[]`＝`focus-…`（`preview.group="focus"`，最多選一個）＋`hyp-N`（`preview.group="hypothesis"`）＋`skip`。
  - 決定存成 `debate_choice={focus, hypotheses[]}`。

> **整頁規則**（對照表第 0 節）：這一頁全部是 AI 模擬。
> - 人設頭像一律用**虛線框**。
> - 原本寫「AI 推測」的標籤，在這一頁一律改成「**AI 模擬**」。
> - 立場數字旁一定標「**AI 估計**」。
> - `disclaimer` 那句話**一定要顯示**，不能收起來。

### 5.1 第一層：報告入口（中間區 `JvxDg`）

版面同第 3 步（`--pv-bg-page`，直向，間距 20，padding 28）。

**(a) 標題列**：

- 標題「Persona AI模擬辯論」：`--pv-type-page-title`，固定文案。
- 副標 14/500 `--pv-text-muted`，**對應**程式算的數字：
  - 格式：「<personas 數> 個人設・<最大 round> 輪 <turns 總數> 則發言・全部是 AI 模擬」。
  - 至少一個人設有 `grounded_in` 時，前面加「人設依據社群痛點・」。
- 匯出鈕：**隱藏**（同第 3 步）。

**(b) 報告入口卡**（`vW89O`）：

- 卡片：白底，`1.5px solid --pv-brand-primary`，圓角 24，直向，間距 18，padding `24px 28px`。整張卡可以點，點了開第二層。
- **上排**（間距 16，垂直置中）：
  - 圖示格 56×56，圓角 16，底 `--pv-bg-selected`，lucide `clipboard-list` 26 `--pv-text-brand`。
  - 文字直向，間距 4：
    - 「Persona 辯論結果」20/800。
    - 數字行 14/500 `--pv-text-muted`：「<questions 數> 題・<personas 數> 個人設・<輪數> 輪 <turns 數> 則發言」。
  - lucide `chevron-right` 20 `--pv-text-brand`。
- **重點句**：16/700，行高 1.5。**對應**第 1 題：「第 1 題「<text>」：正方 <pro_turns> 則、反方 <con_turns> 則模擬發言」。
  - 設計還有「獨居阿姨第 3 輪被說動」：只在 5.2 (c) 的「換邊」規則算得出人時才接上「，<name>第 <round> 輪換邊」。
- **下排**（間距 10）：
  - 左：虛線標籤（高 30，padding `0 12`，`1.5px dashed --pv-brand-primary`，13/700 `--pv-text-brand`）。設計寫「AI 推測」，改「**AI 模擬，不是真人**」。
  - 空白。
  - 右：「開啟報告」按鈕。
    - 樣式：高 44，padding `0 18`，**圓角 12**（不是膠囊），底 `--pv-action-primary`，15/700 白，加 lucide `arrow-right` 16 白，間距 8。

**(c) 模擬說明條**（`R07Ut`）：

- 樣式：底 `--pv-bg-muted`，圓角 12，padding `12px 16px`；13/500，行高 1.5，`--pv-text-secondary`。
- **對應** `persona_debate.disclaimer` 原文照登。設計的「模擬結果只是假設，建議要找請真人填問卷或是訪談真人來驗證。」只是示範。

**(d) 右欄決定卡（第一層，`dgTSO`）**：只是摘要，真正作答在第二層。

- 樣式同第 3 步決定卡。
- 標題：「報告裡有 2 題等你回答」（固定；debate_decide 一定有「先服務誰」和「排哪些假設」兩題）。
- **兩列待答**：
  - 每列：白底，圓角 12，padding `10px 12px`，間距 10，垂直置中。
  - 號碼圈：22×22，底 `--pv-bg-selected`，Manrope 12/800 `--pv-text-brand`。
  - 文字直向，間距 2：
    - 題目 14/700。
    - 說明 12/500 `--pv-text-muted`：第 1 列「單選・<focus 選項 label 用／接起來>」；第 2 列「複選・<hyp 選項數> 個假設」。
  - 狀態 12/700：沒選是「未回答」（`--pv-text-brand`）；選了是「已選」（`--pv-text-muted`）。
- **提示**：13/500，行高 1.6，`--pv-text-secondary`：「答完我才能接著排驗證。<personas 數> 個人設都是模擬的，結論還要靠真人確認。」
- **按鈕**：主要按鈕「開啟報告回答」，加 `arrow-right` 14，開第二層。

### 5.2 第二層：完整報告彈窗

**(a) 遮罩與彈窗**：

- 遮罩：全畫面，`--pv-scrim`（#18171C80）。點遮罩或按 Esc 關閉。
- 彈窗：寬 1208（1440 寬時左右各 116），距頂 48，白底，圓角 24，`--pv-shadow-float`，`overflow:hidden`。
  - 高度：`calc(100vh - 96px)`，裡面的報告欄和右欄**各自捲動**。設計稿是整張攤開畫的。
- **彈窗頭**（`my4fX`）：
  - 樣式：高 68，padding `0 16 0 24`，間距 12，下邊線 `1px solid --pv-border-default`，垂直置中。
  - 由左到右：
    - 圖示格 36×36，圓角 10，`--pv-bg-selected`，`clipboard-list` 18 `--pv-text-brand`。
    - 標題「Persona 辯論結果」17/800；下面數字行 12/500 `--pv-text-muted`，同入口卡，句尾加「・全部是 AI 模擬」。
    - **版本選單**：高 34，padding `0 12`，膠囊，`1px solid --pv-border-strong`；「v<n>」Manrope 13/700，加 `chevron-down` 14 `--pv-text-secondary`。
      - **對應** `persona_debate` 的交接物版本。只有一版時照畫但不能展開。
    - 匯出鈕（36×36，圓角 10，`share` 18）：**隱藏**。
    - 關閉鈕（36×36，圓角 10，lucide `x` 18 `--pv-text-primary`）。
- **彈窗身體**：水平兩欄。
  - 左：報告欄，`flex:1`，`--pv-bg-page`，直向，間距 20，padding 28。
  - 右：寬 380 的右欄，**跟主畫面右欄同一個元件、同一份狀態**（訊息、決定卡、輸入區），讓使用者邊看邊選。

**(b) 報告欄由上而下**：

1. **模擬說明條**：同 5.1 (c)。
2. **辯論卡**（`HuzSB`）：
   - 卡片：白底，`1px solid --pv-border-card`，圓角 24，直向，`overflow:hidden`，`position:relative`。
   - **題目帶**：高 72，padding `0 24`，間距 12，底 `--pv-action-primary`，垂直置中。
     - 左：「第 i 題，共 n 題」12/600 `--pv-on-dark-muted`。
     - 中：題目 22/800 白，置中。**對應** `questions[i].text`。
     - 右：`chevron-left`／`chevron-right` 16，間距 6。可按是白色，到底了用 `--pv-on-dark-muted`。
     - 切題目時，整張卡和下面 3、4、5 段都換成那一題。
   - **兩陣營**（`pdj23`）：左右等寬兩欄。
     - 左（正方）：底 `--pv-bg-selected`，直向，間距 16，padding `24 24 28 24`，水平置中。
     - 右（反方）：底 `--pv-bg-well`，同樣排法。
     - 陣營名：30/800。正方 `--pv-text-brand`，反方 `--pv-text-primary`。**對應** `pro_label`／`con_label`。
     - 插圖（高 188，圓角 16，1.5px 框）：**隱藏**。我們不產生圖片，設計用的 `camp-self.png`／`camp-wait.png` 是示範圖。
     - 數字行（間距 8）：
       - 「正方 <pro_turns> 則模擬發言」14/800（正方 `--pv-text-brand`，反方 `--pv-text-primary`）。
       - 設計還有一句立場說明（「會，拍一下就好」12/500）：schema 沒有這個欄位，**隱藏**。
     - **成員卡**（直向，間距 10）：
       - 哪些人放哪邊：這一題 `turns` 裡，每個人設**最後一則發言**的 `stance`。`pro` 放左、`con` 放右；`neutral` 不放進陣營，只出現在 3 的光譜。
       - 卡片：白底，圓角 14，padding 12，間距 10。
       - 頭像：40×40 圓，`1.5px dashed`，中間是名字第一個字（15/800）。
         - 正方：底 `--pv-bg-selected`、框 `--pv-brand-primary`、字 `--pv-text-brand`。
         - 反方：底 `--pv-bg-well`、框 `--pv-done`、字 `--pv-done-text`。
         - **[a11y]** 設計的反方字是 #85848E，在 #F4F4F2 上只有 3.35，改成 `--pv-done-text`（#6F6E78，4.56）。
       - 名字列（間距 8）：
         - 名字 14/800：`name`。
         - 說明 12/500 `--pv-text-muted`：「<age> 歲・第 <round> 輪」。`age` 是 null 就省略「<age> 歲・」；round 是那則發言的 `round`。
       - 發言：13/500，行高 1.5，`「<turn.text>」`。
       - 卡尾（間距 8）：
         - 依據：12/700 `--pv-text-brand`，「依據 <網域> 原文 <n> 則」。**對應** `grounded_in`，網域取第一則的 `url`；點了開那個網址。
           - 設計寫「出自 Dcard 原文 2 則」。用「依據」不用「出自」，因為發言本身是模擬的，不是從原文抄來的。
           - `grounded_in` 是空的：改寫「沒有引用原文」，12/500 `--pv-text-muted`。
         - **換邊標籤**：padding `2px 8px`，膠囊，底 `--pv-success-bg`；lucide `arrow-left-right` 13 加 12/700，都是 `--pv-success`。
           - 文字「第 <round> 輪換邊」。
           - 規則：這個人設在這一題的發言裡，第一次出現跟他第一則發言不同的 `stance`（不算 neutral），round 取那一則。
           - 程式從 `turns` 算，不是模型直接說的。
     - **VS 圓章**：56×56 圓，白底，`1px solid --pv-border-card`，`--pv-shadow-card-raise`，「VS」。
       - `position:absolute`，水平在兩欄交界正中。
       - 插圖隱藏後，垂直對齊陣營名那一行的中心（設計是對齊插圖中心）。
   - **陣營總覽**（`a6jPo`）：直向，間距 14，padding `22 24 20 24`。
     - **拔河條**（間距 16，`align-items:end`，高 42）：
       - 兩個膠囊條，寬度比例＝`pro_turns : con_turns`，各自最少 200px。
       - 正方條：
         - 高 34，底 `--pv-pro-tint`，padding `0 18 0 52`，間距 8。
         - 內容：「正方」14/800、空白、「<pro_turns> 則」13/800，都是 `--pv-text-brand`。
         - 左邊疊一個 42×42 圓：`--pv-brand-primary`，lucide `thumbs-up` 21 白，`left:-2px; top:-8px`。
       - 反方條：
         - 底 `--pv-bg-muted`，padding `0 52 0 18`。
         - 內容：「<con_turns> 則」、空白、「反方」，都是 `--pv-text-secondary`。
         - 右邊疊 42×42 `--pv-done` 圓，加 `thumbs-down`。
       - 設計在條內還有立場說明（12/600），沒有欄位，**隱藏**。
       - 圓形圖示是裝飾：旁邊有「正方／反方」文字，白圖示對 #E28F40 只有 2.55 也不影響理解。
     - **站邊名單**（間距 16，兩組）：
       - 左組「站在正方的發言」，右組「站在反方的發言」（靠右）。標題 12/700 `--pv-text-muted`。
       - 每人間距 14。頭像 32×32 圓，1.5px **實線**框（顏色同成員卡）。名字 13/700，加「<n> 則」11/500 `--pv-text-muted`，n＝這個人在這一題、這一邊的發言數。
       - 設計的第三行（「2 則・第 3 輪被說動」）只在有換邊時加「・第 <round> 輪換邊」。
     - **總結句**（13/500，行高 1.6）：設計是「辯論後正方略多，但兩個前提沒談攏…」。schema 沒有每題總結，**隱藏**。
3. **光譜與結果**（`NFQty`，水平兩欄，間距 16，等寬）：
   - **左：立場光譜卡**（`bM5oA`）：
     - 卡片：白底，`1px solid --pv-border-card`，圓角 20，padding 18，直向，間距 12。
     - 標題列：「立場光譜：<題目>」14/700，行高 1.45；右邊加「AI 估計」虛線標籤（必加，數字是模型估的）。
     - **圖**：每個人設一行，行距 32。
       - 刻度字：「反對」「中立」「支持」12/500 `--pv-text-muted`。
       - 名字：13/700，寬 56。
       - 軸線：152×1，`--pv-axis-track`；中間刻度 1×11，`--pv-axis-tick`。
       - 前後兩點：
         - 辯論前：11px 白點，`2px solid --pv-done`。
         - 辯論後：13px 實心 `--pv-brand-primary`。
         - 兩點之間連一條 3px `--pv-brand-primary` 的線。
       - 右邊數字：Manrope 12/800 `--pv-text-brand`，＝after − before（例 +60、−40；負號用全形「−」）。
       - 位置換算：`x = 56 + (值 + 100) / 200 × 152`。
       - **對應** `stance_before`／`stance_after`。
       - 只畫 |after − before| ≥ 10 的人，依變動大小排序，最多 4 人。都沒變就寫「這一題沒有人改變立場」（13/500 `--pv-text-muted`）。
     - **圖例**：前點、「辯論前」、`arrow-right` 12、後點、「辯論後」，12/500 `--pv-text-muted`。
     - **「誰改變了立場？」**：14/700。下面一句 13/500，行高 1.6，`--pv-text-secondary`，由前端照數字組：
       - 句型：「<name>從<區>移到<區>」，多人用「；」接。
       - 區的劃分：≤ −34 是反對、−33～33 是中立、≥ 34 是支持。
       - 同區內移動寫「<name>往<支持／反對>移了 <n>」。
       - 設計稿的解釋句（「聽到『拍藥袋就好』後軟化」）是模型的話，沒有欄位，**不畫**。
   - **右：結果欄**（直向，間距 16）：
     - **「兩邊都同意」卡**（`K57Dz`）：
       - 卡片：白底，框同上，圓角 20，padding `20px 22px`，間距 10。
       - 標題 15/800。
       - 每條：lucide `check` 15 `--pv-success`，加 13/500 文字，間距 8。**對應** `common_ground[]`。
       - 空的：整張卡不畫。
     - **抽查卡**（「抽查：這句像真人說的嗎？」、「像／不像」、「已抽 6 句，像 5 句」）：**隱藏**（待後端：沒有地方存使用者的抽查結果，前端自己記也沒有意義）。
       - 隱藏後，「兩邊都同意」卡撐滿右欄高度。
4. **其他題目卡**（`pos1L`）：
   - 卡片：白底，框同上，圓角 24，padding `20px 24px`，直向，間距 6。
   - 只有一題時整張卡不畫。
   - **標題列**：「其他發言選邊站」17/800；空白；圖例「橘＝正方　灰＝反方」12/500 `--pv-text-muted`。
   - **每題一列**（目前這一題以外的題目）：
     - 樣式：間距 14，padding `12px 0`，除了最後一列都有下邊線，垂直置中。
     - 題名：寬 160（設計是 96，我們的題目比較長），直向，間距 1。
       - 「第 k 題」12/700 `--pv-text-muted`；
       - 題目 14/700，最多 2 行。
     - 左選項：寬 150，靠右，間距 6。`pro_label` 13/700 `--pv-text-brand`，加「<pro_turns> 則」12/500 `--pv-text-muted`。
     - 比例條：`flex:1`，高 10，間距 3。
       - 左段 `--pv-brand-primary`、右段 `--pv-disabled-text`，圓角 5。
       - 寬度比例＝`pro_turns : con_turns`。
     - 右選項：寬 170，間距 6。「<con_turns> 則」12/500 `--pv-text-muted`，加 `con_label` 13/700。
     - 點一列：上面的辯論卡切到那一題。
5. **待驗證假設卡**（`E57LY`）：
   - 卡片：白底，框同上，圓角 20，padding `20px 22px`，間距 10。
   - 標題列（間距 8）：「沒談攏，轉成待驗證假設」15/800，加「模擬」虛線標籤（設計原樣）。
   - **對應** `hypotheses[]`，全部列出（不只目前這題）。每條：
     - 樣式：間距 8，垂直置中。
     - 文字：13/500，行高 1.5，`flex:1`。
     - 右邊小按鈕：padding `3px 10px`，膠囊，白底，`1px solid --pv-border-strong`；`arrow-right` 12，加 12/600。
       - 文字依 `needs`：`questionnaire`「加入專家問卷」、`interview`「加入訪談大綱」、`evidence`「加入真人資料」。
       - 按了＝在右欄決定卡勾選對應的 `hyp-N`。
       - 已勾選時：按鈕改「已加入」，加 `check` 12，框和字改 `--pv-success`。再按一次取消。

**(c) 右欄決定卡（第二層，`oKK6P`）**：

- 樣式同第 3 步決定卡。
- **第 1 題**：「產品先服務哪一種人？」17/800，行高 1.4，padding `4px 0`。
  - **對應** `preview.group="focus"` 的選項，單選，可以不選。
  - 每個選項：
    - 樣式：padding `10px 12px`，圓角 12，白底，間距 12，垂直置中。
    - 選中：選項框 `1.5px solid --pv-action-primary`；radio 20×20 白底圓，`6px solid --pv-action-primary`（看起來是粗外圈）。
    - 未選：選項沒有框；radio `1.5px solid --pv-border-strong`。
    - 文字直向，間距 2：
      - `label` 14/700。
      - `desc` 12/500 `--pv-text-muted`（設計「正方 7 則・拍藥袋就能解」，用後端給的）。
- **第 2 題**：
  - 標題列：padding-top 12，間距 8。「哪些假設要排進驗證？」17/800；右邊「已選 n / N 個」13/500 `--pv-text-tertiary`。
  - **對應** `preview.group="hypothesis"` 的選項，複選，勾選樣式同第 3 步。
  - 跟報告欄 5 的「加入…」按鈕是同一份勾選狀態。
- **還沒驗證**：同第 3 步，但標籤改「AI 模擬」，說明「<personas 數> 個人設都是模擬出來的，結論要靠真人確認。」
- **按鈕列**：
  - 次要按鈕（padding `0 14`）：「直接產出產品計劃」，送 `option_ids:["skip"]`（略過第 4～6 步剩下的驗證，直接做概念書）。
  - 主要按鈕：「用問卷進行假設驗證」。
    - 送 `option_ids:[focus 選中的 id（如果有）, …勾選的 hyp-N]`。
    - 一個假設都沒勾時停用，文字改「至少勾 1 個假設」。
  - 送出成功就關閉彈窗。

---

## 6. 第 5 步：競品缺口與專家問卷

pen.dev：`TVWZf`（畫面 `NmTxF`，1440×1496，中間區可捲動）。外殼同第 3 步。

**資料**：架構師對照表 §4.4。

- 交接物 `gap_questionnaire`：
  - `matrix:{features[], competitors[], cells[][], basis}`：`cells` 每格是 `has`、`partial`、`none` 或 `unknown`，由程式從研究報告組。模型沒提到的是 `unknown`，**不是** `none`。
  - `opportunities[]`：`{id, text, pain_index|null, to_verify, evidence_count}`。
  - `gaps[]`：`{id, question, kind:"info_gap"|"ai_only"|"evidence_sufficient", reason, hypothesis_id|null}`。
  - `questions[]`：`{id, gap_id, text, helps_with, drafted_by:"ai"}`。
  - `invites`：一定是空陣列。
  - `delivery:{mode:"copy", note}`。
- 把關點 **expert_decide**（單選）：`export`（複製／下載題目，`GET /projects/{id}/questionnaire.md`）、`interview`（下載訪談大綱）、`skip`。

> **本機 Demo 不會寄出任何東西**（`invites` 一定是空的）。設計裡「寄給 2 位藥師」「林藥師您好」「連結免註冊，7 天有效」「填完會收到彙整摘要」都**不能出現**。

### 6.1 中間區

**(a) 標題列**：

- 標題「競品與產品機會點」：`--pv-type-page-title`。
- 副標：設計是「4 個競品・1,240 則商店評價・4 件事 AI 答不出來」。**對應**「<competitors 數> 個競品・<questions 數> 件事要問真人」。沒有評價則數，不寫。
- 匯出鈕：**隱藏**。

**(b) 競品矩陣卡**（`eti2x`）：

- 卡片：白底，`1px solid --pv-border-card`，圓角 24，直向，`overflow:hidden`。
- **表頭列**：高 48，下邊線 `1px solid --pv-table-head-line`。
  - 第一格寬 136，padding `0 12 0 24`；其他格平分寬度，padding `0 12`。
  - 字：12/700 `--pv-text-muted`。
  - 第一格「功能」；其他格是 `matrix.competitors[]`。
  - 競品名可以點，連到研究報告裡那一家的 `url`（開新分頁；沒有 url 就不能點）。
  - **對應** `matrix.competitor_meta[]`（跟 `competitors` 同順序，`{name, url|null, ai_inferred}`；架構師 12/20 定案）。
    - 有 `url` 才能點。
    - `ai_inferred=true` 時，名字下面加一行 11/700 `--pv-text-brand`「AI 推測」。
- **資料列**：每列高 46，下邊線 `1px solid --pv-border-default`。**對應** `matrix.features[]`。
  - 第一格：功能名 13/700 `--pv-text-primary`。
  - 其他格依 `cells[列][欄]` 畫：

| 值 | 畫法 |
|---|---|
| `has` | lucide `check` 15 `--pv-text-secondary` |
| `partial` | 14×14 圓，`1.5px solid --pv-text-secondary`，左半邊填滿（`background: linear-gradient(90deg, var(--pv-text-secondary) 50%, transparent 50%)`） |
| `none` | lucide `minus` 15 `--pv-text-tertiary` |
| `unknown` | 「未知」12/500 `--pv-text-tertiary`（設計沒畫。不能畫成 `minus`，那代表「沒有」） |

- **「本案概念」欄**（設計最右欄）：
  - 整欄底 `--pv-bg-soft`；表頭「本案概念」12/800 `--pv-text-primary`。
  - **對應** `matrix.ours[]`（跟 `features` 同順序；架構師 12/20 定案）。程式把功能對到研究報告的 MVP 建議：

| 值 | 畫法 |
|---|---|
| `yes`（must） | lucide `check` 17 `--pv-text-primary` |
| `to_verify`（should） | 「待驗證」13/700 `--pv-text-brand` |
| `later`（could） | 「後續」13/700 `--pv-text-primary` |
| `null`（對不到） | lucide `minus` 15 `--pv-text-tertiary` |

  - 這時候還沒選 MVP，所以圖例列右邊的依據說明要加一句（見下）。
  - 「最常見抱怨」列的這一格畫 `minus`。
- **「最常見抱怨」列**（最後一列）：
  - 每一家取 `research_report.competitors[].user_complaints[0]`，13/500 `--pv-text-secondary`。
  - 沒有資料的格子寫「沒有資料」，用 `--pv-text-tertiary`。
  - 每一家都沒有：整列不畫。
- **圖例列**：padding `12 24 14 24`，間距 16。
  - 依序：有（check 14）、部分做到、沒有（minus）、**未知**（新增），字 12/500 `--pv-text-muted`，圖示間距 6。
  - 空白。
  - 右邊依據說明：設計是「依官方說明與 1,240 則商店評價整理」。
    - 改成「依研究報告整理；沒提到的標成未知。本案概念欄依研究報告的 MVP 建議，還沒選」12/500 `--pv-text-muted`。
    - 太長時第二句換行。

**(c) 產品機會點**（`e3THS`）：直向，間距 14。

- 標題「產品機會點」18/800。
- 卡片排成 3 欄格線，間距 16；超過 3 張就換行。
- **每張卡**：
  - 樣式：白底，`1px solid --pv-border-card`，圓角 20，padding 18，直向，間距 12，最小高度 184。
  - 「機會 i」12/700 `--pv-text-muted`。
  - 內容：15/700，行高 1.5。**對應** `text`。
  - 待驗證：12/500，行高 1.5，`--pv-text-muted`，「待驗證：<to_verify>」。設計分成「待訪談驗證」「待專家問卷驗證」；我們沒有欄位標要用哪種方式驗，統一寫「待驗證」。
  - **卡底**（推到最下面）：lucide `corner-down-left` 14，加「痛點 <pain_index+1>・<evidence_count> 則引用」13/700，都是 `--pv-text-brand`，間距 6。
    - 點了回第 3 步，選中那一群。
    - `pain_index` 是 null 就不畫卡底。
- 沒有任何機會點：**誠實空狀態**「研究報告沒有整理出機會點」14/500 `--pv-text-muted`。

**(d) 專家問卷**（`XP8p3`）：直向，間距 14。

- 標題「專家問卷」18/800。
- 副標 14/500 `--pv-text-muted`：「AI 答不出來的 <questions 數> 件事，請真人專家回答」。
- 下面左右兩欄，間距 16。
- **左：缺口與題目卡**（`yTGxh`）：
  - 卡片：白底，框 `--pv-border-card`，圓角 20，padding 16，直向，間距 8。
  - **卡頭**（padding `0 0 4 2`）：
    - 「缺口與問卷題目」15/800。
    - 下面 12/500 `--pv-text-muted`：「<gaps 數> 個缺口・問 <questions 數> 題・約 <questions 數> 分鐘」。分鐘數＝題數 × 1，是固定規則，所以寫「約」。
    - 右邊虛線標籤（高 24，padding `0 10`）：lucide `sparkles` 12，加「題目由 AI 草擬」12/700 `--pv-text-brand`。**一律顯示**。
  - **每個缺口一列**：間距 12，padding `10px 12px`，圓角 12，垂直置中。
    - 排序：`info_gap`、`ai_only`、`evidence_sufficient`。

| `kind` | 外框／底 | 狀態字 |
|---|---|---|
| `info_gap` | `1px solid --pv-error` | 「資訊缺口，建議詢問」12/600 `--pv-error` |
| `ai_only` | `1.5px dashed --pv-brand-primary` | 「只有 AI 模擬」12/600 `--pv-text-brand` |
| `evidence_sufficient` | 底 `--pv-bg-muted`，沒有框 | 「證據充足」12/600 `--pv-text-muted` |

  - 每列的內容，由左到右：
    - 缺口欄：寬 176，直向，間距 3。`question` 13/600，行高 1.45；下面是狀態字。
    - lucide `arrow-right` 14 `--pv-text-tertiary`。
    - 有對應題目（`questions[].gap_id` 等於這個缺口）時：
      - 「Q<n>」Manrope 13/800 `--pv-text-brand`；
      - 題目 13/600，行高 1.5，`flex:1`。
    - `evidence_sufficient`：箭頭後面寫「不問專家，公開資料已經答得出來」13/500 `--pv-text-muted`。
      - 這一列的 `reason` 放在 `title` 提示裡（滑過時顯示）。
    - 鉛筆圖示（編輯題目）：**隱藏**（待後端：沒有改題目的 API；下載的題目是後端產的）。
  - 撐滿空白後，卡底一行 12/500 `--pv-text-secondary`。
    - 設計是「邀請：藥師 2 位（連結免註冊，7 天有效）」，不實。
    - 改成 `delivery.note` 原文（「本機 Demo 無法寄出連結；請複製或下載題目自行寄出，回收後在第 6 步貼回或上傳」）。
- **右：手機預覽欄**（寬 232，直向，間距 10）：
  - 欄頭（間距 6，padding `0 2`）：lucide `smartphone` 16 `--pv-text-secondary`、「問卷手機預覽」14/800。
    - 旁邊的說明設計是「專家收到的樣子」。我們不會寄，改成「示意，系統不會寄出」12/500 `--pv-text-muted`。
  - **手機框**：底 `--pv-action-primary`，padding 8，圓角 34。
  - **螢幕**：白底，圓角 27，padding `22 16 18 16`，直向，間距 10。由上而下：
    1. 「ProdVigator・專家問卷」11/500 `--pv-text-muted`。
    2. 問候：設計「林藥師您好」。我們沒有對象名字，寫「您好」17/800。
    3. 說明 12/500，行高 1.6，`--pv-text-secondary`：「只要約 <n> 分鐘，您的專業會補上這個專案的 <n> 個缺口。」
    4. 進度條：高 4，底 `--pv-bg-muted`，圓角 2；已完成段 `--pv-action-primary`，寬＝目前題號 / n。
    5. 「k / n」Manrope 11/500 `--pv-text-muted`。
    6. 題目 14/700，行高 1.5。**對應** `questions[k].text`。
    7. 「這題會補：<helps_with>」11/500 `--pv-text-muted`。
    8. 回答框：高 88，padding 10，圓角 10，`1px solid --pv-border-strong`。
       - 設計裡的示範答案（「用法寫 BID、TID…」）是假的，**不畫**。
       - 只放提示字「專家在這裡回答」12/500 `--pv-text-tertiary`，不能輸入。
    9. 「下一題」按鈕：寬滿，高 40，圓角 10，`--pv-action-primary`，14/700 白。按了預覽切到下一題，最後一題後回到第 1 題。
    10. 結尾「填完會收到這個專案的彙整摘要，當作小小謝禮。」：**隱藏**（我們做不到這個承諾）。

### 6.2 右欄：決定卡

只在 `pending_action.kind="expert_decide"` 時出現。樣式同第 3 步決定卡。

- **題目**：17/800，行高 1.4，padding-top 4。
  - 設計是「要把這 4 題寄給 2 位藥師，用問卷進行假設驗證嗎？」，不實。
  - 改成「這 <n> 題要怎麼問真人？」（有 `checkpoint.question` 時用它）。
- **說明**：13/500，行高 1.6，`--pv-text-secondary`。設計是「題目看過沒問題的話，我就寄出。」，改成「系統不會寄出。下載題目自己問專家，收回答案後在下一步貼回或上傳。」
- **按鈕列**（padding-top 6，間距 8，靠右）：
  - 次要按鈕「改用訪談」：設計寫「直接進行訪談」。
    - 送 `option_ids:["interview"]`。
    - 同時下載 `GET /projects/{id}/interview-outline.md`（把問卷題目轉成開放式訪談題，由程式組）。
  - 主要按鈕「下載問卷題目」：設計寫「寄出問卷」。
    - 先下載 `GET /projects/{id}/questionnaire.md`，再送 `option_ids:["export"]`。
- **略過**（設計沒畫，按鈕列左邊）：文字連結「先不問，直接往下」13/700 `--pv-text-brand`，送 `option_ids:["skip"]`。
- **送出之後**：
  - 選 export／interview：流程停在第 6 步等使用者補真人資料（不會自動等回覆）。
  - 選 skip：概念書會寫明「尚未用真人驗證」。

---

## 7. 第 6 步：真人證據與證言回查（兩層）

pen.dev：`T7WAn4`。

- 第一層「報告入口」：畫面 `yXwb9`。
- 第二層「完整報告」：彈窗 `Izg7k`，蓋在畫面 `nmV0k` 上。

外殼同第 3 步。

**資料**：架構師對照表 §4.5。

- 交接物 `evidence_report`：
  - `files[]`：`{id, name, kind:"transcript"|"survey_csv"|"note", size, sha256, uploaded_at, consent:{scope, reviewer|null}}`。
  - `testimonies[]`：`{id, quote, file_id, locator:{line_start, line_end}, respondent_label, extracted_by:"ai"|"user", review_status:"pending"|"verified"|"rejected", hypothesis_ids}`。
  - `findings[]`：`{id, statement, stance:"support"|"refute"|"mixed", testimony_ids, respondent_count, status:"verified"|"pending_review"|"unverified"}`。
  - `counts:{files, respondents, verified, pending}`、`empty`。
- API：
  - 上傳：`POST /projects/{id}/evidence/files`。multipart 欄位 `file`、`consent_scope`、`reviewer?`、`respondent_label?`；只收 txt／md／csv，1 MB 以內；音訊、影片、圖片回 415。
  - `GET /projects/{id}/evidence`。
  - 刪除：`DELETE …/evidence/files/{fid}`。
  - 擷取：`POST …/evidence/extract`，回 202。
  - 審核：`POST …/evidence/testimonies/{tid}/review {review_status}`。
  - 看原文：`GET …/evidence/files/{fid}/raw?line=N`。
- 把關點 **evidence**：`adopt`、`skip`。沒有任何真人資料時只有 `skip`。

> **設計稿這一步的不實內容很多，下面都不能出現**：
> - 錄音檔 mp3、錄影 mp4、影片片段播放器：只收文字檔。
> - 「只在你們的環境裡處理」「機敏・地端處理」：擷取證言要送雲端模型。
> - 問卷統計圖（7／10 位、平均排名 1.4、長條圖）：schema 沒有問卷統計。
> - 「真人 10 位」：人數只能用 `counts.respondents`，是程式算的。

### 7.1 第一層：報告入口

**(a) 標題列**：

- 標題「研究報告」：`--pv-type-page-title`。
- 副標：設計「1 份報告・5 個已上傳檔案」。**對應**「<counts.files> 個已上傳檔案・<counts.respondents> 位受訪者已核可」。
- 匯出鈕：**隱藏**。

**(b) 報告入口卡**（`ck0HJ`）：

- 樣式同第 4 步入口卡。點整張卡或「開啟報告」開第二層。
- 標題「需求驗證結果」20/800。
- 數字行：「v<版本>・<files 數> 份資料・<testimonies 數> 則證言」。
- **重點句**（16/700，行高 1.5）：第一個 `status="verified"` 的 finding 的 `statement`；沒有就用第一個 finding，句尾加「（待複核）」。
- **三個數字格**（`H5rfAA`，間距 10，平分）：
  - 每格樣式：底 `--pv-bg-page`，圓角 14，padding `12px 14px`，直向，間距 2。
  - 數字列（間距 4，底對齊）：數字 Manrope 26/800；單位 13/700 `--pv-text-secondary`，外包 `padding-bottom:5`。
  - 說明：13/500，行高 1.45，`--pv-text-muted`。
  - 設計的三格（「7／10 位覺得自己查藥很難」「6 位說藥名太像」「1.4 平均排名」）是問卷統計，我們沒有。改放 `counts` 裡程式算的數：

| 數字 | 單位 | 說明 |
|---|---|---|
| `counts.respondents` | 位 | 受訪者（已核可證言） |
| `counts.verified` | 則 | 已核可的證言 |
| `counts.pending` | 則 | 等你複核的證言 |

- **下排**：
  - 左邊狀態標籤（高 30，padding `0 12`，膠囊，13/700）：
    - `counts.pending > 0`：「<n> 則待複核」，底 `--pv-warning-bg`，字 `--pv-warning`。
    - 都審完了：「全部已複核」，底 `--pv-success-bg`，字 `--pv-success`。
  - 右邊「開啟報告」按鈕（同第 4 步）。

**(c) 沒有真人資料**（`empty=true`）：入口卡換成**誠實空狀態卡**。

- 樣式：白底，`1px solid --pv-border-card`，圓角 24，padding `24px 28px`，直向，間距 14。
- 圖示格 56（同入口卡），lucide `file-text`。
- 標題「還沒有真人資料」20/800。
- 說明 14/500，行高 1.6，`--pv-text-secondary`，照架構師的句子：「你可以上傳訪談逐字稿，或略過這一步（概念書會標明『尚未用真人驗證』）。」
- 按鈕（靠右，間距 8）：
  - 次要「略過這一步」：送 `option_ids:["skip"]`。
  - 主要「上傳逐字稿」：打開 (d) 的上傳表單。

**(d) 已上傳檔案**（`yRAiJ`）：直向，間距 10。

- **標題列**（間距 10）：
  - 「已上傳檔案」13/700。
  - 說明 12/500 `--pv-text-muted`：設計是「5 個・只在你們的環境裡處理」，**不實**。改成「<n> 個・擷取證言時，內容會送到雲端模型處理」。
- **檔案 chip**：自動換行，間距 8。
  - 樣式：padding `8px 10px`，間距 8，白底，`1px solid --pv-border-card`，圓角 8，垂直置中。
  - 圖示 16 `--pv-text-secondary`，依 `kind`：`transcript` 用 lucide `file-text`、`survey_csv` 用 `file-spreadsheet`、`note` 用 `sticky-note`。
  - 檔名 13/500。
  - 刪除：lucide `x` 14 `--pv-text-tertiary`。
    - 第一次按，chip 變成「確定刪除？」13/700 `--pv-error`；再按一次才送 `DELETE`。不要用瀏覽器的 confirm 對話框。
    - 刪檔會連同它的證言一起刪，所以「確定刪除？」旁邊加一行 `title` 提示：「這個檔案的證言也會一起刪掉」。
- **上傳 chip**：
  - 樣式：padding `8px 12px`，間距 6，圓角 8，`1px dashed --pv-border-strong`；lucide `plus` 14，加「上傳檔案」13/600，都是 `--pv-text-secondary`。
  - 按了在 chip 下方展開**上傳表單**（設計沒畫）：
    - 卡片：白底，`1px solid --pv-border-card`，圓角 16，padding 16，直向，間距 12。
    - 欄位標題 12/700 `--pv-text-muted`；輸入框高 40，圓角 10，`1px solid --pv-border-card`，14/500。
    - 欄位：
      1. 檔案：`accept=".txt,.md,.csv"`。說明「只收逐字稿文字檔（txt、md、csv），1 MB 以內」12/500 `--pv-text-muted`。
      2. **同意範圍**（必填）：提示字「例：專案內部＋交付摘要」。
      3. 審核人（選填）。
      4. 受訪者代號（選填）：提示字「例：第 2 位受訪者」。
    - 「上傳」：主要按鈕，同意範圍沒填時停用。
  - 上傳成功：自動送 `POST …/evidence/extract`。右欄 Agent 狀態顯示「研究大師 擷取證言中」。
  - 回 415：表單下方 12/600 `--pv-error`「請先轉成逐字稿文字檔」（照後端的訊息）。

**(e) 右欄決定卡**：只在 `pending_action.kind="evidence"` 時出現。樣式同第 3 步。

- 題目「要用此研究結論開始設計產品嗎？」17/800。
- 說明 13/500，行高 1.6，`--pv-text-secondary`：
  - `counts.pending > 0`：「還有 <n> 則證言待複核。要先採納這個結論往下走嗎？」
  - 都審完了：「證言都複核過了，可以往下走。」
- 按鈕：
  - 次要「直接採納並進行下一步」：送 `option_ids:["adopt"]`。
  - 主要「開啟報告」：開第二層。
  - 按鈕列左邊加文字連結「略過這一步」13/700 `--pv-text-brand`：送 `["skip"]`。
- `empty=true` 時：
  - 題目改「要略過真人驗證嗎？」。
  - 只有一個主要按鈕「略過這一步」（送 `skip`）。沒有 adopt 選項。
- 設計的訊息裡有「真人 1 位」標籤加「看證言」連結（`SGH6g`）：我們的訊息是純文字，**不畫**。

### 7.2 第二層：完整報告彈窗

彈窗外框、遮罩、頭、兩欄排法都同第 4 步 5.2 (a)。

- 標題「需求驗證結果」。
- 數字行：「<files 數> 份資料・<testimonies 數> 則證言・<counts.pending> 則待複核」。
- 版本選單**對應** `evidence_report` 的版本。

**報告欄由上而下**：

1. **資料來源列**（`E89oG`）：
   - 樣式：白底，`1px solid --pv-border-card`，圓角 16，padding `14px 18px`，間距 12，垂直置中。
   - 圖示格 36（同彈窗頭）。
   - 文字直向，間距 2：
     - 設計「需求驗證問卷」，改「真人資料」15/800。
     - 下面 13/500 `--pv-text-muted`：「<files 數> 個檔案：逐字稿 <n>、問卷 <n>、筆記 <n>」，0 的類別不寫。
   - 右邊「真人 <counts.respondents> 位」標籤：padding `3px 9px`，膠囊，底 `--pv-evidence-human`，12/700 白。respondents 是 0 就不畫。
2. **結論卡**（`RP4nQ`，「結論」加一句 18/700）：**隱藏**。schema 沒有總結論，各條結論在下面的表格裡。
3. **三張問卷統計卡**（`MyjUn`：長條圖、排序、開放題）：**隱藏**（待後端：問卷 csv 的統計不在 schema 裡）。
4. **篩選列**（`zxq8Y`）：間距 4，垂直置中。
   - 篩選膠囊：高 36，padding `0 14`。
     - 選中：底 `--pv-bg-muted`，14/700 `--pv-text-primary`。
     - 其他：透明，14/500 `--pv-text-secondary`。
   - 設計是「全部／真人／AI 推測／待複核」。改成依 `findings[].status`：「全部 <n>」「已驗證 <n>」「待複核 <n>」「還沒驗證 <n>」，0 的也照畫。
   - 右邊「輪次：全部」下拉：**隱藏**（我們沒有輪次資料）。
5. **結論表**（`VhSMz`）：
   - 卡片：白底，框 `--pv-border-card`，圓角 24，padding `8 12 12 12`。
   - **表頭**：高 40，下邊線 `--pv-table-head-line`，字 12/700 `--pv-text-muted`，每格 padding `0 12`。欄位改成：

| 設計的欄 | 我們的欄 | 寬 | 內容 |
|---|---|---|---|
| 結論 | 結論 | `flex:1` | `statement` 14/600；前面 lucide `chevron-right` 16 `--pv-text-muted`，展開時換成 `chevron-down` |
| 來源 | 來源 | 132 | `respondent_count > 0`：「真人 <n> 位」（同上的深色標籤）；是 0：「沒有證言」12/500 `--pv-text-tertiary` |
| 輪次 | 立場 | 76 | `stance`：support「支持」、refute「反駁」、mixed「兩面」，14/500 `--pv-text-secondary` |
| 版本 | — | — | **隱藏**，沒有每條結論的版本 |
| 狀態 | 狀態 | 108 | 狀態標籤（padding `2px 8px`，膠囊，12/700）：`verified`「已驗證」用 success 色組；`pending_review`「待複核」用 warning 色組；`unverified`「還沒驗證」底 `--pv-bg-muted`、字 `--pv-text-primary` |

   - **資料列**：高 52，下邊線 `1px solid --pv-border-default`。點一列展開或收起。
     - 排序：`pending_review` 在最上面（設計「待複核的放最上面」），再來 `verified`、`unverified`。
   - **展開區**（`yiVVX`）：
     - 外框：`padding-bottom:14`，下邊線同資料列。
     - 內框：底 `--pv-bg-well`，圓角 16，padding 16。
     - 設計左邊是 248 寬的影片片段（播放鈕、時間軸、「03:12 – 03:31」）：**隱藏**。我們只有文字檔。
     - 右邊改成這條結論的**證言列表**（`testimony_ids`），直向，間距 16。預設只展開第一則，其他收在「看另外 <n> 位」底下。
     - 每則證言：
       - 引文：16/700，行高 1.6，`「<quote>」`。
       - 出處：13/500 `--pv-text-muted`，「<respondent_label>・<檔名> 第 <line_start>–<line_end> 行」。
       - **同意資訊列**（間距 24，三組；每組直向、間距 2，標題 12/700 `--pv-text-muted`，內容 13/600）：
         - 「同意範圍」：`file.consent.scope`。
         - 「審核人」：`file.consent.reviewer`，沒有寫「未指定」。
         - 第三組：設計是「處理方式：機敏・地端處理」，**不實**。改成「擷取方式」：`extracted_by="ai"` 寫「AI 擷取，程式已比對原文」，`user` 寫「手動」。
       - **審核列**（間距 8，垂直置中）：
         - 狀態標籤：
           - `verified`：「已核可」，加 `check` 13，success 色組；
           - `pending`：「待你複核」，warning 色組；
           - `rejected`：「已退回」，底 `--pv-error-bg`、字 `--pv-error`。
         - 說明 12/500 `--pv-text-muted`：「AI 找出的句子已比對過原檔，一字不差；你看過核可才算數」。設計原句「研究員已對過原文與畫面」不適用。
       - **按鈕**（間距 8）：
         - 「核可」（次要按鈕高 36）：送 `review {review_status:"verified"}`。
         - 「退回」（同樣式）：送 `"rejected"`。
         - 已經是那個狀態的按鈕不畫。
         - 「看原文」（文字按鈕高 36，padding `0 14`，13/700 `--pv-text-secondary`）：在展開區下方顯示 `GET …/raw?line=<line_start>` 回來的那段原文。
           - 樣式：白底，圓角 12，padding 12，13/500，行高 1.6，Noto Sans TC。
           - 引文所在的行底色 `--pv-bg-selected`。
         - 設計的「調整片段」：**隱藏**（沒有改起訖的 API）。
   - 沒有任何 finding（有上傳檔案但還沒擷取完）：表格位置顯示「研究大師正在擷取證言，完成後會出現在這裡」14/500 `--pv-text-muted`。

**右欄決定卡（第二層）**：

- 題目、說明同 7.1 (e)。
- 按鈕：
  - 次要：設計寫「修改」。我們不能改結論，改成「略過這一步」，送 `skip`。
  - 主要：「採納結論」，送 `adopt`。

## 8. 第 7 步：概念書與方向決策（兩層，含 7b Persona 版）

pen.dev：`t6z5CB`。

- 第一層「概念書入口」：畫面 `OtEI0`。
- 第二層「完整概念書」：彈窗 `JaOOt`，蓋在畫面 `uFY6n` 上。
- 7b Persona 版：`c3OvM`。

外殼同第 3 步。設計稿左欄目前項畫成「產品需求」，但概念書是研究的產物，我們放在「研究中心」。

**資料**：

- `GET /projects/{id}/concept`（架構師對照表 §4.6；唯讀，即時組，0 次模型呼叫）：
  - `sections[]`：`{id, title, status, items:[{label, text, source, evidence_count?}]}`。
    - `id`：`one_liner`、`audience`、`value`、`feasibility`、`roadmap`、`mvp`、`risks`。
    - `status`：`ready`、`partial`、`unverified`、`not_generated`。
    - `source`：`user`、`research`、`ai_guess`、`ai_simulated`、`human_verified`。
  - `unverified[]`：`{text, reason:"ai_guess"|"no_human_evidence"|"open_question"|"simulated"}`。
  - `five_w1h[]`：`{key, text|null, source}`。
  - `version`、`built_from`。
- 把關點沿用 **select_mvp**：
  - 多選，至少 1。
  - `options[]`：`{id:"mvp-n", label, description, recommended}`。
  - `context.concept_url`；`text` 會變成「使用者補充」。
- 這個端點還沒做（架構師排程第 4 項）。items 的分組（`kind`／`group`）架構師 12/20 已定案，見下面各段。

### 8.1 共用：來源標籤

概念書每個有內容的地方都要看得出來源（對照表：`source` 不是 `user`／`human_verified` 的，都要看得出是 AI 推測或模擬）。

| `source` | 標籤 | 樣式 |
|---|---|---|
| `human_verified` | 真人 <n> 位（n＝`evidence_count`；沒有就寫「真人證據」） | 深色：padding `3px 9px`，膠囊，底 `--pv-evidence-human`，12/700 白 |
| `research` | 研究 <n> 則引用（設計寫「社群 81 則」，我們只有引用則數） | 灰色：padding `2px 8px`，膠囊，底 `--pv-bg-muted`，12/700 `--pv-text-primary` |
| `user` | 你提供 | 灰色（同上） |
| `ai_guess` | AI 推測 | 虛線：`1.5px dashed --pv-brand-primary`，padding `3px 9px`，12/700 `--pv-text-brand` |
| `ai_simulated` | AI 模擬 | 虛線（同上） |

### 8.2 第一層：概念書入口

**(a) 標題列**：

- 標題「產品方向」。
- 副標照設計：「7 段骨架・每段標出證據來源與還沒驗證的地方」（實話）。
- 匯出鈕：**隱藏**。

**(b) 入口卡**：樣式同第 4 步。

- 標題「產品概念書」。
- 數字行：「v<version>・<status 不是 not_generated 的段數>／7 段有內容」。設計的「真人 5 位・社群 412 則」不畫。
- **重點句**：`one_liner` 段第一個 item 的 `text`。
- **三個數字格**（樣式同第 6 步）：

| 設計 | 我們 | 來源 |
|---|---|---|
| 5／6 項・5W1H 有真人或社群證據 | <n>／6 項・5W1H 有研究或真人證據 | `five_w1h` 裡 `source` 是 `research` 或 `human_verified` 的數量（程式算） |
| 4 家競品・都要先打出完整藥名 | <n> 家・競品已對照 | `research_report.competitors` 數 |
| 80 % 以上・驗收門檻 | <n> 個・建議功能 | select_mvp 的 `options` 數。設計的 80% 是假的驗收門檻，不畫 |

- **下排**：
  - 左邊 warning 標籤「<n> 處還沒驗證」，n＝`unverified` 數；0 時不畫。
  - 右邊按鈕「開啟概念書」。

**(c) 還沒驗證說明條**：

- 樣式同第 4 步的模擬說明條（`--pv-bg-muted`，圓角 12，padding `12px 16px`，13/500 `--pv-text-secondary`）。
- 內容由前端組：「<前 3 條 unverified.text 用頓號接起來> 這 <n> 處還沒驗證，概念書裡都有標出來。」
- n＝0 時不畫。

**(d) 右欄決定卡**（`pending_action.kind="select_mvp"`）：

- 標題「概念書裡有 1 題等你回答」。
- 待答列（樣式同第 4 步）：
  - 題目「要用這個方案開始設計產品嗎？」。
  - 說明：設計是「單選・開始設計／先修改」。我們的 select_mvp 是勾功能，改成「複選・<n> 個建議功能」。
- 提示「你回答之後，我才會開始排設計方案。」
- 主要按鈕「開啟概念書回答」，開第二層。

### 8.3 第二層：完整概念書彈窗

彈窗外框同第 4 步 5.2 (a)。

- 標題「產品概念書」。
- 數字行：「7 段骨架・<n> 處還沒驗證」。
- 版本選單**對應** `concept.version`。

**段落卡**（7 段共用外框）：

- 卡片：白底，`1px solid --pv-border-card`，圓角 24，padding `22px 24px`，直向，間距 16。
- **段頭**（間距 10，垂直置中）：
  - 號碼圈：24×24，底 `--pv-bg-muted`，Manrope 12/800 `--pv-text-secondary`。
  - 段名：17/800。**對應** `sections[].title`。
  - 空白。
  - 右邊說明：12/500 `--pv-text-muted`，各段不同（見下）。
  - `status="unverified"` 時，右邊說明換成 warning 標籤「還沒驗證」（padding `2px 8px`，12/700）。
- **`status="not_generated"`**：段頭照畫，內容只有一行 14/500 `--pv-text-muted`「這一段這次沒有產生」。不畫任何示範內容。
  - 依架構師，第 4 段「可行性」和第 7 段「風險」本專案都不產生，所以設計的「可行性三向檢核」「人機協作與風險控管」整塊**不畫**內容。
- 段落順序照 `sections[]`，號碼 1～7：一句話概念與痛點、目標受眾、價值主張、可行性、Roadmap、MVP 範圍、風險。
  - 設計另外有一段「設計取捨與衝突清單」（`DEYWy`，保留的一邊用深色膠囊、vs、另一邊用外框膠囊）：schema 沒有這一段，**隱藏**。

**第 1 段 `one_liner`**（`A9YKKO`）：

- 段頭右邊說明：「5W1H 檢核・6 項裡 <n> 項有證據」（n 同入口卡第一格）。
- 一句話：第一個 item 的 `text`，24/800，行高 1.35。
- 說明：第二個 item 的 `text`（有的話），14/500，行高 1.6，`--pv-text-secondary`。
- **5W1H 格**：2 列 × 3 欄，間距 12。**對應** `five_w1h[]`。
  - 每格：底 `--pv-bg-well`，圓角 14，padding 14，直向，間距 8，最小高度 128。
  - 標題：12/700 `--pv-text-muted`。`key` 對應：who「Who・誰」、when「When・何時」、where「Where・在哪」、what「What・卡在哪」、why「Why・為什麼」、how「How・怎麼解」。
  - 內容：14/600，行高 1.5，`flex:1`。`text=null` 寫「還沒有資料」，用 `--pv-text-tertiary`。
  - 底：8.1 的來源標籤。`text=null` 時不畫。

**第 2 段 `audience`**（`l8UUc`）：

- 段頭右邊說明：
  - 有人物卡時：「人物卡是 AI 模擬，不是真人」。設計原句「人物卡出自社群抱怨與訪談」不實。
  - 沒有人物卡時：不寫。
- 水平排列，間距 12。
- **族群欄**：底 `--pv-bg-well`，圓角 16，padding 16，直向，間距 8，`flex:1`。
  - 第一個 item：
    - 「核心族群」12/700 `--pv-text-muted`；
    - `text` 16/800，行高 1.5；
    - 來源標籤。
  - 其他 item：
    - 外框 `border-top:1px solid --pv-border-default`，`padding-top:10`，間距 6。
    - 「次要族群」12/700，加來源標籤；
    - `text` 13/500，行高 1.6，`--pv-text-secondary`。
- **人物卡**（7b Persona 版；有 `persona_debate` 時才畫）：
  - **對應** `persona_debate.personas[]`，最多畫 2 張。
  - 超過 2 位：卡片下面加文字連結「看全部 <n> 位」13/700 `--pv-text-brand`，開第 4 步的辯論彈窗。
  - 卡片：白底，`1px solid --pv-border-card`，圓角 16，padding 16，直向，間距 10，`flex:1`。
  - 頭（間距 10）：
    - 頭像 36×36 圓，**虛線框**，名字第一個字。設計用照片（`images/persona-…`），我們沒有，也不該用真人照片代表模擬人物。
    - 名字 14/800；下面 12/500 `--pv-text-muted`「<age> 歲・<role>」。
    - 右邊「AI 模擬」標籤。
  - 欄位「背景」12/700 `--pv-text-muted`，加 `background` 13/500，行高 1.5。
  - 「邊界情境」：**隱藏**（沒有欄位）。
  - 「AI 模擬測試假設」小框（「AI 3／3・真人 4／5」「相近」）：**隱藏**（待後端：要把模擬結論跟第 6 步的真人結論配對）。

**第 3 段 `value`**（`iNbwe`）：

- 段頭右邊說明：「對照 <n> 個競品」。設計的「1,240 則評價」不畫。
- 左右兩欄，間距 24。
- **左：價值主張**：
  - 「價值主張」12/700 `--pv-text-muted`；主張 18/800，行高 1.45。
  - 「核心體驗亮點」12/700；每條：lucide `check` 15 `--pv-text-secondary`、關鍵字 13/700、說明 13/500 `--pv-text-secondary`，間距 8。
  - 亮點的 source 不是 `human_verified` 時，句尾加 warning 標籤「待驗證」（設計原樣）。
  - **對應** `item.kind`：`"statement"` 是主張，`"highlight"` 是亮點（亮點的 `label` 當關鍵字、`text` 當說明）。架構師 12/20 定案。
- **右：為什麼不是現有方案**：
  - 「為什麼不是現有方案」12/700 `--pv-text-muted`。
  - 每列：padding `11px 0`，下邊線 `--pv-border-default`，間距 12。
    - 競品名：寬 132，13/700。
    - 理由：13/500，行高 1.5，`--pv-text-secondary`。
  - 前端直接從 `research_report.competitors[]` 組：名字，加 `weaknesses[0]`（沒有就用 `user_complaints[0]`；兩個都沒有就不畫那一家）。
  - `ai_inferred` 的競品名後面加「AI 推測」虛線標籤。
  - 設計還有「問子女」這種非產品的替代方案：沒有資料，不畫。

**第 4 段 `feasibility`**：`not_generated`，見上。

**第 5 段 `roadmap`**（`f2dDs`，段名照設計用 Manrope「Roadmap」）：

- 段頭右邊說明：設計是「每一段過關才往下」，我們沒有過關條件，改成「依研究建議的優先順序」。
- 三欄，間距 16。**對應** `item.group`（取 `mvp_suggestions.priority`）：`must` 放第 1 欄、`should` 放第 2 欄、`could` 放第 3 欄。架構師 12/20 定案。
- **每欄**（直向，間距 10）：
  - 標記列（間距 8）：
    - 第 1 欄：12px 等待點，加 2px 線（`#E28F4066`）。
    - 第 2、3 欄：12px 空心點（`2px solid --pv-idle-ring`），加 2px `--pv-connector` 線。
  - 小標 12/700：「現在」（`--pv-text-brand`）、「接著」、「之後」（`--pv-text-muted`）。設計有週數（第 1–4 週），我們沒有，不寫。
  - 標題 15/800：「必做」「應做」「可以晚點做」。設計是「MVP：拍得到、看得懂」這種口號，沒有欄位。
  - 項目：直向，間距 4。每項 4px 圓點（`--pv-done`），加 13/500 `--pv-text-secondary` 的功能名。
  - 過關框（「過關：5 位裡 4 位…」）：**隱藏**，沒有過關條件的資料。
- 某一欄沒有項目時寫「（沒有）」13/500 `--pv-text-tertiary`。

**第 6 段 `mvp`**（`FMvFe`）：

- 段頭右邊說明：設計是「第 1–4 週」，不寫。
- 水平排列，間距 12。
- **做什麼**欄：底 `--pv-bg-well`，圓角 16，padding 16，間距 10。
  - 每項：lucide `check` 15 `--pv-success`（外包 `padding-top:3`）、功能名 13/700、下面一行 12/500 `--pv-text-muted`。
  - 下面那行：設計寫「驗收：3 步內找到這顆藥」，用 item 的 `text`。
- **明確不做**欄：同樣式，圖示用 lucide `x` 15 `--pv-text-tertiary`。
- **對應** `item.kind`：`"do"` 放「做什麼」，`"dont"` 放「明確不做」。架構師 12/20 定案。
- 第 3、5、6 段的 item 沒有 `kind`／`group` 時（舊資料）：整段退回一般清單，每條 `label` 13/700 加 `text` 13/500，再加來源標籤。
- **領先指標**欄（寬 264，「≥ 80%」「≥ 40%」）：**隱藏**。指標是設計示範，我們沒有這個資料。

**第 7 段 `risks`**：`not_generated`，見上。

**最後加一張「還沒驗證的地方」卡**（設計只在第一層提到，第二層沒有列表）：

- 外框同段落卡；段頭沒有號碼，標題「還沒驗證的地方」。
- **對應** `unverified[]`。每列：13/500 文字加原因標籤，間距 8，padding `8px 0`，下邊線。
- 原因標籤：

| `reason` | 標籤 |
|---|---|
| `ai_guess` | 「AI 推測」虛線 |
| `simulated` | 「AI 模擬」虛線 |
| `no_human_evidence` | warning 色組「沒有真人資料」 |
| `open_question` | 灰色「還沒問」 |

### 8.4 右欄決定卡（第二層）

- 題目「要用這個方案開始設計產品嗎？」17/800。
- **預設收起**（設計樣子），只有兩顆按鈕：
  - 次要「修改」：展開功能清單。
  - 主要「開始設計介面」：直接送 `option_ids:[所有 recommended 的選項]`；一個 recommended 都沒有就送全部。
- **展開後**（設計沒畫）：
  - 題目下面出現 select_mvp 的選項，複選，勾選樣式同第 3 步。
    - 每項：`label` 14/600、`description` 12/500 `--pv-text-muted`。
    - `recommended` 的選項預設勾，名字後面加灰色標籤「建議」。
  - 下面一個「補充說明」多行框（同第 3 步），內容送成 `text`。
  - 主要按鈕改成「用勾選的 <n> 個功能開始設計」，0 個時停用（「至少勾 1 個」）。
  - 「修改」按鈕改成「收起」。

## 9. 第 8 步：產出原型，選視覺提案

pen.dev：`Devlo`（畫面 `TfxGa`，1440×1456）。外殼同第 3 步：左欄目前項「設計方案」；階段軌「需求、研究」完成，「設計」目前。

**資料**：

- 把關點 **select_style**（單選，`allow_text=false`）：`options[]`＝`{id, label, description, recommended, recommend_reason, preview:<StyleOption.tokens>}`。
- **預覽**：Dev B 的 `build_style_previews()`（`backend/agents/dev/style_previews.py`）。
  - 每個提案用**同一份設計規格**、換那個提案的 tokens，真的建置一次，截 3 張手機畫面（390×760）。
  - 每個提案的結果：`{preview_url, screens:[{route, name, url}], metrics:{contrast, button_contrast, body_px}, error?}`。
  - 數字由程式從 tokens 算，算不出來的就不給。
  - 放在 `checkpoint.context.style_previews[option_id]`：`{preview_url, screens:[{route, name, image_url}], metrics, error|null}`。架構師 12/20 定案。
  - 截圖網址的欄位名是 `image_url`。Dev B 函式內部用的是 `url`，由架構師組資料時改名。
- `design_spec.key_screens[]`（`{route, name, why}`）、`design_spec.main_task`（`{name, steps, path}`）：架構師對照表 §2 第 8 列的選填欄位。

### 9.1 #2 要產出的 3 個提案（PM 12/20 第 4 項；Dev B 的 3 點要求）

> 台語測試期間 backend 暫停寫入。PM 通知「測完」後，#2 照這節改，只用 LLM_MOCK 驗證。

**什麼時候用**：`user_context` 判斷是長輩或視力不好的情境時，換成這 3 套，推薦 A。其他情境維持現在的 clean／young／warm。主 Demo（大學生教科書）不會觸發，不用重錄。

**tokens**（key 名稱照 `backend/agents/uiux/styles.py`；顏色已做對比調整，見 tokens.css 第 8 步區塊）：

| key | A 暖陽大字 | B 診所清爽 | C 夜讀高對比 |
|---|---|---|---|
| `bg` | #FFF4E6 | #F3F8F9 | #101114 |
| `surface` | #FFFFFF | #FFFFFF | #22242B |
| `ink` | #3A2A1A | #12303A | #FFFFFF |
| `muted` | #866B52 | #5B757E | #B8BAC2 |
| `line` | #F1DEC6 | #D3E3E6 | #3A3D47 |
| `primary` | #B65314 | #0E7D7F | #FFD23F |
| `primary_fg` | #FFFFFF | #FFFFFF | #101114 |
| `accent` | #FFD9B8 | #CFE9EA | #FFD23F |
| `danger` | #B42318 | #B42318 | #FF8A80 |
| `success` | #1F7A4D | #1F7A4D | #6EE7A0 |
| `font_size` | "22px" | "18px" | "24px" |
| `radius` | "16px" | "8px" | "4px" |
| `font`／`font_heading` | 照現在的 sans | 同左 | 同左 |
| `font_weight_heading` | "800" | "700" | "900" |
| 對比（程式算） | 12.67（顯示 12.7） | 12.99（13.0） | 18.88（18.9） |
| 按鈕對比（程式算） | 4.96（5.0） | 4.93（4.9） | 13.07（13.1） |

- Dev B 的 3 點：
  - ① 深色提案 C 的 `surface`、`muted`、`line`、`accent` 都要給（上表），卡片才不會是白底。
  - ② `key_screens` 一定要給（見下）。
  - ③ 字級用 `tokens.font_size`，字串、單位 px，範圍 14～32px。
- 所有文字色對 `bg` 和 `surface` 都已經驗過 ≥ 4.5。#2 不改色碼，只寫理由。
- `font_weight_heading` 是新 key（12/20 跟 Dev B 定名）。值是 pen.dev 手機畫面標題的實際字重：A 17～19px／800、B 14～16px／700、C 18～20px／900。
  - Dev B 恢復寫檔後才會在模板加這個變數；在那之前標題維持預設字重。
- codegen 對應（Dev B）：`radius` 變成 `--radius`，其他 key 變成 `--c-<key>`。

**`design_spec.key_screens`**：3 筆 `{route, name, why}`。

- 首頁，加上主要流程裡、對應 MVP 功能（`maps_to_feature`）的前 2 個頁面，照主流程順序。
- 由程式挑，不用模型。
- 3 個提案共用同一份頁面結構，所以 key_screens 是**整份設計一份**（Dev B 的 `key_screens(spec)` 讀的是 spec 層級），不是每個提案各給一份。

**`design_spec.main_task`**：

- `{name, steps, path:[route…]}`，從 navbar 和按鈕連結算首頁到完成主要任務的最短點擊數。
- 3 個提案相同，所以畫面上只顯示一次（見 9.2 (b)）。
- 設計裡 A 2 步、B 3 步是不同版面才會有的差異，我們不做（要 3 套版面，模型輸出變 3 倍）。

**推薦理由**：用數字套模板，不由模型編數字。12/20 已實作，A 的實際輸出：

> 內文 22px、文字對比 12.7:1、按鈕對比 5.0:1。暖色淺底、圓角 16px，看起來親切。建議這套：目標使用者是「獨居長輩」，淺色底比較接近一般手機畫面，字也比一般網頁的 16px 大。

- 「三套裡字最大／對比最高」也是程式比出來的，所以只有 C 會出現。
- 數字四捨五入到小數 1 位，跟 Dev B 的 `metrics_for` 一致，提案卡和理由才不會差 0.01。

**打字調整**（PM 12/20 決定開放，測完後做）：

- 使用者在 select_style 帶了 `text` 時，架構師把它存成 `state["style_note"]`。#2 的 finalize 讀它，只改被選提案的 tokens。
- 改完要重算對比，文字 < 4.5 或字級超出 14～32px 就不採用，回覆「這項沒辦法調」並說明原因。
- 不能假裝改了：實際有變的 key 要列在回覆裡。
- 12/20 已實作（`backend/agents/uiux/style_tweak.py`，規則式，不呼叫模型）：
  - 能調的：內文字級、標題粗細、圓角、主色（藍、綠、紅、橘、紫、粉、棕、灰、黑…；重點色跟著換）、顏色柔和度、文字對比。
  - 不能調、會誠實回覆原因的：
    - 背景色、整套換深色或淺色（請改選另一套）；
    - 只調標題大小、換字型、文字換顏色；
    - 版面和功能。
  - 前後兩句互相抵銷（例：先說「字大一點」又說「字小一點」）不算改了。
  - 回覆範例：「依你的要求調整了：- 內文字級：22px → 24px（「字再大一點」）」「這項沒辦法調：「加一個動畫」——…」。

### 9.2 中間區

**(a) 標題列**：

- 標題「產出原型：選一個視覺提案」。
- 副標：設計「3 個提案・每個 3 張關鍵畫面・照概念書的 MVP 範圍畫」。**對應**「<n> 個提案・每個 <k> 張關鍵畫面・同一份設計換 <n> 種外觀」。截圖是真的建置出來的，不是畫的，這句是實話。
- 匯出鈕：**隱藏**。

**(b) 關鍵畫面說明條**（`UKypT`）：

- 樣式：底 `--pv-bg-muted`，圓角 12，padding `10px 16px`，間距 10，垂直置中。
- 內容依序：
  - 「每個提案都截這 <k> 張」13/700。
  - 每張一顆膠囊：padding `4px 12px`，白底，13/600 `--pv-text-secondary`，「<i> <key_screens[i].name>」。
  - 空白。
  - 右邊 13/700 `--pv-text-brand`：「主流程 <main_task.steps> 步・3 個提案相同」。沒有 `main_task` 時不畫。
    - 設計原句「出自概念書 MVP 範圍」：key_screens 確實照 MVP 功能挑，可以放在膠囊的 `title` 提示裡。

**(c) 提案卡**（`Sa5rX`／`UluqC`／`p6bsb`，直向排，間距 20）：

- 卡片：白底，圓角 24，水平兩欄，`overflow:hidden`。
  - 已選：`2px solid --pv-brand-primary`。
  - 其他：`1px solid --pv-border-card`。
  - 一進來預設選 `recommended` 那個。
- **左：資訊欄**（寬 228，直向，間距 12，padding `22 20 20 24`）：
  - 卡頭（間距 8）：
    - 「提案 A／B／C」13/800 `--pv-text-brand`，照 options 順序編。
    - `recommended` 時加虛線標籤「AI 建議」。
  - 名稱：22/800。**對應** `label`。
  - 說明：13/500，行高 1.6，`--pv-text-secondary`。**對應** `description`。
  - **色票**：4 個 22px 圓，間距 6，`1px solid --pv-border-card`。依序是 `preview.bg`、`primary`、`ink`、`accent`。
  - **數字**（直向，間距 6，padding-top 4）：每列是標籤 12/500 `--pv-text-muted`、空白、值 Manrope 13/700。

| 設計的列 | 我們的列 | 值 |
|---|---|---|
| 內文字級「22 pt」 | 內文字級 | `<metrics.body_px> px`（網頁用 px，不寫 pt） |
| 文字對比「12 : 1」 | 文字對比 | `<metrics.contrast> : 1` |
| 查到藥「2 步」 | 按鈕對比 | `<metrics.button_contrast> : 1`。步數 3 個提案相同，已移到 (b) |

    - metrics 少了哪個 key，那一列就不畫。
  - 空白撐開後，最下面是按鈕（寬滿，高 40，膠囊）：
    - 這裡的「選」指目前選中，跟還沒送出的狀態一起看：
      - 選中：「已選這個」，底 `--pv-evidence-human`，13/700 白。
      - 其他：「選這個」，次要按鈕樣式。
    - 跟右欄決定卡的單選是同一份狀態（前端共用一個 selected id）。
    - **只選取，不送出**（PM 12/20 核對後確認；Dev B 12/20 實作是一按就送出，要改）。
      - 按了：卡片外框換成選中樣式，右欄決定卡的 radio 跟著換，同時把右欄捲到看得見。
      - 送出只在右欄按「產出原型」／「調整後產出原型」。
    - 已經決定過（`status=decided`）或回放模式：按鈕全部停用，被選的那張顯示「已選這個」。
- **右：關鍵畫面區**（`flex:1`，底 `--pv-bg-well`，左邊線 `1px solid --pv-border-card`，padding `20 16 16 16`，間距 18，水平置中）：
  - **對應** `screens[]`。每張是直向一欄，間距 10，置中：
    - 手機框：156×320，圓角 24，`3px solid --pv-action-primary`，`overflow:hidden`。裡面放截圖 `<img src=image_url>`，`object-fit:cover; object-position:top`。
    - 下面標籤 12/600 `--pv-text-secondary`：「<i> <name>」。
  - 點手機：開新分頁到 `preview_url#<route>`。這是真的點得動的原型。
  - **狀態**：
    - 還在建置：3 個手機框底 `--pv-bg-muted`，中間 lucide `loader` 旋轉，標籤寫「建置中」。
    - `error`：整區換成一行 13/500 `--pv-text-muted`「這個提案的預覽沒有做成功：<error>」。提案還是可以選。
    - 舊專案或預錄包沒有 `style_previews`，或那個提案的 `error` 有字：沿用 Dev A 現有的色票卡（`StyleSample` 迷你頁）。

### 9.3 右欄決定卡

只在 `pending_action.kind="select_style"` 時出現。

- 題目「用哪個視覺提案做原型？」17/800。
- **選項**：**對應** `options[]`，單選。
  - 樣式：padding `10px 12px`，圓角 12，白底。
  - 選中：外框 `1.5px solid --pv-text-primary`；radio 20×20 實心 `--pv-text-primary`，中間 8px 白點（同第 2 步）。
  - 未選：radio 是 `1.5px solid --pv-border-strong` 的空心圓。
  - 文字：
    - 「<A／B／C> <label>」14/700。
    - 下面 12/500 `--pv-text-secondary`：`recommend_reason`；沒有就由數字組「字 <body_px>px・對比 <contrast>:1」。
      - **PM 12/20 決定**：`recommend_reason` 只顯示第一句（到「樣子：」之前，最多約 40 字，超過加「…」）；完整說明留在第 8 步左欄。
      - **PM 12/20 決定**：第 8 步頂部那條的「主流程 N 步」，N 是 0 時改寫「主流程從首頁就能進到主要功能」，不要顯示一個看起來像壞掉的 0；沒有 `main_task` 就整段不顯示。
- **說明**（padding `4 4 0 4`，13/500，行高 1.6，`--pv-text-secondary`）：
  - 設計是「選好後我會做成一個點得動的 HTML 檔，大約 9 個畫面。」
  - 改成「選好後，開發大師會做成點得動的原型，共 <len(design_spec.pages)> 個畫面。」頁數是程式算的。
- **按鈕**：
  - 次要「調整」（打字改提案）：PM 12/20 決定**開放**（`allow_text=true`）。測完後由架構師改 gate，**改好前先隱藏**。
    - 按了在按鈕列上方展開多行輸入框，樣式同第 3 步「補充說明」。
      - 提示字「想怎麼調？例如：字再大一點、主色換成藍色」。
      - 輸入框有字時，主要按鈕換成「調整後產出原型」，送 `option_ids:[選中的 id], text`。
    - 送出後（架構師 12/20 定的語意）：
      - 等於「用這個提案」，文字存成 `state["style_note"]`，對話顯示「你選了 X，並要求調整：…」。
      - **不會**重跑三個提案，也**不會**多一個把關點。文字空白就跟原本一樣。
      - #2 在套用 tokens 時讀 `style_note`，只調被選提案的 tokens，**不能低於 9.1 的 a11y 下限**（文字 ≥ 4.5、字級 14～32px）。
      - 調整結果是設計大師（`agent:"uiux"`）在對話裡的一則訊息，前端照一般對話訊息顯示（#2 12/20 已實作）：
        - 實際改了哪些 key，例如「已調整：內文字級 22px → 26px」；
        - 做不到的寫「這項沒辦法調：…」加原因，不能假裝改了。
      - 調整後的樣子直接在第 9 步的原型預覽看到。這張卡已經過了，提案卡的截圖和數字**不會**更新。
  - 主要：「產出原型」，送 `option_ids:[選中的 id]`（沒有 `text`）。

---

## 10. 第 9 步：產出原型，可互動 HTML

pen.dev：`w9oCKK`。外殼同第 3 步，左欄目前項「開發原型」。

- 階段軌：trial 把關點在等時，照 1.3 的例外畫成「開發」完成、「測試」目前。設計稿畫的是開發目前，以架構師的規則為準。

**資料**：

- 把關點 **trial**：
  - `option_ids` 是 `accept` 或 `revise`。`revise` 一定要帶 `text`。三輪驗收還沒過時，多出 `back_uiux`、`back_dev`。
  - `context`：`preview_url`、`poc_version`、`acceptance_verdict`、`acceptance_round`、`escalated`、`trial_notes`。
- `trial_notes`：
  - 現有：`usable`、`not_implemented`、`simulated`、`smoke`、`unmet_criteria`。
  - 新加 `by_feature`（v4，架構師對照表 §4.7）：`[{feature, pages:[名稱], status:"works"|"screen_only"|"demo_data"|"no_screen", note}]`。
- 巡檢的可點控制項：`GET /projects/{id}/poc/controls?version=N`（預設最新；架構師 12/20 定案）。
  - 回應：`{available, version, controls:[{route, label, to_route, outcome, kind, testid, detail}], summary:{usable, total, skipped, truncated, fake_feature_pages}}`。
  - 沒有資料時回 200，`available:false`。
- `design_spec.pages`、`design_spec.main_task`、`chosen_style`。
- 下載：只有 ZIP，`GET /projects/{id}/deliverable.zip`（實際檔名 `idea2poc_<pid>_poc-v<n>.zip`）。
  - PM 12/20 決定：Demo 不做單一 HTML 檔，1/3 之後有空檔再看。

### 10.1 中間區

**(a) 標題列**：

- 標題「可互動原型」。
- 副標：設計是「用提案 A 暖陽大字做的・9 個畫面・22 個可以點的地方」。**對應**「用『<chosen_style.name>』做的・<len(pages)> 個畫面・<控制項數> 個可以點的地方」。
  - 控制項數是巡檢實際點到的數量；沒有巡檢資料時省略最後一段。
- 匯出鈕：**隱藏**（下載在下面的檔案列）。

**(b) 檔案列**（`File Bar`）：

- 樣式：白底，`1px solid --pv-border-card`，圓角 16，padding `14px 18px`，間距 14，垂直置中。
- 左邊圖示格：44×44，`--pv-bg-muted`，圓角 12，lucide `file-text` 20 `--pv-text-secondary`。
- 中間文字直向，間距 2：
  - 標題 15/800：「<design_spec.app_name>・原型 v<poc_version>」（PM 12/20：照實作用 app_name，也就是 POC 的名字）。
    - 設計是「藥問就問-原型-v1.html」，那是單一 HTML 檔名，我們沒有這種檔，不照抄。
  - 說明 12/500 `--pv-text-muted`：「ZIP 壓縮檔・原型、原始碼和報告・解壓後照 README 打開」。
    - 設計的「單一 HTML 檔・412 KB・不用安裝，手機瀏覽器就能開」**不實**，不畫。
- 右邊兩顆次要按鈕（高 40，padding `0 16`）：
  - 「複製連結」：複製 `preview_url`。按了之後按鈕文字暫時換成「已複製」2 秒。
    - 旁邊加 `title` 提示「這個連結只有這台電腦打得開」（預覽伺服器在本機）。
  - 「下載 ZIP」：走 `GET /projects/{id}/deliverable.zip`。設計寫「下載 HTML」，照實改字（PM 12/20 決定）。

**(c) 原型工作區**（水平三欄，間距 16）：

- **左：畫面清單**（寬 204）：
  - 卡片：白底，框 `--pv-border-card`，圓角 24，padding `18px 10px`，直向，間距 2。
  - 標題「畫面 <n> 個」14/800，padding `0 8 4 8`。
  - 分組標題：12/700 `--pv-text-muted`，padding `10 8 4 8`。
    - 設計分成「主流程／每天用／設定」，我們沒有這種分組。
    - 改成兩組：「主流程」＝`main_task.path` 的頁，照順序；「其他畫面」＝剩下的頁，照 `pages` 順序。
    - 沒有 `main_task` 就不分組。
  - **每一項**：
    - 樣式：高 36，padding `0 8`，間距 10，圓角 10，垂直置中。
    - 編號：Manrope 12/700，寬 14，`--pv-text-tertiary`。
      - **照清單由上往下的順序編**（主流程組在前，接著其他畫面），不是 `pages` 的順序。教科書範例：主流程「1 首頁、2 刊登書籍」，其他畫面接著從 3 編下去。
      - 翻頁列的「<i> / <n>」、上一頁／下一頁，還有「可以點的地方」卡的「去「<編號> <頁名>」」，都用這同一套編號和順序（PM 12/20）。
    - 名稱：14/500 `--pv-text-secondary`。
    - 目前這一頁：底 `--pv-bg-muted`，編號 `--pv-text-brand`，名稱 14/800 `--pv-text-primary`。
  - 右邊狀態標籤（padding `2px 8px`，膠囊，12/700）：
    - 這一頁在 `trial_notes.not_implemented` 裡（例如 `fake_page`），或對到的功能在 `by_feature` 是 `screen_only`：warning 色組「只有畫面」。
    - 這一頁在 `trial_notes.simulated` 裡：灰色「示範資料」。
  - 點一項：中間預覽切到那一頁。
- **中：預覽台**（`flex:1`）：
  - 外框：底 `--pv-bg-well`，框 `--pv-border-card`，圓角 24，padding `14 16 18 16`，直向，間距 14，水平置中。
  - **工具列**（寬滿，間距 8）：
    - **裝置切換**：白底，`1px solid --pv-border-card`，膠囊，padding 3，間距 2。
      - 兩個選項各高 28，padding `0 10`，間距 6，膠囊。
      - 選中：底 `--pv-bg-muted`，圖示 14 和文字 12/700 都是 `--pv-text-primary`。
      - 未選：圖示和文字 12/500 都是 `--pv-text-secondary`。
      - 「手機」（lucide `smartphone`）、「平板」（lucide `tablet`）。
    - 空白。
    - 「從頭走一次」：lucide `rotate-ccw` 14，加 12/600 `--pv-text-secondary`。按了 iframe 回到 `#/`。
  - **手機框**：
    - 234×480，圓角 36，`5px solid --pv-action-primary`，`overflow:hidden`。
    - 裡面放 `<iframe src="<preview_url>#<route>">`：寬 390、高 800，用 `transform: scale(0.6)`、`transform-origin: top left`，剛好填滿。
    - 選「平板」時：框改 480×640、圓角 24，iframe 768×1024 縮 0.625。
  - **熱點虛線框和編號**（設計畫在手機上）：**隱藏**（待後端）。
    - 預覽在另一個 port，跨網域，前端沒辦法在 iframe 裡畫框。
    - 巡檢的控制項也沒有座標。
    - 「虛線框是可以點的地方」那行一起隱藏。可以點的地方改在右邊清單列出。
  - **翻頁列**（間距 12）：`chevron-left`／`chevron-right` 16 `--pv-text-secondary`，中間「<i> / <n>　<頁名>」13/700。
  - 限制：使用者在 iframe 裡點按鈕換頁時，前端不知道（跨網域），左邊清單和翻頁列不會跟著動。
    - 所以翻頁列下面加一行 12/500 `--pv-text-muted`「在畫面裡點按鈕換頁時，左邊清單不會跟著動」。
    - 這是設計沒有的誠實說明。
- **右：檢視欄**（寬 228，直向，間距 16）：
  - **可以點的地方卡**：
    - 卡片：白底，框 `--pv-border-card`，圓角 24，padding 18，間距 12。
    - 標題「這一頁可以點 <n> 個地方」14/800。
    - **對應**巡檢控制項裡 `route` 等於目前這一頁的那些。每項間距 10：
      - 編號圈：22×22，`--pv-action-primary`，Manrope 12/800 白。
      - `label` 14/700。
      - 去處（間距 4）：lucide `arrow-right` 12 `--pv-text-muted`，加 12/500 `--pv-text-secondary`「去「<編號> <頁名>」」（用 `to_route` 對回頁面）。沒有 `to_route` 就寫「留在這一頁」。
      - `outcome` 不是 `works` 時，名字後面加標籤：
        - `no_effect`「按了沒反應」：warning 色組；
        - `error`「會出錯」、`dead_link`「連結壞了」：error 色組。
    - `available:false` 時，卡片內容只寫「這一版沒有巡檢資料」13/500 `--pv-text-muted`。
  - **這頁的資料卡**：
    - 外框同上，間距 8。
    - 標題「這頁的資料」14/800，加灰色標籤「示範資料」。
    - 說明 13/500，行高 1.6，`--pv-text-secondary`：**對應** `trial_notes.simulated` 裡 `page` 等於這一頁的 `detail`，多筆分段。
    - 這一頁沒有模擬項目：整張卡不畫。
  - **主流程卡**：
    - 外框同上。
    - 標題「主流程」14/800。
    - 路徑：14/700，行高 1.5，`main_task.path` 的頁名用「 → 」接起來。
    - 下面 12/500 `--pv-text-muted`「<頁數> 個畫面・點 <steps> 下走完」。
    - 沒有 `main_task`：不畫。

**(d) 功能對照表**（`Coverage`）：

- 卡片：白底，框 `--pv-border-card`，圓角 24，padding `20 24 12 24`。
- **表頭**（padding-bottom 10）：
  - 「概念書的 MVP 功能，原型都做了嗎？」16/800；
  - 空白；
  - 「<總數> 項裡 <works 數> 項點得動」13/600 `--pv-text-muted`。
- **每列**：**對應** `trial_notes.by_feature[]`。
  - 樣式：高 44，間距 12，下邊線 `1px solid --pv-border-default`，垂直置中。
  - 功能名：寬 200，14/600。
  - 畫面：13/500 `--pv-text-secondary`，寫**頁名**，多頁用「、」接（PM 12/20：照實作，頁名比「畫面 1–3」清楚）。沒有頁就寫「沒有對應畫面」。
  - 狀態標籤：

| `status` | 標籤 |
|---|---|
| `works` | lucide `check` 13，加「點得動」，success 色組 |
| `screen_only` | 「只有畫面，還不能點」，warning 色組 |
| `demo_data` | 「用示範資料代替」，灰色 |
| `no_screen` | 「沒有對應畫面」，error 色組（設計沒畫） |

  - `note` 放在 `title` 提示。
- 舊專案沒有 `by_feature`：沿用 Dev A 現有的三份清單（可試用／尚未實作／模擬）。

### 10.2 右欄決定卡（trial）

- 題目：設計「拿這個原型去找長輩測試？」。改成「拿這個原型去找真人試用？」，不寫死客群。
- 說明：設計是「會進到『1→100 做測試』，先約 5 位長輩走一次主流程。」。1→100 尚未開放，系統也不會幫忙約人，這句**不實**。
  - 改成「確認後會整理成交付文件（原型＋報告）。找誰試用要你自己安排。」
- `trial_notes.unmet_criteria` 不是空的：說明下面加一行 warning 標籤「還有 <n> 條驗收條件沒過」。
  - 點了在卡片裡展開清單，13/500，行高 1.6，每條前面加 lucide `x` 13 `--pv-error`。
- **按鈕**：
  - 次要「修改」：展開多行輸入框（同第 3 步，提示字「說說要改什麼，例如：家人代設那頁要能點」）。
    - 有字才能送 `option_ids:["revise"], text`。
    - 展開後主要按鈕換成「送出修改」。
  - 主要：設計是「送去測試」，改成「確認，整理交付」，送 `["accept"]`。
  - `escalated=true`（三輪驗收沒過）時，按鈕列左邊多兩個文字連結（13/700 `--pv-text-brand`）：
    - 「退回設計」（`back_uiux`）；
    - 「退回開發」（`back_dev`）。

---

## 11. 待確認清單

12/20 晚上更新：
- 架構師的 6 點都定案了（`docs/ProdVigator_9步對照表.md` §8；後端等「測完」通知後才實作），SPEC 已照改。
- PM 決定第 8 項：開放。

| # | 問題 | 結果 |
|---|---|---|
| 1 | 第 5 步矩陣「本案概念」欄 | ✅ `matrix.ours[]`（yes／to_verify／later／null），見 6.1 (b) |
| 2 | 第 5 步競品的 url、ai_inferred | ✅ `matrix.competitor_meta[]` |
| 3 | 第 5 步訪談大綱下載 | ✅ `GET /projects/{id}/interview-outline.md` |
| 4 | 第 7 步 items 分組 | ✅ value／mvp 用 `kind`，roadmap 用 `group`；沒有就退回一般清單 |
| 5 | 第 8 步預覽放哪 | ✅ `context.style_previews[option_id]`，截圖欄位叫 `image_url` |
| 6 | 第 9 步巡檢控制項 API | ✅ `GET /projects/{id}/poc/controls` |
| 7 | 第 9 步單一 HTML 檔下載 | ✅ PM 決定：Demo 只做 ZIP，按鈕寫「下載 ZIP」；單一 HTML 1/3 之後再看 |
| 8 | 第 8 步 `select_style` 的「調整」 | ✅ PM 決定開放（`allow_text=true`），測完後做，見 9.3 |
| 9 | 第 8 步 C 提案標題字重 | ✅ 新 token `font_weight_heading`；Dev B 恢復寫檔後加進模板 |
