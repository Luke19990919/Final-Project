"""#0 PM Agent: clarify the idea through a question-and-answer dialogue, then produce an IdeaBrief.

Interface: run(state) -> state (the same dict, updated in place and returned).

State used:
  state["project_id"]            str
  state["idea"]                  the user's original idea
  state["pm"]                    #0's own working area:
      round                      question rounds already asked
      history                    [{round, questions:[ChatQuestion], answers:{qid: answer}, skipped:[qid]}]
      pending_questions          questions waiting for the user to answer (ChatQuestion dicts; options are {label, desc}, field = draft row)
      answers                    the user's answers to pending_questions {qid: str}; set by the orchestrator / front end
                                 ("__skip__" = skipped; also accepted from pm.skipped [{id, text}])
      skipped                    questions the user skipped this turn [{id, text}] (set by the graph; not an answer)
      start_now                  True = the user pressed 「就照這樣開始」: no more questions, assume the rest (tagged ai_guess)
      draft                      draft table while asking {"rows":[{field,label,value,source,editable}], "missing"} → message meta.draft
      feedback                   user feedback at the "confirm brief" checkpoint (to revise the brief); optional
      brief_issues               issues still left after the quality check (an empty list means qualified)
  state["awaiting_user"]         True = waiting for the user to answer questions (the orchestrator should interrupt)
  state["idea_brief"]            output, IdeaBrief.model_dump(mode="json")

Call order: run → (awaiting_user) → orchestrator fills pm.answers → run → … → idea_brief is produced.
At most MAX_QUESTION_ROUNDS question rounds; the next call must produce the brief (5 turns in total).
"""
from __future__ import annotations

import json
import os
import time
from typing import Any

from shared.schemas import ChatQuestion, IdeaBrief

from ..common import can_use, complete_json, notify
from . import mock, placement, prompts, simulated, sources
from .quality import COPY_TAG, copy_warnings, validate_brief
from .scope import SCOPE_TAG, scope_warnings

AGENT = "pm"
MAX_QUESTIONS_PER_ROUND = 3
MAX_QUESTION_ROUNDS = int(os.getenv("PM_MAX_QUESTION_ROUNDS", "4"))
REPAIR_TIME_BUDGET_S = float(os.getenv("PM_REPAIR_TIME_BUDGET_S", "50"))
# Model tier for #0's live Q&A. Default cheap (flash-lite, 1–3s per turn; the Demo is a live Q&A).
# When the brief fails the quality check, escalate once to strong (Flash) to fix it; without strong quota, keep the lite result + quality_warning.
# PM_TIER=default reverts to the old behaviour (cheap in round 1, default after).
PM_TIER = os.getenv("PM_TIER", "cheap").strip().lower()
ESCALATE_TAG = "escalated_from=cheap"


def _tier(round_no: int = 99) -> str:
    if PM_TIER == "cheap":
        return "cheap"
    return "cheap" if round_no == 1 else "default"


def _pm(state: dict) -> dict:
    pm = state.setdefault("pm", {})
    pm.setdefault("round", 0)
    pm.setdefault("history", [])
    pm.setdefault("pending_questions", [])
    pm.setdefault("answers", None)
    return pm


def _label(o: Any) -> str:
    return str(o.get("label", "") if isinstance(o, dict) else o).strip()


SKIPPED_ANSWER = "（使用者略過，還沒說：之後由你合理假設並標 AI 推測，不要再問這題）"


def _transcript(state: dict) -> str:
    pm = _pm(state)
    lines = [f"使用者的想法：{state.get('idea', '').strip()}"]
    for h in pm["history"]:
        lines.append(f"\n— 第 {h['round']} 輪 —")
        skipped = set(h.get("skipped") or [])
        for q in h["questions"]:
            ans = SKIPPED_ANSWER if q["id"] in skipped else (h.get("answers") or {}).get(q["id"], "（未回答）")
            opts = " / ".join(x for x in (_label(o) for o in q.get("options") or []) if x)
            lines.append(f"Q：{q['text']}（選項：{opts}）\nA：{ans}")
        qids = {q["id"] for q in h["questions"]}
        for k, v in (h.get("answers") or {}).items():  # free text (e.g. free_text from the orchestrator)
            if k not in qids and str(v).strip() and not sources.is_skip(v):
                lines.append(f"使用者補充：{v}")
    return "\n".join(lines)


def _user_text(state: dict) -> str:
    """Only what the user said or chose: the idea, answers / free text, feedback on the brief (not the PM's own questions, not skips)."""
    pm = _pm(state)
    parts = [state.get("idea", "")]
    for h in pm.get("history") or []:
        parts += [str(v) for v in (h.get("answers") or {}).values() if not sources.is_skip(v)]
    parts += [str(pm.get("feedback") or ""), str(state.get("user_feedback") or "")]
    return "\n".join(p for p in parts if p)


def _options(raw: Any) -> list[dict]:
    """2–4 options as {label, desc}: a plain string → {label, desc:""}; label ≤ 20 chars, desc ≤ 30 (the screen shows two lines)."""
    out, seen = [], set()
    for o in raw if isinstance(raw, list) else []:
        label = _label(o)[:20]
        desc = str(o.get("desc", "") if isinstance(o, dict) else "").strip()[:30]
        if label and label not in seen:
            seen.add(label)
            out.append({"label": label, "desc": desc})
    return out[:4]


def _sanitize_questions(raw: list[dict], round_no: int, history: list[dict] | None = None) -> list[dict]:
    out = []
    for q in raw if isinstance(raw, list) else []:
        if not isinstance(q, dict):
            continue
        text = str(q.get("text", "")).strip()
        options = _options(q.get("options"))
        field = q.get("field") if q.get("field") in sources.FIELDS else None
        if not text or len(options) < 2 or sources.repeats_skipped({"text": text, "field": field}, history or []):
            continue                                       # never ask again what the user skipped
        out.append(ChatQuestion(id=f"r{round_no}q{len(out) + 1}", text=text, options=options, allow_free_text=True,
                                field=field).model_dump())
        if len(out) >= MAX_QUESTIONS_PER_ROUND:
            break
    return out


def _absorb_answers(pm: dict) -> None:
    """Move answered (or skipped) pending questions into history. Skips ("__skip__" or pm.skipped) are not answers."""
    skipped = {s.get("id") for s in pm.get("skipped") or [] if isinstance(s, dict) and s.get("id")}
    if pm["pending_questions"] and (pm.get("answers") is not None or skipped):
        raw = dict(pm.get("answers") or {})
        skipped |= {k for k, v in raw.items() if sources.is_skip(v)}
        answers = {k: v for k, v in raw.items() if not sources.is_skip(v) and k not in skipped}
        qids = [q["id"] for q in pm["pending_questions"]]
        pm["history"].append({"round": pm["round"], "questions": pm["pending_questions"], "answers": answers,
                              "skipped": [i for i in qids if i in skipped]})
        pm["pending_questions"] = []
        pm["answers"] = None
    pm["skipped"] = []


def _escalate_note(state: dict) -> bool:
    """Before escalating: when strong still has quota, push "正在補強需求摘要" and return True; otherwise mark a quality warning and return False."""
    pm, pid = _pm(state), state.get("project_id", "")
    if can_use("strong"):
        pm["escalations"] = pm.get("escalations", 0) + 1
        notify(pid, AGENT, "正在補強需求摘要")
        return True
    pm["quality_warning"] = "強模型今日額度已用完，使用輕量模型結果"
    notify(pid, AGENT, "強模型今日額度已用完，使用輕量模型結果")
    return False


def _make_brief(state: dict, extra_user_msg: str | None = None) -> IdeaBrief:
    t0 = time.monotonic()
    msgs = [
        {"role": "system", "content": prompts.BRIEF_SYSTEM},
        {"role": "user", "content": _transcript(state)},
    ]
    if _pm(state).get("start_now"):
        msgs.append({"role": "user", "content": prompts.START_NOW_USER})
    if extra_user_msg:
        msgs.append({"role": "user", "content": extra_user_msg})
    tier = _tier()
    # complete_json itself escalates to strong once when JSON / validation fails (tag=escalate_json)
    brief = complete_json(msgs, IdeaBrief, tier=tier, agent=AGENT, state=state, max_tokens=6000, mock_response=mock.BRIEF)
    # Shared escalation rule: 1st repair stays on the same tier (lite), only the 2nd repair escalates to strong (Flash)
    for fix_no in (1, 2):
        issues = validate_brief(brief, _user_text(state), state.get("idea", ""))
        if not issues or time.monotonic() - t0 >= REPAIR_TIME_BUDGET_S:   # only when there is time (orchestrator times pm out)
            break
        fix_tier = tier
        if fix_no == 2 and all(i.startswith((COPY_TAG, SCOPE_TAG)) for i in issues):
            break                                           # invented copy / scope alone is not worth a strong-model call
        if fix_no == 2:
            if tier != "cheap":
                break                                       # PM_TIER=default: old behaviour, a single repair
            if not _escalate_note(state):
                break                                       # no strong quota: keep the lite result (quality_warning already set)
            fix_tier = "strong"
        msgs = msgs + [
            {"role": "assistant", "content": brief.model_dump_json(exclude={"project_id", "version", "created_by", "created_at"})},
            {"role": "user", "content": prompts.REPAIR_USER.format(issues="\n".join(f"- {x}" for x in issues))},
        ]
        brief = complete_json(msgs, IdeaBrief, tier=fix_tier, agent=AGENT, state=state,
                              tag=ESCALATE_TAG if fix_tier == "strong" else "", max_tokens=6000, mock_response=mock.BRIEF)
    return brief


def _finish(state: dict, brief: IdeaBrief) -> dict:
    pm = _pm(state)
    brief.project_id = state.get("project_id", "")
    brief.created_by = AGENT
    # capabilities a front-end POC cannot really have (voice, camera, push, card reading, real data, payment, GPS, login):
    # say up front how they will be simulated, so the user sees it at checkpoint 1
    brief.constraints, added = simulated.annotate(
        brief.constraints, state.get("idea", ""), _transcript(state), brief.one_liner, " ".join(brief.must_have))
    pm["simulated"] = added
    # core = talking with AI → UIUX puts it on the home page: ACs say 「在首頁…」 (#1 finds the page by route, not by a made-up name)
    pm["core_on_home"] = placement.core_chat_on_home(brief.must_have, brief.acceptance_criteria)
    # step 2 (0→1): which fields the user really said vs AI guesses (skipped questions are never "user"); short project name
    user = _user_text(state)
    sources.apply_to_brief(brief, pm["history"], user, start_now=bool(pm.get("start_now")))
    brief.title = sources.short_title(brief.title, brief.acceptance_criteria, user)
    pm["start_now"] = False
    pm.pop("draft", None)                                  # the brief replaces the Q&A draft (the graph builds it from the brief)
    pm["brief_issues"] = validate_brief(brief, _user_text(state), state.get("idea", ""))
    pm["brief_warnings"] = copy_warnings(brief, _user_text(state)) + scope_warnings(brief)
    state["idea_brief"] = brief.model_dump(mode="json")
    state["awaiting_user"] = False
    return state


def run(state: dict) -> dict:
    pm = _pm(state)

    # A: revise an existing brief based on "confirm brief" checkpoint feedback
    #    (the orchestrator puts feedback in pm.answers.feedback / user_feedback; pm.feedback is also accepted)
    feedback = pm.get("feedback") or (pm.get("answers") or {}).get("feedback") or state.get("user_feedback")
    if state.get("idea_brief") and not pm["pending_questions"] and feedback:
        current = json.dumps(state["idea_brief"], ensure_ascii=False)
        brief = _make_brief(state, prompts.REVISE_USER.format(feedback=feedback, brief=current))
        pm["history"].append({"round": pm["round"], "questions": [], "answers": {"feedback_on_brief": feedback}})
        pm["feedback"], pm["answers"], state["user_feedback"] = None, None, ""
        _say(state, "我依你的回饋修改了需求摘要，請再確認一次。")
        return _finish(state, brief)

    _absorb_answers(pm)
    if pm["pending_questions"]:  # still waiting for the user
        state["awaiting_user"] = True
        return state

    # B: decide whether to keep asking (「就照這樣開始」 = no: go straight to the brief, assuming the rest)
    force = pm["round"] >= MAX_QUESTION_ROUNDS or bool(pm.get("start_now"))
    if not force:
        next_round = pm["round"] + 1
        sys = prompts.DECIDE_SYSTEM.format(max_q=MAX_QUESTIONS_PER_ROUND, max_rounds=MAX_QUESTION_ROUNDS, round=next_round)
        decision: dict[str, Any] = complete_json(
            [{"role": "system", "content": sys}, {"role": "user", "content": _transcript(state)}],
            tier=_tier(next_round),
            agent=AGENT, state=state, max_tokens=2500,                   # questions + the 9-row draft in the same call
            mock_response=mock.DECIDE_BY_ROUND.get(next_round, mock.DECIDE_BY_ROUND[3]),
        )
        questions = [] if decision.get("ready") else _sanitize_questions(decision.get("questions") or [], next_round, pm["history"])
        if questions:
            pm["round"] = next_round
            pm["pending_questions"] = questions
            pm["last_known"] = decision.get("known", "")
            pm["draft"] = sources.draft(decision.get("draft"), pm["history"], _user_text(state))
            state["awaiting_user"] = True
            return state

    # C: produce the brief
    state = _finish(state, _make_brief(state))
    sim = _pm(state).get("simulated") or []
    _say(state, "資訊夠了，我整理出需求摘要與驗收條件，請確認。"
         + (f"注意：{'、'.join(sim)} 在 POC 裡會以模擬方式呈現（細節寫在「限制與假設」），不是真的功能。" if sim else ""))
    return state


def _say(state: dict, text: str) -> None:
    state.setdefault("messages", []).append({"role": "assistant", "agent": AGENT, "content": text})
