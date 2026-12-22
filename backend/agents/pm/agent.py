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
import logging
import os
import time
from typing import Any

from shared.schemas import ChatQuestion, IdeaBrief

from ..common import LLMError, attachments, can_use, complete_json, image_notes, notify
from ..common.llm import StepDeadline, time_for
from ..common.robust import guard
from . import coerce, mock, placement, prompts, simulated, sources
from .quality import COPY_TAG, copy_warnings, keep_scope, kept_back_issue, kept_back_warnings, validate_brief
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
REPAIR_FAILED = "自動修正需求摘要時，AI 的輸出無法使用，保留修正前的版本"
# PM 2026-12-21 (voice bookkeeping #0): an escalation that cannot finish inside the step's time limit is skipped / given up,
# the lite brief is handed over with this warning — the step itself never fails because of it
NO_TIME_TO_ESCALATE = "這一步的時間不夠用強模型補強需求摘要，先交出輕量模型的版本，請在確認需求時檢查"
ESCALATE_TIMED_OUT = "用強模型補強需求摘要時超過這一步的時限，保留補強前的版本，請在確認需求時檢查"
log = logging.getLogger("idea2poc.agents")


def _errors(state: dict) -> list[str]:
    """This turn's plain warnings from skipped post-processing steps / clean-ups (PM 2026-12-21: never fail the project on them);
    they end up in IdeaBrief.quality_warnings."""
    return _pm(state).setdefault("step_errors", [])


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
    v = o.get("label") if isinstance(o, dict) else o
    return "" if v is None or isinstance(v, (dict, list, bool)) else str(v).strip()


SKIPPED_ANSWER = "（使用者略過，還沒說：之後由你合理假設並標 AI 推測，不要再問這題）"


def _transcript(state: dict) -> str:
    pm = _pm(state)
    lines = [f"使用者的想法：{state.get('idea', '').strip()}"]
    for h in pm["history"]:
        lines.append(f"\n— 第 {h['round']} 輪 —")
        skipped = set(h.get("skipped") or [])
        for q in h["questions"]:
            ans = SKIPPED_ANSWER if q["id"] in skipped else (h.get("answers") or {}).get(q["id"], "（未回答）")
            many = (h.get("answers_multi") or {}).get(q["id"]) or []
            if len(many) > 1 and q["id"] not in skipped:
                ans = "、".join(many) + f"（複選 {len(many)} 項，都是使用者選的）"
            opts = " / ".join(x for x in (_label(o) for o in q.get("options") or []) if x)
            lines.append(f"Q：{q['text']}（{'可複選' if q.get('multi') else '單選'}；選項：{opts}）\nA：{ans}")
        qids = {q["id"] for q in h["questions"]}
        for k, v in (h.get("answers") or {}).items():  # free text (e.g. free_text from the orchestrator)
            if k not in qids and str(v).strip() and not sources.is_skip(v):
                lines.append(f"使用者補充：{v}")
    pics = image_notes.notes_txt(state)          # pasted screenshots / photos: what could be read on them (PM 12/22)
    docs = attachments.block(state)              # attached documents / web pages: fenced third-party data (PM 12/22)
    return "\n".join(lines) + "".join(f"\n\n{x}" for x in (pics, docs) if x)


def _user_text(state: dict) -> str:
    """Only what the user said or chose: the idea, answers / free text, feedback on the brief (not the PM's own questions, not skips)."""
    pm = _pm(state)
    parts = [state.get("idea", "")]
    for h in pm.get("history") or []:
        parts += [str(v) for v in (h.get("answers") or {}).values() if not sources.is_skip(v)]
    parts += [str(pm.get("feedback") or ""), str(state.get("user_feedback") or "")]
    parts.append(image_notes.notes_plain(state))           # what the user's own pictures show counts as what they gave us
    parts.append(attachments.plain(state))                 # so does the text of what they attached
    return "\n".join(p for p in parts if p)


def _options(raw: Any) -> list[dict]:
    """2–4 options as {label, desc}: a plain string → {label, desc:""}; label ≤ 20 chars, desc ≤ 30 (the screen shows two lines)."""
    out, seen = [], set()
    for o in raw if isinstance(raw, list) else []:
        label = _label(o)[:20]
        desc = o.get("desc") if isinstance(o, dict) else ""
        desc = desc.strip()[:30] if isinstance(desc, str) else ""
        if label and label not in seen:
            seen.add(label)
            out.append({"label": label, "desc": desc})
    return out[:4]


def _sanitize_questions(raw: list[dict], round_no: int, history: list[dict] | None = None) -> list[dict]:
    out = []
    for q in raw if isinstance(raw, list) else []:
        if not isinstance(q, dict):
            continue
        text = q.get("text").strip() if isinstance(q.get("text"), str) else ""
        options = _options(q.get("options"))
        field = q.get("field") if q.get("field") in sources.FIELDS else None
        if not text or len(options) < 2 or sources.repeats_skipped({"text": text, "field": field}, history or []):
            continue                                       # never ask again what the user skipped
        multi = q.get("multi") not in (False, "false", "False", 0)       # default multi-select; single only when the model says so
        out.append(ChatQuestion(id=f"r{round_no}q{len(out) + 1}", text=text, options=options, allow_free_text=True,
                                field=field, multi=multi).model_dump())
        if len(out) >= MAX_QUESTIONS_PER_ROUND:
            break
    return out


def _absorb_answers(pm: dict) -> None:
    """Move answered (or skipped) pending questions into history. Skips ("__skip__" or pm.skipped) are not answers."""
    skipped = {s.get("id") for s in pm.get("skipped") or [] if isinstance(s, dict) and s.get("id")}
    if pm["pending_questions"] and (pm.get("answers") is not None or skipped):
        raw = dict(pm.get("answers") or {})
        multi = {k: [str(x).strip() for x in v if str(x).strip()] for k, v in (pm.get("answers_multi") or {}).items() if isinstance(v, list)}
        skipped |= {k for k, v in raw.items() if sources.is_skip(v)} | {k for k, v in multi.items() if not v}   # empty list = skipped
        answers = {k: v for k, v in raw.items() if not sources.is_skip(v) and k not in skipped}
        qids = [q["id"] for q in pm["pending_questions"]]
        entry = {"round": pm["round"], "questions": pm["pending_questions"], "answers": answers,
                 "skipped": [i for i in qids if i in skipped]}
        picked = {k: v for k, v in multi.items() if v and k in answers}
        if picked:
            entry["answers_multi"] = picked                 # the raw lists; answers[qid] is the same joined with 「、」
        pm["history"].append(entry)
        pm["pending_questions"] = []
        pm["answers"] = None
    pm["skipped"] = []
    pm["answers_multi"] = {}


def _warn_once(state: dict, text: str) -> None:
    errs = _errors(state)
    if text not in errs:
        errs.append(text)


def _escalate_note(state: dict) -> bool:
    """Before escalating: when strong still has quota and the step still has time for it, push "正在補強需求摘要" and return True;
    otherwise mark a quality warning and return False."""
    pm, pid = _pm(state), state.get("project_id", "")
    if not time_for("strong", state):
        _warn_once(state, NO_TIME_TO_ESCALATE)
        notify(pid, AGENT, "時間不夠用強模型補強，先用輕量模型的結果")
        return False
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
    idea, errs = state.get("idea", ""), _errors(state)
    # output that is almost an IdeaBrief (a null source tag, an extra key, a string for a list) is cleaned up, not rejected (coerce.py)
    model = coerce.brief_model(idea, errs)
    # complete_json itself escalates to strong once when JSON / validation fails (tag=escalate_json)
    try:
        brief = complete_json(msgs, model, tier=tier, agent=AGENT, state=state, max_tokens=6000, mock_response=mock.brief_for(idea))
    except LLMError as e:
        if type(e) is not LLMError:                        # quota / rate limit / overload / budget: their own clear message and kind
            raise
        # the only case #0 fails: not even one usable brief (PM 2026-12-21) — say why in plain words
        raise LLMError(f"#0 無法產生需求摘要：AI 回的內容連續幾次都不是可用的需求摘要（已自動整理格式仍不合格，強模型也沒能補上），"
                       f"沒有可以交出的版本，請稍後重試。最後一次的問題：{str(e)[:300]}") from e
    # Shared escalation rule: 1st repair stays on the same tier (lite), only the 2nd repair escalates to strong (Flash)
    pm, track = _pm(state), {}
    pm["repair_kept_back"], pm["kept_back_warnings"] = [], []
    check = lambda b: guard(errs, "需求摘要品質檢查", validate_brief, b, _user_text(state), idea, default=list)   # noqa: E731
    for fix_no in (1, 2):
        issues = check(brief)
        if not issues or time.monotonic() - t0 >= REPAIR_TIME_BUDGET_S:   # only when there is time (orchestrator times pm out)
            break
        if fix_no == 1 and not time_for(tier, state):
            _warn_once(state, NO_TIME_TO_ESCALATE.replace("用強模型補強", "再修正"))
            break                                           # the step's limit is near: hand over what there is
        fix_tier = tier
        if fix_no == 2 and all(i.startswith((COPY_TAG, SCOPE_TAG)) for i in issues):
            break                                           # invented copy / scope alone is not worth a strong-model call
        if fix_no == 2 and all(i.startswith((COPY_TAG, SCOPE_TAG)) or guard(errs, "修正範圍檢查", kept_back_issue, i, track) for i in issues):
            break                                           # only ACs put back by keep_scope still fail: never Flash for them (PM)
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
        before = brief
        try:
            brief = complete_json(msgs, model, tier=fix_tier, agent=AGENT, state=state,
                                  tag=ESCALATE_TAG if fix_tier == "strong" else "", max_tokens=6000, mock_response=mock.brief_for(idea))
        except Exception as e:  # noqa: BLE001 — the repair is optional: the brief before it is valid, never fail the project here
            log.exception("pm repair call failed; keeping the brief before it")
            late = isinstance(e, StepDeadline) or "timeout" in type(e).__name__.lower() or "timed out" in str(e).lower()
            if fix_tier == "strong" and late:
                _warn_once(state, ESCALATE_TIMED_OUT)
            elif isinstance(e, StepDeadline):
                _warn_once(state, NO_TIME_TO_ESCALATE.replace("用強模型補強", "再修正"))
            elif REPAIR_FAILED not in errs:
                errs.append(REPAIR_FAILED)
            brief = before
            break
        # the repair fixes the named problems only: a feature or flow nobody had is dropped, the earlier AC kept (PM 2026-12-20)
        brief, kept_back = guard(errs, "修正範圍檢查", keep_scope, before, brief, issues, _user_text(state), track,
                                 default=(brief, []))
        pm["repair_kept_back"].extend(kept_back)
    if track:
        # an AC put back keeps its problem (lite result kept, no Flash): say so plainly in the brief's quality warning
        warn = guard(errs, "修正範圍檢查", kept_back_warnings, brief, check(brief), track, default=list)
        pm["kept_back_warnings"] = warn
        if warn:
            pm["quality_warning"] = "；".join(([pm["quality_warning"]] if pm.get("quality_warning") else []) + warn)
    if (not brief.acceptance_criteria and brief.must_have and time.monotonic() - t0 < REPAIR_TIME_BUDGET_S
            and time_for(tier, state)):
        brief = _ask_for_criteria(state, msgs, brief, model, tier)
    return brief


def _ask_for_criteria(state: dict, msgs: list[dict], brief: IdeaBrief, model: Any, tier: str) -> IdeaBrief:
    """PM 2026-12-21: no acceptance criterion after the repairs → one targeted retry (one per must_have). Only its criteria are taken;
    the rest of the brief stays. Still none → coerce.handover fills them from must_have, marked as AI-added."""
    feats = "\n".join(f"- {f}" for f in brief.must_have)
    ask = msgs + [{"role": "assistant", "content": brief.model_dump_json(exclude={"project_id", "version", "created_by", "created_at"})},
                  {"role": "user", "content": prompts.CRITERIA_USER.format(features=feats)}]
    try:
        again = complete_json(ask, model, tier=tier, agent=AGENT, state=state, tag="criteria_retry", max_tokens=6000,
                              mock_response=mock.brief_for(state.get("idea", "")))
    except Exception:  # noqa: BLE001 — optional: the code fallback follows
        log.exception("pm criteria retry failed")
        return brief
    if again.acceptance_criteria:
        brief = brief.model_copy(update={"acceptance_criteria": again.acceptance_criteria})
    return brief


def _finish(state: dict, brief: IdeaBrief) -> dict:
    """Every step after the model call is a helper (PM 2026-12-21): one that raises is skipped and said in quality_warnings, and
    the brief is handed over anyway; the brief itself is always a valid IdeaBrief (coerce.ensure_brief)."""
    pm, errs = _pm(state), _errors(state)
    idea = str(state.get("idea") or "")
    brief = coerce.ensure_brief(brief, idea, errs)
    brief.project_id = str(state.get("project_id") or "")
    brief.created_by = AGENT
    transcript = guard(errs, "整理對話紀錄", _transcript, state, default=idea)
    user = guard(errs, "整理使用者說過的話", _user_text, state, default=idea)
    # capabilities a front-end POC cannot really have (voice, camera, push, card reading, real data, payment, GPS, login):
    # say up front how they will be simulated, so the user sees it at checkpoint 1
    brief.constraints, added = guard(errs, "模擬功能說明", simulated.annotate, brief.constraints, idea, transcript, brief.one_liner,
                                     " ".join(brief.must_have), default=lambda: (list(brief.constraints), []))
    pm["simulated"] = added
    # core = talking with AI → UIUX puts it on the home page: ACs say 「在首頁…」 (#1 finds the page by route, not by a made-up name)
    pm["core_on_home"] = guard(errs, "核心對話放首頁", placement.core_chat_on_home, brief.must_have, brief.acceptance_criteria,
                               default=list)
    # step 2 (0→1): which fields the user really said vs AI guesses (skipped questions are never "user"); short project name
    guard(errs, "標示需求來源", sources.apply_to_brief, brief, pm.get("history") or [], user, start_now=bool(pm.get("start_now")))
    brief.title = guard(errs, "專案短名", sources.short_title, brief.title, brief.acceptance_criteria, user, default=brief.title)
    pm["start_now"] = False
    pm.pop("draft", None)                                  # the brief replaces the Q&A draft (the graph builds it from the brief)
    brief = coerce.ensure_brief(brief, idea, errs)         # a step that left a wrong type behind never reaches the next agent
    brief = guard(errs, "交接前整理", coerce.handover, brief, idea, errs, default=brief)
    pm["brief_issues"] = guard(errs, "需求摘要品質檢查", validate_brief, brief, user, idea, default=list)
    pm["brief_warnings"] = (guard(errs, "文案提醒", copy_warnings, brief, user, default=list)
                            + guard(errs, "範圍提醒", scope_warnings, brief, default=list))
    if "quality_warnings" in IdeaBrief.model_fields:          # the architect's schema field (extra="forbid": only once it exists)
        brief.quality_warnings = list(dict.fromkeys(list(pm.get("kept_back_warnings") or []) + errs))
    state["idea_brief"] = brief.model_dump(mode="json")
    state["awaiting_user"] = False
    return state


def run(state: dict) -> dict:
    pm = _pm(state)
    pm["step_errors"] = []                                 # this turn's skipped steps (→ quality_warnings when the brief is made)
    image_notes.read_new(state, AGENT)                     # pictures pasted in the Q&A → their text (never raises; PM 12/22)
    attachments.tell_unreadable(state, AGENT)              # a url that could not be read: say so once, never guess (PM 12/22)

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
        raw: Any = complete_json(
            [{"role": "system", "content": sys}, {"role": "user", "content": _transcript(state)}],
            tier=_tier(next_round),
            agent=AGENT, state=state, max_tokens=2500,                   # questions + the 9-row draft in the same call
            mock_response=mock.DECIDE_BY_ROUND.get(next_round, mock.DECIDE_BY_ROUND[3]),
        )
        decision: dict[str, Any] = raw if isinstance(raw, dict) else next((x for x in raw if isinstance(x, dict)), {}) \
            if isinstance(raw, list) else {}
        if not decision:                                   # not an object: no usable questions → the brief is made now
            _errors(state).append("AI 決定要不要再問問題時，輸出無法使用，直接整理需求摘要")
        questions = [] if decision.get("ready") in (True, "true", "True") else guard(
            _errors(state), "整理提問", _sanitize_questions, decision.get("questions") or [], next_round, pm["history"], default=list)
        if questions:
            pm["round"] = next_round
            pm["pending_questions"] = questions
            pm["last_known"] = decision.get("known") if isinstance(decision.get("known"), str) else ""
            pm["draft"] = guard(_errors(state), "需求草稿", sources.draft, decision.get("draft"), pm["history"], _user_text(state),
                                default=lambda: sources.draft({}, [], ""))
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
