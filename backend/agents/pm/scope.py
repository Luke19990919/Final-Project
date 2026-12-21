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
    ("AI 對話（可說可聽）", re.compile(r"(?:和|跟|與|陪)[^，。]{0,6}(?:聊天|說話|對話|談心)|(?:AI|機器人)[^，。]{0,6}(?:聊天|對話|陪伴)|語音對話|聊天機器人|陪聊", re.I),
     "ai_result", "AI 對話元件（可說可聽，回覆是示範內容），並寫「POC 以模擬方式呈現」"),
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
    (re.compile(r"分析|生成|產生|摘要|翻譯|解釋|建議|推薦|彙整|AI|聊天|對話|陪伴|談心|說話", re.I), ("ai_result",)),
    (re.compile(r"一鍵|求助|打卡|簽到|報平安|呼叫"), ("action_button",)),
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


# ------------------------------------------------------------------ feature names = what the user gets, never a component name
# prj_145f3f7bde (12/19): must_have became 「語音輸入」「AI 結果」「匯出下載」「表單」 (the component list in the prompt was copied as
# feature names), pages became 「AI 結果頁」「表單頁」, and the idea's core (an AI that talks with the elder) was split over two
# unconnected pages. These are hard issues (one repair; may escalate like any other issue).
FEATURE_TAG = "[功能名]"
COMPONENT_NAMES = ["語音輸入", "語音", "麥克風", "AI 結果", "AI 回覆", "AI 分析", "AI", "匯出下載", "匯出", "下載", "表單", "表格",
                   "搜尋", "搜尋框", "列表", "清單", "卡片", "卡片列表", "詳情", "詳情頁", "篩選", "標籤", "標籤編輯", "複製",
                   "拍照", "拍照辨識", "相機", "購物車", "按鈕", "頁面", "首頁", "導覽列", "文字", "輸入框", "輸入", "設定",
                   "彈窗", "提示", "通知"]
_GENERIC_TAIL = re.compile(r"(功能|頁面|頁|按鈕|元件|區塊|畫面|模組|系統|介面|欄位|區)$")


def _bare(name: str) -> str:
    t = re.sub(r"[\s，。、,.／/（）()「」：:]", "", str(name or "")).lower()
    while True:
        u = _GENERIC_TAIL.sub("", t)
        if u == t or not u:
            return t
        t = u


_COMPONENT_BARE = {_bare(x) for x in COMPONENT_NAMES}
# page names that only name a component (「語音輸入頁」「拍照辨識頁」「首頁」 are fine page names: they say what the page is for)
_GENERIC_PAGES = {_bare(x) for x in ("表單", "表格", "AI 結果", "AI 回覆", "AI", "匯出下載", "列表", "清單", "卡片", "按鈕", "輸入框",
                                     "文字", "彈窗", "結果", "元件")}


def is_component_name(feature: str) -> bool:
    """「AI 結果」「表單頁」「匯出下載功能」 → True; 「一鍵緊急求助按鈕」「語音輸入藥品」 → False (they say what the user gets)."""
    return _bare(feature) in _COMPONENT_BARE


# words that carry no product meaning when comparing the idea with the feature names
_FILLER = re.compile(r"幫我|我想|想要|想做|做一個|做個|一個|能夠|可以|應用程式|應用|程式|App|平台|系統|工具|軟體|網站|AI\s*Agent|Agent|"
                     r"(?<![A-Za-z])AI(?![A-Za-z])|他們|她們|我們|感覺|這樣子|這樣|裡面", re.I)
_STOP = set("的了和與及或在把被讓給我你他她它們個一這那就也都很能會要想做幫用於是有沒不可以到再去來還比較時候什麼樣")
# a core intent of the idea that must survive as ONE feature (not be split into a voice page + an AI-result page)
CORE_INTENTS = [
    ("和 AI 對話／陪伴聊天", re.compile(r"說說話|說話|聊天|對話|講話|談心|陪(?:伴|他|她|長輩|老人)"), re.compile(r"聊天|對話|說話|談心|講話|陪伴|陪聊")),
]


def _content_chars(text: str) -> set[str]:
    t = _FILLER.sub("", text or "")
    return {ch for ch in t if "\u4e00" <= ch <= "\u9fff" and ch not in _STOP}


def feature_name_issues(brief, idea: str = "") -> list[str]:
    out = []
    for f in brief.must_have:
        if is_component_name(f):
            out.append(f"{FEATURE_TAG} must_have「{f}」是畫面元件的名稱，不是使用者得到的價值：改成使用者的說法"
                       f"（例：「和 AI 陪伴聊天（用說的，AI 也用說的回）」「〈事項〉提醒」「一鍵求助」「〈對象〉基本資料」），"
                       f"對應驗收條件的 maps_to_feature 和頁面名稱也要一起改")
    for a in brief.acceptance_criteria:
        for m in re.finditer(r"在\s*「?([^「」，。、在]{1,10}?)」?\s*頁", a.description or ""):
            if _bare(m.group(1)) in _GENERIC_PAGES:
                out.append(f"{FEATURE_TAG} {a.id} 的頁面叫「{m.group(1)}頁」，那是元件名稱：頁面要用功能的名字（使用者看得懂的）")
                break
    if idea:
        core = _content_chars(idea)
        if core and brief.must_have and not any(len(core & _content_chars(f)) >= 2 for f in brief.must_have):
            out.append(f"{FEATURE_TAG} 點子的核心「{idea[:40]}」沒有成為任何一項必要功能（必要功能的名稱跟點子幾乎沒有共同的字）："
                       f"第一項必要功能要用使用者的說法寫出點子最想要的那件事")
        for name, in_idea, in_feature in CORE_INTENTS:
            if in_idea.search(idea) and not any(in_feature.search(f) for f in brief.must_have):
                out.append(f"{FEATURE_TAG} 點子的核心是「{name}」，但必要功能裡沒有這一項：要用一項功能完整寫出來"
                           f"（例：「和 AI 陪伴聊天：用說的，AI 也用說的回」），不要拆成「語音輸入」和「AI 結果」兩個互不相連的頁面")
    return list(dict.fromkeys(out))
