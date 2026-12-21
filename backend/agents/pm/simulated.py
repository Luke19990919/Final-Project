"""Capabilities a front-end POC (fake data, no back end) cannot really provide: detect them from the idea / Q&A / brief, and say up front how
the POC will simulate them, so the user sees it at checkpoint 1 (confirm brief) instead of discovering a dead button while trying the POC.

Deterministic (keyword table, no LLM call). Written into IdeaBrief.constraints as "POC 以模擬方式呈現：…" (no schema change).
Voice input / photos are partly real (Dev B's components, 2026-12-19): voice_input really recognises speech when the preview is allowed
the microphone, and fills demo text marked 「模擬」 when it is refused or there is no device; photo_capture really opens the camera
(or a file picker) but the recognition result is demo data. The automated acceptance environment always sees the simulated path.
"""
from __future__ import annotations

import re

# #2 UIUX (agents/uiux agent.needs_voice) matches the strings 「以模擬方式呈現」 + 「語音輸入」 in brief.constraints to force a
# voice_input component: keep both, or tell UIUX before changing them (guarded by test_simulated_voice_line_contract).
# Likewise UIUX's needs_ai_talk matches lines starting 「POC 以模擬方式呈現：AI 對話」 (one ai_result with voice + speak, never split
# over two pages): keep that start, or tell UIUX first (guarded by test_simulated_ai_talk_line_contract).
PREFIX = "POC 以模擬方式呈現："

# PM 2026-12-20 (any idea): data that belongs to another organisation's system — a school, a government office, a shop, a hospital —
# is never really connected; #0 writes 「以示範資料代替〈系統〉」 naming it. Organisation + data word (學校課表、店家的庫存、政府開放資料),
# or a word that is a system by itself (課表、庫存、POS、開放資料、串接、API).
_ORG = r"學校|校方|校務|教務|選課|系所|政府|公部門|機關|縣市|店家|商家|餐廳|醫院|診所|健保署?|銀行|物流|公司|官方|圖書館|公車|捷運|氣象"
_SYS = r"系統|資料庫|資料|紀錄|後台|API|公告|課表|庫存|排班表|名單"
_ALONE = r"課表|庫存|進銷存|POS|開放資料|即時資料|資料串接|串接|API|資料庫查詢|病歷|就診紀錄|健保卡?紀錄"
EXTERNAL_RE = rf"(?:{_ORG})的?(?:開放資料|即時資料|{_SYS})|{_ALONE}"
# PM 2026-12-20: numbers an AI would produce (估價、推薦分數、預測、評分、建議售價) are demo numbers labelled 「AI 模擬」.
# 評分 only with AI / 系統 / 自動 before it: a user's own rating is real input, not an AI number.
AI_NUMBER_RE = r"估價|估算|鑑價|建議售價|建議價格|推薦分數|推薦指數|預測|(?:AI|ＡＩ|系統|自動)[^，。；]{0,6}(?:評分|打分|分數|評估)"

# (name, keyword regex, how the POC presents it)
CAPABILITIES: list[tuple[str, str, str]] = [
    ("語音輸入", r"語音|麥克風|錄音|口述|用講的|用說的|說出|聲控",
     "語音輸入：在預覽畫面允許麥克風時會真的語音辨識，再由 AI 聽懂這句話填進欄位（AI 用不了時改用固定規則）；這個環境沒有麥克風（或拒絕使用）時，按麥克風會用示範句子代替你說話。必填的都講到就直接記下（幾秒內可復原），少講的會提示還差什麼"),
    ("拍照／掃描辨識", r"拍照|相機|掃描|掃碼|QR\s*code|條碼|OCR|辨識照片|照片辨識|拍下",
     "拍照／掃描辨識：會開啟相機（或選擇照片）實際拍照，但辨識結果是預設的示範資料"),
    ("瀏覽器擴充功能／右鍵選單", r"擴充功能|擴充套件|外掛|插件|extension|右鍵",
     "瀏覽器擴充功能／右鍵選單：POC 是一般網頁，不會安裝成擴充功能；以頁面裡的示範文章，選取段落後按按鈕代替右鍵選單"),
    ("AI 對話（可說可聽）", r"(?:和|跟|與|陪)[^，。]{0,6}(?:聊天|說話|說說話|對話|談心)|(?:AI|機器人)[^，。]{0,6}(?:聊天|對話|陪伴)|語音對話|聊天機器人|陪聊",
     "AI 對話（可說可聽）：可以用說的和 AI 聊天（允許麥克風時真的辨識，否則填入示範內容），AI 的回覆會顯示並念出來（瀏覽器能發聲時），"
     "但回覆內容是預先寫好的示範，不是真的 AI"),
    ("AI 分析／生成", r"(?<![A-Za-z])AI(?![A-Za-z])|人工智慧|ChatGPT|GPT|OpenAI|LLM|語言模型",
     "AI 分析／生成：不會真的呼叫 AI，按下按鈕後顯示預先寫好的示範結果"),
    ("推播通知", r"推播|通知|鬧鐘|定時提醒|提醒",
     "推播通知：不會真的發送手機通知，以畫面上的提醒列表與彈窗代替"),
    ("讀取實體卡片", r"健保卡|讀卡|身分證|IC\s*卡|NFC|悠遊卡|信用卡晶片",
     "讀取健保卡等實體卡片：不會真的讀卡，以假資料代替卡片內容"),
    ("硬體裝置", r"藍牙|感測器|穿戴|手環|智慧手錶|IoT|血壓計|血糖機|體重計",
     "硬體裝置：不會真的連線裝置，以假資料代替裝置傳來的數值"),
    ("外部系統資料", EXTERNAL_RE,
     "外部系統資料：不會真的連到別的系統，以示範資料代替"),          # how is rewritten by detect() to name the systems
    ("AI 產生的數值", AI_NUMBER_RE,
     "AI 產生的數值：估價、分數、預測這類數字不是真的算出來的，畫面上一律標示「AI 模擬」的示範數值"),
    ("付款／金流", r"付款|金流|刷卡|信用卡|轉帳|LINE\s*Pay|街口|Apple\s*Pay|收款",
     "付款／金流：不會真的扣款，以模擬的付款成功畫面代替"),
    ("定位／地圖", r"定位|GPS|附近的|離我|距離|地圖|導航",
     "定位／地圖：不會讀取你的位置，以固定的示範位置與距離代替"),
    ("真實登入", r"登入|註冊|帳號|會員|Google\s*登入|FB\s*登入|LINE\s*登入",
     "登入／帳號：沒有真的帳號系統，以示範帳號直接進入"),
]


# words that say "connect" (they make it an outside system) but are not a system's name: never written as 「連到串接」
_ACTION_ONLY = {"串接", "資料串接"}


def systems(text: str) -> list[str]:
    """The outside systems the text names (「學校課表」「店家的庫存」→「店家庫存」), first three, in order of appearance.
    Connection verbs alone (串接) are not names."""
    names = [n for n in (re.sub(r"的", "", m.group(0)) for m in re.finditer(EXTERNAL_RE, text or "", re.I)) if n not in _ACTION_ONLY]
    out: list[str] = []
    for n in names:                                       # 「學校課表」 already covers a later bare 「課表」
        if not any(n in o for o in out):
            out = [o for o in out if o not in n] + [n]
    return out[:3]


def detect(*texts: str) -> list[tuple[str, str]]:
    """[(capability name, how the POC presents it)] for capabilities mentioned in any of the texts, in table order.
    外部系統資料 names the systems: 「外部系統資料：不會真的連到學校課表，以示範資料代替學校課表」."""
    blob = "\n".join(t for t in texts if t)
    out = []
    for name, pat, how in CAPABILITIES:
        if not re.search(pat, blob, re.I):
            continue
        if name == "外部系統資料":
            sy = "、".join(systems(blob)) or "外部系統"
            how = f"外部系統資料：不會真的連到{sy}，以示範資料代替{sy}"
        out.append((name, how))
    return out


def annotate(brief_constraints: list[str], *texts: str) -> tuple[list[str], list[str]]:
    """Append missing "POC 以模擬方式呈現：…" lines to constraints. Returns (new constraints, names added)."""
    out = list(brief_constraints or [])
    have = "\n".join(out)
    added = []
    for name, how in detect(*texts):
        if f"{PREFIX}{how}" in have or (PREFIX in have and how.split("：")[0] in have):
            continue
        out.append(f"{PREFIX}{how}")
        added.append(name)
    return out, added
