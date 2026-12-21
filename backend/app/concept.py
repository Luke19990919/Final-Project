"""第 7 步概念書（唯讀、即時組、0 次 LLM）：只用已存在的 idea_brief／research_report／select_mvp 決定（以及有的話 persona_debate／evidence_report）。

規則（對照表 §0）：沒有資料的段落不編造——status 寫明 unverified／not_generated；每個 item 帶 source，畫面據此標「AI 推測／AI 模擬／真人驗證」；
數字只放程式數得出來的（stats）。
source：user｜research｜ai_guess｜ai_simulated｜human_verified｜None（不知道來源，畫面不貼標籤）。
"""
from __future__ import annotations

from typing import Optional

from . import db


def _src(brief: dict, field: str) -> Optional[str]:
    return (brief.get("field_sources") or {}).get(field)


def _selected_mvp(pid: str) -> Optional[list[dict]]:
    """最新一次已決定、未被作廢的 select_mvp：回 [{id,title}]；還沒決定回 None。"""
    cps = [c for c in db.list_checkpoints(pid) if c["kind"] == "select_mvp" and c["status"] == "decided" and not c.get("superseded")]
    if not cps:
        return None
    cp = cps[-1]
    ids = set((cp.get("user_decision") or {}).get("option_ids") or [])
    return [{"id": o["id"], "title": o["label"]} for o in cp["options"] if o["id"] in ids]


def build(pid: str) -> Optional[dict]:
    brief = db.get_artifact(pid, "idea_brief")
    if not brief:
        return None
    rr = db.get_artifact(pid, "research_report") or {}
    debate = db.get_artifact(pid, "persona_debate")
    evidence = db.get_artifact(pid, "evidence_report")
    chosen = _selected_mvp(pid)
    sugg = rr.get("mvp_suggestions") or []
    comps = rr.get("competitors") or []
    pains = rr.get("pain_points") or []
    human = bool(evidence) and bool((evidence.get("counts") or {}).get("verified"))

    users = [u for u in brief.get("target_users") or [] if u]
    pain_txt = [p for p in brief.get("pain_points") or [] if p]
    must = [m for m in brief.get("must_have") or [] if m]
    five = [
        {"key": "who", "text": "；".join(users) or None, "source": _src(brief, "target_users") if users else None},
        {"key": "when", "text": None, "source": None},          # 需求書沒有這一格：不編造
        {"key": "where", "text": None, "source": None},
        {"key": "what", "text": (pain_txt[0] if pain_txt else None), "source": _src(brief, "pain_points") if pain_txt else None},
        {"key": "why", "text": "；".join(pain_txt) or None, "source": _src(brief, "pain_points") if pain_txt else None},
        {"key": "how", "text": "；".join(must) or None, "source": _src(brief, "must_have") if must else None},
    ]
    sections = []
    one = brief.get("one_liner")
    sections.append({"id": "one_liner", "title": "一句話概念與痛點", "status": "partial" if any(f["text"] is None for f in five) else "ready",
                     "items": ([{"label": "一句話概念", "text": one, "source": None}] if one else [])})
    aud = [{"label": "目標客群", "text": u, "source": _src(brief, "target_users")} for u in users]
    if debate:
        aud += [{"label": p.get("name", "Persona"), "text": f"{p.get('role', '')}：{p.get('background', '')}".strip("："), "source": "ai_simulated"}
                for p in debate.get("personas") or []]
    sections.append({"id": "audience", "title": "目標受眾與使用情境", "status": "ready" if debate else ("partial" if aud else "unverified"), "items": aud})
    value = []
    opp = rr.get("opportunities") or []
    if opp:
        value.append({"label": "和現有做法的差別", "text": opp[0], "kind": "statement", "source": "research"})
        value += [{"label": f"機會 {i}", "text": o, "kind": "highlight", "source": "research"} for i, o in enumerate(opp[1:], 2)]
    for c in comps:
        w = "、".join(c.get("weaknesses") or [])
        if w:
            value.append({"label": c.get("name", "競品"), "text": w, "kind": "highlight", "source": "research" if c.get("url") else "ai_guess"})
    sections.append({"id": "value", "title": "價值主張與差異化", "status": "ready" if value else "unverified", "items": value})
    sections.append({"id": "feasibility", "title": "可行性三向檢核", "status": "not_generated", "items": []})
    road = [{"label": s.get("title", ""), "text": s.get("rationale", ""), "group": s.get("priority", "should"), "source": "research"} for s in sugg]
    sections.append({"id": "roadmap", "title": "Roadmap（依研究報告的建議）", "status": "ready" if road else "unverified", "items": road})
    mvp_items = []
    if chosen is not None:
        ids = {m["id"] for m in chosen}
        mvp_items += [{"label": m["title"], "text": "這次要做", "kind": "do", "source": "user"} for m in chosen]
        mvp_items += [{"label": s.get("title", ""), "text": "這次不做", "kind": "dont", "source": "user"} for s in sugg if s.get("id") not in ids]
    else:
        mvp_items += [{"label": s.get("title", ""), "text": "研究報告建議（還沒選）", "kind": "do" if s.get("priority") == "must" else "dont",
                       "source": "research"} for s in sugg]
    for ac in brief.get("acceptance_criteria") or []:
        mvp_items.append({"label": ac.get("id", ""), "text": ac.get("description", ""), "kind": "ac", "source": None})
    sections.append({"id": "mvp", "title": "MVP 範圍與驗收", "status": "ready" if chosen else ("partial" if mvp_items else "unverified"), "items": mvp_items})
    sections.append({"id": "risks", "title": "人機協作與風險控管", "status": "not_generated", "items": []})

    unverified = []
    for field, label in (("target_users", "目標客群"), ("pain_points", "想解決的問題"), ("must_have", "必要功能"), ("constraints", "限制")):
        if _src(brief, field) == "ai_guess" and brief.get(field):
            unverified.append({"text": f"{label}是 AI 先假設的，使用者沒有明說：{'；'.join(map(str, brief[field]))}", "reason": "ai_guess"})
    for a in brief.get("assumptions") or []:
        if a.get("source") == "ai_guess":
            unverified.append({"text": a.get("text", ""), "reason": "ai_guess"})
    no_quote = [p.get("summary", "") for p in pains if not [e for e in p.get("evidence") or [] if e.get("source_type") != "AI推測"]]
    for s in no_quote:
        unverified.append({"text": f"痛點「{s}」沒有真實引用（AI 推測）", "reason": "ai_guess"})
    for q in brief.get("open_questions") or []:
        unverified.append({"text": q, "reason": "open_question"})
    if debate:
        unverified.append({"text": "Persona 辯論是 AI 模擬的，不是真人說的", "reason": "simulated"})
    for c in brief.get("constraints") or []:
        if str(c).startswith("POC 以模擬方式呈現："):
            unverified.append({"text": str(c)[len("POC 以模擬方式呈現："):], "reason": "simulated"})
    if not human:
        unverified.append({"text": "目前沒有任何真人資料驗證這份概念書（沒有上傳訪談或問卷回覆）", "reason": "no_human_evidence"})

    items = [i for s in sections for i in s["items"]]
    stats = {"items": len(items), **{k: sum(1 for i in items if i.get("source") == k) for k in ("user", "research", "ai_guess", "ai_simulated", "human_verified")},
             "unknown_source": sum(1 for i in items if i.get("source") is None)}
    return {"version": 1, "project_id": pid,
            "built_from": {"brief_version": brief.get("version"), "research_version": rr.get("version"),
                           "mvp_selected": [m["title"] for m in chosen] if chosen is not None else None,
                           "persona_debate_version": (debate or {}).get("version"), "evidence_version": (evidence or {}).get("version")},
            "quality_warnings": [str(w) for w in brief.get("quality_warnings") or [] if str(w).strip()],
            "five_w1h": five, "sections": sections, "unverified": unverified, "stats": stats}
