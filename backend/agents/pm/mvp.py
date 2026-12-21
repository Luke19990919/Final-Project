"""#0 MVP consolidation: turn the research report's MVP suggestions into the options for checkpoint 2 ("choose MVP scope").

Interface: run(state) -> state
  reads:  state["research_report"], state["idea_brief"], state["user_feedback"] (user feedback after trying the POC; optional)
  writes: state["mvp_candidates"] = [{id, title, description, recommended, recommend_reason, source, differentiator_ref}]
          state["messages"] gets one line from #0

No feedback: convert directly from research_report.mvp_suggestions (no LLM call; must items first, then the AI differentiators
tagged ［AI 差異化］ with what competitors lack / what AI does, then the rest). One differentiator is ticked by default (the first with
evidence, else the first) unless a ticked must item already is one (PM 2026-12-21).
With feedback: the LLM adjusts the candidate list based on it (add / change / reorder), then the feedback is cleared.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Optional

from ..common import complete_json
from .scope import classify_candidate

AGENT = "pm"
_PRI = {"must": 0, "should": 1, "could": 2}
_PRI_LABEL = {"must": "必要", "should": "建議", "could": "可選"}

REVISE_SYSTEM = """你是「#0 PM Agent」。使用者試用 POC 或看完研究後給了回饋，請據此調整 MVP 功能候選清單（給使用者勾選這次 POC 要做的範圍）。
回饋一律「照字面」處理，不要擴大解讀：
1. 先判斷回饋是不是「現有功能（候選清單或 must_have）壞了或少了東西」：是的話「不要新增項目」，把對應的既有項目排前面、
   recommended=true，description 用「回饋：「原話」→ 要修：…」說明要修什麼。
   例：清單已有「語音輸入〈資料〉」，回饋「語音輸入頁沒有麥克風按鈕」→ 這是既有項目的缺陷，不是新功能。
2. 只有回饋明確要求清單裡完全沒有的功能時才新增項目（id 用 mvp-new-1、mvp-new-2…，最多 2 項），而且：
   - 一定要附 quote：從回饋「逐字」複製的片段（程式會檢查，不是逐字就丟掉），title 會直接用 quote；
   - 不可以把回饋變成更大的功能（例：「沒有語音對話功能」不可以變成「雙向即時語音對話」）。
3. 保留原本仍適用的項目（id 不變）；共 4～10 項。title ≤15 字；description ≤60 字。
recommended：是否建議這次 POC 納入；recommend_reason ≤40 字（不推薦給 null）。
只輸出 JSON：{"candidates": [{"id": "", "title": "", "quote": "新增項目才需要", "description": "", "recommended": true, "recommend_reason": ""}],
"reply": "一句話告訴使用者你怎麼調整的（照字面引用他的話）"}"""


def _clean(t: str) -> str:
    return re.sub(r"[\s，。、,.！!？?「」『』\"'：:；;（）()]", "", t or "")


def _quote_ok(quote: str, feedback: str) -> bool:
    q = _clean(quote)
    return len(q) >= 2 and q in _clean(feedback)


def _clip(t: str, n: int = 24) -> str:
    t = (t or "").strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def _enforce_literal(cands: list[dict], base_ids: set[str], feedback: str) -> list[dict]:
    """New items (ids not in the current list) must quote the user verbatim: title := 「quote」; otherwise dropped.
    New items never go above the existing recommended (must) items."""
    old, new = [], []
    for c in cands:
        if c["id"] in base_ids:
            old.append(c)
            continue
        q = str(c.get("quote") or "")
        if not _quote_ok(q, feedback):
            continue                                   # not verbatim → could be an inflated feature: drop
        c = {**c, "title": f"「{_clip(q)}」", "description": f"使用者回饋：「{_clip(q, 50)}」" + (f"｜{c['description']}" if c.get("description") else "")}
        new.append(c)
    musts = [c for c in old if c.get("recommended")]
    rest = [c for c in old if not c.get("recommended")]
    return musts + new[:2] + rest


def _from_triage(state: dict, base: list[dict]) -> Optional[list[dict]]:
    """Architect's feedback triage already split the feedback: kind=new_feature items become options titled with the user's own words
    (no LLM call). Returns None when there is no usable triage."""
    items = [i for i in ((state.get("feedback_triage") or {}).get("items") or []) if i.get("kind") == "new_feature" and i.get("quote")]
    if not items:
        return None
    current = state.get("mvp_candidates") or base
    names = {p.get("route"): p.get("name") or p.get("route") for p in (state.get("design_spec") or {}).get("pages") or [] if isinstance(p, dict)}
    # the place the user named (triage item "at", e.g. 首頁 → "/"): said explicitly so UIUX builds it THERE (test7: it went to a new page)
    where = lambda i: "、".join(f"{names.get(r, r)}（{r}）" for r in i.get("at") or [] if r in names)       # noqa: E731
    adds = [{"id": f"mvp-new-{k}", "title": f"「{_clip(i['quote'])}」", "description": f"使用者回饋：「{_clip(i['quote'], 50)}」"
             + (f"｜{i['summary']}" if i.get("summary") else "") + (f"｜要放在：{where(i)}" if where(i) else ""),
             "recommended": True, "recommend_reason": "你在試用時提出的需求"}
            for k, i in enumerate(items[:3], 1)]
    musts = [c for c in current if c.get("recommended")]
    return musts + adds + [c for c in current if not c.get("recommended")]


def _scoped(c: dict) -> dict:
    """Front-end POC scope: an option no component can provide is not recommended (it would become a fake page downstream);
    an option a component only simulates says so."""
    kind, why = classify_candidate(c["title"], c.get("description", ""))
    if kind == "blocked":
        return {**c, "recommended": False, "recommend_reason": None,
                "description": f"［加分：前端 POC 做不到{why}，選了也只能做成模擬或標成尚未實作］{c.get('description', '')}"}
    if kind == "simulated" and "模擬" not in c.get("description", ""):
        return {**c, "description": f"{c.get('description', '')}（{why}以模擬方式呈現）"}
    return c


DIFF_TAG = "［AI 差異化］"


def _origin(s: dict, diffs: dict[str, dict]) -> dict:
    """source / differentiator_ref carried to the option (graph shows them as the option's preview). A differentiator option's
    description says what the competitors lack and what AI does, so UIUX reads it in selected_mvp."""
    ref = s.get("differentiator_ref") if s.get("differentiator_ref") in diffs else None
    src = "differentiator" if ref else (s.get("source") if s.get("source") in ("research", "brief_features") else None)
    return {"source": src, "differentiator_ref": ref}


def _from_report(report: dict) -> list[dict]:
    """Must items first (recommended), then the AI differentiators (the user picks them at select_mvp; PM 2026-12-21), then the rest."""
    diffs = {d["id"]: d for d in report.get("differentiators") or [] if isinstance(d, dict) and d.get("id")}
    sugg = sorted(report.get("mvp_suggestions") or [], key=lambda s: _PRI.get(s.get("priority", "should"), 1))
    cands = []
    for s in sugg:
        o = _origin(s, diffs)
        d = diffs.get(o["differentiator_ref"] or "") or {}
        extra = "".join(x for x in (f"｜競品沒有：{d['what_competitors_lack']}" if d.get("what_competitors_lack") else "",
                                    f"｜AI 自動：{d['ai_automation']}" if d.get("ai_automation") else "")
                        if x and x[1:] not in (s.get("rationale") or ""))
        cands.append(_scoped({"id": s["id"], "title": s["title"],
                              "description": ((DIFF_TAG if d else "") + f"［{_PRI_LABEL.get(s.get('priority', 'should'), '建議')}］"
                                              f"{s.get('rationale', '')}{extra}").strip(),
                              "recommended": s.get("priority") == "must",
                              "recommend_reason": (f"研究建議必做：{s.get('rationale', '')}".strip("：") if s.get("priority") == "must" else None),
                              **o}))
    return ([c for c in cands if c["recommended"]] + [c for c in cands if not c["recommended"] and c["differentiator_ref"]]
            + [c for c in cands if not c["recommended"] and not c["differentiator_ref"]])


def _default_differentiator(cands: list[dict], report: dict) -> tuple[list[dict], Optional[dict]]:
    """PM 2026-12-21: the user asked for "AI automation the others do not have", so ONE differentiator option is ticked by default —
    the first with evidence, else the first; the rest stay unticked. Nothing changes when a differentiator is already ticked (a
    must item linked to one) or every one is set aside (POC cannot do it / its pain points were not adopted at select_pain).
    Returns (candidates with the pick moved right after the ticked ones, the pick or None)."""
    opts = [c for c in cands if c.get("differentiator_ref")]
    if not opts or any(c.get("recommended") for c in opts):
        return cands, None
    usable = [c for c in opts if not str(c.get("description") or "").startswith(("［加分", "［對應的痛點這次不做"))]
    if not usable:
        return cands, None
    diffs = {d.get("id"): d for d in report.get("differentiators") or [] if isinstance(d, dict)}
    first = next((c for c in usable if (diffs.get(c["differentiator_ref"]) or {}).get("evidence")), None)
    pick = first or usable[0]
    pick = {**pick, "recommended": True,
            "recommend_reason": "預設勾一項 AI 差異化：競品沒有、AI 自動幫你做" + ("（有競品佐證）" if first else "（目前沒有找到佐證）")}
    ticked = [c for c in cands if c.get("recommended")]
    return ticked + [pick] + [c for c in cands if not c.get("recommended") and c["id"] != pick["id"]], pick


def _focus(cands: list[dict], report: dict, selected: Any) -> tuple[list[dict], int]:
    """select_pain (step 3): candidates whose research pain_refs point ONLY at pain points the user did not adopt go last, unchecked,
    saying which pain they were for. No refs (old report / model gave none) → unchanged; no selected_pain_ids (gate off) → unchanged.
    Returns (candidates, how many were moved)."""
    if not isinstance(selected, list) or not selected:
        return cands, 0
    sel = {str(x) for x in selected}
    names = {f"pain-{i}": str(p.get("summary", "")) for i, p in enumerate(report.get("pain_points") or [], 1)}
    refs = {s.get("id"): [r for r in s.get("pain_refs") or [] if r in names] for s in report.get("mvp_suggestions") or []}
    keep, later = [], []
    for c in cands:
        r = refs.get(c["id"]) or []
        if r and not set(r) & sel:
            why = _clip("、".join(names[x] for x in r), 40)
            later.append({**c, "recommended": False, "recommend_reason": None,
                          "description": f"［對應的痛點這次不做：{why}］{c.get('description', '')}"})
        else:
            keep.append(c)
    return keep + later, len(later)


def run(state: dict) -> dict:
    report = state.get("research_report") or {}
    base, moved = _focus(_from_report(report), report, state.get("selected_pain_ids"))
    base, picked = _default_differentiator(base, report)
    feedback = (state.get("user_feedback") or "").strip()
    pm = state.setdefault("pm", {})
    note = (state.get("pain_note") or "").strip()                # text the user added at select_pain: used once, like feedback
    use_note = bool(note) and not feedback and pm.get("pain_note_applied") != note
    msg = "研究完成，我整理了 MVP 功能建議（必要的排在前面），請勾選這次 POC 要做的範圍。"
    if moved:
        n = len(state.get("selected_pain_ids") or [])
        msg = (f"研究完成，我依你採納的 {n} 個痛點整理了 MVP 功能建議（必要的排在前面）；"
               f"只對應到其他痛點的 {moved} 項排在最後、預設不勾。請勾選這次 POC 要做的範圍。")
    if picked:
        msg += f"另外預設勾了一項 AI 差異化「{_clip(picked['title'])}」（競品沒有、AI 自動幫你做），不需要可以取消。"
    candidates = base
    triaged = _from_triage(state, base) if feedback else None
    if triaged is not None:
        candidates = triaged
        msg = f"收到你的回饋：「{_clip(feedback, 40)}」。我把你提到的新功能照原話加進候選清單，請重新確認 MVP 範圍。"
        state["user_feedback"] = ""
    elif feedback or use_note:
        if use_note:
            feedback = note
            pm["pain_note_applied"] = note
        user = json.dumps({"feedback": feedback, "current_candidates": state.get("mvp_candidates") or base,
                           "must_have": (state.get("idea_brief") or {}).get("must_have", [])}, ensure_ascii=False)
        try:
            out = complete_json([{"role": "system", "content": REVISE_SYSTEM}, {"role": "user", "content": user}],
                                tier="cheap" if os.getenv("PM_TIER", "cheap").strip().lower() == "cheap" else "default",  # live Q&A: follows PM_TIER
                                agent=AGENT, state=state, max_tokens=2000,
                                mock_response={"candidates": base, "reply": f"收到你的回饋：「{feedback}」，我已納入，請重新確認 MVP 範圍。"})
            cands = [{"id": str(c["id"]), "title": str(c["title"]), "quote": str(c.get("quote") or ""),
                      "description": str(c.get("description", "")), "recommended": bool(c.get("recommended")),
                      "recommend_reason": (str(c["recommend_reason"]) if c.get("recommended") and c.get("recommend_reason") else None)}
                     for c in out.get("candidates", []) if c.get("id") and c.get("title")]
            prev = {c["id"]: c for c in (state.get("mvp_candidates") or base)}
            cands = _enforce_literal(cands, set(prev), feedback)
            for c in cands:
                c.pop("quote", None)
                for k in ("source", "differentiator_ref"):        # the model never sees these: kept from the same option
                    c[k] = prev.get(c["id"], {}).get(k)
            if cands:
                candidates = cands
                msg = out.get("reply") or msg
        except Exception:
            msg = f"收到你的回饋：「{feedback}」。我先保留原本的 MVP 建議，請重新確認範圍，也可以在文字欄補充。"
        state["user_feedback"] = ""

    # ids must be unique
    seen, uniq = set(), []
    for c in candidates:
        if c["id"] not in seen:
            seen.add(c["id"])
            uniq.append(c)
    state["mvp_candidates"] = uniq
    state.setdefault("messages", []).append({"role": "assistant", "agent": AGENT, "content": msg})
    return state
