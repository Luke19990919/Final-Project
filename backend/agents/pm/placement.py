"""Feedback that names a place: was the request really put there? (PM 12/20 P1-3, test7)

test7: 「首頁的地方見面要像一般的open AI或是Cloud的界面只用語音輸入方式可以跟長輩對話」 → UIUX added a new page /remind with the
AI conversation and only added buttons to 首頁; the trial card listed the request as done. The user named 首頁, so the voice
conversation must be ON 首頁, not just reachable from it.

    named_pages(quote, pages, nav) -> [route]     pages the user's words point at (triage stores it as item["at"])
    wanted(quote) -> [component type]             the action components the request needs (ai_result, voice_input, …)
    placement_gap(item, pages) -> str | None      reason for the trial card's unmet_request, None when placed (or not checkable)
    core_chat_on_home(must_have, acs) -> [AC id]  #0: when the core feature is an AI conversation, its page is the home page "/"
                                                  (UIUX 12/20) → ACs say 「在首頁…」, not a made-up 「對話頁」

Deterministic (no LLM). Only action components are checked: a request about wording / colours / size on a named page has nothing
to check here (the architect's changed_pages check covers "the named page was not touched at all").
"""
from __future__ import annotations

import re
from typing import Optional

from .scope import FEATURES, MECHANISMS

# components that DO something; a request needing one of these is checkable by "is it on the named page"
ACTION = ("ai_result", "voice_input", "photo_capture", "export_download", "copy_button", "tag_editor", "action_button", "cart")
_NAMES = {"ai_result": "AI 對話／生成", "voice_input": "語音輸入", "photo_capture": "拍照", "export_download": "匯出／下載",
          "copy_button": "複製", "tag_editor": "標籤", "action_button": "一鍵按鈕", "cart": "購物車"}
_HOME = re.compile(r"首頁|主頁|主畫面|首畫面|第一頁|開頭的畫面|一打開")
_BEFORE = r"(?:在|到|把|從|進|於|放|移到|改到|搬到)"
_AFTER = r"(?:的地方|的位置|頁面|頁|上面|上方|下方|中間|裡面|裡|中|畫面|那邊|那裡|區塊|區|上)"


def _home(pages: list[dict]) -> Optional[dict]:
    return next((p for p in pages if (p.get("route") or "") == "/"), pages[0] if pages else None)


def _places(pages: list[dict], nav: Optional[list] = None) -> list[tuple[str, dict]]:
    """(words naming a page, page): page names and the navbar labels that lead to them (「打卡紀錄」 → 打卡紀錄與家屬檢視)."""
    by_route = {p.get("route"): p for p in pages}
    out = [(str(p.get("name") or "").strip(), p) for p in pages]
    for n in nav or []:
        if isinstance(n, dict) and n.get("to") in by_route:
            out.append((str(n.get("label") or "").strip(), by_route[n["to"]]))
    return [(w, p) for w, p in out if len(w) >= 2]


def _named(quote: str, pages: list[dict], nav: Optional[list] = None) -> tuple[list[str], list[str]]:
    """(routes, the words that named them)."""
    q = quote or ""
    pages = [p for p in pages or [] if isinstance(p, dict)]
    out: list[str] = []
    words: list[str] = []

    def add(p: Optional[dict], word: str) -> None:
        r = (p or {}).get("route")
        if r and r not in out:
            out.append(r)
        if r:
            words.append(word)
    for m in _HOME.finditer(q):
        add(_home(pages), m.group(0))
    for p in pages:
        route = str(p.get("route") or "")
        if route and route != "/" and re.search(re.escape(route) + r"(?![\w/-])", q):
            add(p, route)
    for name, p in _places(pages, nav):
        if name not in q:
            continue
        n = re.escape(name)
        if name.endswith(("頁", "頁面", "畫面")) or re.search(_BEFORE + n, q) or re.search(n + _AFTER, q):
            add(p, name)
    return out, words


def named_pages(quote: str, pages: list[dict], nav: Optional[list] = None) -> list[str]:
    """Routes of the existing pages the words point at: 首頁／主畫面… (the "/" page), a route written out (/remind), or a page name /
    navbar label (≥2 characters) used as a place — it ends in 頁／畫面, or 在／到／把… comes before it or 的地方／頁／上／裡… after it."""
    return _named(quote, pages, nav)[0]


def _without_places(quote: str, pages: list[dict], nav: Optional[list] = None) -> str:
    """The request minus the words used as the PLACE (「打卡紀錄的地方要能匯出」: 打卡 is where, not a wanted 打卡 button); a page
    name that is not used as a place stays (「在首頁就能拍照辨識」 still wants photo_capture although 拍照辨識 is also a nav label)."""
    q = quote or ""
    for w in sorted(set(_named(q, pages, nav)[1]), key=len, reverse=True):
        q = q.replace(w, " ")
    return q


def wanted(quote: str) -> list[str]:
    """Action components the request needs: the simulating component of a mechanism it names (AI 對話 → ai_result, 語音 →
    voice_input, …), plus feature words that only an action component can do."""
    q = quote or ""
    out: list[str] = []
    for _name, pat, comp, _hint in MECHANISMS:
        if comp in ACTION and pat.search(q) and comp not in out:
            out.append(comp)
    for pat, comps in FEATURES:
        if pat.search(q):
            out += [c for c in comps if c in ACTION and c not in out]
    return out


def _covers(have: set[str], want: list[str]) -> bool:
    """A named page satisfies the request when it has one of the wanted components; the AI conversation component also listens and
    speaks (voice), so ai_result covers voice_input when both are wanted (「用語音和 AI 對話」)."""
    if "ai_result" in want and "ai_result" in have:
        return True
    return bool(have & set(want))


def placement_gap(item: dict, pages: list[dict], nav: Optional[list] = None) -> Optional[str]:
    """item: a triage item ({quote, at?}); pages: the CURRENT DesignSpec pages. Returns why the request is not where the user
    asked, or None (placed, no place named, nothing checkable). Old feedback without "at" is resolved from its quote. Never raises."""
    try:
        return _gap(item, pages, nav)
    except Exception:                                   # the trial card must render even if a record is odd
        return None


def _gap(item: dict, pages: list[dict], nav: Optional[list]) -> Optional[str]:
    quote = str(item.get("quote") or "")
    pages = [p for p in pages or [] if isinstance(p, dict)]
    at = [r for r in (item.get("at") if isinstance(item.get("at"), list) else named_pages(quote, pages, nav)) if r]
    want = wanted(_without_places(quote, pages, nav))
    if not at or not want:
        return None
    by_route = {p.get("route"): p for p in pages}
    named = [by_route[r] for r in at if r in by_route]
    types = lambda p: {c.get("type") for c in p.get("components") or [] if isinstance(c, dict)}        # noqa: E731
    if any(_covers(types(p), want) for p in named):
        return None
    what = "用語音和 AI 對話" if {"ai_result", "voice_input"} <= set(want) else "、".join(_NAMES.get(c, c) for c in want[:2])
    where = "、".join(f"「{p.get('name') or p.get('route')}」" for p in named) or "、".join(f"「{r}」" for r in at)
    elsewhere = [f"{p.get('name') or p.get('route')}（{p.get('route')}）" for p in pages if p not in named and _covers(types(p), want)]
    gone = "" if named else "（那一頁已經不在設計規格裡）"
    return (f"你指定在{where}，但「{what}」沒有放在那一頁{gone}" + (f"，目前只做在：{'、'.join(elsewhere[:2])}" if elsewhere else ""))


# ---------------------------------------------------------------- #0 brief: the core AI conversation lives on the home page
_CHAT_PAGE = re.compile(r"在[^，。、「」\s]{0,8}?(?:對話|聊天|陪伴|陪聊|談心)[^，。、「」\s]{0,4}?(?:頁面|頁|畫面)")


def core_chat_on_home(must_have: list[str], acs: list) -> list[str]:
    """UIUX puts the conversation of an idea whose core (must_have[0]) is talking with AI on the home page "/", named after the
    feature (「AI 陪伴對話」). An AC that says 「在對話頁…」／「在 AI 陪伴聊天頁…」 would send #1 looking for a page that does not
    exist under that name: rewrite it to 「在首頁…」. acs: AcceptanceCriterion objects or dicts (description edited in place).
    Returns the ids changed."""
    core = str((must_have or [""])[0] or "")
    chat = next((pat for name, pat, comp, _h in MECHANISMS if comp == "ai_result" and "對話" in name), None)
    if not chat or not chat.search(core):
        return []
    changed = []
    for ac in acs or []:
        get = ac.get if isinstance(ac, dict) else (lambda k, a=ac: getattr(a, k, None))
        desc = str(get("description") or "")
        new = _CHAT_PAGE.sub("在首頁", desc, count=1)
        if new != desc:
            if isinstance(ac, dict):
                ac["description"] = new
            else:
                ac.description = new
            changed.append(str(get("id") or ""))
    return changed
