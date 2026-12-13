"""#0 MVP consolidation: turn the research report's MVP suggestions into the options for checkpoint 2 ("choose MVP scope").

Interface: run(state) -> state
  reads:  state["research_report"], state["idea_brief"], state["user_feedback"] (user feedback after trying the POC; optional)
  writes: state["mvp_candidates"] = [{id, title, description, recommended, recommend_reason}]
          state["messages"] gets one line from #0

No feedback: convert directly from research_report.mvp_suggestions (no LLM call; must items first).
With feedback: the LLM adjusts the candidate list based on it (add / change / reorder), then the feedback is cleared.
"""
from __future__ import annotations

import os

import json

from ..common import complete_json

AGENT = "pm"
_PRI = {"must": 0, "should": 1, "could": 2}
_PRI_LABEL = {"must": "必要", "should": "建議", "could": "可選"}

REVISE_SYSTEM = """你是「#0 PM Agent」。使用者試用 POC 或看完研究後給了回饋，請據此調整 MVP 功能候選清單（給使用者勾選這次 POC 要做的範圍）。
規則：保留原本仍適用的項目（id 不變）；新增的項目 id 用 mvp-new-1、mvp-new-2…；回饋明確要的功能放最前面；共 4～10 項。
title ≤15 字；description ≤60 字，說明為什麼要做（引用回饋或研究）。
recommended：你是否建議這次 POC 納入（回饋要的、必要功能 → true）；recommend_reason：推薦理由 ≤40 字（不推薦給 null）。
只輸出 JSON：{"candidates": [{"id": "", "title": "", "description": "", "recommended": true, "recommend_reason": ""}], "reply": "一句話告訴使用者你怎麼調整的"}"""


def _from_report(report: dict) -> list[dict]:
    sugg = sorted(report.get("mvp_suggestions") or [], key=lambda s: _PRI.get(s.get("priority", "should"), 1))
    return [{"id": s["id"], "title": s["title"],
             "description": f"［{_PRI_LABEL.get(s.get('priority', 'should'), '建議')}］{s.get('rationale', '')}".strip(),
             "recommended": s.get("priority") == "must",
             "recommend_reason": (f"研究建議必做：{s.get('rationale', '')}".strip("：") if s.get("priority") == "must" else None)}
            for s in sugg]


def run(state: dict) -> dict:
    base = _from_report(state.get("research_report") or {})
    feedback = (state.get("user_feedback") or "").strip()
    msg = "研究完成，我整理了 MVP 功能建議（必要的排在前面），請勾選這次 POC 要做的範圍。"
    candidates = base
    if feedback:
        user = json.dumps({"feedback": feedback, "current_candidates": state.get("mvp_candidates") or base,
                           "must_have": (state.get("idea_brief") or {}).get("must_have", [])}, ensure_ascii=False)
        try:
            out = complete_json([{"role": "system", "content": REVISE_SYSTEM}, {"role": "user", "content": user}],
                                tier="cheap" if os.getenv("PM_TIER", "cheap").strip().lower() == "cheap" else "default",  # live Q&A: follows PM_TIER
                                agent=AGENT, state=state, max_tokens=2000,
                                mock_response={"candidates": base, "reply": f"收到你的回饋：「{feedback}」，我已納入，請重新確認 MVP 範圍。"})
            cands = [{"id": str(c["id"]), "title": str(c["title"]), "description": str(c.get("description", "")),
                      "recommended": bool(c.get("recommended")),
                      "recommend_reason": (str(c["recommend_reason"]) if c.get("recommended") and c.get("recommend_reason") else None)}
                     for c in out.get("candidates", []) if c.get("id") and c.get("title")]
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
