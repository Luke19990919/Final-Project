"""Acceptance criterion for a new feature the user asked for while trying the POC (PM 12/20, decision 5a; no LLM call).

test7: the two new features from trial feedback were picked into the MVP but never got an AC, so acceptance never checked them and
every round "passed". The architect's graph._feedback_acs adds one AC per picked mvp-new-N item (source "feedback"); this module
writes its wording:

    criterion_for(item, pages, nav=None) -> {"description": str, "type": "functional" | "visual"}

item = the feedback_triage new_feature item ({quote, at?}); pages / nav = the current DesignSpec. The text follows the brief rules
(「在〔頁〕〔操作〕後，〔看得到什麼〕」, 「」 only around test data — never around the user's whole sentence, or #1 would look for
it on screen): place from item["at"] (首頁 / 「X」頁), action from the component the request needs (pm.placement.wanted).
A request no component can do (wording, colours, layout) becomes a visual AC → UIUX.
"""
from __future__ import annotations

import re
from typing import Optional

from .placement import _without_places, named_pages, wanted

_SPEAK = re.compile(r"念|唸|朗讀|讀出|讀給|播放語音|說出來|講出來|發音")
_ACTION = {
    "ai_result": "輸入「你好」並送出後，畫面出現 AI 的回覆",
    "voice_input": "按麥克風按鈕後，輸入框被填入示範內容",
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
