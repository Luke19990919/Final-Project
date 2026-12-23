"""Steps 4–6 of the 0→1 flow (docs/ProdVigator_9步對照表.md §4.3–4.5, §5): persona debate, competitor gaps + expert questionnaire,
evidence from uploaded interview transcripts. Owned by #1 (created_by="research").

Three rules the screen depends on, enforced here by code (never left to the model):
  1. Anything AI-simulated carries source="ai_simulated" / is_synthetic=True and the fixed disclaimer.
  2. No real data → honest empty state (EvidenceReport.empty=True), never sample values.
  3. No made-up numbers: every count is computed from data (turns, evidence, verified testimonies); model numbers only where the
     contract says "AI 估計" (stance_before/after). Statistics in simulated speech (「八成」「60%」) are dropped.
Quotes are checked against the source text: a persona's grounded_in quote must be in the research report's real (crawled /
searched) evidence of that pain point; a testimony quote must be a substring of the uploaded file (its line numbers come from code).

Calls (lite, default tier): debate 1, gaps + questions 1, evidence 1 per ~10k characters of transcript. No Flash.
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional

from ..common import complete_json
from . import mock

AGENT = "research"
DISCLAIMER = "以下是 AI 模擬的辯論，不是真人說的，結論要靠真人確認。"
NO_DISSENT_NOTE = "這次模擬沒有出現反對意見，不代表真人也同意"
SUPPORT_ONLY_NOTE = "這次擷取到的結論都是支持的；AI 可能漏掉反對或保留的話，請對照原文檢查"
RECALL_NOTE = "這次擷取 {n} 段{files}，AI 可能漏掉，原文共 {m} 行：請回頭對照原文"
RECALL_NOTE_NO_LINES = "這次擷取 {n} 段{files}，AI 可能漏掉：請回頭對照原文"
DELIVERY_NOTE = "本機 Demo 無法寄出連結；請複製或下載題目自行寄出，回收後在第 6 步貼回或上傳"
MAX_PERSONAS, ROUNDS = 6, 3
STANCES = ("pro", "con", "neutral")
NEEDS = ("interview", "questionnaire", "evidence")
GAP_KINDS = ("info_gap", "ai_only", "evidence_sufficient")
CHUNK_CHARS = 10_000
_STAT = re.compile(r"\d+(?:\.\d+)?\s*[%％]|百分之|[一二三四五六七八九十兩]成(?!本|功|立|就|為|長|熟|績|員|果)|\d+\s*成(?!本)"
                   r"|半數|過半|一半以上|大多數|(?:大部分|多數|少數)的?(?:人|學生|同學|使用者|用戶|新生|賣家|買家|大學生|長輩|家長)")
_NEGATION = re.compile(r"無法|沒有|不能|不支援|不提供|未提供|缺少|缺乏|沒辦法|做不到|不可")
_PUNCT = re.compile(r"[\s\u3000，。、！？；：,.!?;:「」『』（）()【】\[\]\"'／/·・…—\-]+")


def _norm(t: Any) -> str:
    return _PUNCT.sub("", str(t or "")).lower()


def _grams(t: Any) -> set[str]:
    s = _norm(t)
    return {s[i:i + 2] for i in range(len(s) - 1)}


def _clip(t: Any, n: int) -> str:
    return str(t or "").strip()[:n]


# ================================================================ step 4: persona debate
DEBATE_SYSTEM = """你是「#1 研究 Agent」的模擬辯論主持人。根據需求摘要和社群痛點（含原文引述），模擬 6 位可能的使用者或相關角色，
針對 1～2 個關鍵產品問題辯論 3 輪。這是 AI 模擬，不是真人；目的是找出要拿去問真人的假設。

規則：
1. personas：6 位，角色要不同（例：目標使用者本人、家人、專業人員、競品使用者、持懷疑態度的人），每位：
   {"id": "P1", "name": "化名（2～4 字）", "role": "角色（≤12 字）", "age": 數字或 null, "background": "≤40 字",
    "grounded_in": [{"pain_index": 痛點編號, "quote": "從那個痛點的 quotes「逐字」複製一段"}]}
   沒有適合的原文就給 []，不要自己編引述。
2. questions：1～2 題最影響產品方向、正反兩方都說得通的問題：
   {"id": "D1", "text": "問題", "pro_label": "≤10 字", "con_label": "≤10 字",
    "turns": [{"round": 1, "persona_id": "P1", "stance": "pro" 或 "con" 或 "neutral", "text": "≤60 字口語"}],
    "stance_before": {"P1": -100～100}, "stance_after": {"P1": -100～100}, "common_ground": ["≤3 點共識"]}
   每輪每位各說 1 句（3 輪 × 6 位＝18 句）；第 2、3 輪要回應別人的說法。正數＝偏 pro。
   - 發言用角色自己的口吻；提到別人時用化名，不要寫 P1 這類編號；不要把 quotes 的原句整段貼進發言。
   - 立場只有在別人提出具體事實時才改變，並說出是哪個事實。不要為了收斂讓大家都同意：
     辯論結束時要保留真實存在的疑慮，至少 2 位維持 con 或 neutral，並說出還缺什麼證據。
3. hypotheses：3～5 個辯論後仍沒定論、要拿去問真人的假設：
   {"text": "≤40 字", "from_persona_id": "P1", "question_id": "D1", "needs": "interview" 或 "questionnaire" 或 "evidence"}
4. 不要寫任何統計數字（「八成使用者」「60% 的人」這類），比例只能由真人資料得到。

只輸出 JSON：{"personas": [...], "questions": [...], "hypotheses": [...]}"""


def _pain_quotes(report: dict, selected: Optional[list] = None) -> list[dict]:
    """[{pain_index, summary, quotes:[{quote, url}]}] — only real (crawled / searched) evidence can ground a persona."""
    sel = {str(x) for x in selected} if isinstance(selected, list) and selected else None
    out = []
    for i, p in enumerate(report.get("pain_points") or [], 1):
        if sel is not None and f"pain-{i}" not in sel:
            continue
        quotes = [{"quote": e.get("quote", ""), "url": e.get("url")} for e in p.get("evidence") or []
                  if isinstance(e, dict) and e.get("source_type") in ("爬蟲", "搜尋") and str(e.get("quote", "")).strip()]
        out.append({"pain_index": i, "summary": p.get("summary", ""), "quotes": quotes})
    return out


def _ground(raw: Any, pains: list[dict], dropped: list[dict]) -> list[dict]:
    by = {p["pain_index"]: p["quotes"] for p in pains}
    out = []
    for g in raw if isinstance(raw, list) else []:
        if not isinstance(g, dict):
            continue
        try:
            idx = int(g.get("pain_index"))
        except (TypeError, ValueError):
            idx = -1
        q = _norm(g.get("quote"))
        hit = next((e for e in by.get(idx, []) if q and q in _norm(e["quote"])), None) if len(q) >= 4 else None
        if hit is None:
            dropped.append({"kind": "grounded_in", "text": _clip(g.get("quote"), 80), "reason": "原文裡找不到這段引述"})
            continue
        if not any(x["pain_index"] == idx and x["quote"] == hit["quote"] for x in out):
            out.append({"pain_index": idx, "quote": hit["quote"], "url": hit.get("url")})   # the real quote and url, not the model's copy
    return out


def _stance_map(raw: Any, ids: dict[str, str]) -> dict[str, int]:
    out = {}
    for k, v in (raw or {}).items() if isinstance(raw, dict) else []:
        pid = ids.get(str(k))
        try:
            n = int(round(float(v)))
        except (TypeError, ValueError):
            continue
        if pid:
            out[pid] = max(-100, min(100, n))
    return out


def _names(text: str, who: dict[str, str]) -> str:
    """Persona ids the model wrote into speech ("P2學長") → the persona's name; other text unchanged."""
    return re.sub(r"(?<![A-Za-z0-9])([A-Za-z]{1,2}\d{1,2})(?!\d)", lambda m: who.get(m.group(1), m.group(1)), text) if who else text


def build_debate(raw: dict, report: dict, selected: Optional[list] = None) -> dict:
    """Model output → PersonaDebate fields (no ArtifactBase meta). Every check and every count is done here."""
    pains = _pain_quotes(report, selected)
    dropped: list[dict] = []
    ids: dict[str, str] = {}
    personas = []
    for p in (raw.get("personas") or [])[:MAX_PERSONAS] if isinstance(raw, dict) else []:
        if not isinstance(p, dict) or not str(p.get("name", "")).strip():
            continue
        pid = f"P{len(personas) + 1}"
        ids.setdefault(str(p.get("id") or pid), pid)       # a repeated model id keeps pointing at the first persona
        age = p.get("age")
        personas.append({"id": pid, "name": _clip(p.get("name"), 8), "role": _clip(p.get("role"), 16),
                         "age": age if isinstance(age, int) and 1 <= age <= 110 else None,
                         "background": _clip(p.get("background"), 60), "is_synthetic": True,
                         "grounded_in": _ground(p.get("grounded_in"), pains, dropped)})
    by_pid = {p["id"]: p["name"] for p in personas}
    who = {mid: by_pid[pid] for mid, pid in ids.items()}          # model id → persona name (for "P2 學長" in simulated speech)
    questions, qids = [], {}
    for q in (raw.get("questions") or [])[:2] if isinstance(raw, dict) else []:
        if not isinstance(q, dict) or not str(q.get("text", "")).strip():
            continue
        qid = f"D{len(questions) + 1}"
        qids.setdefault(str(q.get("id") or qid), qid)
        turns = []
        for t in q.get("turns") or []:
            if not isinstance(t, dict):
                continue
            pid, text = ids.get(str(t.get("persona_id"))), _clip(t.get("text"), 120)
            try:
                rnd = int(t.get("round"))
            except (TypeError, ValueError):
                rnd = 0
            if not pid or not text or not 1 <= rnd <= ROUNDS or t.get("stance") not in STANCES:
                continue
            if _STAT.search(text):
                dropped.append({"kind": "turn", "text": text[:80], "reason": "模擬發言不能有統計數字"})
                continue
            turns.append({"round": rnd, "persona_id": pid, "stance": t["stance"], "text": text})
        turns.sort(key=lambda t: (t["round"], int(t["persona_id"][1:])))
        for t in turns:
            t["text"] = _names(t["text"], who)
        last = [t["stance"] for t in turns if t["round"] == max((x["round"] for x in turns), default=0)]
        one_sided = bool(last) and not any(st in ("con", "neutral") for st in last)   # last round: nobody against or holding back
        questions.append({"id": qid, "text": _clip(q.get("text"), 80), "pro_label": _clip(q.get("pro_label"), 12) or "贊成",
                          "one_sided": one_sided, "one_sided_note": NO_DISSENT_NOTE if one_sided else None,   # code, never the model
                          "con_label": _clip(q.get("con_label"), 12) or "反對", "turns": turns,
                          "stance_before": _stance_map(q.get("stance_before"), ids), "stance_after": _stance_map(q.get("stance_after"), ids),
                          "pro_turns": sum(1 for t in turns if t["stance"] == "pro"),           # counted, never the model's number
                          "con_turns": sum(1 for t in turns if t["stance"] == "con"),
                          "common_ground": [_names(_clip(x, 60), who) for x in (q.get("common_ground") or [])[:3] if str(x).strip()]})
    hyps = []
    for h in raw.get("hypotheses") or [] if isinstance(raw, dict) else []:
        if not isinstance(h, dict) or not str(h.get("text", "")).strip():
            continue
        text = _clip(h.get("text"), 60)
        if _STAT.search(text):
            dropped.append({"kind": "hypothesis", "text": text, "reason": "假設不能有統計數字"})
            continue
        hyps.append({"id": f"H{len(hyps) + 1}", "text": _names(text, who), "from_persona_id": ids.get(str(h.get("from_persona_id"))),
                     "question_id": qids.get(str(h.get("question_id"))),
                     "needs": h.get("needs") if h.get("needs") in NEEDS else "interview", "status": "unverified"})
    return {"source": "ai_simulated", "disclaimer": DISCLAIMER, "personas": personas, "questions": questions,
            "hypotheses": hyps[:6], "dropped": dropped}


def persona_debate(state: dict) -> dict:
    """Step 4: one lite call for the whole debate → state["persona_debate"] (contract fields; the architect adds ArtifactBase meta)."""
    brief = state.get("idea_brief") or {}
    report = state.get("research_report") or {}
    pains = _pain_quotes(report, state.get("selected_pain_ids"))
    user = json.dumps({"brief": {k: brief.get(k) for k in ("title", "one_liner", "target_users", "must_have")},
                       "assumptions": [a.get("text") for a in brief.get("assumptions") or [] if isinstance(a, dict)],
                       "pain_points": pains}, ensure_ascii=False)
    raw = complete_json([{"role": "system", "content": DEBATE_SYSTEM}, {"role": "user", "content": user}],
                        tier="default", agent=AGENT, state=state, max_tokens=6000, mock_response=mock.DEBATE, tag="persona_debate")
    out = build_debate(raw if isinstance(raw, dict) else {}, report, state.get("selected_pain_ids"))
    state["persona_debate"] = out
    return out


# ================================================================ step 5: gaps + expert questionnaire
GAP_SYSTEM = """你是「#1 研究 Agent」。下面是我們的功能清單、研究找到的競品資料（features／strengths／weaknesses／user_complaints）、
痛點與引用數、模擬辯論留下的待驗證假設。請判斷競品矩陣、找出「資訊缺口」，並為真人專家或使用者草擬問卷題目。

規則：
0. cells：只列研究資料「有寫到」的格子 {"feature_index": 1, "competitor_index": 1, "value": "has" 或 "partial" 或 "none", "basis": "…"}。
   basis 必須「逐字」複製該競品的其中一項資料：has 只能引用 features／strengths，none 只能引用 weaknesses／user_complaints，partial 都可以。
   請逐一檢查「每個功能 × 每個競品」的每一格：只要該競品資料裡有一項能當依據（包括用不同說法講同一件事），就要列出來。
   研究沒寫到就不要列（畫面會顯示「未知」），不可以因為沒提到就判 none。
1. gaps：3～6 個 {"question": "要弄清楚的事（≤40 字）", "kind": …, "reason": "≤40 字", "hypothesis_id": "H1" 或 null}
   kind 只能是：info_gap（研究資料不夠，要問真人）、ai_only（目前只有 AI 模擬／推測，要問真人）、evidence_sufficient（引用已經夠，不用問）。
2. questions：只為 info_gap 和 ai_only 寫題目，每題 {"gap_id": "G1", "text": "問卷題目（≤40 字，問經驗或做法，不要誘導）", "helps_with": "≤30 字"}，共 3～6 題。
3. to_verify：每個機會點一句要驗證的事 {"opportunity_index": 1, "pain_index": 對應的痛點編號或 null, "text": "≤40 字"}。
4. 不要寫統計數字或比例。
5. 有 focus 時：使用者想聚焦這些角色（和補充說明），題目要優先問到他們關心的事。

只輸出 JSON：{"cells": [...], "gaps": [...], "questions": [...], "to_verify": [...]}"""


_BASIS = {"has": ("features", "strengths"), "none": ("weaknesses", "user_complaints"),
          "partial": ("features", "strengths", "weaknesses", "user_complaints")}


def _comps(report: dict) -> list[dict]:
    return [c for c in report.get("competitors") or [] if isinstance(c, dict) and c.get("name")]


def _basis_ok(comp: dict, value: str, basis: Any) -> Optional[str]:
    """The competitor's own research text the cell rests on (exact item, whitespace/punctuation ignored), or None."""
    b = _norm(basis)
    for key in _BASIS.get(value, ()):
        for item in comp.get(key) or []:
            if b and _norm(item) == b:
                return str(item)
    return None


def matrix(features: list[str], report: dict, proposed: Any = None) -> dict:
    """Feature × competitor table from research_report only. A cell is has / partial / none only when it rests on that competitor's
    own research item (has ← features/strengths, none ← weaknesses/user_complaints; the model may propose the mapping, code checks
    the item exists); a feature literally among the competitor's features is "has" without the model. Everything else: "unknown"."""
    comps = _comps(report)
    cells = [["unknown"] * len(comps) for _ in features]
    basis: list[list[Optional[str]]] = [[None] * len(comps) for _ in features]
    for fi, f in enumerate(features):
        for ci, c in enumerate(comps):
            hit = next((str(x) for x in c.get("features") or [] if _norm(x) and (_norm(f) in _norm(x) or _norm(x) in _norm(f))), None)
            if hit:
                cells[fi][ci], basis[fi][ci] = "has", hit
    for p in proposed if isinstance(proposed, list) else []:
        if not isinstance(p, dict) or p.get("value") not in _BASIS:
            continue
        try:
            fi, ci = int(p.get("feature_index")) - 1, int(p.get("competitor_index")) - 1
        except (TypeError, ValueError):
            continue
        if not (0 <= fi < len(features) and 0 <= ci < len(comps)) or basis[fi][ci]:
            continue
        b = _basis_ok(comps[ci], p["value"], p.get("basis"))
        if b:
            # "none" only when the research says the competitor can't do it; a complaint about it means it exists but works badly
            cells[fi][ci], basis[fi][ci] = ("partial" if p["value"] == "none" and not _NEGATION.search(b) else p["value"]), b
    return {"features": features, "competitors": [c["name"] for c in comps], "cells": cells, "cell_basis": basis,
            "basis": "research_report"}


def _pain_for(text: str, report: dict) -> Optional[int]:
    best, idx = 1, None
    for i, p in enumerate(report.get("pain_points") or [], 1):
        n = len(_grams(text) & _grams(p.get("summary", "")))
        if n > best:
            best, idx = n, i
    return idx


def build_gaps(raw: dict, report: dict, features: list[str], hypotheses: list[dict]) -> dict:
    hids = {h.get("id") for h in hypotheses}
    pains = report.get("pain_points") or []
    verify, linked = {}, {}
    for v in raw.get("to_verify") or [] if isinstance(raw, dict) else []:
        try:
            k = int(v.get("opportunity_index"))
        except (TypeError, ValueError, AttributeError):
            continue
        verify[k] = _clip(v.get("text"), 60)
        try:
            pi = int(v.get("pain_index"))
            if 1 <= pi <= len(pains):
                linked[k] = pi
        except (TypeError, ValueError):
            pass
    opps = []
    for i, text in enumerate(report.get("opportunities") or [], 1):
        pi = linked.get(i) or _pain_for(str(text), report)
        opps.append({"id": f"O{i}", "text": str(text), "pain_index": pi, "to_verify": verify.get(i, ""),
                     "evidence_count": len(pains[pi - 1].get("evidence") or []) if pi else 0})   # = the pain's 「N 則引用」
    gaps, gid_map = [], {}
    for g in raw.get("gaps") or [] if isinstance(raw, dict) else []:
        if not isinstance(g, dict) or not str(g.get("question", "")).strip() or g.get("kind") not in GAP_KINDS:
            continue
        gid = f"G{len(gaps) + 1}"
        gid_map[str(g.get("id") or gid)] = gid
        gaps.append({"id": gid, "question": _clip(g.get("question"), 60), "kind": g["kind"], "reason": _clip(g.get("reason"), 60),
                     "hypothesis_id": g.get("hypothesis_id") if g.get("hypothesis_id") in hids else None})
    askable = {g["id"] for g in gaps if g["kind"] != "evidence_sufficient"}
    questions = []
    for q in raw.get("questions") or [] if isinstance(raw, dict) else []:
        if not isinstance(q, dict) or not str(q.get("text", "")).strip():
            continue
        gid = gid_map.get(str(q.get("gap_id")), q.get("gap_id"))
        if gid not in askable or _STAT.search(str(q.get("text"))):
            continue                                       # no question for evidence that is already sufficient
        questions.append({"id": f"Q{len(questions) + 1}", "gap_id": gid, "text": _clip(q.get("text"), 60),
                          "helps_with": _clip(q.get("helps_with"), 40), "drafted_by": "ai"})
    return {"matrix": matrix(features, report, raw.get("cells") if isinstance(raw, dict) else None), "opportunities": opps, "gaps": gaps, "questions": questions[:8],
            "invites": [], "delivery": {"mode": "copy", "note": DELIVERY_NOTE}}


def chosen_hypotheses(state: dict) -> list[dict]:
    """The hypotheses to verify: the ones the user picked at the debate gate (state["debate_choice"]["hypotheses"], our H ids);
    no choice recorded (gate off / older project) → all of them."""
    hyps = [h for h in (state.get("persona_debate") or {}).get("hypotheses") or [] if isinstance(h, dict) and h.get("id")]
    choice = state.get("debate_choice")
    if not isinstance(choice, dict) or not isinstance(choice.get("hypotheses"), list):
        return hyps
    picked = {str(x) for x in choice["hypotheses"]}
    return [h for h in hyps if h["id"] in picked]


def _focus(state: dict) -> dict:
    """The personas the user wants to focus on (debate_choice.focus_ids, or the older single focus) and the user's note."""
    choice = state.get("debate_choice") if isinstance(state.get("debate_choice"), dict) else {}
    ids = [str(x) for x in choice.get("focus_ids") or ([choice["focus"]] if choice.get("focus") else [])]
    people = {p.get("id"): p for p in (state.get("persona_debate") or {}).get("personas") or [] if isinstance(p, dict)}
    out = {"personas": [{"name": people[i].get("name"), "role": people[i].get("role")} for i in ids if i in people]}
    if str(choice.get("note") or "").strip():
        out["user_note"] = str(choice["note"]).strip()[:300]
    return out


def _features(state: dict) -> list[str]:
    brief = state.get("idea_brief") or {}
    feats = [str(m.get("title")) for m in state.get("selected_mvp") or [] if isinstance(m, dict) and m.get("title")]
    return list(dict.fromkeys(feats or [str(x) for x in brief.get("must_have") or []]))


def gap_questionnaire(state: dict) -> dict:
    """Step 5: matrix and opportunities by code; one lite call for gaps + questions → state["gap_questionnaire"]."""
    report = state.get("research_report") or {}
    hyps = chosen_hypotheses(state)
    feats = _features(state)
    comps = [{"competitor_index": i, **{k: c.get(k) or [] for k in ("features", "strengths", "weaknesses", "user_complaints")},
              "name": c["name"]} for i, c in enumerate(_comps(report), 1)]
    pains = [{"pain_index": i, "summary": p.get("summary", ""), "evidence_count": len(p.get("evidence") or [])}
             for i, p in enumerate(report.get("pain_points") or [], 1)]
    user = json.dumps({"features": [{"feature_index": i, "name": f} for i, f in enumerate(feats, 1)], "competitors": comps,
                       "pain_points": pains, "hypotheses": [{"id": h["id"], "text": h["text"]} for h in hyps],
                       "opportunities": [{"opportunity_index": i, "text": t} for i, t in enumerate(report.get("opportunities") or [], 1)],
                       **({"focus": _focus(state)} if _focus(state)["personas"] or _focus(state).get("user_note") else {})},
                      ensure_ascii=False)
    raw = complete_json([{"role": "system", "content": GAP_SYSTEM}, {"role": "user", "content": user}],
                        tier="default", agent=AGENT, state=state, max_tokens=3000, mock_response=mock.GAPS, tag="gap_questionnaire")
    out = build_gaps(raw if isinstance(raw, dict) else {}, report, feats, hyps)
    state["gap_questionnaire"] = out
    return out


def questionnaire_md(gq: dict, title: str = "") -> str:
    """Questions as Markdown for copy / download (GET /questionnaire.md). Minutes = number of questions × 1 (fixed rule, 「約」)."""
    qs = gq.get("questions") or []
    lines = [f"# {title or '產品'}：專家／使用者問卷", "", f"共 {len(qs)} 題，約 {len(qs)} 分鐘。題目由 AI 草擬，寄出前請自己看過。", ""]
    lines += [f"{i}. {q['text']}" for i, q in enumerate(qs, 1)]
    return "\n".join(lines) + "\n"


# ================================================================ step 6: evidence from transcripts
EVIDENCE_SYSTEM = """你是「#1 研究 Agent」。下面是使用者上傳的訪談逐字稿（真人說的話）和要驗證的假設。請擷取能支持或反駁假設的證言。
人的回答常常有保留或反對，這些和支持的話一樣重要；產品團隊最需要知道的是「誰、為什麼不會用」。

規則：
1. refute_or_reserved（先填這個）：受訪者說不會用、寧願用別的方式（例：電子檔、影印、Line 群組）、有條件（「除非」「前提是」「只要不用…」）、
   懷疑、覺得不划算或太麻煩的話。請一位一位受訪者看過；真的沒有就給 []，但不可以編造。
   每則 {"quote": "…", "respondent_label": "…", "hypothesis_ids": ["H1"], "kind": "refute"（反對、不會用）或 "reserved"（有條件、保留）}
2. support：支持假設的話。每則 {"quote": "…", "respondent_label": "…", "hypothesis_ids": ["H1"]}
   - quote 從逐字稿「逐字」複製，≤120 字，不可改寫；每則只能取自「同一行」，不要把兩行合成一則（要用就分成兩則）。
   - respondent_label 是說話的人在逐字稿裡的稱呼（沒有就 null）。只擷取受訪者說的話，不要擷取訪談者的問題。
   - 逐字稿是「訪談者問（Q1）：…」「受訪者答：…」這種格式時，只能從「受訪者答」開頭的行複製（quote 不要包含「受訪者答：」這幾個字）；
     「訪談者問」是題目、第一行是表頭，都不是證言。
   - 同一句話不要同時放進兩個清單；有條件的支持放 refute_or_reserved（kind=reserved）。
3. findings：2～5 個結論 {"statement": "≤40 字", "stance": "support" 或 "refute" 或 "mixed", "refs": ["R1", "S2"]}
   refs：R1＝refute_or_reserved 第 1 則，S1＝support 第 1 則。
   refute_or_reserved 不是空的時候，至少要有 1 個 refute 或 mixed 的結論。
   statement 只描述這幾則證言說了什麼（例：你寫「賣家說約面交要喬很久」，人數由程式算），
   不要推論到所有人，不要用「常」「常常」「經常」「大家」「都」「多數」「普遍」這類概括的字：
   受訪者自己說「常常」時，你寫「有受訪者說常常…」，不可以寫成「常遇到…」這種事實陳述。
4. 不要寫統計數字或比例；人數由程式依證言計算。

只輸出 JSON：{"refute_or_reserved": [...], "support": [...], "findings": [...]}"""


def _locate(text: str, quote: str) -> Optional[tuple[int, int, str]]:
    """(line_start, line_end, exact text in the file) when the quote is really in the file: exact first, then ignoring whitespace."""
    q = str(quote or "").strip()
    if len(q) < 4:
        return None
    i = text.find(q)
    if i >= 0:
        return text.count("\n", 0, i) + 1, text.count("\n", 0, i + len(q)) + 1, q
    flat, pos = [], []                                     # whitespace-insensitive match, mapped back to file offsets
    for k, ch in enumerate(text):
        if not ch.isspace():
            flat.append(ch)
            pos.append(k)
    qq = "".join(ch for ch in q if not ch.isspace())
    j = "".join(flat).find(qq)
    if j < 0 or not qq:
        return None
    a, b = pos[j], pos[j + len(qq) - 1]
    return text.count("\n", 0, a) + 1, text.count("\n", 0, b) + 1, text[a:b + 1]


# The interview page's transcript (architect 12/23) has a fixed format:
#   訪談逐字稿｜受訪者：A01｜同意範圍：…
#   訪談者問（Q1）：題目
#   受訪者答：回答            （或「受訪者答（語音轉文字，可能有錯字）：回答」）
# Only the 受訪者答 turns are what the person said. The header and the 訪談者問 lines are the interviewer's words: a quote found only
# there is dropped, and a quote that is also in an answer points at the answer line. Other transcripts are read as before.
_TURN = re.compile(r"^[ \t\u3000]*(訪談者問|受訪者答)[^：:\n]{0,30}[：:][ \t\u3000]*")
_HEADER = re.compile(r"^[ \t\u3000]*訪談逐字稿[｜|]")
_HEAD_WHO = re.compile(r"受訪者[：:][ \t\u3000]*([^｜|\n]{1,20}?)[ \t\u3000]*(?:[｜|]|$)", re.M)
QUESTION_REASON = "這段是訪談者的問題或逐字稿的表頭，不是受訪者說的話"


def interview_format(text: str) -> bool:
    """True for the interview page's transcript: it has 受訪者答 turns and either the header or 訪談者問 turns."""
    lines = (text or "").splitlines()
    turns = [m.group(1) for m in (_TURN.match(x) for x in lines) if m]
    return "受訪者答" in turns and (bool(lines and _HEADER.match(lines[0])) or "訪談者問" in turns)


def answer_spans(text: str) -> list[tuple[int, int]]:
    """[(start, end)] character ranges of the 受訪者答 turns (after the 「受訪者答：」 prefix, up to the next turn or header line;
    a line without a prefix continues the turn above it)."""
    spans, cur, off = [], None, 0
    for line in text.splitlines(keepends=True):
        m = _TURN.match(line)
        if m or _HEADER.match(line):
            if cur is not None:
                spans.append((cur, off))
            cur = off + m.end() if m and m.group(1) == "受訪者答" else None
        off += len(line)
    if cur is not None:
        spans.append((cur, off))
    return spans


def header_respondent(text: str) -> str:
    """「受訪者：A01」 from the header line, else ""."""
    first = (text or "").split("\n", 1)[0]
    m = _HEAD_WHO.search(first) if _HEADER.match(first) else None
    return m.group(1).strip() if m else ""


def _locate_answer(text: str, quote: str, spans: list[tuple[int, int]]) -> Optional[tuple[int, int, str]]:
    """Like _locate, but only inside the 受訪者答 turns; a leading 「受訪者答：」／「訪談者問：」 in the quote is not part of it."""
    q = _TURN.sub("", str(quote or "").strip(), count=1)
    for a, b in spans:
        lo = _locate(text[a:b], q)
        if lo:
            base = text.count("\n", 0, a)
            return lo[0] + base, lo[1] + base, lo[2]
    return None


def chunks(text: str, size: int = CHUNK_CHARS) -> list[tuple[int, str]]:
    """Split at line ends into pieces ≤ size characters → [(offset, piece)]."""
    out, start = [], 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            nl = text.rfind("\n", start, end)
            end = nl + 1 if nl > start else end
        out.append((start, text[start:end]))
        start = end
    return out or [(0, "")]


def _items(raw: Any) -> list[tuple[str, dict, Optional[str]]]:
    """[(ref, item, stance)] from either answer shape. New: refute_or_reserved (R1…) then support (S1…); old: testimonies (1, 2…)."""
    if not isinstance(raw, dict):
        return []
    out = []
    for i, t in enumerate(raw.get("refute_or_reserved") or [], 1):
        if isinstance(t, dict):
            out.append((f"R{i}", t, t.get("kind") if t.get("kind") in ("refute", "reserved") else "refute"))
    for i, t in enumerate(raw.get("support") or [], 1):
        if isinstance(t, dict):
            out.append((f"S{i}", t, "support"))
    for i, t in enumerate(raw.get("testimonies") or [], 1):                     # the one-list shape (older prompt / mock)
        if isinstance(t, dict):
            out.append((str(i), t, {"support": "support", "refute": "refute", "mixed": "reserved"}.get(t.get("stance"))))
    return out


def build_testimonies(raw: dict, text: str, file: dict, hyp_ids: set[str], start_no: int = 1) -> tuple[list[dict], list[dict], list[dict]]:
    """(testimonies, findings, dropped) for one model answer about one file. Quotes not in the file are dropped; a quote in both lists
    is kept once as refute / reserved; testimonies are numbered in file order. stance = which list the model put it in (a person
    still reviews every testimony)."""
    kept: dict[tuple[int, int, str], dict] = {}            # (line_start, line_end, quote) → testimony (without id yet)
    refs: dict[str, list[tuple[int, int, str]]] = {}
    dropped = []
    label_fixed = str(file.get("respondent_label") or "").strip()
    spans = answer_spans(text) if interview_format(text) else None       # interview page format: only 受訪者答 turns count
    head_label = header_respondent(text) if spans is not None else ""

    def where(s: str) -> Optional[tuple[int, int, str]]:
        return _locate(text, s) if spans is None else _locate_answer(text, s, spans)

    def drop(t: str) -> None:
        asked = spans is not None and _locate(text, _TURN.sub("", t.strip(), count=1)) is not None   # in the file, but not in an answer
        dropped.append({"kind": "testimony", "file_id": file.get("id"), "text": _clip(t, 120),
                        "reason": QUESTION_REASON if asked else "逐字稿裡找不到這段話"})

    for ref, t, stance in _items(raw):
        q = str(t.get("quote") or "")
        loc = where(q)
        found = [loc] if loc else []
        if loc is None:                    # the model joined separate lines: keep each sentence that is in the file on its own
            parts = [x.strip() for x in re.split(r"(?<=[。！？!?])", q) if len(x.strip()) >= 4]
            for part in parts if len(parts) > 1 else []:
                pl = where(part) or where(part.rstrip("。！？!?"))   # the stored quote is always the file's own text
                found.append(pl) if pl else drop(part)
            if not found and len(parts) <= 1:
                drop(q)
        model_label = str(t.get("respondent_label") or "").strip()
        if spans is not None:              # one respondent per interview transcript: the header names them, the model's label is not used
            label = label_fixed or head_label or "受訪者"
        else:
            label = label_fixed or (model_label if model_label and model_label in text else "受訪者")
        hyps = [h for h in t.get("hypothesis_ids") or [] if h in hyp_ids]
        for lo in found:
            key = (lo[0], lo[1], lo[2])
            if key in kept:                # same sentence again: one testimony; doubt wins over support
                old = kept[key]
                old["hypothesis_ids"] += [h for h in hyps if h not in old["hypothesis_ids"]]
                if old["stance"] in (None, "support") and stance in ("refute", "reserved"):
                    old["stance"] = stance
            else:
                kept[key] = {"quote": lo[2], "file_id": file.get("id"), "locator": {"line_start": lo[0], "line_end": lo[1]},
                             "respondent_label": label, "extracted_by": "ai", "review_status": "pending",
                             "hypothesis_ids": list(hyps), "stance": stance}
            refs.setdefault(ref, []).append(key)
    tests, ids = [], {}
    for n, key in enumerate(sorted(kept), start_no):
        ids[key] = f"T{n}"
        tests.append({"id": f"T{n}", **kept[key]})
    finds = []
    for f in raw.get("findings") or [] if isinstance(raw, dict) else []:
        if not isinstance(f, dict) or not str(f.get("statement", "")).strip() or _STAT.search(str(f.get("statement"))):
            continue
        wanted = [str(r).strip().upper() for r in f.get("refs") or []] + [str(i) for i in f.get("testimony_indexes") or []]
        tids = list(dict.fromkeys(ids[k] for r in wanted for k in refs.get(r, [])))
        if tids:
            finds.append({"statement": _clip(f.get("statement"), 60),
                          "stance": f.get("stance") if f.get("stance") in ("support", "refute", "mixed") else "mixed", "testimony_ids": tids})
    return tests, finds, dropped


def extract_evidence(state: dict, file: dict, text: str, start_no: int = 1) -> dict:
    """Step 6: testimonies from ONE uploaded transcript (lite, 1 call per ~10k chars) → {testimonies, findings, dropped, calls, lines}
    (lines = line_count(text), for EvidenceFile.lines and recall_note()).
    The caller (architect's upload API) must already have shown the user that the text goes to the cloud model."""
    hyps = chosen_hypotheses(state)
    hyp_ids = {h.get("id") for h in hyps}
    tests, finds, dropped = [], [], []
    pieces = chunks(text)
    for off, piece in pieces:
        user = json.dumps({"hypotheses": [{"id": h["id"], "text": h["text"]} for h in hyps], "transcript": piece}, ensure_ascii=False)
        raw = complete_json([{"role": "system", "content": EVIDENCE_SYSTEM}, {"role": "user", "content": user}],
                            tier="default", agent=AGENT, state=state, max_tokens=3000, mock_response=mock.evidence_for(piece),
                            tag="evidence_extract")
        t, f, d = build_testimonies(raw if isinstance(raw, dict) else {}, text, file, hyp_ids, start_no + len(tests))
        tests += t
        finds += f
        dropped += d
    return {"testimonies": tests, "findings": finds, "dropped": dropped, "calls": len(pieces), "lines": line_count(text)}


def evidence_report(files: list[dict], testimonies: list[dict], findings: list[dict], dropped: Optional[list[dict]] = None) -> dict:
    """EvidenceReport fields, every number from data. respondent_count / counts.respondents = distinct respondent_label among
    VERIFIED testimonies; a finding is verified only when all its testimonies are verified, pending_review while any is pending."""
    by_id = {t["id"]: t for t in testimonies}
    out_f = []
    for i, f in enumerate(findings, 1):
        ts = [by_id[t] for t in f.get("testimony_ids") or [] if t in by_id and by_id[t].get("review_status") != "rejected"]
        st = [t.get("review_status") for t in ts]
        status = "unverified" if not ts else "verified" if all(s == "verified" for s in st) else "pending_review"
        out_f.append({"id": f.get("id") or f"F{i}", "statement": f["statement"], "stance": f["stance"], "testimony_ids": [t["id"] for t in ts],
                      "respondent_count": len({t.get("respondent_label") for t in ts if t.get("review_status") == "verified"}),
                      "status": status})
    verified = [t for t in testimonies if t.get("review_status") == "verified"]
    one_sided = bool(out_f) and all(f["stance"] == "support" for f in out_f)       # code, never the model
    return {"files": files, "testimonies": testimonies, "findings": out_f, "dropped": list(dropped or []),
            "one_sided": one_sided, "one_sided_note": SUPPORT_ONLY_NOTE if one_sided else None,
            "counts": {"files": len(files), "respondents": len({t.get("respondent_label") for t in verified}),
                       "verified": len(verified), "pending": sum(1 for t in testimonies if t.get("review_status") == "pending")},
            "empty": not files, **({"recall_note": recall_note(files, testimonies)} if _report_has("recall_note") else {})}


def line_count(text: str) -> int:
    """Lines of a transcript as the source viewer numbers them (str.splitlines; locator line_start / line_end use the same)."""
    return len(str(text or "").splitlines())


def recall_note(files: list[dict], testimonies: list[dict]) -> Optional[str]:
    """PM 2026-12-20: one extraction found 5 passages where another found 12 in the same transcript, so beside the result say how
    many the AI took and how long the original is: 「這次擷取 N 段，AI 可能漏掉，原文共 M 行：請回頭對照原文」.
    N = AI-extracted testimonies (whatever their review status: that is what this extraction found); M = the files' lines
    (EvidenceFile.lines, or "lines" in the file dict); without line counts the note leaves M out. None when there is no file."""
    if not files:
        return None
    n = sum(1 for t in testimonies if (t.get("extracted_by") or "ai") == "ai")
    m = sum(int(f.get("lines") or 0) for f in files)
    many = f"（{len(files)} 個檔案）" if len(files) > 1 else ""
    return (RECALL_NOTE if m else RECALL_NOTE_NO_LINES).format(n=n, m=m, files=many)


def _report_has(field: str) -> bool:
    """EvidenceReport is extra='forbid' (architect's schema): add a key only once the schema has it."""
    try:
        from shared.schemas import EvidenceReport
        return field in EvidenceReport.model_fields
    except Exception:  # noqa: BLE001
        return False


def calls_for(text: str) -> int:
    """How many lite calls extract_evidence will make for this text (for the upload screen's notice)."""
    return len(chunks(text)) if text else 0


def lookup(state: dict) -> dict:
    """Registry key "lookup" (architect: backend.agents.research.zero_to_one:lookup) — build-time lookup, see research/lookup.py.
    Writes and returns state["lookup_data"]; imported here lazily so the two modules do not import each other at load time."""
    from .lookup import lookup as run
    return run(state)
