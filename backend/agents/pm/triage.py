"""#0 trial-feedback triage: is the user's feedback after trying the POC a fix to what already exists, or a new feature?

Interface: run(state) -> state (agreed with the architect, backend/app/graph.py triage_feedback / _after_triage)
  reads:  state["user_feedback"] (the user's own words), state["selected_mvp"], state["idea_brief"], state["design_spec"]["pages"]
  writes: state["feedback_triage"] = {
            "kind": "fix" | "new_feature",          # fix if ANY item is a fix
            "targets": ["uiux", "dev"] subset,      # union of the fix items' targets ([] when there is no fix)
            "summary": one sentence for the user,   # shown as「我判斷這是…：{summary}」
            "items": [{"kind", "targets", "quote", "maps_to", "summary", "at"}]}
          at: routes of the existing pages the item's words name as the place (「首頁的地方…」 → ["/"]), for fix AND new_feature,
              computed here without the model (pm/placement.named_pages); the trial card checks the request really landed there.

Rules (feedback is taken literally; never inflated into a bigger feature):
  - fix  = something inside the confirmed MVP / existing pages is broken or missing (a button, text, a step that does nothing).
           Only valid when it maps to an existing page route or MVP title (maps_to); otherwise it becomes new_feature.
           targets: interface / copy / missing button or element → ["uiux", "dev"]; logic broken, layout already right → ["dev"].
  - new_feature = a capability outside the confirmed scope. Its option title later quotes the user verbatim (pm/mvp.py).
  - Ambiguous → fix (cheaper to get wrong), as long as it maps.
  - quote must be a verbatim excerpt of user_feedback (checked here; repaired to the closest clause, else the whole feedback).
One lite call, never escalated (tier cheap, escalate=False, retries=1). LLM_MOCK gives a deterministic keyword-based result.
Errors propagate: the graph falls back to the old pm_mvp path.
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..common import complete_json, is_mock
from .placement import named_pages

AGENT = "pm"
TARGETS = {"uiux", "dev"}

SYSTEM = """你是「#0 PM Agent」，要判斷使用者試用 POC 後的回饋，是「修正現有功能」還是「新功能」。回饋一律照字面處理，不要擴大解讀。

輸入有：使用者回饋原話、這次確認的 MVP 功能、POC 的頁面清單（name、route、元件）。

規則：
1. 一則回饋可能講好幾件事，拆成 items，每項一件事。
2. fix：MVP 或現有頁面「範圍內」的東西壞了、少了、沒反應、文字不對（例如某頁少了按鈕、按了沒反應、欄位錯）。
   - maps_to 必填：填對應頁面的 route（例如 "/voice-input"），或 MVP 功能標題，只能用輸入裡真的有的。
   - targets：介面、文案、字太小、顏色、缺按鈕或元件 → ["uiux","dev"]；
     畫面元件都在、只是按了沒反應、資料沒出現、頁面還是空的、數字不對（邏輯或資料問題）→ 只有 ["dev"]。
3. new_feature：要求 MVP 和現有頁面都沒有的新能力。maps_to 給 null。
4. 模糊時偏 fix，但前提是找得到對應的頁面或 MVP 功能；找不到才判 new_feature。
   例：MVP 已有「語音輸入藥單」，回饋「沒有語音對話功能」→ 使用者其實是說語音輸入用不了 → fix，maps_to "/voice-input"。
5. quote：從回饋「逐字」複製這一項對應的片段，不可改字、不可摘要。
6. summary：一句話（≤40 字），直接對使用者說（用「你」，不要寫「使用者」），例如「你說的麥克風按鈕在語音輸入頁，屬於現有功能要修正」。

只輸出 JSON：{"items": [{"kind": "fix|new_feature", "targets": ["uiux","dev"], "quote": "", "maps_to": "/route 或 MVP 標題 或 null", "summary": ""}],
"summary": "整體一句話判斷理由"}"""


def _norm(t: str) -> str:
    return re.sub(r"[\s，。、,.！!？?「」『』\"'：:；;（）()~～]", "", t or "")


def _clauses(feedback: str) -> list[str]:
    return [c.strip() for c in re.split(r"[，。！？!?；;\n]|、(?=[^、]{4,})", feedback or "") if c.strip()]


def _fix_quote(quote: str, feedback: str) -> str:
    """Keep the model's quote when it is verbatim; otherwise the feedback clause sharing the most characters with it; else the whole feedback."""
    if quote and _norm(quote) and _norm(quote) in _norm(feedback):
        return quote.strip()
    cl = _clauses(feedback)
    if quote and cl:
        best = max(cl, key=lambda c: len(set(c) & set(quote)))
        if len(set(best) & set(quote)) >= 2:
            return best
    return feedback.strip()


def _context(state: dict) -> dict:
    pages = [{"name": p.get("name"), "route": p.get("route"),
              "components": [c.get("type") + (f":{c.get('label') or c.get('title') or ''}" if c.get("label") or c.get("title") else "")
                             for c in (p.get("components") or []) if isinstance(c, dict) and c.get("type")][:12]}
             for p in ((state.get("design_spec") or {}).get("pages") or [])]
    mvp = [m.get("title") for m in (state.get("selected_mvp") or []) if isinstance(m, dict) and m.get("title")]
    if not mvp:
        mvp = list((state.get("idea_brief") or {}).get("must_have") or [])
    return {"mvp": mvp, "pages": pages}


def _valid_maps(ctx: dict) -> dict[str, str]:
    """Accepted maps_to values (normalised → canonical): page routes, page names (→ route), MVP titles."""
    out: dict[str, str] = {}
    for p in ctx["pages"]:
        if p.get("route"):
            out[_norm(p["route"])] = p["route"]
            if p.get("name"):
                out[_norm(p["name"])] = p["route"]
    for m in ctx["mvp"]:
        out[_norm(m)] = m
    return out


def _bigrams(t: str) -> set[str]:
    t = _norm(t).lower()
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _guess_maps(text: str, ctx: dict, min_shared: int = 2) -> str | None:
    """Map by shared 2-character chunks with page names / labelled components / MVP titles (≥2 in common).
    Used when the model's maps_to is invalid, and in mock mode."""
    best, score, tb = None, min_shared - 1, _bigrams(text)
    for p in ctx["pages"]:
        keys = [p.get("name") or ""] + [c.split(":", 1)[1] for c in p.get("components") or [] if ":" in c]
        for key in keys:
            s = len(_bigrams(key) & tb)
            if key and s > score:
                best, score = p.get("route"), s
    for m in ctx["mvp"]:
        s = len(_bigrams(m) & tb)
        if s > score:
            best, score = m, s
    return best


_FIX_WORDS = re.compile(r"沒有|沒反應|按了|點了|沒辦法|不能|無法|壞|錯|少了|沒有.{0,8}(按鈕|欄位|按鍵)|找不到|看不到|太小|看不清|顏色|空的|還是空")
_UI_WORDS = re.compile(r"按鈕|欄位|按鍵|文字|字|顏色|版面|畫面|圖示|位置|太小|看不清")


def _mock(feedback: str, ctx: dict) -> dict:
    """Offline (LLM_MOCK) result: the whole feedback as one item, keyword rules only."""
    maps = _guess_maps(feedback, ctx, min_shared=1)
    if _FIX_WORDS.search(feedback) and maps:
        it = {"kind": "fix", "targets": ["uiux", "dev"] if _UI_WORDS.search(feedback) else ["dev"], "quote": feedback,
              "maps_to": maps, "summary": f"你提到的問題對應到現有的「{maps}」，屬於修正"}
    else:
        it = {"kind": "new_feature", "targets": [], "quote": feedback, "maps_to": None, "summary": "你提到的內容不在目前的範圍內，屬於新功能"}
    return {"items": [it], "summary": it["summary"]}


def _finalize(raw: dict, feedback: str, ctx: dict) -> dict:
    valid = _valid_maps(ctx)
    items = []
    for it in (raw.get("items") or [])[:6]:
        if not isinstance(it, dict):
            continue
        kind = it.get("kind") if it.get("kind") in ("fix", "new_feature") else "new_feature"
        quote = _fix_quote(str(it.get("quote") or ""), feedback)
        summary = str(it.get("summary") or "").strip()[:80]
        maps = None
        if kind == "fix":
            m = str(it.get("maps_to") or "")
            maps = valid.get(_norm(m)) or _guess_maps(quote + m, ctx)
            if not maps:                                  # agreed rule: a fix must map to something that exists
                kind, summary = "new_feature", summary or "找不到對應的現有頁面或功能，當作新功能"
        targets = sorted({t for t in (it.get("targets") or []) if t in TARGETS}, key=["uiux", "dev"].index) if kind == "fix" else []
        if kind == "fix" and not targets:
            targets = ["uiux", "dev"]
        items.append({"kind": kind, "targets": targets, "quote": quote, "maps_to": maps,
                      "summary": summary or ("屬於現有功能的修正" if kind == "fix" else "屬於新功能")})
    if not items:
        items = [{"kind": "new_feature", "targets": [], "quote": feedback.strip(), "maps_to": None, "summary": "無法拆解回饋，當作新功能"}]
    fixes = [i for i in items if i["kind"] == "fix"]
    targets = [t for t in ("uiux", "dev") if any(t in i["targets"] for i in fixes)]
    summary = str(raw.get("summary") or "").strip()[:80] or (fixes or items)[0]["summary"]
    return {"kind": "fix" if fixes else "new_feature", "targets": targets, "summary": summary, "items": items}


def run(state: dict) -> dict:
    feedback = (state.get("user_feedback") or "").strip()
    ctx = _context(state)
    if not feedback:
        state["feedback_triage"] = {"kind": "new_feature", "targets": [], "summary": "沒有收到回饋內容", "items": []}
        return state
    user: dict[str, Any] = {"feedback": feedback, **ctx}
    raw = complete_json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(user, ensure_ascii=False)}],
                        tier="cheap", agent=AGENT, state=state, max_tokens=1500, retries=1, escalate=False,
                        mock_response=_mock(feedback, ctx) if is_mock() else None)
    out = _finalize(raw if isinstance(raw, dict) else {}, feedback, ctx)
    spec = state.get("design_spec") or {}
    for it in out["items"]:
        it["at"] = named_pages(it["quote"], spec.get("pages") or [], spec.get("nav") or [])
    state["feedback_triage"] = out
    return state
