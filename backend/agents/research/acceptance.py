"""#1 acceptance: drive the POC with Dev B's screenshot tool, check each acceptance criterion, and compare screenshots against the DesignSpec.

Interface: run(state) -> state
  reads:  state["idea_brief"], state["design_spec"] (optional), state["poc_build"], state["round"] (rounds of acceptance already done; default 0)
  writes: state["acceptance_report"] (AcceptanceReport dict; round = state["round"] + 1)
          state["acceptance"] = {"log": [...], "plans": {...}, "runs": {...}}  for debugging / the front end

Flow (one isolated browser session per criterion):
  1. Read the POC source (routes, data-testid, copy) + DesignSpec → the LLM plans the steps for each criterion
  2. run_steps() executes them and screenshots every step
  3. The VLM looks at the screenshots + visible text + step results → pass / fail / unknown, and assigns an owner on fail:
     - POC differs from the DesignSpec (dev did not build it to spec) → dev
     - POC matches the DesignSpec but the criterion still is not met (the spec itself is wrong / missing) → uiux
     - unsure → follow the criterion type: functional→dev, visual→uiux
  When evidence is not enough → unknown; never force a verdict.
  A criterion that has the user SAY something (「說／語音輸入「X」」) runs one speak step per line instead of pressing the mic
  (coverage.use_speech, PM 2026-12-21); the mic of a chat_home / voice_input in the spec is never a spec gap (ownership).
  Live: a plan that speaks runs with window.__I2P_FILL__ = true (the POC asks the AI what the line means); a spoken criterion that
  fails while the rules understood the line (mock / CI, or the AI was off) is unknown, not fail (coverage.rules_heard).
  Such an entry saves by itself once every required field was heard (Dev B 12/21: 「已記下 ✓」 + the list), so an assert_value
  after the line becomes an assert_text (coverage.saved_not_filled) and the judge never expects 「說完後輸入框填入 X」.

Environment variables: ACCEPTANCE_OUT_DIR (screenshot folder; default backend/agents/research/out/acceptance)
                       POC_RUNTIME_DIR (default <repo>/poc-runtime)
"""
from __future__ import annotations

import base64
import json
import os
import re
import sys
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

from shared.schemas import AcceptanceReport, CriterionResult, IdeaBrief

from ..common import complete_json, is_mock, progress_handler
from ..common.amounts import amount_parts, parts_in
from . import coverage, locators, ownership, smoke

AGENT = "research"
SPEAK_ACTION = coverage.SPEAK      # simulated speech step agreed with Dev B (shot.mjs → window.__i2pSimulateSpeech; also ?speech=)
_REPO = Path(__file__).resolve().parents[3]
OUT_DIR = Path(os.getenv("ACCEPTANCE_OUT_DIR") or (Path(__file__).resolve().parent / "out" / "acceptance"))
MAX_IMAGES = 3
MAX_PARALLEL = int(os.getenv("ACCEPTANCE_PARALLEL", "3"))

RunSteps = Callable[..., dict]


def _default_tool() -> Optional[RunSteps]:
    rt = os.getenv("POC_RUNTIME_DIR") or str(_REPO / "poc-runtime")
    if rt not in sys.path:
        sys.path.insert(0, rt)
    try:
        from pocrt.screenshot import run_steps  # type: ignore
        return run_steps
    except Exception:
        return None


# ------------------------------------------------------------------ prompts
PLAN_SYSTEM = """你是「#1 驗收 Agent」，要為每一條驗收條件設計瀏覽器操作步驟，在 POC 上驗證它。
POC 是 React＋HashRouter 的前端原型（假資料）。

可用的 step（JSON）：
  {"action": "goto", "value": ""}               ""＝首頁；"#/browse"＝hash 路由；可加 ?state=empty|loading|error 看狀態頁（例 "#/browse?state=empty"）
  {"action": "click", "selector": "...", "expect_change": true}   expect_change：這次點擊「應該」造成變化（導頁、出現新內容、輸入框被填入…）
  {"action": "fill", "selector": "...", "value": "..."}
  {"action": "select", "selector": "...", "value": "選項文字"}
  {"action": "wait", "value": "500"}            等待毫秒
  {"action": "speak", "value": "要說的話"}        模擬語音：把這句話當成麥克風聽到的內容，交給頁面上的語音元件（流程和真的辨識一樣）
  {"action": "assert_text", "value": "應該出現的文字"}   只看畫面上的文字；「看不到」輸入框裡的字
  {"action": "assert_value", "selector": "role=textbox[name=名稱]", "value": "示範內容"}   輸入框／下拉選單「實際的值」要等於 value（placeholder 灰字不算）
  {"action": "assert_url", "value": "#/browse"}     目前網址要包含這段（檢查導頁，例如送出表單後應導到哪）
  {"action": "assert_visible", "selector": "testid=browse-card_grid-3"}   元素存在且看得見（V1）
  {"action": "assert_count", "selector": "[data-component=card]", "value": ">=3"}   數量："3"、">=3"、"<=3"、">3"、"<3"
  {"action": "assert_order", "value": ["testid=home-hero-1", "testid=home-card_grid-2"]}   由上到下的順序（每個 selector 之前都要先 assert_visible 過）
  {"action": "wait", "value": "300", "viewport": [375, 812]}   任一步可帶 viewport，從該步起換成手機尺寸（V9）
  {"action": "assert_no_hscroll"}                    上一步畫面沒有橫向捲動（V9）
  {"action": "screenshot"}
selector 寫法：text=刊登｜role=button[name=刊登]｜role=textbox[name=書名]｜testid=post-form-1｜CSS（例 input[name=title]）；後綴 @N 取第 N 個（0 起算），例 role=button[name=兌換]@1
（每步做完都會自動截圖；每條條件都在全新的瀏覽器裡從首頁開始。）

規則：
1. 只用原始碼中真的存在的路由、文字、testid、欄位名稱，不要捏造。
2. 步驟要短（≤10 步），最後一步之後的畫面要能看出條件是否成立；需要的話用 assert_text 檢查關鍵文字。
3. 如果原始碼裡完全找不到對應功能，仍給出最合理的嘗試步驟（例如前往最相關頁面並截圖），並在 expect 寫明。
4. expect：一句話描述「條件成立時，最後的畫面應該看到什麼」。
5. visual 條件：對應到下列檢查項（可多項），在 checks 列出，例如 ["V1","V5"]；能用 DOM 確定的優先用 testid=／assert_text，不要只靠截圖：
   V1 版面結構：goto 該頁 route，用 assert_visible 確認 spec 元件（testid=<頁>-<type>-<n>）都在，再用 assert_order 檢查順序
   V2 導覽：navbar 顯示 app_name，連結文字與 nav[].label 一致（assert_text）
   V3 主色與風格：由程式比對 theme.css，步驟只需截主要頁面
   V4 元件樣貌：card_grid 多欄卡片、list 單欄、form 欄位順序與 label、detail 欄位與 actions
   V5 文案：hero title／subtitle／cta、section_title、submit_label、actions label、search placeholder 一字不差（assert_text）
   V6 三種狀態：goto "#/<route>?state=empty"／loading／error，assert_text 該頁 copy.empty／loading／error
   V7 成功回饋：走完表單或 action，出現 success_message／actions[].message 並導向 success_to
   V9 手機版：帶 viewport [375,812] 後 assert_no_hscroll（只記錄，不作為 fail 依據，除非條件明講）
   V8 可讀性：只記錄，不作為 fail 依據（除非條件明講）

6. deterministic：如果這條條件「完全」可以用斷言（assert_text／assert_url／assert_visible／assert_count／assert_order／assert_no_hscroll）驗證
   （例如：文字有沒有出現、導覽列文字、狀態頁文案、成功訊息與導頁、搜尋結果、元件是否存在與順序、數量、手機版沒有橫向捲動），給 true；
   需要看顏色、樣貌、多欄或單欄排版、整體感受的給 false。
   deterministic=true 時，所有斷言都成立就直接判通過、不再看圖，所以斷言要涵蓋條件的每個要點。

7. 輸入框的內容一律用 assert_value 驗證，不可以用 assert_text 或截圖；placeholder（灰色提示字，例如「例：示範內容」）不是內容。
8. 條件是「點擊／按 X 後，Y」：一定要 click X 並標 "expect_change": true，接著斷言 Y（文字用 assert_text，輸入框用 assert_value，導頁用 assert_url）。
   ⚠️ 不可以自己用 fill 把 Y 要出現的字填進去，那是驗收自己造出來的結果，不是 POC 做到的。
   條件寫「說／講／語音輸入「X」」：用一步 {"action": "speak", "value": "X"} 送出這句話，不要 click 麥克風、不要 fill X、也不要再按送出；
   接著斷言結果。語音／對話記錄入口（chat_home、有 fields 的 voice_input）講到所有必填欄位就直接存：畫面出現「已記下 ✓」、列表馬上多一筆，
   輸入框不會留著那些字，所以不要用 assert_value 檢查輸入框，改用 assert_text「已記下」和列表裡的值；
   缺必填欄位時才不存，出現「還差「〈欄位名〉」…」。
   拍照、掃描、讀卡、定位這類瀏覽器自動化做不到的動作：只 click 觸發元件（相機鈕…），看 POC 是否自己產生結果（模擬），不要替它 fill。
9. 條件提到按鈕、麥克風、開關、連結等可操作元件時（visual 條件也一樣），一定要 click 它一次並標 "expect_change": true，確認不是點了沒反應的假按鈕；
   （條件要說出「X」時，麥克風由 speak 代替，不用 click。）
   要看外觀的話，先截圖或 assert_visible，再 click。
10. 選取器的名稱一律以「實際畫面」區塊為準（程式先打開每一頁看過）：
   - 規格的 label 和畫面上的名稱不同時，用畫面上的（「可點的元素」列出的 role 與名稱就是 role=…[name=…] 要用的）。
   - DesignSpec 裡有 to 的 button、hero 的 cta、可點的卡片，畫面上是「連結」：用 role=link[name=…] 或 text=…，不是 role=button。
   - 不可以把 CSS 和 role=／text=／testid= 寫在同一段（「[data-testid=x] role=button[name=y]」是錯的）。要限定範圍時用 CSS 後代選取器
     （例 [data-testid="items-card_grid-2"] a）或串接寫法（例 [data-testid="items-card_grid-2"] >> text=項目A）。
   - testid 只能用畫面或原始碼裡真的有的（<頁>-<type>-<n>、voice-btn…），不要自己取名（例如 testid=navbar、testid=nav-back 不存在）。
   - 條件寫「首頁」＝ route "/"（goto ""）；首頁在 DesignSpec 的 name 常是功能名（例如「AI 陪伴對話」），不是「首頁」。
     條件寫的頁名在 DesignSpec 找不到時，用導覽列標籤或頁面用途對到最接近的 route，不要因為名稱不同就去找不存在的頁。
10b. 條件裡的「每一個」動作都要有對應步驟：例如「點擊新增標籤按鈕並輸入「科技」後…且在搜尋框輸入「科技」時…」要有
   click 新增標籤、fill 科技（標籤欄）、fill 科技（搜尋框）三步，少一步程式會退回重做。
11. 有「上一輪的計畫」時：頁面沒變的部分照抄上一輪的步驟和選取器，只改真的需要改的地方，讓每一輪的結果可以比較。
12. 模擬元件的行為（驗收環境一律是模擬版）：
   - voice_input：主鈕 testid=voice-btn（名稱＝規格 label，aria-label 以「麥克風」開頭）。點一下用 sample_text 當成聽到的話：
     · 有 fields（自動存，auto_save 不是 false）：必填欄位都有就直接存，顯示「已記下 ✓：欄位＝值…」，5 秒內有「復原」鈕 testid=voice-undo，
       列表馬上出現這筆 → 用 assert_text 檢查「已記下」和值，不要 assert_value；缺欄位時把有的值填進表單並顯示「還差…」。
     · 只有 target、沒有 fields：把 sample_text 填進 target 欄位（用 assert_value，選取器寫 input[name=<target>]）。
     顯示「模擬：…（不是真的語音辨識）」，有 success_text 會顯示；不會導頁。
   - chat_home（對話首頁）：輸入框 testid=chat-input，送出 testid=chat-send，麥克風 testid=chat-mic；打字送出或 speak 一句話後，
     必填欄位都有就直接存：對話出現「已記下 ✓」和「欄位＝值」的小標籤，列表馬上多一筆；缺欄位時 AI 回「已幫你填好：…。還差「〈欄位〉」…」、不存。
     重試鈕 testid=voice-retry（名稱＝retry_label）：清空剛填的欄位並顯示 retry_status。要測重試：先點 voice-btn、再點 voice-retry，不需要 ?state=error。
   - photo_capture：主鈕 testid=photo-btn（名稱＝規格 label）。點一下立刻用示範照片「辨識」，把 fills 填進同頁表單欄位（assert_value input[name=…]），
     顯示「辨識結果為模擬…」；有 success_to 時約 1.5 秒後導到該頁並預填表單：先 {"action":"wait","value":"2000"} 再 assert_url／assert_value。
   - ai_result（AI 對話）：輸入框 textarea[name=ai_input]；送出鈕 testid=ai-btn（名稱＝button_label）；回覆 testid=ai-reply。
     有 voice 時麥克風鈕 testid=ai-voice-btn（名稱＝voice.label，預設「按住說話」），點了把示範句填進 ai_input、留在框裡，不會自己送出；
     有 speak 時回覆會被念出（程式會檢查念過的文字，不必 assert）。
     輸入框是空的時按送出「不會」回覆，只顯示 testid=ai-empty-note（role=status「請先打字或按麥克風說出你的問題」）；
     規格的 initial 會讓框裡一開始就有一句範例，所以條件只寫「點送出後顯示 X」時，直接 click ai-btn 就會用那句回覆。
     框下的小字 testid=ai-initial-note（「這是範例問題，可以改成你要問的」）只是提示，不是回覆；送出後框裡的句子不會清空，
     不要斷言輸入框被清空。斷言回覆一律用 testid=ai-reply（例 {"action":"assert_text","selector":"testid=ai-reply","value":"…"}）。
     要測「用說的和 AI 聊天」：click ai-voice-btn → click ai-btn → assert_text 回覆裡的字。
   - reminder（提醒＝跳窗＋確認）：外層 testid=reminder。按 testid=reminder-test-btn（名稱＝test_label，預設「測試提醒」）會「立刻」跳出
     testid=reminder-dialog（role=alertdialog），問句在 testid=reminder-question（例「〈名稱〉該吃了，已經吃了嗎？」），不用等提醒時間；
     沒有符合的那筆就不跳窗，只在 testid=reminder-status 顯示「目前沒有要提醒的」。
     視窗裡的鈕：testid=reminder-confirm（名稱＝confirm.label）、testid=reminder-snooze（名稱＝snooze.label，預設「等一下再提醒」）。
     要測確認：click reminder-test-btn → click reminder-confirm → assert_text reminder-status 裡的 confirm.message；
     同頁有顯示那個集合的狀態欄時，也可以斷言那筆的狀態變成 confirm.value。
     要測稍後提醒：click reminder-snooze（視窗關掉）→ {"action":"wait","value":"〈snooze.seconds＋1〉000"} → assert_visible testid=reminder-dialog。
   - action_button（一鍵動作）：testid=action-btn（名稱＝label），點了立刻新增一筆並顯示 success_text，不用填任何欄位。
   - 有 confirm 的 row_actions（例如刪除）：點了只會先跳出確認框（data-testid=confirm-dialog，按鈕「返回」「確定」），
     下一步一定要 click [data-testid=confirm-dialog] button:has-text("確定") 才會真的執行，再斷言結果。
   - navbar：返回鍵 testid=nav-back（名稱＝back.label，預設「返回」），頁面標題 testid=nav-title。
   - navbar 有 lang_switch:true（國語／台語）：程式平常先替使用者選好國語、直接進首頁，一般條件不用管語言。
     條件要測「一打開先選語言」：goto "" 後 click testid=lang-option-nan（台語）或 testid=lang-option-zh（國語），程式看到 lang-option
     就會讓選擇頁出現；之後切換語言用 navbar 的 testid=lang-switch-nan／lang-switch-zh（目前的語言 aria-pressed=true）。
   - 陣列欄位（例如 tags）：每個值畫成一個膠囊 testid=chip（外層 testid=chips）。條件提到標籤／膠囊／標籤數量時，
     用 assert_count testid=chip（數量依 data_model）或 assert_visible testid=chip 驗證，不要只靠截圖。
   - 任何頁面都可加 ?state=loading|error|empty；voice_input／photo_capture 本身沒有獨立的錯誤狀態。
13. 條件的「」把項目和金額寫在一起（例「項目A 120 元」）或分開寫（項目「項目A」、金額 120）：POC 常把它們拆成兩欄（「項目A」和「NT$ 120」），
   金額格式也不一定。不要 assert_text 整串；用「一步」assert_visible 檢查同一張卡片／同一列同時有兩者，金額只寫數字：
   卡片 [data-testid=card]:has-text("項目A"):has-text("120")；清單列 [data-testid=row]:has-text("項目A"):has-text("120")。

14. 條件要求兩台裝置或即時同步（一方操作、另一方馬上看到）：只有一個瀏覽器，用同一個瀏覽器的兩個畫面驗證：
   在 A 方的頁面操作（click 並標 "expect_change": true），再 goto B 方的頁面斷言結果；不要假設有第二台裝置。

只輸出 JSON：{"plans": [{"criterion_id": "AC-1", "checks": [], "deterministic": false, "steps": [...], "expect": ""}]}"""

JUDGE_SYSTEM = """你是「#1 驗收 Agent」，要依據截圖、畫面文字與步驟執行結果，判定一條驗收條件是否通過。

判定：
- pass：證據清楚顯示條件成立。
- fail：證據清楚顯示條件不成立（功能缺少、結果錯誤、畫面元素缺少或不符）。
- unknown：證據不足以判斷（例如步驟設計失誤、選擇器找不到但畫面上其實可能有、截圖看不出來）。不要硬判。

visual 條件的判定依據一律是 DesignSpec，不是「好不好看」：
- V1～V7（版面結構、導覽、主色與圓角、元件樣貌、文案一字不差、三種狀態、成功回饋）不符 → 可判 fail。
- V8 可讀性、V9 手機版問題只寫進 note，不判 fail（除非條件明講）。
- 「程式檢查」區塊的結果（例如 theme.css 與 tokens 比對）是確定的事實，優先採用，不要用看圖推翻。
- 主觀條件（例如「給人安心的感覺」）：先看是否套用了選定風格（V3），其餘看不出就判 unknown。

輸入框與按鈕（很重要）：
- 輸入框的內容只看「輸入框實際內容（DOM value）」區塊；截圖裡輸入框中的灰色提示字是 placeholder，不是內容，絕對不能當成「輸入框顯示了某段文字」。
- 「程式檢查」說某次點擊後網址、畫面文字、DOM 都沒有變化，是確定的事實：條件要求點擊後要發生的事就沒有發生 → fail（dev）。
- 元件「看起來」像按鈕但點了沒反應（假按鈕），即使大小、位置、顏色都符合，也是 fail（dev）。

依語意比對（很重要）：
- 條件「」裡是要看到的「資訊」，不要求字面一字不差（V5 文案、按鈕名稱、狀態頁文案仍要一字不差）：
  拆成多欄顯示（「項目A」＋「NT$ 120」）、金額寫法不同（120 元＝NT$ 120＝$120＝120）、空白或全形半形不同，
  只要「同一張卡片／同一列」看得到全部資訊就算符合；分散在不同卡片、或只看得到一部分，不算。
- 狀態、提醒、標籤類的字（「紅燈警示」「已完成」「超過上限」）也看語意：畫面用不同字表達同一件事就算符合。
  正例：條件要「紅燈警示」，畫面有紅色的「紅燈」標籤，旁邊一行「⚠ 這兩項不能一起用」的警示說明 → pass（紅燈＋警示都在）。
  反例：同一條件，畫面只有綠色「可以一起用」、或只有清單沒有任何警示 → fail；意思不同、或只做到一半（有紅燈沒有警示說明）都不算。
  不能因為「語意可接受」放過真的缺陷：條件要的資訊或狀態畫面上根本沒有，就不是語意問題。
- 依語意判定 pass 時，note 的「畫面看到什麼」要寫判斷理由，例：同一張卡片顯示「項目A」與「NT$ 120」（拆欄顯示，語意相符）。

語音／對話記錄（chat_home、有 fields 的 voice_input，Dev B 12/21）：
- 講到所有必填欄位就直接存：畫面出現「已記下 ✓」、列表多一筆，輸入框不會留著那些字。條件是舊寫法「說完後輸入框填入 X」時，
  看到「已記下」且 X 出現在記下的內容或列表裡就算符合，不可以因為輸入框是空的判 fail。
- 只有缺必填欄位時才不存，畫面是「還差「〈欄位〉」…」：條件要的是記下來，而說的句子其實有那個欄位 → fail（dev，抽取漏了）；
  條件本來就是測缺欄位 → 看有沒有出現「還差」和缺的欄位名稱。

判定範圍（很重要）：
- 只判定「這一條」驗收條件描述本身要求的事。DesignSpec 裡有、但這條條件沒提到的其他要求（例如別的條件要的計數文字、其他頁面的元件），
  不可作為這條 fail 的理由；看到不一致只寫進 design_mismatch。
- 步驟執行失敗（ok=false，例如點擊或填寫的選擇器找不到）時，看「程式檢查」裡該步驟的目標是否存在於 POC 原始碼：
  · 目標元素在原始碼裡根本不存在（例如導覽列沒有那個連結、沒有那個路由）→ 是 POC 的問題，可判 fail；
  · 原始碼裡有該元素（只是選擇器寫錯、點錯位置）→ 是驗收步驟設計失誤，判 unknown，不要判 fail。

fail 時判斷問題歸屬 owner：
- spec 有寫，但 POC 沒做到或做錯（功能壞掉、元件少了、文案不同、theme.css 色碼不等於 tokens）→ "dev"
- POC 照 spec 做了，但 spec 本身漏了（少頁、少元件、少狀態文案、條件要求的東西 spec 沒有）→ "uiux"
  看「規格對照」區塊：條件要求的元素或文字標示「規格沒有」而畫面上也沒有 → 一律 "uiux"（開發照規格做不出規格沒寫的東西）
- 條件要求的感受與選定風格衝突（例如選了清爽專業但條件要活潑）→ "uiux"，note 寫明衝突
- console errors 含 "Content Security Policy"（POC 想連外或載入外部圖片）而影響畫面／功能 → "dev"
- 看不出來時：functional 條件 → "dev"，visual 條件 → "uiux"
另外比對截圖與設計規格，若有明顯不一致寫進 design_mismatch（沒有就給空字串）。

note 格式固定為（#2／#3 會直接拿來修改，請照格式）：「route｜V#（functional 條件寫 F）｜spec 寫什麼｜畫面看到什麼」，≤120 字。
例：/browse｜V6｜copy.empty=「找不到符合的書…」｜?state=empty 時畫面顯示「沒有資料」

只輸出 JSON：{"status": "pass|fail|unknown", "owner": "dev|uiux|null", "note": "", "design_mismatch": ""}"""


# ------------------------------------------------------------------ helpers
def _source_context(build: dict, limit: int = 16000) -> str:
    src = Path(build.get("source_path") or "")
    gen = src / "src" / "generated"
    if not gen.exists():
        return "（讀不到 POC 原始碼）"
    parts = []
    for p in [gen / "App.jsx", *sorted((gen / "pages").glob("*.jsx"))]:
        if p.exists():
            parts.append(f"// {p.relative_to(src)}\n{p.read_text('utf-8', errors='ignore')}")
    ui = src / "src" / "lib" / "ui.jsx"
    if ui.exists():
        parts.append(f"// src/lib/ui.jsx（元件庫，節錄）\n{ui.read_text('utf-8', errors='ignore')[:6000]}")
    return "\n\n".join(parts)[:limit]


def _spec_context(spec: Optional[dict], feature: Optional[str] = None, limit: int = 12000) -> str:
    """app_name / nav / chosen_style + pages (with feature, the pages for that feature come first)."""
    if not spec:
        return "（沒有 DesignSpec）"
    pages = spec.get("pages", [])
    if feature:
        pages = sorted(pages, key=lambda p: p.get("maps_to_feature") != feature)
    slim = {"app_name": spec.get("app_name", ""), "nav": spec.get("nav", []),
            "chosen_style": (spec.get("chosen_style") or {}) and {k: spec["chosen_style"].get(k) for k in ("name", "tokens")},
            "pages": pages}
    return json.dumps(slim, ensure_ascii=False)[:limit]


_TOKEN_VAR = {"radius": "--radius", "font": "--font"}


def theme_check(spec: Optional[dict], build: dict) -> Optional[dict]:
    """V3: compare theme.css with chosen_style.tokens (deterministic). Returns {"ok", "diffs":[...]}, or None if it cannot be checked."""
    tokens = ((spec or {}).get("chosen_style") or {}).get("tokens") or {}
    css_path = Path(build.get("source_path") or "") / "src" / "generated" / "theme.css"
    if not tokens or not css_path.exists():
        return None
    css = css_path.read_text("utf-8", errors="ignore")
    vars_ = dict(re.findall(r"(--[\w-]+)\s*:\s*([^;]+);", css))
    diffs = []
    for k, v in tokens.items():
        if not isinstance(v, (str, int, float)):
            continue
        var = _TOKEN_VAR.get(k, "--c-" + k.replace("_", "-"))
        got = vars_.get(var)
        if got is None:
            diffs.append(f"theme.css 缺少 {var}（tokens.{k}={v}）")
        elif str(got).strip().lower() != str(v).strip().lower():
            diffs.append(f"{var}={got.strip()}，tokens.{k}={v}")
    return {"ok": not diffs, "diffs": diffs}


def _img(path: str) -> Optional[dict]:
    try:
        b = Path(path).read_bytes()
    except OSError:
        return None
    return {"type": "image_url", "image_url": {"url": "data:image/png;base64," + base64.b64encode(b).decode()}}


def _pick_shots(run: dict) -> list[str]:
    """Pick screenshots: the last step, the last failing step, and the step before the last."""
    steps = [s for s in run.get("steps", []) if s.get("screenshot")]
    if not steps:
        return []
    chosen = [steps[-1]]
    fails = [s for s in steps if not s.get("ok")]
    if fails and fails[-1] is not steps[-1]:
        chosen.insert(0, fails[-1])
    if len(steps) >= 2 and steps[-2] not in chosen:
        chosen.insert(0, steps[-2])
    return [s["screenshot"] for s in chosen[-MAX_IMAGES:]]


# ------------------------------------------------------------------ main flow
def plan_steps(brief: IdeaBrief, spec: Optional[dict], build: dict, state: dict, page_info: str = "",
               prior: Optional[dict] = None, only: Optional[set] = None, feedback: str = "") -> dict[str, dict]:
    """page_info: what the real pages show (locators.inventory_txt); prior: last round's plans for these criteria (page changed);
    only: plan just these criterion ids."""
    crit = [c.model_dump() for c in brief.acceptance_criteria if not only or c.id in only]
    prior_txt = ""
    if prior:
        prior_txt = ("\n\n## 上一輪的計畫（頁面有改；沒變的部分請沿用步驟和選取器）\n"
                     + json.dumps({k: v.get("steps") for k, v in prior.items()}, ensure_ascii=False)[:5000])
        gone = {k: v["stale_values"] for k, v in prior.items() if v.get("stale_values")}
        if gone:
            prior_txt += ("\n\n## 上一輪計畫用到、但目前 DesignSpec 已經沒有的值（假資料或文字改了：不要再用，改用目前 DesignSpec 裡的值）\n"
                          + "\n".join(f"- {k}：" + "、".join(f"「{x}」" for x in v) for k, v in gone.items()))
    user = (f"## 驗收條件\n{json.dumps(crit, ensure_ascii=False)}\n\n"
            + (f"## 實際畫面（程式先探測過；選取器的名稱以這裡為準）\n{page_info}\n\n" if page_info else "")
            + f"## DesignSpec\n{_spec_context(spec)}\n\n## POC 原始碼\n{_source_context(build)}{prior_txt}"
            + (f"\n\n## 上一版計畫的問題（這次一定要補上）\n{feedback}" if feedback else ""))
    mock = {"plans": [{"criterion_id": c["id"], "steps": [{"action": "screenshot"}], "expect": c["description"]} for c in crit]}
    out = complete_json([{"role": "system", "content": PLAN_SYSTEM}, {"role": "user", "content": user}],
                        tier="default", agent=AGENT, state=state, max_tokens=8000, mock_response=mock)
    plans = {p["criterion_id"]: p for p in out.get("plans", []) if p.get("criterion_id")}
    return plans


def _presence_txt(crit: dict, spec: Optional[dict], plan: dict) -> str:
    desc = crit.get("description") or ""
    if not spec:
        return "（沒有 DesignSpec）"
    blob, values = ownership.spec_text_blob(spec), ownership.spec_values(spec)
    steps = plan.get("steps") or []
    route = locators._route_at(steps, len(steps)) if steps else "/"
    nav = bool(re.search(r"導覽列|導航列|nav", desc, re.I))
    rows = []
    typed = ownership.typed_values(desc, plan)
    for q in _QUOTED.findall(desc):
        if ownership.is_typed(q, typed):
            rows.append(f"「{q}」：驗收時自己輸入的值（不需要在規格裡；存了沒出現是開發的問題）")
            continue
        has = ownership.text_in_spec(q, spec, blob) or ownership._norm(q) in values
        rows.append(f"「{q}」：{'規格有' if has else '規格沒有'}")
    for name, pat, _ in ownership.ELEMENTS:
        if pat.search(desc):
            rows.append(f"{name}{'（導覽列）' if nav else ''}：{'規格有' if ownership.element_in_spec(name, spec, route, nav) else '規格沒有'}")
    contra = ownership.data_contradiction(desc, spec)
    if contra:
        rows.append("與假資料矛盾：" + contra)
    return "\n".join(rows) or "（條件沒有引號文字或可對照的元素）"


def _inputs_txt(run: dict) -> str:
    last = next((s for s in reversed(run.get("steps", [])) if isinstance(s.get("inputs"), list)), None)
    if last is None:
        return "（工具沒有回報輸入框內容；截圖中輸入框裡的字可能只是 placeholder，不可當成內容）"
    rows = [f"- {x.get('testid') or x.get('label') or '?'}：value={json.dumps(x.get('value', ''), ensure_ascii=False)}"
            f"（placeholder={json.dumps(x.get('placeholder', ''), ensure_ascii=False)}）" for x in last["inputs"][:12]]
    return "\n".join(rows) or "（畫面上沒有輸入框）"


def judge(crit: dict, plan: dict, run: dict, spec: Optional[dict], state: dict, theme: Optional[dict] = None,
          url_checks: Optional[list[dict]] = None) -> dict:
    steps_txt = "\n".join(
        f"{s.get('index')}. {s.get('action')} {s.get('note') or ''} → {'OK' if s.get('ok') else 'FAIL: ' + str(s.get('error'))[:150]}"
        + (f"（念出：{json.dumps(s['spoken'][-2:], ensure_ascii=False)[:160]}）" if s.get("spoken") else "")
        + (f"（瀏覽器對話框：{json.dumps([d.get('message') if isinstance(d, dict) else d for d in s['dialogs']][-2:], ensure_ascii=False)[:160]}，已按確定）"
           if s.get("dialogs") else "")
        for s in run.get("steps", []))
    last_text = next((s.get("visible_text") for s in reversed(run.get("steps", [])) if s.get("visible_text")), "") or ""
    text = (f"## 驗收條件\n{json.dumps(crit, ensure_ascii=False)}\n\n## 預期\n{plan.get('expect', '')}\n\n"
            f"## 執行步驟\n{json.dumps(plan.get('steps', []), ensure_ascii=False)}\n\n## 執行結果\n{steps_txt}\n"
            f"console errors：{run.get('console_errors', [])[:5]}\n\n## 最後畫面的文字（前 2000 字）\n{last_text}\n\n"
            f"## 輸入框實際內容（DOM value；placeholder 是灰色提示字，不是內容）\n{_inputs_txt(run)}\n\n"
            f"## 檢查項\n{plan.get('checks') or ('F' if crit.get('type') == 'functional' else '未指定')}\n\n"
            f"## 程式檢查（確定的事實）\n{_theme_txt(theme) if _about_theme(crit, plan) else ''}\n{_local_txt(url_checks)}\n"
            f"{chr(10).join(failed_targets(plan, run, state.get('poc_build') or {}))}\n"
            f"## 規格對照（程式檢查：條件提到的文字／元素，DesignSpec 裡有沒有）\n{_presence_txt(crit, spec, plan)}\n"
            + (f"驗收計畫原本用 fill 自己填入預期結果 {plan['removed_fills']}，已移除（結果必須由 POC 產生）\n" if plan.get('removed_fills') else "")
            + (f"驗收計畫沒有做到條件裡的這些動作：{'、'.join(plan['missing_actions'])}；如果因此看不出結果，判 unknown，不要判 dev\n"
               if plan.get('missing_actions') else "")
            + (f"預期結果 {plan['preexisting']} 在操作「之前」就已經出現在畫面上（多半是假資料），不能證明是這次操作產生的；"
               f"要看操作後是否出現「新的」對應結果\n" if plan.get('preexisting') else "")
            + "\n"
            f"## DesignSpec（相關頁面在前）\n{_spec_context(spec, crit.get('maps_to_feature'), 6000)}\n\n（附圖依序是最後幾步的截圖）")
    content: list[dict] = [{"type": "text", "text": text}]
    content += [i for i in (_img(p) for p in _pick_shots(run)) if i]
    mock = {"status": "unknown", "owner": None, "note": "（離線模式，未實際判讀）", "design_mismatch": ""}
    return complete_json([{"role": "system", "content": JUDGE_SYSTEM}, {"role": "user", "content": content}],
                         tier="vision", agent=AGENT, state=state, max_tokens=800, mock_response=mock)


_AFTER = re.compile(r"後[，,、]?")
_NONTYPE_VERBS = ("說出", "說", "唸出", "唸", "講出", "講", "錄音", "錄", "拍照", "拍", "掃描", "掃", "讀取", "讀卡", "辨識")


def result_strings(description: str) -> tuple[list[str], str]:
    """Quoted strings in the AC's result part (text after the first 「後」), and the action part. ([], whole) when there is no 「後」."""
    m = _AFTER.search(description or "")
    if not m:
        return [], description or ""
    return _QUOTED.findall(description[m.end():]), description[:m.start()]


def self_fulfilling_fills(c, steps: list[dict]) -> list[int]:
    """Indexes of fill steps that type the AC's expected result themselves (the check would fulfil itself).
    A result string counts as user input (fill is legitimate) when the action part mentions it, unless it is introduced by
    something a browser cannot do (說出／拍照／掃描…: the POC must produce that text itself, e.g. by simulation)."""
    results, action = result_strings(getattr(c, "description", "") or "")
    bad = []
    for i, st in enumerate(steps):
        if not isinstance(st, dict) or st.get("action") != "fill":
            continue
        val = str(st.get("value") or "")
        for q in results:
            if _PLACEHOLDER.search(q):
                continue
            parts = amount_parts(q)
            if parts and q not in val:
                # typing a piece of 「午餐 120 元」 into its own column (item 「午餐」 / amount 「120」) fulfils it too, unless the action
                # part asks for that piece to be typed
                v = val.strip()
                piece = next((w for w in parts[:-1] if v == w), None) or (parts[-1] if v.replace(",", "") == parts[-1] else None)
                spots = [m.start() for m in re.finditer(re.escape(piece), action)] if piece else []
                if piece and not any(not any(x in action[max(0, p - 4):p] for x in _NONTYPE_VERBS) for p in spots):
                    bad.append(i)
                    break
                continue
            if q not in val:
                continue
            spots = [m.start() for m in re.finditer(re.escape(f"「{q}」"), action)]
            typed = any(not any(v in action[max(0, p - 4):p] for v in _NONTYPE_VERBS) for p in spots)
            if not typed:
                bad.append(i)
                break
    return bad


def _hash_route(u: str) -> str:
    h = (u or "").split("#", 1)[1] if "#" in (u or "") else ""
    return "/" + h.split("?", 1)[0].strip("/")


# ------------------------------------------------------------------ routes written without the # (PM 12/22)
def hash_router(build: dict) -> bool:
    """Does the POC route by hash? The template does (poc-runtime/template/src/main.jsx: HashRouter); False only when the build's
    main.jsx says BrowserRouter and not HashRouter."""
    try:
        t = (Path(build.get("source_path") or "") / "src" / "main.jsx").read_text("utf-8", errors="ignore")
    except OSError:
        return True
    return not ("BrowserRouter" in t and "HashRouter" not in t)


def hash_routes(steps: list[dict], preview_url: str) -> list[str]:
    """goto / assert_url written as a path ("/budget", "/x?state=empty", "/", "/#/x", or the preview URL + "/budget") → "#/…"
    in place: on a HashRouter POC a path is a server 404 (14 of 120 non-passing results in 31 reports, PM 12/22), never a page.
    By code, not by the model. assert_url "/" stays (every URL has it). Returns ["/budget → #/budget", …]."""
    base = (preview_url or "").split("#", 1)[0]
    fixed = []
    for st in steps:
        if not isinstance(st, dict) or st.get("action") not in ("goto", "assert_url") or not isinstance(st.get("value"), str):
            continue
        v = st["value"].strip()
        if base and v.startswith(base):
            rest = v[len(base):]
            v = "/" + rest.lstrip("/") if rest and not rest.startswith(("#", "?")) else v
        new = None
        if v.startswith("/#"):
            new = v[1:]
        elif v.startswith("/") and (st["action"] == "goto" or len(v) > 1):
            new = "#" + v
        if new and new != st["value"]:
            fixed.append(f"{st['value']} → {new}")
            st["value"] = new
    return fixed


def off_preview(tool_steps: list[dict], res: dict, preview_url: str) -> list[str]:
    """URLs a goto landed on outside the POC (another path on the server, another site): the plan went off the POC, so the
    screens say nothing about it → tool (PM 12/22)."""
    base = (preview_url or "").split("#", 1)[0].split("?", 1)[0]
    if not base:
        return []
    off = 0 if (tool_steps and tool_steps[0].get("action") == "goto") else 1
    rs, out = res.get("steps") or [], []
    for i, st in enumerate(tool_steps):
        j = i + off
        if st.get("action") != "goto" or j >= len(rs):
            continue
        got = str(rs[j].get("url") or "").split("#", 1)[0].split("?", 1)[0]
        if got and re.sub(r"/(index\.html)?$", "", got) != base.rstrip("/") and got not in out:
            out.append(got)
    return out


# ------------------------------------------------------------------ why a criterion did not pass (PM 12/22; shared/schemas CriterionResult.cause)
AI_DOWN = {"quota", "rate_limit", "unavailable", "budget", "billing"}   # billing: Claude credit used up
CAUSES = ("poc", "tool", "ai_unavailable", "template_limit")
CAUSE_LABEL = {"poc": "POC 的問題", "tool": "驗收工具", "ai_unavailable": "AI 暫時不能用", "template_limit": "模板做不到"}


def cause_of_error(e: BaseException) -> str:
    """The model could not be used (quota, the per-minute limit, overload, the project budget) → ai_unavailable; else tool."""
    return "ai_unavailable" if getattr(e, "error_kind", "") in AI_DOWN else "tool"


def settle_causes(results: list[CriterionResult]) -> list[CriterionResult]:
    """Only a POC problem may fail the POC (PM 12/22; the architect's graph sends only cause poc to the fix loop):
      pass → cause None; fail without a cause → poc; fail with another cause → unknown (owner None), the cause kept;
      unknown without a cause → tool (acceptance could not decide; nothing for dev / uiux to fix)."""
    out = []
    for r in results:
        if r.status == "pass":
            r = r.model_copy(update={"cause": None})
        elif r.status == "fail" and r.cause not in (None, "poc"):
            r = r.model_copy(update={"status": "unknown", "owner": None, "note": (r.note + "｜不是 POC 的問題，不派人修")[:400]})
        elif r.status == "fail":
            r = r.model_copy(update={"cause": "poc"})
        elif r.cause is None:
            r = r.model_copy(update={"cause": "tool"})
        out.append(r)
    return out


def _bigrams(t: str) -> set[str]:
    s = re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(t or ""))).lower()
    return {s[i:i + 2] for i in range(len(s) - 1)}


def unbacked_pass(c, res: dict, plan: Optional[dict] = None) -> list[str]:
    """Quoted results of the criterion (after 「…後」) of which not one two-character piece is on any screen of the run. The judge
    may pass by meaning (「紅燈警示」 = a 「紅燈」 label with a warning line), but not with nothing of it shown (PM 12/22):
    such a pass becomes unknown. Placeholders and values the plan typed itself are skipped; no screen text → nothing to say."""
    desc = getattr(c, "description", "") or ""
    m = _AFTER.search(desc)
    part = desc[m.end():] if m else desc
    seen = set().union(*(_bigrams(s.get("visible_text") or "") for s in res.get("steps") or [])) if res.get("steps") else set()
    if not seen:
        return []
    typed = " ".join(str(s.get("value") or "") for s in (plan or {}).get("steps") or []
                     if isinstance(s, dict) and s.get("action") in ("fill", "select", SPEAK_ACTION))
    out = []
    for q in _QUOTED.findall(part):
        if _PLACEHOLDER.search(q) or q in typed:
            continue
        b = _bigrams(q)
        if b and not (b & seen):
            out.append(q)
    return out


def missing_routes(tool_steps: list[dict], res: dict, spec: Optional[dict]) -> list[str]:
    """Routes the plan navigates to that the DesignSpec defines, but the POC sends somewhere else (e.g. falls back to home):
    the page does not exist in the build. A deterministic dev failure, independent of what the planner wrote afterwards."""
    pats = []
    for p in (spec or {}).get("pages") or []:
        r = "/" + (p.get("route") or "").strip("/")
        pats.append((r, re.compile("^" + re.sub(r":\w+", "[^/]+", re.escape(r).replace("\\:", ":")) + "$")))
    off = 0 if (tool_steps and tool_steps[0].get("action") == "goto") else 1
    rs, out = res.get("steps") or [], []
    for i, st in enumerate(tool_steps):
        if st.get("action") != "goto" or not str(st.get("value") or "").lstrip().startswith(("#/", "/#/")):
            continue
        want = _hash_route("#" + str(st["value"]).split("#", 1)[1])
        j = i + off
        if want == "/" or j >= len(rs) or not rs[j].get("ok", True) or not rs[j].get("url"):
            continue
        got = _hash_route(rs[j]["url"])
        if got != want and any(rx.match(want) for _, rx in pats) and want not in out:
            out.append(want)
    return out


def preexisting_results(c, tool_steps: list[dict], res: dict) -> list[str]:
    """Result strings of a 「…後，Y」 criterion that were already on screen BEFORE the first interaction (e.g. in mock data).
    Asserting them proves nothing about the action, so the program must not pass on them."""
    results, _ = result_strings(getattr(c, "description", "") or "")
    results = [q for q in results if not _PLACEHOLDER.search(q)]
    if not results:
        return []
    off = 0 if (tool_steps and tool_steps[0].get("action") == "goto") else 1
    first = next((i for i, st in enumerate(tool_steps) if st.get("action") in ("click", "fill", "select")), None)
    rs = res.get("steps") or []
    if first is None or first + off - 1 < 0 or first + off - 1 >= len(rs):
        return []
    before_step = rs[first + off - 1]
    before = before_step.get("visible_text") or ""
    here = _route(before_step.get("url", ""))

    def produced(q: str) -> bool:
        # the same page shows the string MORE times after the action (static copy 「請填寫王大明…」 + the new list row) → the action
        # produced it (prj_145f3f7bde AC-6: the spec's own text contained the test name, the save really added the row)
        n0 = before.count(q)
        return any((st.get("visible_text") or "").count(q) > n0 for st in rs[first + off:] if _route(st.get("url", "")) == here)

    def split_before(q: str) -> bool:
        # 「午餐 120 元」 shown split (「午餐」 / 「NT$ 120」): already there when every part was on screen before the action and the
        # item did not appear more often after it
        parts = amount_parts(q)
        return bool(parts) and q not in before and parts_in(before, parts) and not any(produced(w) for w in parts[:-1])

    return [q for q in results if (q in before and not produced(q)) or split_before(q)]


_CONTROL = re.compile(r"按鈕|按鍵|麥克風|開關|切換鈕")
_BUTTONISH = re.compile(r"-button-\d|role=(button|link)|^text=", re.I)


_VOICEISH = re.compile(r"麥克風|語音|錄音|🎙|🎤")


def _spec_control(desc: str, steps: list[dict], spec: Optional[dict]) -> Optional[str]:
    """The control a criterion talks about, found in the DesignSpec page the plan visits: a voice_input component, or a button whose
    label matches (麥克風/語音 → a voice-looking button). Selector = its generated testid (<slug>-<type>-<n>, n counts every component)."""
    if not spec or not _VOICEISH.search(desc):
        return None
    goto = next((str(st.get("value") or "") for st in steps if st.get("action") == "goto"), "")
    route = "/" + re.sub(r"^[#/]+|[?].*$", "", goto).strip("/")
    for i, p in enumerate(spec.get("pages") or []):
        if (p.get("route") or "").rstrip("/") != route.rstrip("/") and not (route == "/" and p.get("route") in ("", "/")):
            continue
        try:
            from ..dev.codegen import slugify                      # same slug the generated page uses
            slug = slugify((p.get("route") or "").strip("/").replace(":id", "") or "home", i)
        except Exception:
            slug = None
        for n, comp in enumerate(p.get("components") or []):
            label = str(comp.get("label") or "")
            if comp.get("type") == "voice_input" or (comp.get("type") == "button" and _VOICEISH.search(label)):
                if slug:
                    return f"testid={slug}-{comp['type']}-{n}"
                return f'text="{label}"' if label else None
    return None


def auto_click(c, steps: list[dict], spec: Optional[dict] = None) -> Optional[list[dict]]:
    """The criterion names a control (按鈕／麥克風…) but the plan never clicks it: append one click on it (expect_change), plus a wait,
    so a good-looking but dead button is caught. Target: an asserted button-like selector, else 「X」按鈕 → text="X",
    else the matching control in the DesignSpec page the plan visits."""
    desc = getattr(c, "description", "") or ""
    if not _CONTROL.search(desc) or any(st.get("action") in ("click", SPEAK_ACTION) for st in steps):
        return None                                   # a speak step already drives the mic's component (coverage.use_speech)
    sel = next((str(st.get("selector")) for st in reversed(steps)
                if st.get("action") in ("assert_visible", "assert_count") and st.get("selector")
                and _BUTTONISH.search(str(st.get("selector"))) and not _INPUTISH.search(str(st.get("selector")))), None)
    if not sel:
        m = re.search(r"「([^「」]{1,20})」\s*(?:按鈕|按鍵)", desc)
        sel = f'text="{m.group(1)}"' if m else None
    if not sel:
        sel = _spec_control(desc, steps, spec)
    if not sel:
        return None
    wait = "7000" if re.search(r"語音|麥克風|錄音", desc) else "800"
    return steps + [{"action": "click", "selector": sel.split("@")[0], "expect_change": True, "note": "auto: 確認按鈕有反應"},
                    {"action": "wait", "value": wait, "note": "auto"}]


def _label_of(sel: str) -> str:
    """The visible text a selector aims at: text=X / role=…[name=X] / [name*=X] / has-text("X")."""
    m = re.search(r"""name\*?=\s*["']?([^"'\]]+)""", sel or "") or re.search(r"""^text\s*=\s*["']?(.+?)["']?$""", sel or "") \
        or re.search(r"""has-text\(\s*["']([^"']+)""", sel or "")
    return (m.group(1).strip() if m else "").split("@")[0].strip()


_INPUTISH = re.compile(r"role=(textbox|combobox|searchbox|spinbutton)|^\s*(input|textarea|select)\b|\b(input|textarea|select)\[|"
                       r"testid=[\w-]*-(search|form|filter)-\d", re.I)


def _sig(st: dict) -> tuple:
    inputs = st.get("inputs")
    return (st.get("url") or "", st.get("visible_text") or "", st.get("dom_hash"),
            tuple(sorted((str(x.get("testid")), str(x.get("value"))) for x in inputs)) if isinstance(inputs, list) else None)


def trigger_clicks(c, tool_steps: list[dict]) -> list[int]:
    """Clicks that must cause a change: marked expect_change by the planner; otherwise, for a functional 「點擊／按…後」 criterion,
    the last click before the first assertion. Clicks on inputs (focusing a text box) never count."""
    clicks = [i for i, st in enumerate(tool_steps) if st.get("action") == "click" and not _INPUTISH.search(str(st.get("selector") or ""))]
    marked = [i for i in clicks if tool_steps[i].get("expect_change")]
    if marked:
        return marked
    desc = getattr(c, "description", "") or ""
    if getattr(c, "type", "") == "functional" and _AFTER.search(desc) and re.search(r"點擊|點選|按下|按「|按", desc):
        first_assert = next((i for i, st in enumerate(tool_steps) if str(st.get("action", "")).startswith("assert")), len(tool_steps))
        before = [i for i in clicks if i < first_assert]
        return before[-1:] if before else []
    return []


def dead_clicks(c, tool_steps: list[dict], res: dict, url: str, tool, out_dir: Path, build_info: Optional[dict] = None) -> list[dict]:
    """Program check for 「點擊 X 後 Y」: a trigger click after which URL, visible text, DOM hash and input values are all unchanged
    = the control does nothing. If the trigger click itself failed (selector miss), retry it once by its visible text (probe run)."""
    rs = res.get("steps") or []
    off = 0 if (tool_steps and tool_steps[0].get("action") == "goto") else 1     # the tool prepends a goto when the plan has none
    out: list[dict] = []
    blob = None
    for ti in trigger_clicks(c, tool_steps):
        ri = ti + off
        if ri <= 0 or ri >= len(rs):
            continue
        label = _label_of(str(tool_steps[ti].get("selector") or ""))
        before, after = rs[ri - 1], rs[ri]
        if after.get("ok"):
            # dead only if nothing changed from the click to the end of the run (some controls react late, e.g. a 6s voice fallback)
            if all(_sig(before) == _sig(x) for x in rs[ri:]):
                out.append({"label": label or str(tool_steps[ti].get("selector")), "probe": False})
            continue
        if not label or tool is None:
            continue
        # retry by text only when the control really exists in the reachable POC source (= the selector was wrong);
        # exact match (text="…"), so we never click some other text that merely contains the label
        if blob is None:
            blob = _source_blob(build_info or {})
        if label not in blob:
            continue
        frag = re.sub(r"^[^#]*", "", before.get("url") or "") or ""
        # exact text first, then interactive elements only (a button / link whose name contains the label): never random static text
        for cand in (f'text="{label}"', f"role=button[name*={label}]", f"role=link[name*={label}]"):
            try:
                pr = tool(url, [{"action": "goto", "value": frag}, {"action": "click", "selector": cand, "note": "probe"},
                                {"action": "wait", "value": "7000", "note": "probe"}], str(out_dir / "probe"))
            except Exception:
                break
            ps = pr.get("steps") or []
            if len(ps) >= 3 and ps[1].get("ok"):
                if _sig(ps[0]) == _sig(ps[1]) == _sig(ps[2]):
                    out.append({"label": label, "probe": True})
                break
    return out


_TESTID = re.compile(r"""data-testid\s*[=~*^$|]*\s*["']?([\w\-]+)""")
_TEXTSEL = re.compile(r"""(?:text\s*=\s*["']?|has-text\(\s*["']|text\(\s*["'])([^"')\]]+)""")


def _source_blob(build: dict) -> str:
    """Only code the user can actually reach: App.jsx + pages mounted on a Route (an unmounted page file does not count) + mock data + component library."""
    src = Path(build.get("source_path") or "")
    gen = src / "src" / "generated"
    app = gen / "App.jsx"
    routed = set(re.findall(r"element=\{<(\w+)", app.read_text("utf-8", errors="ignore"))) if app.exists() else set()
    pages = [p for p in sorted((gen / "pages").glob("*.jsx")) if p.stem in routed]
    parts = []
    for p in [app, *pages, gen / "mock.json", src / "src" / "lib" / "ui.jsx"]:
        if p.exists():
            parts.append(p.read_text("utf-8", errors="ignore"))
    return "\n".join(parts)


def failed_targets(plan: dict, run: dict, build: dict) -> list[str]:
    """Program check: for each failed click / fill / select step, does its target exist in the POC source?
    Lets the judge tell "the POC really lacks it" (fail) from "the step's selector was wrong" (unknown)."""
    blob = None
    out = []
    plan_steps = [s for s in plan.get("steps", []) if isinstance(s, dict) and s.get("action") not in LOCAL_ACTIONS]
    for s in run.get("steps", []):
        if s.get("ok") or s.get("action") not in ("click", "fill", "select"):
            continue
        i = s.get("index")
        sel = ""
        if isinstance(i, int):
            # the tool may prepend a goto: try both alignments
            for cand in (plan_steps[i] if i < len(plan_steps) else None, plan_steps[i - 1] if 0 < i <= len(plan_steps) else None):
                if cand and cand.get("action") == s.get("action"):
                    sel = str(cand.get("selector") or "")
                    break
        if not sel:
            continue
        blob = blob if blob is not None else _source_blob(build)
        keys = _TESTID.findall(sel) + [t.strip() for t in _TEXTSEL.findall(sel) if t.strip()] + ([_label_of(sel)] if _label_of(sel) else [])
        if not keys or not blob:
            out.append(f"步驟 {i} {s.get('action')} {sel} → 無法判斷是否存在")
            continue
        found = [k for k in keys if k in blob or (k.rsplit("-", 1)[0] in blob and k.rsplit("-", 1)[-1].isdigit())]
        out.append(f"步驟 {i} {s.get('action')} {sel} → 目標" + ("「存在」於 POC 原始碼（多半是選擇器寫錯 → unknown）" if found
                                                              else "「不存在」於 POC 原始碼（POC 真的沒有 → 可判 fail）"))
    return out


# ------------------------------------------------------------------ program checks (decided without the VLM)
LOCAL_ACTIONS = {"assert_url", "assert_order", "assert_no_hscroll"}   # handled by acceptance itself; not sent to Dev B's tool


# ------------------------------------------------------------------ fewer VLM calls / "fix had no effect" (PM 12/19, prj_145f3f7bde)
def _css_hash(build_dir: Optional[str]) -> str:
    """The built CSS (a style-only fix changes how the page looks without touching the DOM)."""
    import hashlib
    h = hashlib.md5()
    for f in sorted(Path(build_dir).glob("dist/assets/*.css")) if build_dir else []:
        try:
            h.update(f.read_bytes())
        except Exception:
            pass
    return h.hexdigest()


def judge_key(c, steps: list[dict], res: dict, url_checks: list[dict], spec: Optional[dict], theme: Optional[dict],
              build_dir: Optional[str] = None) -> Optional[str]:
    """Everything the VLM judge sees for one criterion: criterion, plan, step outcomes, page content per step (the screenshot tool's
    dom_hash, else the screenshot bytes), URL checks, the spec pages the
    run visited (+ data model / style). Same key as last round → the judge would see the same thing: reuse its verdict
    (test5: 37 of 56 VLM calls were on byte-identical screenshots). None when a screenshot cannot be read (→ always ask)."""
    import hashlib
    shots = []
    for st in res.get("steps") or []:
        if st.get("dom_hash") and c.type != "visual":  # page content: stable, unlike pixels (animations, caret); visual ACs use pixels
            shots.append(f"dom:{st['dom_hash']}|{st.get('url', '').split('#')[-1]}|{len(st.get('visible_text') or '')}")
            continue
        try:
            shots.append(hashlib.md5(Path(st["screenshot"]).read_bytes()).hexdigest())
        except Exception:
            return None
    routes = {(_route(st.get("url", "")).split("?")[0] or "/") for st in res.get("steps") or []}
    pages = [p for p in (spec or {}).get("pages") or []
             if any(re.match("^" + re.sub(r":\w+", r"[^/]+", (p.get("route") or "/").rstrip("/") or "/") + "/?$", r) for r in routes)]
    blob = {"c": [c.type, c.description], "steps": [[st.get("action"), st.get("selector"), st.get("value")] for st in steps],
            "ok": [st.get("ok") for st in res.get("steps") or []], "shots": shots, "url": [u.get("ok") for u in url_checks or []],
            "pages": pages, "spec": {k: (spec or {}).get(k) for k in ("app_name", "nav", "data_model", "chosen_style")},
            "theme": theme, "css": _css_hash(build_dir)}
    return hashlib.sha1(json.dumps(blob, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def verdict_flip(how: str, status: str, prev_how: Optional[str], prev: Optional[dict], prev_version: Any) -> str:
    """A fresh VLM verdict that turned pass↔fail against last round's VLM (or cached) verdict: a note for people
    (test6 AC-5: same cards, v1 pass, v3 fail). Nothing changes in the verdict or the routing, no extra call."""
    before = (prev or {}).get("status")
    if how != "vlm" or prev_how not in ("vlm", "cache") or {before, status} != {"pass", "fail"}:
        return ""
    parts = [x for x in str((prev or {}).get("note") or "").split("｜") if x and "沿用上一輪判讀" not in x]
    why = (parts[3] if len(parts) > 3 else parts[-1] if parts else "")[:40]
    return f"｜判讀與上一輪不同（上一輪{f' v{prev_version}' if prev_version is not None else ''}：{before}" + (f"，{why}" if why else "") + "）"


_FIX_NOTE = re.compile(r"依驗收問題（([^）]*)）修改\s*(\d+)\s*個檔案")


def fixed_criteria(build: dict) -> set[str]:
    """AC ids the latest applied dev fix targeted (known_limitations 「依驗收問題（AC-3, AC-4）修改 2 個檔案…」; a list or a JSON string)."""
    kl = build.get("known_limitations") or []
    if isinstance(kl, str):
        try:
            kl = json.loads(kl)
        except Exception:
            kl = [kl]
    hits = [m for line in kl for m in _FIX_NOTE.finditer(str(line)) if int(m.group(2)) > 0]
    return {x.strip() for x in hits[-1].group(1).split(",")} if hits else set()


def failure_signature(steps: list[dict], res: dict, url_checks: list[dict]) -> str:
    """Where a run failed: the first failed step (action + text), else the first failed URL check, else the last screenshot's bytes."""
    import hashlib
    off = 0 if (steps and steps[0].get("action") == "goto") else 1
    for i, st in enumerate(res.get("steps") or []):
        if not st.get("ok"):
            plan_st = steps[i - off] if 0 <= i - off < len(steps) else {}
            return f"{st.get('action')} {plan_st.get('value') or plan_st.get('selector') or ''}".strip()[:80]
    for u in url_checks or []:
        if not u.get("ok"):
            return f"{u.get('kind', 'assert_url')} {u.get('value') or ''}".strip()
    try:
        return "畫面 " + hashlib.md5(Path((res.get("steps") or [{}])[-1]["screenshot"]).read_bytes()).hexdigest()[:10]
    except Exception:
        return "?"


def _split_local(steps: list[dict]) -> tuple[list[dict], list[dict]]:
    """Take local assertions out and remember how many real steps come before each one."""
    tool_steps, checks = [], []
    for st in steps:
        if st.get("action") in LOCAL_ACTIONS:
            checks.append({"kind": st["action"], "value": st.get("value"), "after": len(tool_steps)})
        else:
            tool_steps.append(st)
    return tool_steps, checks


def _eval_local(tool_steps: list[dict], checks: list[dict], res: dict) -> list[dict]:
    """assert_url: url of the preceding step contains value
    assert_order: value=[selector, ...]; the earlier assert_visible/assert_count boxes[0].y for these selectors increase from top to bottom
    assert_no_hscroll: preceding step has scroll_width <= client_width (V9 mobile)"""
    rs = res.get("steps", [])
    offset = 0 if (tool_steps and tool_steps[0].get("action") == "goto") else 1  # the tool prepends a goto automatically
    out = []
    for ck in checks:
        prev = rs[offset + ck["after"] - 1] if 0 <= offset + ck["after"] - 1 < len(rs) else {}
        if ck["kind"] == "assert_url":
            got = prev.get("url", "")
            ok = bool(got) and str(ck["value"] or "") in got
        elif ck["kind"] == "assert_no_hscroll":
            sw, cw = prev.get("scroll_width"), prev.get("client_width")
            ok = sw is not None and cw is not None and sw <= cw
            got = f"scroll_width={sw}, client_width={cw}, viewport={prev.get('viewport')}"
        else:  # assert_order
            ys = []
            for sel in ck["value"] or []:
                y = None
                for i, ts in enumerate(tool_steps[:ck["after"]]):
                    r = rs[offset + i] if offset + i < len(rs) else {}
                    if ts.get("selector") == sel and r.get("boxes"):
                        y = r["boxes"][0].get("y")
                ys.append(y)
            ok = len(ys) >= 2 and None not in ys and all(a <= b for a, b in zip(ys, ys[1:]))
            got = f"y={ys}"
        out.append({"kind": ck["kind"], "value": ck["value"], "got": got, "ok": ok})
    return out


def _local_txt(checks: Optional[list[dict]]) -> str:
    if not checks:
        return ""
    names = {"assert_url": "網址應含", "assert_order": "元件順序", "assert_no_hscroll": "無橫向捲動"}
    return "程式斷言：" + "；".join(f"{names[c['kind']]} {c['value'] or ''} → {'成立' if c['ok'] else '不成立（' + str(c['got']) + '）'}"
                                for c in checks)


def _route(url: str) -> str:
    if "#" in (url or ""):
        return url.split("#", 1)[1] or "/"
    return "/"


def deterministic_verdict(c, plan: dict, res: dict, url_checks: list[dict], theme: Optional[dict]) -> Optional[dict]:
    """Return a verdict when the program can decide for sure; otherwise None (hand off to the VLM). Only "certain" cases are decided here:
      1. page is blank and has console errors → fail (dev)
      2. a visual criterion that only checks V3 → decided by the theme.css comparison
      3. plan.deterministic and every assertion (assert_text / assert_url) holds → pass
    Failed assertions are not judged fail here: the plan itself may be wrong, so the VLM looks at the screenshots to decide fail / unknown."""
    rs = res.get("steps", [])
    last = rs[-1] if rs else {}
    route = _route(last.get("url", ""))
    if last.get("visible_text") == "" and res.get("console_errors"):
        return {"status": "fail", "owner": "dev",
                "note": f"{route}｜{'F' if c.type == 'functional' else 'V1'}｜頁面應正常顯示｜畫面空白，console 錯誤：{str(res['console_errors'][0])[:80]}"}
    checks = [str(x) for x in (plan.get("checks") or [])]
    if c.type == "visual" and checks == ["V3"] and theme is not None:
        if theme["ok"]:
            return {"status": "pass", "owner": None, "note": f"{route}｜V3｜chosen_style.tokens｜theme.css 全部一致（程式判定）"}
        return {"status": "fail", "owner": "dev", "note": f"{route}｜V3｜chosen_style.tokens｜theme.css 不一致：" + "；".join(theme["diffs"][:3])}
    asserts = [s for s in rs if s.get("action") in ("assert_text", "assert_visible", "assert_count", "assert_value")]
    _m = _AFTER.search(getattr(c, "description", "") or "")
    _res_part = (getattr(c, "description", "") or "")[_m.end():] if _m else ""
    # "…後，輸入框顯示「X」" / "欄位帶入「X」": the AC is about an input's content → only assert_value can prove it
    needs_value = bool(re.search(r"(輸入框|文字框|欄位)[^，。；]{0,4}(顯示|出現|填入|帶入|變成|內容)", _res_part)) and bool(_QUOTED.search(_res_part))
    has_value = any(s.get("action") == "assert_value" for s in plan.get("steps", []) if isinstance(s, dict))
    if plan.get("deterministic") and (asserts or url_checks) and rs and all(s.get("ok") for s in rs) \
            and all(u["ok"] for u in url_checks) and not uncovered_strings(c, plan) \
            and not plan.get("removed_fills") and not plan.get("preexisting") \
            and not (needs_value and not has_value and not plan.get("saved_not_filled")) \
            and not plan.get("missing_actions"):
        n = len(asserts) + len(url_checks)
        sem = semantic_matches(c, plan)
        why = f"；依語意比對：{'；'.join(sem)}（拆欄或金額格式不同也算）" if sem else ""
        return {"status": "pass", "owner": None,
                "note": f"{route}｜{'/'.join(checks) or ('F' if c.type == 'functional' else 'V')}｜{n} 項斷言｜全部成立（程式判定）{why}"}
    return None


_QUOTED = re.compile(r"「([^「」]{1,40})」")
_PLACEHOLDER = re.compile(r"(?<![A-Za-z])[NnXx](?![A-Za-z])|\{[^}]*\}")


def uncovered_strings(c, plan: dict) -> list[str]:
    """The concrete strings in 「」 in the AC description that the plan neither used (typed / selected / clicked) nor asserted.
    If any is missing, the plan's assertions do not cover what the AC asks for (e.g. it asserted "微積分" but not "共 1 筆"),
    so the program must not call it a pass; hand it to the VLM. Templates such as 「共 N 筆」 are not literal and are skipped."""
    used, asserted = [], []
    for st in plan.get("steps", []):
        if not isinstance(st, dict):
            continue
        val = str(st.get("value") or "")
        if st.get("action") in ("fill", "select", SPEAK_ACTION):     # a spoken line is input too (PM 2026-12-21)
            used.append(val)
        elif st.get("action") == "click":
            used.append(str(st.get("selector") or ""))
        elif st.get("action") in ("assert_text", "assert_visible", "assert_count", "assert_order", "assert_value"):
            asserted.append(val + " " + str(st.get("selector") or ""))
    out = []
    for q in _QUOTED.findall(getattr(c, "description", "") or ""):
        if _PLACEHOLDER.search(q):
            continue
        if any(q in u for u in used) or any(q in a for a in asserted):
            continue
        parts = amount_parts(q)
        if parts and any(parts_in(a, parts) for a in asserted):
            continue                                       # one assertion holds the item AND the amount (same card / row)
        out.append(q)
    return out


def semantic_matches(c, plan: dict) -> list[str]:
    """「午餐 120 元」 covered by meaning only: no step has the string itself, but one assertion holds the item and the amount
    together (e.g. [data-testid=card]:has-text("午餐"):has-text("120")). Named in the note as the reason (PM 2026-12-20)."""
    asserted = [str(st.get("value") or "") + " " + str(st.get("selector") or "") for st in plan.get("steps", [])
                if isinstance(st, dict) and st.get("action") in ("assert_text", "assert_visible", "assert_count", "assert_order")]
    out = []
    for q in _QUOTED.findall(getattr(c, "description", "") or ""):
        parts = amount_parts(q)
        if parts and not any(q in a for a in asserted) and any(parts_in(a, parts) for a in asserted):
            out.append(f"「{q}」＝同一張卡片／同一列有「{'」「'.join(parts[:-1])}」與金額 {parts[-1]}")
    return out


_DEGRADED = re.compile(r"占位頁[^「]*頁面「([^」]+)」[^）)]*功能降級")


def degraded_features(build: dict, spec: Optional[dict]) -> dict[str, str]:
    """Features #3 replaced with a placeholder page ("…改用占位頁（頁面「X」功能降級）" in known_limitations).
    Returns {maps_to_feature: page name}; ACs for those features are failed directly (owner=dev), no VLM needed."""
    pages = {p.get("name"): p.get("maps_to_feature") for p in (spec or {}).get("pages", [])}
    out: dict[str, str] = {}
    for line in build.get("known_limitations") or []:
        for name in _DEGRADED.findall(str(line)):
            feat = pages.get(name) or name          # without a DesignSpec, try the page name as the feature name
            out.setdefault(feat, name)
    return out


_GAP = re.compile(r"\[詞彙表缺口\]\s*頁面「([^」]+)」")


def vocabulary_gaps(build: dict, spec: Optional[dict], brief: IdeaBrief) -> dict[str, str]:
    """#2 used a custom component outside the vocabulary and #3 rendered it as a text placeholder: a known gap, not dev's fault → related ACs are unknown.
    Source: poc_meta.json vocabulary_gaps [{page, kind, name, description, acceptance_ids}] (preferred);
    otherwise "[詞彙表缺口] 頁面「X」…" in known_limitations, mapped page → maps_to_feature → AC.
    Returns {criterion_id: description}."""
    out: dict[str, str] = {}
    page_feat = {p.get("name"): p.get("maps_to_feature") for p in (spec or {}).get("pages", [])}
    by_feat: dict[str, list[str]] = {}
    for c in brief.acceptance_criteria:
        if c.maps_to_feature:
            by_feat.setdefault(c.maps_to_feature, []).append(c.id)
    gaps: list[dict] = []
    meta_p = Path(build.get("source_path") or "") / "poc_meta.json"
    if meta_p.exists():
        try:
            gaps = json.loads(meta_p.read_text("utf-8")).get("vocabulary_gaps") or []
        except (OSError, json.JSONDecodeError):
            gaps = []
    if not gaps:
        gaps = [{"page": name, "name": "", "acceptance_ids": []}
                for line in build.get("known_limitations") or [] for name in _GAP.findall(str(line))]
    for g in gaps:
        desc = f"頁面「{g.get('page', '')}」自訂元件「{g.get('name', '')}」以文字占位呈現"
        ids = g.get("acceptance_ids") or by_feat.get(page_feat.get(g.get("page")) or "", [])
        for cid in ids:
            out.setdefault(cid, desc)
    return out


def _stub_cfg(state: dict) -> Optional[dict]:
    """Test stub: project options.acceptance_stub or env ACCEPTANCE_STUB (JSON). Format:
      {"default": "pass",                                    # status for criteria not listed (pass|unknown)
       "fail": {"AC-2": {"owner": "dev", "rounds": [1]},     # which round(s) to fail; omit rounds = every round
                "AC-6": {"owner": "uiux"}}}
    Only the verdict is replaced; planning, real screenshots, and the program checks still run (screenshots stay as evidence).
    Only active before the first trial checkpoint: state["acceptance_first_run"] is False → returns None (real judging)."""
    if state.get("acceptance_first_run", True) is False:
        # set by the orchestrator: once the trial checkpoint has appeared (redo after retracting a decision, re-verify after edits),
        # the stub is off entirely and real judging is used
        return None
    raw = (state.get("options") or {}).get("acceptance_stub") or os.getenv("ACCEPTANCE_STUB")
    if not raw:
        return None
    return json.loads(raw) if isinstance(raw, str) else dict(raw)


def _stub_verdict(stub: dict, cid: str, round_no: int) -> dict:
    f = (stub.get("fail") or {}).get(cid)
    if f is not None and (not f.get("rounds") or round_no in f["rounds"]):
        return {"status": "fail", "owner": f.get("owner", "dev"),
                "note": f.get("note") or f"（stub）第 {round_no} 輪指定 {cid} 未通過"}
    return {"status": stub.get("default", "pass"), "owner": None, "note": "（stub）"}


_THEME_WORDS = re.compile(r"主色|配色|色系|顏色|色調|風格|圓角|字型|字體|#[0-9a-fA-F]{3,6}")


def _about_theme(crit: dict, plan: dict) -> bool:
    """Only criteria about colour / style see the theme.css comparison (otherwise the judge fails e.g. a layout AC on colour)."""
    return crit.get("type") == "visual" and ("V3" in (plan.get("checks") or []) or bool(_THEME_WORDS.search(crit.get("description") or "")))


def _theme_txt(theme: Optional[dict]) -> str:
    if theme is None:
        return "V3 theme.css 比對：無法檢查（沒有 chosen_style.tokens 或 theme.css）"
    return "V3 theme.css 比對：一致" if theme["ok"] else "V3 theme.css 比對：不一致 → " + "；".join(theme["diffs"][:8])


def run(state: dict, on_progress: Callable[[str], None] | None = None, tool: Optional[RunSteps] = None,
        auditor: Optional[smoke.Auditor] = None) -> dict:
    """on_progress must be the 2nd positional parameter: the orchestrator (backend/app/runner.py) passes it positionally.
    auditor: the feature audit (default pocrt.audit.audit_poc, only when the screenshot tool is the default one too, so tests that
    inject a fake tool never start a browser); options.smoke=false turns it off."""
    with progress_handler(state.get("project_id", ""), on_progress):
        return _run(state, on_progress, tool, auditor)


def _run(state: dict, on_progress: Callable[[str], None] | None, tool: Optional[RunSteps],
         auditor: Optional[smoke.Auditor] = None) -> dict:
    t0 = time.perf_counter()
    acc = state.setdefault("acceptance", {"log": []})

    def log(msg: str) -> None:
        acc["log"].append(f"[{time.perf_counter() - t0:5.1f}s] {msg}")
        if on_progress:
            try:
                on_progress(msg)
            except Exception:
                pass

    brief = IdeaBrief.model_validate(state["idea_brief"])
    spec = state.get("design_spec")
    build = state["poc_build"]
    round_no = int(state.get("round") or 0) + 1
    poc_version = int(build.get("version") or 1)
    if auditor is None and tool is None and (state.get("options") or {}).get("smoke", True) is not False:
        auditor = smoke.default_auditor()
    tool = tool or _default_tool()
    out_dir = OUT_DIR / (state.get("project_id") or "local") / f"v{poc_version}" / f"r{round_no}"
    crits = {c.id: c for c in brief.acceptance_criteria}

    def finish(results: list[CriterionResult]) -> dict:
        results = settle_causes(results)
        st = {r.status for r in results}
        verdict = "fail" if "fail" in st else "unknown" if "unknown" in st else "pass"  # same rule as backend/app/contracts.py
        causes = {k: sum(r.status != "pass" and (r.cause or "poc") == k for r in results) for k in CAUSES}   # contracts recounts the same way
        report = AcceptanceReport(project_id=state.get("project_id", ""), created_by=AGENT, poc_version=poc_version,
                                  results=results, verdict=verdict, round=round_no, cause_counts=causes)
        state["acceptance_report"] = report.model_dump(mode="json")
        n = {k: sum(r.status == k for r in results) for k in ("pass", "fail", "unknown")}
        why = "、".join(f"{CAUSE_LABEL[k]} {v}" for k, v in causes.items() if v)
        log(f"驗收完成：{ {'pass': '通過', 'fail': '未通過', 'unknown': '無法判定'}[verdict] }"
            f"（通過 {n['pass']}、未通過 {n['fail']}、無法判定 {n['unknown']}）" + (f"；沒通過的原因：{why}" if why else ""))
        return state

    if tool is None or not build.get("preview_url"):
        why = "截圖工具無法使用" if tool is None else "POCBuild 沒有預覽網址"
        log(why)
        return finish([CriterionResult(criterion_id=cid, status="unknown", cause="tool", note=f"無法自動驗收：{why}") for cid in crits])

    stub = _stub_cfg(state)
    if stub:
        log("測試模式：使用指定的驗收結果（acceptance_stub）")
    theme = theme_check(spec, build)
    acc["theme_check"] = theme
    gaps = vocabulary_gaps(build, spec, brief)
    if gaps:
        acc["vocabulary_gaps"] = gaps
        log(f"有 {len(gaps)} 條條件碰到詞彙表缺口（自訂元件以文字占位），標為無法判定")
    degraded = degraded_features(build, spec)
    if degraded:
        acc["degraded"] = degraded
        log(f"POC 有 {len(degraded)} 個功能是占位頁（{'、'.join(degraded)}），相關條件直接判未通過")
    if theme is not None:
        log("主色與圓角比對：" + ("與選定風格一致" if theme["ok"] else f"{len(theme['diffs'])} 項不一致"))
    prev_rep = state.get("acceptance_report") or {}
    prev_res = {r.get("criterion_id"): r for r in prev_rep.get("results") or []}
    prev_cache, prev_sig, prev_streak = dict(acc.get("judge_cache") or {}), dict(acc.get("fail_sig") or {}), dict(acc.get("fail_streak") or {})
    prev_how = dict(acc.get("judged_by") or {})
    acc["verdict_flips"] = []
    acc["judge_cache"], acc["fail_sig"], acc["fail_streak"], acc["ineffective_fixes"] = {}, {}, {}, {}
    try:
        fix_applied = prev_rep.get("poc_version") is not None and poc_version > int(prev_rep["poc_version"])
    except (TypeError, ValueError):
        fix_applied = False
    fixed_ids = fixed_criteria(build) if fix_applied else set()
    # same criterion + same spec pages as last round → reuse last round's (repaired) plan, so rounds stay comparable
    prev_plans, prev_keys = dict(acc.get("plans") or {}), dict(acc.get("plan_keys") or {})
    prev_anchors = dict(acc.get("plan_anchors") or {})
    prev_status = {r.get("criterion_id"): r.get("status") for r in (state.get("acceptance_report") or {}).get("results") or []}
    reuse, stale = {}, {}
    for cid, c in crits.items():
        old = prev_plans.get(cid)
        if not old:
            continue
        gone = locators.stale_values(prev_anchors.get(cid) or [], spec)
        if gone:                         # a value the plan took from the spec (mock data, a label) is gone: never reuse, tell the planner
            stale[cid] = gone
            prev_plans[cid] = {**old, "stale_values": gone}
        elif prev_keys.get(cid) and prev_status.get(cid) == "pass" \
                and locators.plan_key(c.type, c.description, spec, old.get("steps") or []) == prev_keys[cid]:
            reuse[cid] = {**old, "reused": True}
    if stale:
        log("設計規格的資料或文字改了，這些條件的舊計畫用到的值已經不在規格裡，重新規劃：" +
            "；".join(f"{k}（{'、'.join(v[:3])}）" for k, v in stale.items()))
    to_plan = [cid for cid in crits if cid not in reuse]
    plans = dict(reuse)
    if reuse:
        log(f"沿用上一輪通過的驗收計畫 {len(reuse)} 條（條件與頁面結構都沒變）；未通過或無法判定的一律重新規劃")
    if to_plan:
        inv = {} if stub else locators.page_inventory(tool, build["preview_url"], spec, out_dir)
        acc["inventory_routes"] = sorted(inv)
        log(f"規劃 {len(to_plan)} 條驗收條件的操作步驟（先探測了 {len(inv)} 個頁面的實際畫面）")
        new = plan_steps(brief, spec, build, state, page_info=locators.inventory_txt(inv),
                         prior={cid: prev_plans[cid] for cid in to_plan if cid in prev_plans}, only=set(to_plan))
        plans.update({cid: p for cid, p in new.items() if cid in to_plan})

        def by_code(cid: str, plan: dict) -> dict:
            """Before running (PM 2026-12-21): lines the criterion says go in through the simulated-speech entry (coverage.use_speech);
            clicks the criterion names but the plan skipped are inserted from the spec's controls."""
            try:
                steps, spoken = coverage.use_speech(crits[cid].description, plan.get("steps") or [])
            except Exception:  # noqa: BLE001 — a helper: the plan as it is still runs
                steps, spoken = plan.get("steps") or [], []
            if spoken:
                log(f"{cid} 條件要用說的（{'、'.join('「' + x + '」' for x in spoken)}），改用模擬語音入口送出，不點麥克風等辨識"
                    + ("" if is_mock() else "；真模型時每句由 AI 理解後填欄位（/api/poc/fill，每句 1 次 lite，算進這個專案的用量）"))
                plan = {**plan, "steps": steps, "speech": list(dict.fromkeys((plan.get("speech") or []) + spoken))}
            try:
                steps, saved = coverage.saved_not_filled(plan.get("steps") or [], spec)
            except Exception:  # noqa: BLE001 — a helper: the plan as it is still runs
                saved = []
            if saved:
                log(f"{cid} 說完必填欄位齊了會直接存（「{coverage.SAVED_TEXT}」），不會留在輸入框：{'、'.join('「' + x + '」' for x in saved)} 改看畫面上記下的內容")
                plan = {**plan, "steps": steps, "saved_not_filled": saved}
            try:
                steps, added, needless = coverage.insert_missing_clicks(crits[cid].description, plan.get("steps") or [], spec)
            except Exception:  # noqa: BLE001 — a helper: the plan as it is still runs
                return plan
            if not added and not needless:
                return plan
            log(f"{cid} 驗收計畫漏了條件裡的點擊，程式依設計規格補上：{'、'.join(added) or '無'}"
                + (f"；{'、'.join(needless)} 在規格裡是區塊標題，內容已經在頁面上，不需點擊" if needless else ""))
            return {**plan, "steps": steps, "code_clicks": list(dict.fromkeys((plan.get("code_clicks") or []) + added)),
                    "needless_clicks": list(dict.fromkeys((plan.get("needless_clicks") or []) + needless))}

        def gaps_of(cid: str, plan: dict) -> list[str]:
            return coverage.missing_actions(crits[cid].description, plan.get("steps") or [], spec, plan.get("needless_clicks"))

        for cid in to_plan:
            if cid in plans:
                plans[cid] = by_code(cid, plans[cid])
        cov_gaps = {cid: gaps_of(cid, plans[cid]) for cid in to_plan if cid in plans}
        cov_gaps = {k: v for k, v in cov_gaps.items() if v}
        if cov_gaps:
            log(f"{len(cov_gaps)} 條驗收計畫漏了條件裡的動作，重新規劃一次（{'；'.join(f'{k} 漏 {chr(12289).join(v)}' for k, v in cov_gaps.items())}）")
            fb = "\n".join(f"- {k}：漏了 {'、'.join(v)}" for k, v in cov_gaps.items())
            try:
                again = plan_steps(brief, spec, build, state, page_info=locators.inventory_txt(inv),
                                   prior={k: plans[k] for k in cov_gaps}, only=set(cov_gaps), feedback=fb)
            except Exception:
                again = {}
            for k in cov_gaps:
                if k in again:
                    cand = by_code(k, again[k])
                    if len(gaps_of(k, cand)) < len(cov_gaps[k]):
                        plans[k] = cand
                left = gaps_of(k, plans[k])
                if left:
                    plans[k] = {**plans[k], "missing_actions": left}
    acc["plans"] = plans
    acc.setdefault("plan_keys", {})
    acc.setdefault("plan_anchors", {})
    inv_for_prepare = {} if not to_plan or stub else inv
    log(f"開始操作 POC 並截圖（{len(plans)}/{len(crits)} 條已規劃）")

    def one(cid: str) -> CriterionResult:
        c = crits[cid]
        plan = plans.get(cid)
        if not plan:
            return CriterionResult(criterion_id=cid, status="unknown", cause="tool", note="未能規劃驗收步驟")
        steps = [{**s, "note": s.get("note") or cid} for s in plan.get("steps", []) if isinstance(s, dict)]
        hashed = hash_routes(steps, build["preview_url"]) if hash_router(build) else []
        if hashed:                                         # PM 12/22: 「/budget」 on a HashRouter POC is a server 404, not the page
            plan = {**plan, "hash_fixed": hashed}
            log(f"{cid} 驗收計畫的網址少了 #（POC 用 hash 路由），程式補上：{'、'.join(hashed)}")
        for st in steps:                                   # planner sometimes writes {"testid": "x"} instead of a selector
            if not st.get("selector") and st.get("action") not in ("goto", "wait", "screenshot", "assert_text", "assert_url", "assert_order"):
                if st.get("testid"):
                    st["selector"] = f"testid={st.pop('testid')}"
                elif st.get("role") and st.get("name"):
                    st["selector"] = f"role={st.pop('role')}[name={st.pop('name')}]"
        if "planned_steps" not in plan:
            plan = {**plan, "planned_steps": [dict(st) for st in plan.get("steps", []) if isinstance(st, dict)]}
        # a fill that types the AC's own expected result would make the check fulfil itself: drop it before running
        removed = self_fulfilling_fills(c, steps)
        if removed:
            kept = [st for i, st in enumerate(steps) if i not in set(removed)]
            plan = {**plan, "steps": kept, "removed_fills": [steps[i].get("value") for i in removed]}
            steps = kept
        extra = auto_click(c, steps, spec)
        if extra is not None:
            steps = extra
            plan = {**plan, "steps": steps, "auto_click": True}
        steps, confirms = locators.add_confirm_steps(steps, spec)
        if confirms:
            plan = {**plan, "steps": steps, "auto_confirm": confirms}
        steps, sel_fixes = locators.prepare(steps, inv_for_prepare)
        bad_sel = [st for st in steps if st.get("unusable")]
        if bad_sel:                                        # never guess a generic selector: no verdict on a step we cannot aim
            plans[cid] = {**plan, "steps": steps, "selector_fixes": sel_fixes}
            acc.setdefault("judged_by", {})[cid] = "program"
            return CriterionResult(criterion_id=cid, status="unknown", cause="tool",
                                   note=f"驗收步驟的選取器無法安全修正（{bad_sel[0]['unusable'][:80]}），不判定；下一輪會重新規劃")
        full_steps = steps
        steps, url_asserts = _split_local(steps)
        extra: dict = {}
        if locators.needs_lang_gate(full_steps):       # the AC is about the 國語／台語 gate: do not let the tool preset the language
            extra["default_lang"] = None
            plan = {**plan, "lang_gate": True}
        if not stub and not is_mock() and any(st.get("action") == SPEAK_ACTION for st in steps):
            extra["init_script"] = coverage.AI_FILL_INIT   # live: the POC asks the AI (/_fill) what the line means (PM 12/21)
            plan = {**plan, "ai_fill": True}
        run = (lambda *a, **k: tool(*a, **{**k, **extra})) if extra else tool       # noqa: E731
        try:
            res = run(build["preview_url"], steps, str(out_dir / cid))
        except Exception as e:
            res = {"ok": False, "steps": [], "console_errors": [], "error": f"{type(e).__name__}: {e}"}
        if not stub and res.get("steps"):
            fixed_steps, res, rep_fixes = locators.repair(steps, res, spec, run, build["preview_url"], out_dir / cid)
            for f in rep_fixes:                            # steps are the same dicts as in the full plan → patch in place
                steps[f["step"]]["selector"] = f["to"]
            sel_fixes += rep_fixes
        seen_dialogs = [] if stub or not res.get("steps") else locators.confirm_after_run(steps, res)
        if seen_dialogs:                                   # a dialog the spec does not describe (custom page): press its confirm, run again
            for i, sel in reversed(seen_dialogs):
                at = next(k for k, st in enumerate(full_steps) if st is steps[i])
                full_steps.insert(at + 1, {"action": "click", "selector": sel, "expect_change": True, "auto_confirm": True,
                                           "note": "auto: 點擊後跳出確認框，按確認"})
            plan = {**plan, "auto_confirm": (plan.get("auto_confirm") or []) + [sel for _, sel in seen_dialogs]}
            steps, url_asserts = _split_local(full_steps)
            try:
                res = run(build["preview_url"], steps, str(out_dir / cid))
            except Exception as e:
                res = {"ok": False, "steps": [], "console_errors": [], "error": f"{type(e).__name__}: {e}"}
            log(f"{cid}：點擊後跳出確認框，計畫沒有按確認，自動補上「按確認」再跑一次")
        if sel_fixes:
            plan = {**plan, "selector_fixes": sel_fixes}
        # the final (normalised + repaired) plan is what next round reuses
        plans[cid] = {**plan, "steps": full_steps}
        acc["plan_keys"][cid] = locators.plan_key(c.type, c.description, spec, full_steps)
        acc["plan_anchors"][cid] = locators.plan_anchors(full_steps, spec)
        acc.setdefault("runs", {})[cid] = {"ok": res.get("ok"), "error": res.get("error"),
                                          "steps": [{k: s.get(k) for k in ("index", "action", "ok", "error", "screenshot", "url")}
                                                    for s in res.get("steps", [])]}
        shots = [s["screenshot"] for s in res.get("steps", []) if s.get("screenshot")]
        if not shots:
            return CriterionResult(criterion_id=cid, status="unknown", cause="tool", note=f"沒有截圖可判讀：{str(res.get('error'))[:120]}")
        url_checks = _eval_local(steps, url_asserts, res)
        dead = [] if stub else dead_clicks(c, steps, res, build["preview_url"], run, out_dir / cid, build)
        missing = [] if stub else missing_routes(steps, res, spec)
        away = [] if stub else off_preview(steps, res, build["preview_url"])
        cause: Optional[str] = None
        pre = preexisting_results(c, steps, res)
        if pre:
            plan = {**plan, "preexisting": pre}
        acc.setdefault("dead_clicks", {})[cid] = dead
        if dead or removed:
            plan = {**plan, "dead_clicks": dead}
        how = "stub" if stub else "program"
        if stub:
            v = _stub_verdict(stub, cid, round_no)
        elif c.maps_to_feature and c.maps_to_feature in degraded:
            page = degraded[c.maps_to_feature]
            v = {"status": "fail", "owner": "dev",
                 "note": f"{_route((res.get('steps') or [{}])[-1].get('url', ''))}｜{'F' if c.type == 'functional' else 'V1'}｜"
                         f"頁面「{page}」應實作「{c.maps_to_feature}」｜#3 build 失敗改用占位頁（功能降級）"}
        elif away:                                         # the plan left the POC: its screens say nothing about the POC
            v = {"status": "unknown", "owner": None,
                 "note": f"{away[0]}｜驗收計畫的網址離開了 POC（{away[0]}），畫面不是 POC 的頁面；驗收工具的錯，不判 POC"}
            cause = "tool"
        elif missing:
            v = {"status": "fail", "owner": "dev",
                 "note": f"{missing[0]}｜{'F' if c.type == 'functional' else 'V1'}｜進入「{missing[0]}」頁｜"
                         f"網址被導回 {_route((res.get('steps') or [{}])[0].get('url', '')) or '/'}，這一頁在 POC 裡不存在（程式判定）"}
        elif dead:
            d = dead[0]
            route = _route((res.get("steps") or [{}])[-1].get("url", ""))
            v = {"status": "fail", "owner": "dev",
                 "note": f"{route}｜{'F' if c.type == 'functional' else 'V4'}｜點擊「{d['label']}」後應有反應｜"
                         f"點擊後網址、畫面文字與 DOM 都沒有變化，按鈕沒有作用（程式判定{'，改用文字點擊重試' if d['probe'] else ''}）"}
        elif cid in gaps:
            v = {"status": "unknown", "owner": None,
                 "note": f"{_route((res.get('steps') or [{}])[-1].get('url', ''))}｜詞彙表缺口｜{gaps[cid]}｜已知限制，非 dev 錯誤，請人工確認"}
            cause = "template_limit"
        else:
            v = deterministic_verdict(c, plan, res, url_checks, theme)
        if v is None:
            how = "vlm"
            key = judge_key(c, steps, res, url_checks, spec, theme, build.get("source_path"))
            cached = prev_cache.get(cid)
            if key and cached and cached.get("key") == key:
                how, v = "cache", dict(cached["verdict"])     # identical screens, plan and spec pages: the VLM would see the same
                v["note"] = str(v.get("note", "")) + "｜（畫面與上一輪完全相同，沿用上一輪判讀）"
            else:
                try:
                    v = judge(c.model_dump(), plan, res, spec, state, theme, url_checks)
                except Exception as e:
                    return CriterionResult(criterion_id=cid, status="unknown", evidence_screenshot=shots[-1], cause=cause_of_error(e),
                                           note=f"判讀失敗：{e}"[:200])
            if key:
                acc["judge_cache"][cid] = {"key": key, "verdict": cached["verdict"] if how == "cache" else v}
        acc.setdefault("judged_by", {})[cid] = how
        status = v.get("status") if v.get("status") in {"pass", "fail", "unknown"} else "unknown"
        owner = v.get("owner") if v.get("owner") in {"uiux", "dev"} else None
        if status == "fail" and owner is None:
            owner = "dev" if c.type == "functional" else "uiux"
        note = str(v.get("note", ""))
        unbacked = unbacked_pass(c, res, plan) if status == "pass" and how in ("vlm", "cache") else []
        if unbacked:                                       # passing by meaning, but nothing of it is on any screen (PM 12/22)
            status, cause = "unknown", "tool"
            note += f"｜判讀說通過，但畫面上完全沒有「{'」「'.join(unbacked)}」或其中的字；語意相同可以，什麼都沒有不行，不判通過"
        if status == "fail" and how in ("vlm", "program", "cache") and not (missing or dead or (c.maps_to_feature and c.maps_to_feature in degraded)):
            d = ownership.decide(c.description, {"steps": steps}, res, {**v, "owner": owner}, spec,
                                 locators._route_at(steps, len(steps)) if steps else "/", plan.get("missing_actions"))
            if d:
                owner, note = d[0], note + d[1]
                acc.setdefault("owner_rule", {})[cid] = d[0]
            elif owner == "dev" and how in ("vlm", "cache") and plan.get("missing_actions"):
                # the plan never did everything the criterion asks: that is not evidence against the POC
                status, cause = "unknown", "tool"
                note += f"｜驗收計畫漏了 {'、'.join(plan['missing_actions'])}，不判開發的錯（下一輪重新規劃）"
        if status == "fail" and not stub and not (missing or dead or (c.maps_to_feature and c.maps_to_feature in degraded)):
            why = coverage.rules_heard(steps, res, bool(plan.get("ai_fill")))     # a dead control / missing page is not about understanding
            if why:                                    # PM 12/21: a spoken criterion is judged on what the AI understood
                status, owner, cause = "unknown", None, "ai_unavailable"
                note += f"｜{why}；規則抓不到自然的說法不算 POC 的錯，語音條件以 AI 開著（live）時的結果為準"
        if status == "fail" and owner == "dev" and not stub:
            sig = failure_signature(steps, res, url_checks)
            acc["fail_sig"][cid] = sig
            before = prev_res.get(cid) or {}
            same = before.get("status") == "fail" and before.get("owner") == "dev" and prev_sig.get(cid) == sig
            acc["fail_streak"][cid] = (prev_streak.get(cid, 1) + 1) if same else 1
            if same and fix_applied and cid in fixed_ids:
                k = acc["fail_streak"][cid]
                acc["ineffective_fixes"][cid] = {"streak": k, "from_version": int(prev_rep["poc_version"]), "to_version": poc_version, "same": sig}
                note += f"｜修正無效：v{prev_rep['poc_version']}→v{poc_version} 已依這條修改，失敗處相同（{sig}；連續第 {k} 輪）"
        if how in ("vlm", "cache") and _about_theme(c.model_dump(), plan) and theme is not None and not theme["ok"] and "theme.css" not in note:
            note += "｜V3 theme.css 與 tokens 不一致：" + "；".join(theme["diffs"][:3])
        if v.get("design_mismatch"):
            note += f"｜與設計規格不符：{v['design_mismatch']}"
        flip = verdict_flip(how, status, prev_how.get(cid), prev_res.get(cid), prev_rep.get("poc_version"))
        if flip:                                           # shown to people only: the verdict and the routing stay as judged
            acc.setdefault("verdict_flips", []).append(cid)
        evidence = (_pick_shots(res) or shots)[-1]
        return CriterionResult(criterion_id=cid, status=status, evidence_screenshot=evidence, cause=None if status == "pass" else cause,
                               owner=owner if status == "fail" else None, note=note[:400 - len(flip)] + flip)

    _label = {"pass": "通過", "fail": "未通過", "unknown": "無法判定"}
    results = []
    with ThreadPoolExecutor(max_workers=MAX_PARALLEL) as ex:
        for k, r in enumerate(ex.map(one, list(crits)), 1):
            results.append(r)
            log(f"驗收 {k}/{len(crits)}：{r.criterion_id} {_label[r.status]}")
    jb = list(acc.get("judged_by", {}).values())
    acc["stats"] = {k: jb.count(k) for k in ("program", "vlm", "stub")}
    if jb.count("cache"):
        acc["stats"]["cache"] = jb.count("cache")
        log(f"{jb.count('cache')} 條的畫面與上一輪完全相同，沿用上一輪判讀（省下 {jb.count('cache')} 次 VLM 呼叫）")
    if acc["ineffective_fixes"]:
        log("修正無效：" + "、".join(f"{k}（{v['same']}）" for k, v in acc["ineffective_fixes"].items()))
    if acc["verdict_flips"]:
        log(f"{len(acc['verdict_flips'])} 條的 VLM 判讀跟上一輪相反（{'、'.join(sorted(acc['verdict_flips']))}），note 已標示，判定照這次的結果")
    if auditor and not stub:
        results += _smoke(state, acc, spec, build, auditor, log)
    return finish(results)


def _smoke(state: dict, acc: dict, spec: Optional[dict], build: dict, auditor: smoke.Auditor, log) -> list[CriterionResult]:
    """Feature audit: every link / button / field of the POC operated once → SMOKE-n results (see smoke.py)."""
    log("功能巡檢：逐一操作每個按鈕、連結、輸入框…")
    res = smoke.run_audit(build["preview_url"], spec, build.get("source_path"), auditor)
    if not res or "error" in res or res.get("controls") is None:
        acc["smoke_summary"] = {"error": str((res or {}).get("error") or "巡檢沒有輸出")[:300]}
        log(f"功能巡檢沒有完成，這一輪不列巡檢結果：{acc['smoke_summary']['error'][:120]}")
        return []
    acc["audit_result"] = res          # the raw audit (architect: graph saves it to the POC version's poc_meta.json, then drops it)
    items, summary = smoke.to_results(res, spec)
    acc["smoke_summary"] = summary
    log(f"功能巡檢：可用功能 {summary['usable']}/{summary['total']}" + (f"，假功能頁 {summary['fake_pages']} 個" if summary["fake_pages"] else "")
        + (f"；問題 {len(summary['issues'])} 個：" + "、".join("｜".join(i.split("｜")[:2]) for i in summary["issues"][:6]) if summary["issues"] else "")
        + ("（已達時間或數量上限，部分元件沒檢查）" if summary["truncated"] else ""))
    if summary["page_issues"]:
        log("巡檢頁面提醒：" + "；".join(i[:90] for i in summary["page_issues"][:5]))
    if summary.get("skipped_fields"):
        log("巡檢略過（工具沒有定位到輸入框，不算 POC 的錯）：" + "；".join(i[:90] for i in summary["skipped_fields"][:5]))
    if summary.get("dismissed"):
        log("巡檢依按鈕文字猜沒有提供、但頁面上確實有對應元件，不列為問題：" + "、".join(summary["dismissed"][:5]))
    return items
