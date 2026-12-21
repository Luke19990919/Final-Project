"""Acceptance criterion for a new feature the user asked for while trying the POC (PM 12/20, decision 5a; no LLM call).

test7: the two new features from trial feedback were picked into the MVP but never got an AC, so acceptance never checked them and
every round "passed". The architect's graph._feedback_acs adds one AC per picked mvp-new-N item (source "feedback"); this module
writes its wording:

    criterion_for(item, pages, nav=None) -> {"description": str, "type": "functional" | "visual"}

item = the feedback_triage new_feature item ({quote, at?}); pages / nav = the current DesignSpec. The text follows the brief rules
(「在〔頁〕〔操作〕後，〔看得到什麼〕」, 「」 only around test data — never around the user's whole sentence, or #1 would look for
it on screen): place from item["at"] (首頁 / 「X」頁), action from the component the request needs (pm.placement.wanted).
A request no component can do (wording, colours, layout) becomes a visual AC → UIUX.

    criterion_for_differentiator(diff, pages=None, nav=None) -> {"description", "type", "exact"}   (PM 2026-12-21)
An AI differentiator the user picked at select_mvp gets one AC too, from the differentiator's demo (say / type / click + what
appears); see the function. "exact" is False for the outcome-only fallback (drop the key before saving).
"""
from __future__ import annotations

import json
import re
from typing import Optional

from .placement import _without_places, named_pages, wanted

_SPEAK = re.compile(r"念|唸|朗讀|讀出|讀給|播放語音|說出來|講出來|發音")
_ACTION = {
    "ai_result": "輸入「你好」並送出後，畫面出現 AI 的回覆",
    "voice_input": "按麥克風按鈕（模擬語音）後，出現「已記下」，且列表多出剛剛說的那一筆",   # 必填都講到就直接存（Dev B 12/21）
    "photo_capture": "按拍照按鈕後，畫面出現辨識結果",
    "export_download": "按匯出按鈕後，出現匯出內容的預覽或下載",
    "copy_button": "按複製按鈕後，出現已複製的提示",
    "tag_editor": "新增標籤「重要」後，畫面出現「重要」標籤",
    "action_button": "按下這個功能的按鈕後，畫面顯示完成的提示",
    "cart": "把一項商品加入購物車後，購物車顯示 1 項",
}


def _place(at: list[str], pages: list[dict]) -> str:
    names = {p.get("route"): p.get("name") for p in pages if isinstance(p, dict)}
    if not at:
        return "在相關頁面"
    if at[0] == "/":
        return "在首頁"
    return f"在「{names.get(at[0]) or at[0]}」頁"


def _plain(t: str, n: int = 40) -> str:
    t = re.sub(r"[「」『』\"]", "", re.sub(r"\s+", " ", str(t or ""))).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def criterion_for(item: dict, pages: Optional[list[dict]] = None, nav: Optional[list] = None) -> dict:
    quote = str(item.get("quote") or "")
    pages = [p for p in pages or [] if isinstance(p, dict)]
    at = item.get("at") if isinstance(item.get("at"), list) else named_pages(quote, pages, nav)
    place = _place([r for r in at or [] if r], pages)
    want = wanted(_without_places(quote, pages, nav))
    if "ai_result" in want and _SPEAK.search(quote):
        act = "送出一句話（例如「你好」）後，畫面出現 AI 的回覆，而且回覆可以念出來（有朗讀按鈕或朗讀中的提示）"
    elif "ai_result" in want and "voice_input" in want:
        act = "按麥克風按鈕（模擬語音）或輸入「你好」並送出後，畫面出現 AI 的回覆"
    elif want:
        act = _ACTION[want[0]]
    else:                                              # wording / colour / layout: the screen itself is the check → UIUX
        return {"description": f"{place}的畫面已經照你試用時的意見調整（{_plain(quote)}）", "type": "visual"}
    return {"description": f"{place}{act}", "type": "functional"}


# ------------------------------------------------------------------ picked AI differentiators (PM 2026-12-21)
def _page_name(p: dict) -> str:
    if (p.get("route") or "/") in ("", "/"):
        return "首頁"
    name = str(p.get("name") or p.get("route"))
    return f"「{name}」" if name.endswith("頁") else f"「{name}」頁"


def _texts_of(c: dict) -> str:
    return " ".join(str(v) for v in c.values() if isinstance(v, str))


def _diff_place(demo: dict, pages: list[dict]) -> str:
    """Where to do it, only when the DesignSpec already says: the page with a mic for say, the page naming the field / button for
    type / click. Empty before design (select_mvp): UIUX places the feature and acceptance plans the page."""
    if not pages:
        return ""
    if demo["how"] == "say":
        from ..research.ownership import has_mic
        p = next((p for p in pages if any(isinstance(c, dict) and has_mic(c) for c in p.get("components") or [])), None)
    else:
        key = re.sub(r"\s+", "", demo["where"])
        p = next((p for p in pages if any(isinstance(c, dict) and key and key in re.sub(r"\s+", "", _texts_of(c)
                                                                                        + " " + json.dumps(c, ensure_ascii=False))
                                          for c in p.get("components") or [])), None)
    return f"在{_page_name(p)}" if p else ""


def criterion_for_differentiator(diff: dict, pages: Optional[list[dict]] = None, nav: Optional[list] = None) -> dict:
    """One runnable AC for an AI differentiator the user picked at select_mvp (no LLM call; the architect's graph saves it with
    source="differentiator"). With a usable diff["demo"] (research/differentiators.clean_demo) it says what to input and what
    appears, in the brief's shape: 「〔在 X〕用語音說「input」後，畫面出現「a」、「b」」 / 「在「欄位」輸入「input」並按「鈕」後…」 /
    「點擊「鈕」後…」 — acceptance speaks a say line through the simulated-speech entry. Without one it can only describe the outcome
    (no quoted test strings; "exact": False so the graph can warn). No feature → empty description (the graph records a warning).
    nav is accepted for the same signature as criterion_for."""
    from ..research.differentiators import clean_demo
    d = diff if isinstance(diff, dict) else {}
    feature = _plain(d.get("feature"))
    if not feature:
        return {"description": "", "type": "functional", "exact": False}
    pages = [p for p in pages or [] if isinstance(p, dict)]
    demo = clean_demo(d.get("demo"))
    if demo is None:
        ai = _plain(d.get("ai_automation"), 60)
        return {"description": f"使用{feature}這項功能後，畫面要看得到 AI 自動完成的結果" + (f"：{ai}" if ai else ""),
                "type": "functional", "exact": False}
    place = _diff_place(demo, pages)
    if demo["how"] == "say":
        act = f"{place}用語音說「{demo['input']}」"
    elif demo["how"] == "type":
        act = (f"{place}的「{demo['where']}」" if place else f"在「{demo['where']}」") + f"輸入「{demo['input']}」" \
            + (f"並按「{demo['button']}」" if demo["button"] else "")
    else:
        act = f"{place}點擊「{demo['where']}」"
    return {"description": f"{act}後，畫面出現" + "、".join(f"「{e}」" for e in demo["expect"]), "type": "functional", "exact": True}
