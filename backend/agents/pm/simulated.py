"""Capabilities a front-end POC (fake data, no back end) cannot really provide: detect them from the idea / Q&A / brief, and say up front how
the POC will simulate them, so the user sees it at checkpoint 1 (confirm brief) instead of discovering a dead button while trying the POC.

Deterministic (keyword table, no LLM call). Written into IdeaBrief.constraints as "POC 以模擬方式呈現：…" (no schema change).
Voice input is special: Dev B's voice_input component really tries speech recognition in a supported browser with microphone
permission, and otherwise fills demo text marked as 「模擬」 (the acceptance environment always sees the simulated version).
"""
from __future__ import annotations

import re

# #2 UIUX (agents/uiux agent.needs_voice) matches the strings 「以模擬方式呈現」 + 「語音輸入」 in brief.constraints to force a
# voice_input component: keep both, or tell UIUX before changing them (guarded by test_simulated_voice_line_contract).
PREFIX = "POC 以模擬方式呈現："

# (name, keyword regex, how the POC presents it)
CAPABILITIES: list[tuple[str, str, str]] = [
    ("語音輸入", r"語音|麥克風|錄音|口述|用講的|用說的|說出|聲控",
     "語音輸入：瀏覽器支援且允許麥克風時會嘗試真的語音辨識；不支援或未授權時，按下麥克風會填入標示「模擬」的示範內容"),
    ("拍照／掃描辨識", r"拍照|相機|掃描|掃碼|QR\s*code|條碼|OCR|辨識照片|照片辨識|拍下",
     "拍照／掃描辨識：不會開啟相機，按下後以預設的示範照片與辨識結果代替"),
    ("推播通知", r"推播|通知|鬧鐘|定時提醒|提醒",
     "推播通知：不會真的發送手機通知，以畫面上的提醒列表與彈窗代替"),
    ("讀取實體卡片", r"健保卡|讀卡|身分證|IC\s*卡|NFC|悠遊卡|信用卡晶片",
     "讀取健保卡等實體卡片：不會真的讀卡，以假資料代替卡片內容"),
    ("外部真實資料", r"健保署|醫院系統|政府資料|開放資料|即時資料|串接|真實資料|資料庫查詢|爬蟲|API|病歷|就診紀錄|健保(卡)?紀錄|交互作用|藥物.{0,8}衝突",
     "外部真實資料（健保、醫院、政府或其他系統）：不會真的串接，以內建的假資料代替"),
    ("付款／金流", r"付款|金流|刷卡|信用卡|轉帳|LINE\s*Pay|街口|Apple\s*Pay|收款",
     "付款／金流：不會真的扣款，以模擬的付款成功畫面代替"),
    ("定位／地圖", r"定位|GPS|附近的|離我|距離|地圖|導航",
     "定位／地圖：不會讀取你的位置，以固定的示範位置與距離代替"),
    ("真實登入", r"登入|註冊|帳號|會員|Google\s*登入|FB\s*登入|LINE\s*登入",
     "登入／帳號：沒有真的帳號系統，以示範帳號直接進入"),
]


def detect(*texts: str) -> list[tuple[str, str]]:
    """[(capability name, how the POC presents it)] for capabilities mentioned in any of the texts, in table order."""
    blob = "\n".join(t for t in texts if t)
    return [(name, how) for name, pat, how in CAPABILITIES if re.search(pat, blob, re.I)]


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
