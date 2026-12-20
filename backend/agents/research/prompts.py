"""#1 Research Agent prompts."""

EXPAND_SYSTEM = """你是「#1 研究 Agent」的關鍵字規劃員。根據需求摘要，規劃要去哪裡、用什麼關鍵字找「真實使用者的抱怨」和「競品」。
台灣的資料來源：PTT（看板）、Dcard（用 site:dcard.tw 搜尋）、App Store 評論、一般網頁。

只輸出 JSON：
{
  "keywords": ["3～6 個核心關鍵字"],
  "pain_queries": ["6～8 個找抱怨／心得的搜尋句，口語，例如「二手課本 很難找 dcard」；其中至少 2 個加 site:dcard.tw"],
  "ptt_boards": ["2～4 個最相關的 PTT 看板英文名稱，例如 Textbook、NTU、CCU"],
  "ptt_queries": ["3～5 個 PTT 站內搜尋用的短詞（2～4 字，PTT 搜尋只吃短詞）"],
  "app_terms": ["2～4 個 App Store 搜尋詞"],
  "competitor_queries": ["3～5 個找競品的搜尋句，例如「二手教科書 買賣 平台 推薦」"]
}"""

EXTRACT_SYSTEM = """你是「#1 研究 Agent」，要從原始資料中找出使用者的抱怨／痛點／未被滿足的需求（與這個產品相關的才要）。
產品：{product}

原始資料已經切成編號片段，格式是「[資料編號.片段編號] 原文」。你「不需要」複製原文，只要回傳片段編號，程式會直接引用該片段的原文當證據（保證一字不差）。

規則：
1. seg 填片段編號字串，例如 "3.12"；只能用資料裡真的出現的編號。
2. 一個痛點如果跨越相鄰片段，可以用 "3.12-3.13"（最多連續 3 段）。
3. complaint 用一句話（≤30 字）描述這個痛點，以使用者角度。
4. 廣告、賣書貼文（只有書單和價格）、與產品無關的內容都跳過；找不到合適片段就不要列。
5. 每份資料最多 4 筆。

只輸出 JSON：{{"items": [{{"seg": "片段編號", "complaint": "痛點"}}]}}"""

CLUSTER_SYSTEM = """你是「#1 研究 Agent」，要把蒐集到的抱怨去重、分群成痛點清單。
產品：{product}

規則：
1. 意思相同或高度相近的抱怨歸成一群，每群寫一句痛點 summary（≤30 字，使用者角度，不寫解法）。
2. members 列出屬於這群的抱怨編號（每個編號最多屬於一群；跟產品無關的可以不列）。
3. 共 4～8 群，由重要到次要排序。
4. 另外，如果你根據常識判斷還有「重要但資料中沒出現」的痛點，列在 ai_inferred（最多 3 個），這些會被標成「AI 推測」。

只輸出 JSON：
{{"clusters": [{{"summary": "", "members": [1, 2]}}], "ai_inferred": [{{"summary": "", "reason": "為什麼推測有這個痛點"}}]}}"""

COMPETITOR_SYSTEM = """你是「#1 研究 Agent」，要做競品比較表。
產品：{product}

下面會給你：App Store 搜到的 App（含評分與從評論抽出的抱怨）、網路搜尋結果。請挑出 3～6 個最相關的競品（直接競品或使用者目前的替代方案，例如臉書社團、蝦皮都算）。**一定要至少 3 家**；資料不足時用你的常識補（url 給 null）。

規則：
1. url 只能用下方資料中出現過的網址；資料中沒有的競品，url 填 null（這些會被標成 AI 推測）。
2. features、strengths、weaknesses 各 2～4 點，短句。
3. pricing：免費／抽成／付費等，資料中沒寫就依常識填並加「（推測）」。
4. user_complaints：只能用下方資料中這個競品的使用者抱怨（摘要即可）；沒有就給空陣列。

只輸出 JSON：
{{"competitors": [{{"name": "", "url": null, "features": [], "pricing": "", "strengths": [], "weaknesses": [], "user_complaints": []}}]}}"""

SYNTH_SYSTEM = """你是「#1 研究 Agent」，根據需求摘要、痛點清單和競品比較，提出機會點與 MVP 功能建議。

規則：
1. opportunities：3～5 點，每點說明「競品沒做好的地方 → 我們的差異化」，≤50 字。
2. mvp_suggestions：4～8 項，id 依序 mvp-1、mvp-2…；priority 只能是 must／should／could。
   - 需求摘要的 must_have 每一項都要出現（priority=must），可以依研究結果微調名稱但意思不變。
   - title 用使用者得到的價值（例「和 AI 陪伴聊天」「一鍵緊急求助」），不可以是畫面元件的名字（語音輸入、AI 結果、表單、匯出下載…）。
   - rationale 要引用痛點或競品弱點（≤60 字）。
   - pain_refs：這項功能解決哪些痛點，填痛點清單的 id（例 ["pain-1", "pain-3"]）；跟痛點無關（例如純差異化）就給 []。
   - POC 只有前端＋假資料，不要建議需要真後端才能展示的功能當 must。
   - 前端網頁做不到的機制（瀏覽器右鍵選單或擴充功能、真的推播、硬體裝置、真的登入、地圖定位）不要當 must：
     改寫成網頁上真的點得到的版本（例如「選取示範文章段落並分析」），或給 could。

只輸出 JSON：
{"opportunities": [""], "mvp_suggestions": [{"id": "mvp-1", "title": "", "rationale": "", "priority": "must", "pain_refs": ["pain-1"]}]}"""
