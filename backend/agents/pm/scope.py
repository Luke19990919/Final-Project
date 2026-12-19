"""What a front-end POC (pages + fake data, built only from the codegen component vocabulary) can and cannot build.

#0 uses it so must_have only lists features the components can really do (PM plan 12/19, POC quality item 5):
- a mechanism no component can provide (browser right-click menu / extension, push, hardware, real login, maps) must not be
  promised by a must_have or by an AC's action: downstream would otherwise build a fake page whose button does nothing.
  → rewrite it as what the web POC shows (e.g. 「在示範文章選取段落並分析」), with a 「POC 以模擬方式呈現：…」 line, or move it to
  nice_to_have;
- a capability a component SIMULATES (AI result → ai_result, payment → cart checkout, voice → voice_input, photo → photo_capture)
  is fine in must_have, as long as constraints say it is simulated (simulated.annotate adds that line).
Deterministic (keyword tables, no LLM call).
"""
from __future__ import annotations

import re
from typing import Optional

SCOPE_TAG = "[範圍]"            # issues from scope_issues(): one lite repair, never a reason to escalate to the strong model

# (mechanism, regex, simulating component or None, what to do instead)
MECHANISMS: list[tuple[str, re.Pattern, Optional[str], str]] = [
    ("瀏覽器右鍵選單／擴充功能", re.compile(r"右鍵|擴充功能|擴充套件|外掛|插件|extension|瀏覽器工具列|任何網頁", re.I), None,
     "改寫成網頁裡做得到的版本，例如「在示範文章選取段落並 AI 分析」（文字＋AI 結果元件），並寫「POC 以模擬方式呈現」"),
    ("推播通知", re.compile(r"推播|(?:手機|系統|即時|桌面)通知|push", re.I), None,
     "改寫成畫面上看得到的「提醒列表／提醒彈窗」，推播本身寫進「POC 以模擬方式呈現」"),
    ("硬體裝置", re.compile(r"藍牙|NFC|感測器|穿戴|手環|智慧手錶|IoT|讀卡機|讀取健保卡|指紋|臉部辨識|Face\s*ID", re.I), None,
     "改寫成以假資料呈現裝置的數值，或移到 nice_to_have"),
    ("真的登入／帳號", re.compile(r"登入|註冊|帳號系統|會員系統|第三方登入|OAuth", re.I), None,
     "POC 以示範帳號直接進入：移到 nice_to_have"),
    ("地圖／定位", re.compile(r"地圖|導航|GPS|即時定位", re.I), None,
     "改寫成固定的示範地點與距離列表，或移到 nice_to_have"),
    ("金流／付款", re.compile(r"金流|線上付款|線上支付|刷卡|扣款|收款"), "cart",
     "用購物車＋模擬付款成功畫面呈現，並寫「POC 以模擬方式呈現」"),
    ("AI 分析／生成", re.compile(r"(?<![A-Za-z])AI(?![A-Za-z])|人工智慧|ChatGPT|GPT|OpenAI|LLM|語言模型", re.I), "ai_result",
     "AI 結果元件顯示預先寫好的示範結果，並寫「POC 以模擬方式呈現」"),
    ("語音輸入", re.compile(r"語音|麥克風|口述"), "voice_input", ""),
    ("拍照／掃描", re.compile(r"拍照|相機|掃描|拍攝|條碼|QR\s*code", re.I), "photo_capture", ""),
]

# what the components can build (feature words → component types); a must_have should match at least one
FEATURES: list[tuple[re.Pattern, tuple[str, ...]]] = [
    (re.compile(r"列表|清單|卡片|庫|總覽|紀錄|瀏覽|檢視|首頁|一覽|收藏|追蹤|歷史"), ("card_grid", "list")),
    (re.compile(r"詳情|詳細|內容頁|介紹|說明|個人頁|主頁|資料頁|評價"), ("detail",)),
    (re.compile(r"狀態|進度"), ("list", "detail")),
    (re.compile(r"搜尋|查詢|查找|找"), ("search",)),
    (re.compile(r"篩選|分類|排序"), ("filter",)),
    (re.compile(r"標籤"), ("tag_editor",)),
    (re.compile(r"新增|刊登|建立|填寫|登記|預約|設定|編輯|修改|輸入|提醒|鬧鐘|記錄|報名|申請|留言|評論|評分|儲存|存到|加入"), ("form",)),
    (re.compile(r"匯出|下載|備份|Markdown|PDF|CSV", re.I), ("export_download",)),
    (re.compile(r"複製|分享"), ("copy_button",)),
    (re.compile(r"分析|生成|產生|摘要|翻譯|解釋|建議|推薦|彙整|AI", re.I), ("ai_result",)),
    (re.compile(r"語音|麥克風|口述"), ("voice_input",)),
    (re.compile(r"拍照|相機|掃描|辨識|拍攝"), ("photo_capture",)),
    (re.compile(r"購物車|下單|結帳|訂購|購買|付款"), ("cart",)),
    (re.compile(r"配對|媒合|交換|兌換|比較|預覽"), ("form", "list")),
    (re.compile(r"彈出|視窗|彈窗|頁面|畫面"), ("detail",)),
]


def mechanisms(text: str) -> list[tuple[str, Optional[str], str]]:
    """[(mechanism, simulating component or None, what to do instead)] named in text."""
    return [(name, comp, hint) for name, pat, comp, hint in MECHANISMS if pat.search(text or "")]


def blocked(text: str) -> list[tuple[str, str]]:
    """Mechanisms in text that NO component can provide: [(mechanism, what to do instead)]."""
    return [(name, hint) for name, comp, hint in mechanisms(text) if comp is None]


def components_for(feature: str) -> list[str]:
    """Component types that can build a must_have feature (empty: nothing matched — vague or not buildable)."""
    out: list[str] = []
    for pat, comps in FEATURES:
        if pat.search(feature or ""):
            out += [c for c in comps if c not in out]
    return out


def _action_part(desc: str) -> str:
    m = re.search(r"後[，,、]?", desc or "")
    return desc[:m.start()] if m else (desc or "")


def scope_issues(brief) -> list[str]:
    """Hard rule (tagged SCOPE_TAG): a must_have, or the action an AC asks the user to do, relies on a mechanism no component can
    provide (prj_a7a41c5c15: must_have「右鍵選單分析文字」, AC-1「點擊右鍵選單的「AI 重點分析」」 → a fake right-click page)."""
    out = []
    for f in brief.must_have:
        for name, hint in blocked(f):
            out.append(f"{SCOPE_TAG} must_have「{f}」要靠{name}，前端 POC 做不到：{hint}；"
                       f"改名時，對應驗收條件的 maps_to_feature 也要一起改")
    for a in brief.acceptance_criteria:
        for name, hint in blocked(_action_part(a.description)):
            out.append(f"{SCOPE_TAG} {a.id} 要使用者操作{name}，POC 是一般網頁做不到：改寫成網頁上真的點得到的操作（{hint}）")
    return list(dict.fromkeys(out))


def scope_warnings(brief) -> list[str]:
    """Soft rule (recorded only): a must_have no component obviously builds (vague, or something like a chart / chat)."""
    return [f"must_have「{f}」對不上現有元件（列表、詳情、搜尋、篩選、表單、標籤、匯出、複製、AI 結果、語音、拍照、購物車），"
            f"設計可能只能標成「尚未實作」" for f in brief.must_have if not components_for(f) and not blocked(f)]


def classify_candidate(title: str, description: str = "") -> tuple[str, str]:
    """For an MVP option: ("blocked", hint) when no component can provide it, ("simulated", mechanism) when a component only
    simulates it, ("ok", "") otherwise. Only the title decides "blocked" (the rationale often mentions things in passing)."""
    b = blocked(title)
    if b:
        return "blocked", b[0][0]
    sim = [name for name, comp, _ in mechanisms(title) if comp]
    return ("simulated", sim[0]) if sim else ("ok", "")
