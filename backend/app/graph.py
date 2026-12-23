"""LangGraph 調度圖：5 階段、4 個把關點、驗收退回分支（最多 3 輪）。

圖狀態只有一個 channel `s`（整份 ProjectState dict），Agent 可自由新增 key 不會被丟掉。
節點在 interrupt 恢復後會「從頭重跑」，所以 interrupt 之前不可有非冪等副作用。
"""
from __future__ import annotations

import copy
import os
import threading
import json
import logging
import re
from pathlib import Path
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from shared.schemas import CheckpointDecision

from . import brief_draft, budget, bundle, contracts, db, events, failure, faults, files, lookup, runner, trial_notes, usage, validation
from .registry import AGENT_NAME, get_agent

log = logging.getLogger(__name__)

MAX_ROUNDS = 3


class GraphState(TypedDict):
    s: dict


# ---------------------------------------------------------------- 輔助
def _set_stage(s: dict, stage: str) -> None:
    if s.get("stage") != stage:
        s["stage"] = stage
        db.update_project(s["project_id"], stage=stage, status="running", round=s.get("round", 0))
        events.emit(s["project_id"], "stage_changed", {"stage": stage, "round": s.get("round", 0)})


def _persist_new_messages(s: dict, before: int, agent: str) -> None:
    for m in s.get("messages", [])[before:]:
        if m.get("role") == "assistant":
            rec = db.add_message(s["project_id"], "assistant", m.get("content", ""), m.get("agent", agent), m.get("meta"))
            events.emit(s["project_id"], "message", rec)


def _say(s: dict, text: str, agent: str = "pm") -> None:
    """在把關點套用決定時就要說的話：寫進 state 也立刻存檔＋推播（agent_node 只會存「Agent 執行期間」新增的訊息）。"""
    s.setdefault("messages", []).append({"role": "assistant", "agent": agent, "content": text})
    rec = db.add_message(s["project_id"], "assistant", text, agent, None)
    events.emit(s["project_id"], "message", rec)


def _questions_message(s: dict, agent: str) -> None:
    qs = s.get("pm", {}).get("pending_questions") or []
    if not (s.get("awaiting_user") and qs):
        return
    def _label(o) -> str:                                  # 選項可以是字串（舊）或 {label, desc}（新）
        return o if isinstance(o, str) else str((o or {}).get("label", ""))
    text = "\n".join(f"{i}. {q['text']}" + (f"（{ ' / '.join(_label(o) for o in q['options']) }）" if q.get("options") else "")
                     for i, q in enumerate(qs, 1))
    meta = {"questions": qs}
    draft = s.get("pm", {}).get("draft")                    # #0 的草稿表格（brief_draft 格式）；沒有就不放
    if draft:
        meta["draft"] = draft
    m = {"role": "assistant", "agent": agent, "content": text, "meta": meta}
    s.setdefault("messages", []).append(m)
    rec = db.add_message(s["project_id"], "assistant", text, agent, meta)
    events.emit(s["project_id"], "message", rec)


def agent_node(key: str, stage: str, outputs: list[str], task: str | None = None,
               post: Callable[[dict], None] | None = None, pre: Callable[[dict], None] | None = None):
    def node(gs: GraphState) -> dict:
        s = copy.deepcopy(gs["s"])
        pid = s["project_id"]
        agent = AGENT_NAME[key]
        label = task or key
        _set_stage(s, stage)
        if task:
            s["task"] = task
        if pre:
            pre(s)
        fn, is_real = get_agent(key, s)
        tid = db.start_task(pid, agent, label, stage, s.get("round", 0))
        usage.set_context(pid, agent, tid)
        events.emit(pid, "agent_started", {"agent": agent, "task": label, "real": is_real})
        n_msgs = len(s.get("messages", []))
        prev_round = s.get("round", 0)
        kind = "exception"
        out = None
        try:
            budget.check(pid)          # 超預算 → BudgetExceeded，不啟動 Agent（任務仍記為 failed/budget）
            if label != "triage":      # 回饋分流失敗有自己的退回機制（走原本的選 MVP），不做故障注入
                faults.maybe_inject(pid, stage, s.get("round", 0), s.get("options"), label)
            out = runner.run_with_timeout(
                fn, s, key, lambda msg: events.emit(pid, "agent_progress", {"agent": agent, "task": label, "message": str(msg)}))       # 逾時 → AgentTimeout
            kind = "validation"
            if not isinstance(out, dict):
                raise contracts.ContractError(key, [f"run() 必須回傳 dict（收到 {type(out).__name__}）"])
            s = out
            s["project_id"] = pid
            valid = contracts.validate(key, task, s, outputs, prev_round)   # 全部通過才存檔
            kind = "exception"
            if "acceptance_report" in valid:
                files.rewrite_evidence(pid, valid["acceptance_report"])
            for k, v in valid.items():
                s[k] = db.save_artifact(pid, k, v, agent)
                events.emit(pid, "artifact", {"type": k, "version": s[k]["version"]})
            if post:
                post(s)
            _persist_new_messages(s, n_msgs, agent)
            if key == "pm_clarify":
                _questions_message(s, agent)
        except Exception as e:  # noqa: BLE001
            if isinstance(e, runner.AgentTimeout):
                kind = "timeout"
            elif isinstance(e, contracts.ContractError):
                kind = "validation"
            elif getattr(e, "error_kind", None) in ("quota", "billing", "rate_limit", "unavailable", "timeout"):     # llm.py 的 QuotaExceeded／CreditExhausted(billing)／RateLimited／服務端過載(503)／StepDeadline（步驟時限快到）
                kind = e.error_kind
            elif re.search(r"RateLimit|429|RESOURCE_EXHAUSTED|quota|Too Many Requests", f"{type(e).__name__} {e}", re.I):
                kind = "quota" if re.search(r"per.?day|daily", str(e), re.I) else "rate_limit"
            elif isinstance(e, budget.BudgetExceeded) or type(e).__name__ == "BudgetExceeded":   # 含 llm.py 的同名例外
                kind = "budget"
                if not isinstance(e, budget.BudgetExceeded):
                    events.emit(pid, "budget_exceeded", budget.status(pid))
            db.finish_task(tid, str(e), kind)
            if kind == "validation" and isinstance(out, dict):      # 留下被擋下的原始輸出（截斷），事後才查得到 AI 到底回了什麼
                events.emit(pid, "agent_output_rejected", {"agent": agent, "task": label, "step": key,
                                                           "output": failure.clip_output(out)})
            events.emit(pid, "agent_failed", {"agent": agent, "task": label, "step": key, "stage": stage, "kind": kind, "error": str(e),
                                              "problems": getattr(e, "problems", None), "retryable": True,
                                              "traceback": failure.tb_text(e)})
            raise
        db.finish_task(tid)
        events.emit(pid, "agent_finished", {"agent": agent, "task": label})
        budget.warn_if_near(pid)
        return {"s": s}
    return node


def _before_verify(s: dict) -> None:
    """展示用的指定退回（fake_rejections／acceptance_stub）只對「第一次交給使用者試用之前」的驗收生效：
    只要這個專案曾經出現過試用把關（含已決定／被撤回作廢的），之後撤回重做的驗收就不再指定退回。"""
    s["acceptance_first_run"] = not any(c["kind"] == "trial" for c in db.list_checkpoints(s["project_id"]))


def _keep_passing(s: dict) -> list[dict]:
    """最近一輪驗收已通過的需求驗收條件（不含 SMOKE-*）：給 UIUX／Dev 修正時「不要改壞」用。"""
    ar = s.get("acceptance_report") or {}
    desc = {c["id"]: c.get("description", "") for c in (s.get("idea_brief") or {}).get("acceptance_criteria", [])}
    return [{"id": r["criterion_id"], "description": desc.get(r["criterion_id"], ""), "evidence_screenshot": r.get("evidence_screenshot")}
            for r in ar.get("results", []) if r.get("status") == "pass" and not str(r.get("criterion_id", "")).startswith("SMOKE-")]


def _save_audit(s: dict) -> None:
    """驗收（#1）把這一輪功能巡檢的完整結果放在 state["acceptance"]["audit_result"]：存進該 POC 版本的 poc_meta.json（audit_controls／
    audit_summary），之後試用卡的「依功能整理」和第 9 步「這一頁可以點哪裡」讀事實，不重跑巡檢。存完就從 state 拿掉（不留大物件）。沒有就略過。"""
    acc = s.get("acceptance") or {}
    res = acc.pop("audit_result", None)
    if not res:
        return
    try:
        root = str(Path(__file__).resolve().parents[2] / "poc-runtime")
        import sys
        if root not in sys.path:
            sys.path.insert(0, root)
        from pocrt import VersionStore               # type: ignore
        from pocrt.audit import save_audit           # type: ignore
        ver = int((s.get("poc_build") or {}).get("version") or 1)
        save_audit(VersionStore(bundle.versions_dir()), s["project_id"], f"v{ver}", res)
    except Exception:                                 # 存不到不影響流程（頁面會顯示「這一版沒有巡檢資料」）
        return


def _after_verify(s: dict) -> None:
    _save_audit(s)
    ar = s["acceptance_report"]
    s["round"] = ar.get("round", s.get("round", 0) + 1)
    fails = [r for r in ar["results"] if r["status"] == "fail" and _fixable(r)]    # 只有 POC 本身的問題才派人修；工具錯／AI 暫時不能用／模板做不到，修正派工也沒用
    s["feedback_for"] = {"issues": fails, "keep_passing": _keep_passing(s)}
    db.update_project(s["project_id"], round=s["round"])
    _decide_after_verify(s, ar, fails)


def _fixable(r: dict) -> bool:
    """驗收項的 cause 是 poc（或舊資料沒有 cause）才算「POC 的問題」，才進修正迴圈／「沒有進展」判斷。"""
    return (r.get("cause") or "poc") == "poc"


def _decide_after_verify(s: dict, ar: dict, fails: list[dict]) -> None:
    """驗收後的去向（寫進 state 讓路由讀）。除了「有 fail 且還沒滿 MAX_ROUNDS → 退回」之外，加「沒有進展」偵測：
    這一輪失敗的驗收項目跟上一輪完全相同、而且中間的修正有套用（程式有改或設計規格有變）→ 再派同一方沒有意義：
    第一次改派另一方（dev→uiux／uiux→dev），改派後還是一樣 → 直接進試用把關點請使用者決定（s["no_progress"]）。
    AI 工程師的 state["acceptance"]["ineffective_fixes"]（{AC id: {streak, from_version, to_version, same}}，只列這一輪修正無效的）涵蓋所有失敗項目時也視為沒有進展。"""
    ids = sorted(r["criterion_id"] for r in fails)
    hist = s.setdefault("fail_hist", [])
    applied = bool(s.pop("_fix_applied", False))
    flagged = set((s.get("acceptance") or {}).get("ineffective_fixes") or {})
    same = bool(ids) and bool(hist) and hist[-1]["ids"] == ids
    stalled = bool(ids) and ((same and applied) or set(ids) <= flagged)
    hist.append({"round": s["round"], "ids": ids, "stalled": stalled})
    s.pop("_verify_next", None)
    s.pop("no_progress", None)
    if not fails or ar["verdict"] != "fail":      # fails 只含 poc 類：只剩非 poc 類沒過的項目，沒有東西可自動修，直接交給使用者
        s["_verify_next"] = "gate_trial"
        return
    owners = {r.get("owner") for r in fails}
    if s["round"] >= MAX_ROUNDS:
        if stalled:
            s["no_progress"] = {"criteria": ids, "rounds": s["round"]}
        s["_verify_next"] = "gate_trial"
        return
    if not stalled:
        s.pop("_swapped", None)
        s["_verify_next"] = "uiux_revise" if "uiux" in owners else "dev_fix"
        return
    if s.get("_swapped") or len(owners) != 1:           # 已改派過仍沒進展，或兩方都有問題（改派沒有意義）
        s["no_progress"] = {"criteria": ids, "rounds": s["round"]}
        s["_verify_next"] = "gate_trial"
        return
    s["_swapped"] = True
    swap_to = "dev" if owners == {"uiux"} else "uiux"
    s["_verify_next"] = "uiux_revise" if swap_to == "uiux" else "dev_fix"
    why = f"（{_WHO[next(iter(owners))]}連續修正沒有效果，請改從{_WHO[swap_to]}這邊檢查：" + ("設計規格是否缺元件、假資料或承諾的動作）" if swap_to == "uiux" else "程式有沒有照設計規格做出來）")
    s["feedback_for"] = {"issues": [{**r, "owner": swap_to, "note": (r.get("note") or "") + why} for r in fails], "keep_passing": _keep_passing(s)}


# ---------------------------------------------------------------- 對話等待
def wait_message(gs: GraphState) -> dict:
    s = copy.deepcopy(gs["s"])
    pid = s["project_id"]
    val = interrupt({"type": "message"})
    um = {"role": "user", "content": val["content"]}
    for k in ("images", "files", "urls"):              # 只放參照；讀圖用 backend.app.images.load(project_id, name)，讀文件／網頁文字用 backend.app.docs.load_text(project_id, id)
        if val.get(k):
            um[k] = val[k]
    s.setdefault("messages", []).append(um)
    qs = s.get("pm", {}).get("pending_questions") or []
    skipped = val.get("skipped") or []
    given = val.get("answers")
    answers = given if (given or skipped) else ({qs[0]["id"]: val["content"]} if len(qs) == 1 else {"free_text": val["content"]})
    s.setdefault("pm", {})["answers"] = answers
    qtext = {q.get("id"): q.get("text", "") for q in qs}
    s["pm"]["skipped"] = [{"id": i, "text": qtext.get(i, "")} for i in skipped]
    s["pm"]["answers_multi"] = val.get("answers_multi") or {}      # 複選的原始清單 {qid:[選項文字…]}；pm.answers 裡同一題是用「、」串起來的字串
    if val.get("start_now"):                          # 「就照這樣開始」：不要再問了，缺的都先假設（標 AI 推測），直接出需求書
        s["pm"]["start_now"] = True   # 略過＝還沒說；#0 可以假設，但要標 AI 推測，也不要再問同一題
    return {"s": s}


# ---------------------------------------------------------------- 把關點
def gate_node(kind: str, stage: str, build: Callable[[dict], dict], apply: Callable[[dict, dict, dict], None]):
    """build(s)->{question, options, multi_select, allow_text, context}；apply(s, cp, decision)。"""
    def node(gs: GraphState) -> dict:
        s = copy.deepcopy(gs["s"])
        pid = s["project_id"]
        spec = build(s)
        cp, created = db.get_or_create_pending_checkpoint(
            pid, stage, kind, spec["question"], spec["options"], spec.get("multi_select", False),
            spec.get("allow_text", True), spec.get("context", {}))
        if created:
            events.emit(pid, "checkpoint_created", cp)
        decision = CheckpointDecision(**interrupt({"type": "checkpoint", "checkpoint_id": cp["id"],
                                                   "kind": kind})).model_dump()
        db.mark_checkpoint_applied(cp["id"])      # API 已原子地 claim 決定；這裡只標記「已套用」
        refs = {k: decision[k] for k in ("images", "files", "urls") if decision.get(k)}      # 附件只放參照，掛在這次決定產生的使用者訊息上
        if decision["text"] or refs:
            s.setdefault("messages", []).append({"role": "user", "content": decision["text"], **refs})
        apply(s, cp, decision)
        return {"s": s}
    return node


def _opt(id_: str, label: str, desc: str = "", recommended: bool = False,
         reason: str | None = None, preview: dict | None = None) -> dict:
    return {"id": id_, "label": label, "description": desc, "recommended": bool(recommended),
            "recommend_reason": reason, "preview": preview}


def _build_brief(s: dict) -> dict:
    b = s["idea_brief"]
    rev = s.get("brief_revision")
    q = f"請確認需求摘要與驗收條件：「{b['title']}」"
    if rev:
        q = f"你的{'補充' if rev.get('source') == 'approve_with_text' else '修改'}已經加進需求書，請再確認一次：「{b['title']}」"
    return {"question": q, "multi_select": False,
            "options": [_opt("approve", "確認，開始研究", recommended=True, reason="需求與驗收條件已整理完成"), _opt("revise", "需要修改（請寫明修改處）")],
            "context": {"artifact": "idea_brief", "version": b["version"], "revision": rev or None, "draft": brief_draft.build(b)}}


def _apply_brief(s: dict, cp: dict, d: dict) -> None:
    text = (d.get("text") or "").strip()
    approve_with_text = d["option_ids"] != ["revise"] and bool(text)      # 按「確認」但同時寫了補充：不能丟掉，視同要求修改
    if d["option_ids"] == ["revise"] or approve_with_text:
        s["pm"] = {**s.get("pm", {}), "answers": {"feedback": d["text"]}}
        s["user_feedback"] = d["text"]
        s["awaiting_user"] = False
        s["_brief_revise"] = True
        s["brief_revision"] = {"text": text, "source": "approve_with_text" if approve_with_text else "revise"}
        if approve_with_text:
            _say(s, "你按了「確認」但也寫了補充，我不會直接略過它：先把補充加進需求書，再請你確認一次。")
    else:
        s["_brief_revise"] = False
        s.pop("brief_revision", None)


def pain_gate_on(s: dict) -> bool:
    """研究後的「採納痛點」關卡。預設開（新介面 #/ 與舊介面 #/classic 都能顯示這一關）。
    建立專案時 options.pain_gate=false 或環境變數 IDEA2POC_PAIN_GATE=0 可關。"""
    o = (s.get("options") or {}).get("pain_gate")
    if o is not None:
        return bool(o)
    return os.environ.get("IDEA2POC_PAIN_GATE", "1").strip().lower() not in ("0", "false", "off", "no")


def pain_cards(s: dict) -> list[dict]:
    """痛點卡片資料：全部由程式從 research_report 算，不用模型。evidence_count＝實際引用則數；frequency 是模型估的，標「AI 估計」。"""
    out = []
    for i, pt in enumerate((s.get("research_report") or {}).get("pain_points") or [], 1):
        ev = [e for e in pt.get("evidence") or [] if isinstance(e, dict)]
        by = {k: sum(1 for e in ev if e.get("source_type") == k) for k in ("爬蟲", "搜尋", "AI推測")}
        out.append({"id": f"pain-{i}", "summary": pt.get("summary", ""), "evidence_count": len(ev), "by_source": by,
                    "quotes": [{"quote": e.get("quote", ""), "url": e.get("url"), "source_type": e.get("source_type", "AI推測")} for e in ev],
                    "frequency_estimate": int(pt.get("frequency") or 0), "frequency_label": "AI 估計",
                    "unsupported": bool(pt.get("unsupported") or not ev), "rationale": pt.get("rationale") or ""})
    return out


def _source_desc(card: dict) -> str:
    if not card["evidence_count"]:
        return "沒有找到佐證（AI 推測，未經研究驗證）"
    parts = "、".join(f"{k}{n}" for k, n in card["by_source"].items() if n)
    return f"{card['evidence_count']} 則引用：{parts}"


def _build_pain(s: dict) -> dict:
    cards = pain_cards(s)
    return {"question": "用哪些痛點往下做產品？", "multi_select": True, "allow_text": True,
            "options": [_opt(c["id"], c["summary"], _source_desc(c)) for c in cards],
            "context": {"artifact": "research_report", "pain_points": cards, "default_selected": [c["id"] for c in cards],
                        "note": "分群與則數是 AI 依搜尋結果整理的，還沒有用真人驗證。"}}


def _apply_pain(s: dict, cp: dict, d: dict) -> None:
    ids = set(d["option_ids"])
    cards = pain_cards(s)
    chosen = [c["summary"] for c in cards if c["id"] in ids]
    s["selected_pain_points"] = chosen
    s["selected_pain_ids"] = [c["id"] for c in cards if c["id"] in ids]       # ["pain-2", …]：順序＝research_report.pain_points（從 1 起），給 pm_mvp 對 MvpSuggestion.pain_refs
    text = (d.get("text") or "").strip()
    if text:
        s["pain_note"] = text
    left = len(cards) - len(chosen)
    _say(s, f"收到。這次往下做的痛點有 {len(chosen)} 個" + ("，" + f"另外 {left} 個先不做" if left else "") + "：" + "；".join(chosen)
         + ("。你的補充我也記下了：" + text if text else "。"))


# ---------------------------------------------------------------- 第 4～6 步（驗證；options.validation="on" 才會跑）
def _build_debate(s: dict) -> dict:
    d = s["persona_debate"]
    names = {p["id"]: p["name"] for p in d["personas"]}
    opts = [_opt(f"focus-{p['id']}", f"先服務「{p['name']}」", p.get("role", ""), False, None, {"group": "focus"}) for p in d["personas"]]
    opts += [_opt(f"hyp-{i}", h["text"], {"interview": "適合訪談", "questionnaire": "適合問卷", "evidence": "要找真人資料"}.get(h.get("needs"), ""), False, None,
                  {"group": "hypothesis", "id": h["id"]}) for i, h in enumerate(d["hypotheses"], 1)]
    opts.append(_opt("skip", "略過驗證，直接進概念書", "後面的專家問卷與真人資料都不做；概念書會標明「尚未用真人驗證」", False, None, {"group": "skip"}))
    return {"question": "AI 模擬的辯論結束了：要先服務誰？有哪些假設要排進驗證？", "multi_select": True, "allow_text": True, "options": opts,
            "context": {"artifact": "persona_debate", "disclaimer": d["disclaimer"], "source": "ai_simulated", "personas": d["personas"], "questions": d["questions"],
                        "hypotheses": d["hypotheses"], "persona_names": names}}


def _apply_debate(s: dict, cp: dict, d: dict) -> None:
    ids = d["option_ids"]
    hyp_map = {f"hyp-{i}": h for i, h in enumerate(s["persona_debate"]["hypotheses"], 1)}
    if "skip" in ids:
        s["validation"] = "skipped"
        s["debate_choice"] = {"focus": None, "focus_ids": [], "hypotheses": []}
        _say(s, "好，這次略過驗證，直接進概念書（概念書會標明「尚未用真人驗證」）。")
        return
    s["validation"] = "on"
    focus_ids = [i[len("focus-"):] for i in ids if i.startswith("focus-")]
    focus = focus_ids[0] if focus_ids else None             # focus＝第一個（相容舊讀法）；focus_ids＝全部
    s["debate_choice"] = {"focus": focus, "focus_ids": focus_ids, "hypotheses": [hyp_map[i]["id"] for i in ids if i in hyp_map], "note": (d.get("text") or "").strip()}
    names = {p["id"]: p["name"] for p in s["persona_debate"]["personas"]}
    who = ("先服務" + "、".join(f"「{names.get(f, f)}」" for f in focus_ids) + "，") if focus_ids else ""
    _say(s, f"收到。{who}{len(s['debate_choice']['hypotheses'])} 個假設排進驗證（AI 模擬的辯論不是真人說的，要靠真人確認）。")


def route_after_persona(gs: GraphState) -> str:
    """沒有產出任何模擬使用者（契約已設 validation=skipped 與原因）→ 略過第 4～6 步直接做 MVP；不讓專案失敗。"""
    return "pm_mvp" if gs["s"].get("validation") == "skipped" else "gate_debate"


def route_after_debate(gs: GraphState) -> str:
    return "pm_mvp" if gs["s"].get("validation") == "skipped" else "gap_analysis"


def _build_expert(s: dict) -> dict:
    pid = s["project_id"]
    opts = [_opt("export", "複製或下載問卷題目", "本機沒有寄信功能，請自己寄出；回收後在下一步貼回或上傳", False, None, {"group": "export"}),
            _opt("interview", "用訪談補資料（下一步直接進行訪談）", "下一步會開訪談頁，一題一題記下受訪者的回答；也可以先下載訪談大綱", False, None, {"group": "interview"}),
            _opt("skip", "略過，不問專家", "", False, None, {"group": "skip"})]
    g = s["gap_questionnaire"]
    return {"question": "資料還有缺口：要怎麼補？", "multi_select": False, "allow_text": False, "options": opts,
            "context": {"artifact": "gap_questionnaire", "questionnaire_url": f"/api/projects/{pid}/questionnaire.md", "interview_url": f"/api/projects/{pid}/interview-outline.md",
                        "matrix": g["matrix"], "opportunities": g["opportunities"], "gaps": g["gaps"], "questions": g["questions"],
                        "delivery": g["delivery"], "competitor_meta": g["competitor_meta"]}}


def _apply_expert(s: dict, cp: dict, d: dict) -> None:
    s["expert_choice"] = d["option_ids"][0]
    if s["expert_choice"] == "skip":
        s["validation"] = "skipped"


def route_after_expert(gs: GraphState) -> str:
    return "pm_mvp" if gs["s"].get("validation") == "skipped" else "gate_evidence"


def _build_evidence(s: dict) -> dict:
    r = validation.load(s["project_id"])
    pid = s["project_id"]
    opts = [_opt("adopt", "採納目前的真人資料結論，往下走", "要先有審核通過的證言；沒有的話請先上傳並審核，或選略過", False, None, {"group": "adopt"}),
            _opt("interview", "進行訪談", "開訪談頁，一題一題記下受訪者的回答；做完回到這裡再選採納或略過", False, None, {"group": "interview", "action": "open_page"}),
            _opt("skip", "略過，概念書標「尚未用真人驗證」", "", False, None, {"group": "skip"})]
    return {"question": "有真人資料嗎？可以直接進行訪談、上傳訪談逐字稿，或略過這一步。", "multi_select": False, "allow_text": False, "options": opts,
            "context": {"artifact": "evidence_report", "empty": r["empty"], "counts": r["counts"], "evidence_url": f"/api/projects/{pid}/real-evidence", "interview_page_url": f"/api/projects/{pid}/interview",
                        "max_bytes": validation.MAX_BYTES, "allowed_types": list(validation.TEXT_EXT),
                        "empty_text": "還沒有真人資料。你可以上傳訪談逐字稿，或略過這一步（概念書會標明「尚未用真人驗證」）。"}}


def _apply_evidence(s: dict, cp: dict, d: dict) -> None:
    s["evidence_adopted"] = d["option_ids"][0] == "adopt"
    if not s["evidence_adopted"]:
        s["validation"] = "skipped"


def _mvp_origin(c: dict) -> dict | None:
    """MVP 選項的來源（放在 option.preview；MVP 把關點的 preview 原本是空的）：{source, differentiator_ref}；兩個都沒有就 None。"""
    o = {k: c[k] for k in ("source", "differentiator_ref") if c.get(k)}
    return o or None


def _build_mvp(s: dict) -> dict:
    return {"question": "請勾選這次 POC 要做的 MVP 功能範圍（可多選）", "multi_select": True,
            "options": [_opt(c["id"], c["title"], c.get("description", ""), c.get("recommended", False),
                      c.get("recommend_reason"), _mvp_origin(c)) for c in s.get("mvp_candidates", [])],
            "context": {"artifact": "research_report", "concept_url": f"/api/projects/{s['project_id']}/concept"}}


def _feedback_acs(s: dict) -> None:
    """使用者回饋的「新功能」被選進 MVP 後，程式為每一項補 1 條 AC（不花模型呼叫）寫進新版 idea_brief，讓驗收一定會檢查到。
    對應：mvp 候選 id「mvp-new-N」＝feedback_triage 的第 N 個 new_feature 項目（agents/pm/mvp.py）。AC 句子由 agents/pm/feedback_acs.criterion_for 產生；位置不對由驗收的歸屬判斷退給 UIUX。"""
    brief = s.get("idea_brief")
    if not brief:
        return
    chosen = {c["id"] for c in s.get("selected_mvp", []) if str(c.get("id", "")).startswith("mvp-new-")}
    items = [i for i in ((s.get("feedback_triage") or {}).get("items") or []) if i.get("kind") == "new_feature" and i.get("quote")][:3]
    pages = {p.get("route"): p.get("name") or p.get("route") for p in (s.get("design_spec") or {}).get("pages") or [] if isinstance(p, dict)}
    acs, musts = list(brief.get("acceptance_criteria") or []), list(brief.get("must_have") or [])
    added = []
    for k, it in enumerate(items, 1):
        if f"mvp-new-{k}" not in chosen:
            continue
        quote = it["quote"].strip()
        if any(a.get("source") == "feedback" and a.get("maps_to_feature") == quote[:40] for a in acs):
            continue
        try:                                              # AC 文字由 pm/feedback_acs 依需要的元件與位置寫成可操作、可檢查的句子（不呼叫模型）
            from backend.agents.pm.feedback_acs import criterion_for
            c = criterion_for(it, (s.get("design_spec") or {}).get("pages") or [], (s.get("design_spec") or {}).get("nav"))
        except Exception:                                 # 模組不存在／失敗：退回簡單句型（原話不放進「」，避免被當成畫面測試字串）
            at = [r for r in it.get("at") or [] if r]
            where = "、".join(f"{pages.get(r, r)}頁" for r in at)
            c = {"description": f"在{where or '畫面上'}能找到並操作使用者回饋的新功能：{quote}", "type": "functional"}
        n = 1 + max([int(re.sub(r"\D", "", a["id"]) or 0) for a in acs] or [0])
        acs.append({"id": f"AC-{n}", "description": c["description"], "type": c["type"], "maps_to_feature": quote[:40], "source": "feedback"})
        musts.append(quote[:60])
        added.append(f"AC-{n}")
    if added:
        s["idea_brief"] = db.save_artifact(s["project_id"], "idea_brief", {**brief, "acceptance_criteria": acs, "must_have": musts}, "pm")
        events.emit(s["project_id"], "artifact", {"type": "idea_brief", "version": s["idea_brief"]["version"]})
        _say(s, f"你提的新功能已經寫進需求書的驗收條件（{'、'.join(added)}），之後驗收一定會檢查它。")


def _differentiator_acs(s: dict) -> None:
    """使用者在 select_mvp 勾了 source=differentiator 的選項：程式補 1 條 AC（source=differentiator）進新版 idea_brief，UIUX 設計與驗收都看得到。
    AC 文字由 agents/pm/feedback_acs.criterion_for_differentiator(diff, pages, nav) 產生（不呼叫模型）；產不出來就在 brief.quality_warnings 記一句，不失敗。沒勾就不補；同一條不重複補。"""
    brief = s.get("idea_brief")
    if not brief:
        return
    diffs = {d.get("id"): d for d in ((s.get("research_report") or {}).get("differentiators") or []) if isinstance(d, dict)}
    picked = [(c, diffs.get(c.get("differentiator_ref"))) for c in s.get("selected_mvp", []) if c.get("source") == "differentiator" and c.get("differentiator_ref")]
    if not picked:
        return
    spec = s.get("design_spec") or {}
    acs, musts, warns = list(brief.get("acceptance_criteria") or []), list(brief.get("must_have") or []), list(brief.get("quality_warnings") or [])
    added = []
    for cand, diff in picked:
        name = str((diff or {}).get("feature") or cand.get("title") or "").strip()
        key = name[:40]
        if not name or any(a.get("source") == "differentiator" and a.get("maps_to_feature") == key for a in acs):
            continue
        c = None
        try:
            from backend.agents.pm.feedback_acs import criterion_for_differentiator
            c = criterion_for_differentiator(diff or {"feature": name}, spec.get("pages") or [], spec.get("nav"))
            if not (isinstance(c, dict) and str(c.get("description") or "").strip() and c.get("type") in ("functional", "visual")):
                c = None
        except Exception as e:  # noqa: BLE001
            log.warning("criterion_for_differentiator failed for %s: %s: %s", name, type(e).__name__, e)
        if not c:
            w = f"你勾選的 AI 差異化功能「{name}」沒有產生驗收條件，驗收不會檢查它"
            if w not in warns:
                warns.append(w)
            continue
        if c.get("exact") is False:                     # 沒有具體示範操作：AC 只能看整體結果（criterion_for_differentiator 回 exact=False）
            w = f"AI 差異化功能「{name}」沒有具體的操作示範，驗收只能看整體結果"
            if w not in warns:
                warns.append(w)
        n = 1 + max([int(re.sub(r"\D", "", a["id"]) or 0) for a in acs] or [0])
        acs.append({"id": f"AC-{n}", "description": c["description"], "type": c["type"], "maps_to_feature": key, "source": "differentiator"})   # exact 等其他鍵不存
        if name[:60] not in musts:
            musts.append(name[:60])
        added.append(f"AC-{n}")
    if added or warns != list(brief.get("quality_warnings") or []):
        s["idea_brief"] = db.save_artifact(s["project_id"], "idea_brief", {**brief, "acceptance_criteria": acs, "must_have": musts, "quality_warnings": warns}, "pm")
        events.emit(s["project_id"], "artifact", {"type": "idea_brief", "version": s["idea_brief"]["version"]})
    if added:
        _say(s, f"你選的 AI 差異化功能已經寫進需求書的驗收條件（{'、'.join(added)}），設計與驗收都會看到。")


def _apply_mvp(s: dict, cp: dict, d: dict) -> None:
    ids = set(d["option_ids"])
    s["selected_mvp"] = [c for c in s.get("mvp_candidates", []) if c["id"] in ids]
    _feedback_acs(s)
    _differentiator_acs(s)
    text = (d.get("text") or "").strip()
    if text:                                           # 勾選時寫的補充：當成一條使用者補充的範圍，UIUX／Dev 讀 selected_mvp 就看得到
        s["selected_mvp"].append({"id": "user-note", "title": "使用者補充：" + text[:24], "description": text, "user_note": True})
        _say(s, f"你在選範圍時補充了「{text}」，我已經把它加進這次要做的範圍，設計與開發都會看到。")


def style_previews_on(s: dict) -> bool:
    """風格選擇關卡的「真預覽」（每個風格用同一份設計規格真的建一版、截 3 張手機畫面）：要真的建置＋截圖，慢，所以預設關。
    options.style_previews=true 或環境變數 IDEA2POC_STYLE_PREVIEWS=1 才開；預設何時改開由 PM 決定。"""
    o = (s.get("options") or {}).get("style_previews")
    if o is not None:
        return bool(o)
    return os.environ.get("IDEA2POC_STYLE_PREVIEWS", "0").strip().lower() in ("1", "true", "on", "yes")


NO_SHOT = "這個提案還沒有實際截圖"


def _style_previews(s: dict) -> dict:
    """Dev B 的 build_style_previews → context.style_previews[option_id]={preview_url, screens:[{route,name,image_url}], metrics, error|null}。
    放在背景執行緒、最多等 STYLE_PREVIEWS_TIMEOUT 秒（預設 60）：超時或失敗就照常出提案，每個提案帶 error="這個提案還沒有實際截圖"，不擋流程；0 次模型呼叫。"""
    spec = s["design_spec"]
    fallback = {o["id"]: {"preview_url": None, "screens": [], "metrics": o.get("metrics") or {}, "error": NO_SHOT} for o in spec["style_options"]}
    box: dict = {}
    limit = float(os.environ.get("STYLE_PREVIEWS_TIMEOUT", "60"))

    def work() -> None:
        try:
            from backend.agents.dev.style_previews import build_style_previews      # 延後載入：沒開的時候不碰 poc-runtime／瀏覽器
            box["raw"] = build_style_previews(spec, spec["style_options"], s["project_id"], base_url=bundle.preview_base(), time_limit=limit)
        except Exception:  # noqa: BLE001
            box["raw"] = None
    th = threading.Thread(target=work, daemon=True)
    th.start()
    th.join(limit + 5)       # Dev B 的函式自己也有 time_limit；多給 5 秒收尾
    raw = box.get("raw")
    if not raw:
        return fallback
    out = dict(fallback)
    for oid, r in raw.items():
        out[oid] = {"preview_url": r.get("preview_url"), "screens": r.get("screens") or [], "metrics": r.get("metrics") or {},
                    "error": r.get("error") or (NO_SHOT if r.get("timed_out") or not r.get("screens") else None)}
    return out


def _build_style(s: dict) -> dict:
    ctx = {"artifact": "design_spec", "version": s["design_spec"]["version"]}
    if style_previews_on(s):
        ctx["style_previews"] = _style_previews(s)
    return {"question": "請選定介面風格（可以再寫一句想調整的地方）", "multi_select": False, "allow_text": True,
            "options": [_opt(o["id"], o["name"], o.get("rationale", ""), o.get("recommended", False),
                        o.get("rationale") if o.get("recommended") else None, o.get("tokens") or None)
                        for o in s["design_spec"]["style_options"]],
            "context": ctx}


def _apply_style(s: dict, cp: dict, d: dict) -> None:
    chosen = next(o for o in s["design_spec"]["style_options"] if o["id"] == d["option_ids"][0])
    s["chosen_style"] = chosen
    note = (d.get("text") or "").strip()
    s["style_note"] = note                                   # 選風格＋一句調整：沒有新的關卡、不重跑風格提案；uiux finalize 讀它
    if note:
        _say(s, f"你選了「{chosen['name']}」，並要求調整：{note}")


def _escalated(s: dict) -> bool:
    ar = s.get("acceptance_report") or {}
    return ar.get("verdict") == "fail"


def _build_trial(s: dict) -> dict:
    ar = s["acceptance_report"]
    esc = _escalated(s)
    opts = [_opt("accept", "符合需求，交付" if not esc else "接受現況，交付"),
            _opt("revise", "要調整（請寫明回饋，系統會判斷是修正還是新功能）")]
    q = "請試用 POC 並確認是否符合需求"
    np_ = s.get("no_progress")
    if esc:
        q = (f"自動修正沒有進展（同樣的驗收項目一再失敗，修正沒有解決），請你決定下一步" if np_
             else f"自動驗收 {MAX_ROUNDS} 輪仍未通過，請決定下一步")
        opts += [_opt("back_uiux", "退回 UIUX 調整介面"), _opt("back_dev", "退回開發調整功能")]
    return {"question": q, "multi_select": False, "options": opts,
            "context": {"preview_url": s["poc_build"]["preview_url"], "poc_version": s["poc_build"]["version"],
                        "acceptance_verdict": ar["verdict"], "acceptance_round": ar["round"], "escalated": esc,
                        "no_progress": _no_progress_ctx(s) if np_ else None,
                        "trial_notes": trial_notes.for_state(s)}}


def _no_progress_ctx(s: dict) -> dict:
    desc = {c["id"]: c["description"] for c in (s.get("idea_brief") or {}).get("acceptance_criteria", [])}
    own = {r["criterion_id"]: r.get("owner") for r in s["acceptance_report"]["results"] if r["status"] == "fail"}
    return {"rounds": s["no_progress"]["rounds"],
            "criteria": [{"id": i, "description": desc.get(i, ""), "owner": own.get(i)} for i in s["no_progress"]["criteria"]]}


def _apply_trial(s: dict, cp: dict, d: dict) -> None:
    choice = d["option_ids"][0]
    if choice == "accept" and (d.get("text") or "").strip():       # 按「接受」卻寫了補充：不能丟掉，當成調整要求交給分流
        choice = "revise"
        _say(s, "你按了「接受」但也寫了補充，我先把它當成調整要求處理。如果那只是備註、不需要改，請在處理完後再按一次接受（不用寫文字）。")
    s["_trial"] = choice
    if choice == "revise":
        s["user_feedback"] = d["text"]
    if choice in ("back_uiux", "back_dev"):
        s["feedback_for"] = {"issues": [r for r in s["acceptance_report"]["results"] if r["status"] == "fail"],
                             "user_note": d["text"], "keep_passing": _keep_passing(s)}
    if choice != "accept":
        s["round"] = 0
        for k in ("no_progress", "_swapped", "_fix_applied", "_verify_next"):
            s.pop(k, None)
        s["fail_hist"] = []
    log = s.get("feedback_log") or []
    if log and choice != "revise":
        log[-1]["closed"] = True                           # 退回／接受：之後的 Agent 動作不再算進上一則回饋


def deliver(gs: GraphState) -> dict:
    s = copy.deepcopy(gs["s"])
    pid = s["project_id"]
    db.update_project(pid, status="delivered", stage="verify", waiting_for=None)
    events.emit(pid, "delivered", {"preview_url": s["poc_build"]["preview_url"],
                                   "poc_version": s["poc_build"]["version"]})
    return {"s": s}


# ---------------------------------------------------------------- 試用回饋分流
_WHO = {"uiux": "UIUX", "dev": "開發"}


def _after_triage(s: dict) -> None:
    """分流結果：新功能 → 維持原路（pm_mvp 會讀 user_feedback）；修正 → 把使用者原話帶進 feedback_for，跳過選 MVP／選風格。"""
    t = s["feedback_triage"]
    quote = (s.get("user_feedback") or "").strip()
    t["quote"] = quote                                   # 以使用者原話為準，不用模型改寫過的
    items = t.get("items") or []
    fixes = [i for i in items if i.get("kind") == "fix"] or [{"kind": "fix", "targets": t["targets"], "quote": quote,
                                                               "maps_to": None, "summary": t["summary"]}]
    news = [i for i in items if i.get("kind") == "new_feature"]
    caps = _capabilities(t)
    s["_route_triage"] = None
    if t["kind"] == "new_capability":
        _after_capability(s, t, caps, quote)
        return
    if t["kind"] == "fix":
        issues = []
        for it in fixes:
            where = f"（對應：{it['maps_to']}）" if it.get("maps_to") else ""
            for o in it.get("targets") or t["targets"]:
                issues.append({"criterion_id": "USER-FB", "status": "fail", "owner": o,
                               "note": f"{it.get('quote') or quote}{where}"})
        s["feedback_for"] = {"issues": issues, "user_note": quote, "keep_passing": _keep_passing(s)}
        s["user_feedback"] = ""                          # 已經交給修正；避免之後的 pm_mvp 重複讀到
        who = "、".join(_WHO[o] for o in t["targets"])
        text = (f"我判斷這是「修正現有功能」：{t['summary']}。直接交給 {who} 修正，不用重新選 MVP 範圍。"
                "如果你要的其實是新功能，請按「撤回這個決定」重新選擇。")
        if caps:
            text += "另外你提到的「" + "」「".join(str(c.get("quote")) for c in caps) + "」需要 AI 上網查資料，這一輪不處理，修正完成後可以再提出。"
        if news:
            s["pending_new_features"] = [i.get("quote") for i in news]
            text += "另外你提到的「" + "」「".join(str(i.get("quote")) for i in news) + "」屬於新功能，這一輪不會處理，修正完成後可以再提出。"
    else:
        text = f"我判斷這是新功能：{t['summary']}。請在下方重新確認 MVP 範圍。"
    s.setdefault("messages", []).append({"role": "assistant", "agent": "pm", "content": text})
    events.emit(s["project_id"], "feedback_triaged", {"kind": t["kind"], "targets": t["targets"], "summary": t["summary"]})
    _log_feedback(s, quote, t["kind"], t["targets"], t["summary"], items,
                  [i.get("quote") for i in news] if t["kind"] == "fix" else [])
    if t["kind"] == "fix":
        _fix_acs(s, fixes)


def _capabilities(t: dict) -> list[dict]:
    """分流結果裡「POC 本來做不到的能力」：頂層 capabilities，沒有就從 items 找；去掉沒有原話的。"""
    caps = [c for c in (t.get("capabilities") or []) if isinstance(c, dict)] or [i for i in (t.get("items") or []) if isinstance(i, dict) and i.get("kind") == "new_capability"]
    return [c for c in caps if (c.get("quote") or "").strip()]


NO_NET = "POC 執行時不能連網，只能用模擬資料，並清楚標示是模擬的"


def _after_capability(s: dict, t: dict, caps: list[dict], quote: str) -> None:
    """要 AI 上網查資料等回饋：不交給 Dev 硬做（會做出假的「已爬取」）。
    web_lookup → 回 UIUX 在 maps_to 那一頁加 lookup_plan＋ai_lookup 元件，再 lookup → 重新 build；
    其餘（unsupported）→ 照實告訴使用者，回到試用。"""
    web = [c for c in caps if c.get("capability") == "web_lookup"]
    rest = [c for c in caps if c.get("capability") != "web_lookup"]
    if web:
        issues = []
        for c in web:
            where = f"（對應：{c['maps_to']}）" if c.get("maps_to") else ""
            issues.append({"criterion_id": "USER-FB", "status": "fail", "owner": "uiux",
                           "note": f"{c.get('quote')}{where}。使用者要 AI 去網路查資料自動填入；POC 執行時不能連網，請在對應頁面的表單加 ai_lookup 元件，"
                                   "並在 design_spec.lookup_plan 寫要查的名稱（最多 5 個）和 topics（key＝表單欄位名稱）；不要用假資料假裝已爬取"})
        s["feedback_for"] = {"issues": issues, "user_note": quote, "keep_passing": _keep_passing(s)}
        s["user_feedback"] = ""
        s["_route_triage"] = "uiux_revise"
        text = (f"我判斷你要的是「讓 AI 去網路查資料自動填入」：{t['summary']}。{NO_NET}，所以做法是建置前先查好、帶出處放進 POC。"
                "我請 UIUX 加上查資料的按鈕和要查的名稱，再重新建置。")
        if rest:
            text += "另外你提到的「" + "」「".join(str(c.get("quote")) for c in rest) + f"」這一輪做不到：{NO_NET}。"
        _fix_acs(s, [{"quote": c["quote"], "targets": ["uiux"]} for c in web])
    else:
        s["user_feedback"] = ""
        s["_route_triage"] = "gate_trial"
        text = (f"你提到的「{'」「'.join(str(c.get('quote')) for c in rest)}」我做不到：{NO_NET}。"
                "這次不會硬做一個假的，請回到試用，決定接受目前的樣子、或改提別的調整。")
    s.setdefault("messages", []).append({"role": "assistant", "agent": "pm", "content": text})
    events.emit(s["project_id"], "feedback_triaged", {"kind": "new_capability", "targets": ["uiux"] if web else [], "summary": t["summary"]})
    _log_feedback(s, quote, "new_capability", ["uiux"] if web else [], t["summary"], t.get("items") or [], [])
    if not web:
        for e in s.get("feedback_log") or []:
            e["closed"] = True


def _fix_acs(s: dict, fixes: list[dict]) -> None:
    """USER-FB：使用者的修正回饋原文變成一條必查的驗收條件（source=feedback，不呼叫模型）。
    驗收（AI）照條件檢查；feedback_guard 再由程式覆核：修正沒有真的改變程式或設計、或只有宣稱資料來源的說明文字，一律判沒過。"""
    brief = s.get("idea_brief")
    if not brief:
        return
    acs, added = list(brief.get("acceptance_criteria") or []), []
    for it in fixes[:3]:
        quote = (it.get("quote") or "").strip()
        if not quote or any(a.get("source") == "feedback" and a.get("maps_to_feature") == quote[:40] for a in acs):
            continue
        targets = it.get("targets") or s.get("feedback_triage", {}).get("targets") or []
        n = 1 + max([int(re.sub(r"\D", "", a["id"]) or 0) for a in acs] or [0])
        acs.append({"id": f"AC-{n}", "type": "visual" if targets == ["uiux"] else "functional", "maps_to_feature": quote[:40], "source": "feedback",
                    "description": f"使用者回饋要求修正：{quote}。修正後的 POC 要真的看得到或操作得到這個改變；只有說明文字、標籤或假資料不算通過"})
        added.append(f"AC-{n}")
    if added:
        s["idea_brief"] = db.save_artifact(s["project_id"], "idea_brief", {**brief, "acceptance_criteria": acs}, "pm")
        events.emit(s["project_id"], "artifact", {"type": "idea_brief", "version": s["idea_brief"]["version"]})


def _log_feedback(s: dict, quote: str, kind: str, targets: list, summary: str, items: list, deferred: list) -> None:
    """每則使用者回饋留一筆紀錄（試用卡「上次回饋的處理結果」用）：原話、分流結果，之後各 Agent 的動作由 _log_step 補進 steps。"""
    log = s.setdefault("feedback_log", [])
    for e in log:
        e["closed"] = True
    log.append({"n": len(log) + 1, "quote": quote, "kind": kind, "targets": list(targets), "summary": summary,
                "items": [{k: i.get(k) for k in ("kind", "targets", "quote", "maps_to", "summary", "at", "capability")} for i in items],
                "deferred": [d for d in deferred if d], "closed": False,
                "steps": [{"agent": "pm", "what": ("判斷為「修正現有功能」：" if kind == "fix" else "判斷為「新功能」：") + summary
                           if summary else "已分流", "changed": None}]})


def _log_step(s: dict, agent: str, what: str, changed: bool | None) -> None:
    log = s.get("feedback_log") or []
    if log and not log[-1].get("closed"):
        log[-1].setdefault("steps", []).append({"agent": agent, "what": what[:200], "changed": changed})


def _spec_diff(before: list | None, spec: dict | None) -> tuple[bool, str]:
    """設計規格頁面／元件前後差異的白話描述（沒有差異＝UIUX 這次沒有真的改規格）。"""
    after = (spec or {}).get("pages") or []
    b = {p.get("name") or p.get("route"): p for p in before or []}
    a = {p.get("name") or p.get("route"): p for p in after}
    parts = []
    if set(a) - set(b):
        parts.append("新增頁面：" + "、".join(sorted(map(str, set(a) - set(b)))))
    if set(b) - set(a):
        parts.append("移除頁面：" + "、".join(sorted(map(str, set(b) - set(a)))))
    chg = [str(n) for n in a if n in b and json.dumps(a[n], sort_keys=True, ensure_ascii=False) != json.dumps(b[n], sort_keys=True, ensure_ascii=False)]
    if chg:
        parts.append("調整頁面：" + "、".join(chg[:6]))
    return bool(parts), "；".join(parts)


def _changed_page_keys(before: list | None, spec: dict | None) -> set[str]:
    def key(p): return p.get("name") or p.get("route")
    b = {key(p): p for p in before or []}
    out: set[str] = set()
    for p in (spec or {}).get("pages") or []:
        k = key(p)
        if k not in b or json.dumps(p, sort_keys=True, ensure_ascii=False) != json.dumps(b[k], sort_keys=True, ensure_ascii=False):
            out |= {str(x) for x in (p.get("name"), p.get("route")) if x}
    return out


def _spec_hash(spec: dict | None) -> str:
    """設計規格的內容指紋（不含版本、時間、蓋章、warnings）：UIUX 修訂後規格實際沒變就不重產 POC。"""
    import hashlib
    d = {k: v for k, v in (spec or {}).items() if k not in ("project_id", "version", "created_by", "created_at", "warnings")}
    return hashlib.sha1(json.dumps(d, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()


def _pre_rebuild(s: dict) -> None:
    """整份重新 build 前：一定把上一版交給 Dev B（沿用之前修好的部分）。state["rebuild_from"]＝{version, source_path, preview_url}，
    state["keep_passing"]＝上一輪已通過的驗收條件（不要退步）。"""
    pb = s.get("poc_build") or {}
    if pb:
        s["rebuild_from"] = {"version": pb.get("version"), "source_path": pb.get("source_path"), "preview_url": pb.get("preview_url")}
    s["keep_passing"] = _keep_passing(s)


def _pre_spec(s: dict) -> None:
    s["_spec_hash_before"] = _spec_hash(s.get("design_spec"))
    s["_pages_before"] = _page_sig(s.get("design_spec"))
    s["_pages_full_before"] = copy.deepcopy((s.get("design_spec") or {}).get("pages") or [])
    s["_plan_before"] = lookup.plan_of(s.get("design_spec"))


def _post_uiux(s: dict) -> None:
    before = s.pop("_pages_full_before", None)
    changed, text = _spec_diff(before, s.get("design_spec"))
    task = s.get("task")
    plan_before = s.pop("_plan_before", None)
    hash_before = s.pop("_spec_hash_before", None)
    s["_spec_same"] = task == "revise" and hash_before is not None and hash_before == _spec_hash(s.get("design_spec"))
    if task == "revise":
        plan_now = lookup.plan_of(s.get("design_spec"))
        s["_need_lookup"] = bool(plan_now) and plan_now != plan_before
        log = s.get("feedback_log") or []
        if log and not log[-1].get("closed"):                      # 這次 UIUX 真的動到的頁面（名稱與 route），用來檢查「使用者指定的頁面有沒有被改」
            log[-1].setdefault("changed_pages", [])
            log[-1]["changed_pages"] = sorted(set(log[-1]["changed_pages"]) | _changed_page_keys(before, s.get("design_spec")))
        _log_step(s, "uiux", ("調整了設計規格：" + text) if changed else "檢視後沒有修改設計規格（頁面與元件都沒有變）", changed)
        if changed:
            s["_fix_applied"] = True
        elif s["_spec_same"] and s.get("feedback_for"):     # 規格實際沒變：問題不在設計，交給 Dev 在現有程式上修（不整份重產）
            note = "（設計規格這輪檢視後沒有需要修改，請從程式這邊修）"
            s["feedback_for"] = {**s["feedback_for"], "issues": [{**i, "owner": "dev", "note": (i.get("note") or "") + note} for i in s["feedback_for"].get("issues") or []]}
    else:
        _log_step(s, "uiux", ("產生設計規格：" + text) if changed else "重新確認設計規格", changed)


def _post_dev(s: dict) -> None:
    pb = s.get("poc_build") or {}
    s.pop("_need_lookup", None)
    s.pop("rebuild_from", None)
    if s.get("task") == "build":
        _log_step(s, "dev", "依最新設計規格重新建置 POC（v%s）" % pb.get("version"), True)
        s["_fix_applied"] = True
        return
    meta = {}
    try:                                                  # 真 dev 的修改紀錄在版本目錄的 poc_meta.json（交接物 schema 不收這些欄位）
        meta = json.loads((Path(pb.get("source_path") or "/nonexistent") / "poc_meta.json").read_text("utf-8"))
    except (OSError, ValueError):
        pass
    files = meta.get("fix_patch_files") or []
    summary = (meta.get("fix_summary") or "").strip()
    applied = bool(files)
    _log_step(s, "dev", (summary or f"修改了 {len(files)} 個檔案") if applied else "修正沒有套用到程式（沒有檔案被修改）" + (f"：{summary}" if summary else ""), applied)
    if applied:
        s["_fix_applied"] = True


def triage_feedback(gs: GraphState) -> dict:
    """分類失敗／逾時／預算 → 不卡住，退回原本的行為（走選 MVP）；失敗的任務紀錄仍保留供查。"""
    inner = agent_node("pm_triage", "verify", [], task="triage", post=_after_triage)
    try:
        return inner(gs)
    except Exception as e:  # noqa: BLE001
        s = copy.deepcopy(gs["s"])
        quote = (s.get("user_feedback") or "").strip()
        s["feedback_triage"] = {"kind": "new_feature", "targets": [], "quote": quote, "fallback": True,
                                "summary": f"自動判斷沒有成功（{type(e).__name__}）"}
        text = "我沒辦法自動判斷你的回饋是修正還是新功能，先依原流程回到 MVP 範圍確認，你可以在那裡一併調整。"
        s.setdefault("messages", []).append({"role": "assistant", "agent": "pm", "content": text})
        _log_feedback(s, quote, "new_feature", [], s["feedback_triage"]["summary"], [], [])
        rec = db.add_message(s["project_id"], "assistant", text, "pm", None)
        events.emit(s["project_id"], "message", rec)
        events.emit(s["project_id"], "feedback_triaged", {"kind": "new_feature", "targets": [], "fallback": True,
                                                          "error": str(e)[:200]})
        return {"s": s}


def _page_sig(spec: dict | None) -> list:
    return sorted((p.get("route") or p.get("name") or "") for p in (spec or {}).get("pages", []))


def _before_revise(s: dict) -> None:
    _pre_spec(s)


# ---------------------------------------------------------------- 路由
def route_clarify(gs: GraphState) -> str:
    return "wait_message" if gs["s"].get("awaiting_user") else "gate_brief"


def route_brief(gs: GraphState) -> str:
    return "pm_clarify" if gs["s"].get("_brief_revise") else "research"


def _after_pain(s: dict) -> str:
    return "persona_debate" if validation.validation_on(s) else "pm_mvp"


def route_after_finalize(gs: GraphState) -> str:
    """設計定稿後：spec 有 lookup_plan 才查資料（關閉與否由 registry 決定：關掉也會留一筆 status=off，元件才能照實說）。"""
    return "lookup" if lookup.has_plan(gs["s"]) else "dev_build"


def route_research(gs: GraphState) -> str:
    s = gs["s"]
    return "gate_pain" if pain_gate_on(s) and pain_cards(s) else _after_pain(s)


def route_pain(gs: GraphState) -> str:
    return _after_pain(gs["s"])


def route_verify(gs: GraphState) -> str:
    s = gs["s"]
    ar = s["acceptance_report"]
    if s.get("_verify_next"):
        return s["_verify_next"]
    if ar["verdict"] == "fail" and s.get("round", 0) < MAX_ROUNDS:
        owners = {r.get("owner") for r in ar["results"] if r["status"] == "fail"}
        return "uiux_revise" if "uiux" in owners else "dev_fix"
    return "gate_trial"


def route_trial(gs: GraphState) -> str:
    return {"accept": "deliver", "revise": "triage_feedback", "back_uiux": "uiux_revise",
            "back_dev": "dev_fix"}[gs["s"]["_trial"]]


def route_triage(gs: GraphState) -> str:
    t = gs["s"]["feedback_triage"]
    if t["kind"] == "new_capability":
        return gs["s"].get("_route_triage") or "gate_trial"
    if t["kind"] != "fix":
        return "pm_mvp"
    return "uiux_revise" if "uiux" in t["targets"] else "dev_fix"


def route_revise(gs: GraphState) -> str:
    """UIUX 改完規格後：頁面結構（頁面數／路由）變了 → 依新規格重新 build（patch 補不出整頁）；沒變 → 在現有程式上 patch fix。"""
    s = gs["s"]
    if s.get("_need_lookup"):                       # 這次 UIUX 新加或改了查資料計畫：先查資料，再整個重新 build
        return "lookup"
    if s.get("_spec_same"):                         # 規格內容沒變（hash 相同）：不重產，直接在現有程式上修
        return "dev_fix"
    return "dev_fix" if _page_sig(s["design_spec"]) == s.get("_pages_before", _page_sig(s["design_spec"])) else "dev_rebuild"


def route_after_lookup(gs: GraphState) -> str:
    return "dev_rebuild" if gs["s"].get("_need_lookup") else "dev_build"


# ---------------------------------------------------------------- 組圖
def build_graph(checkpointer):
    g = StateGraph(GraphState)
    g.add_node("pm_clarify", agent_node("pm_clarify", "clarify", ["idea_brief"]))
    g.add_node("wait_message", wait_message)
    g.add_node("gate_brief", gate_node("confirm_brief", "clarify", _build_brief, _apply_brief))
    g.add_node("research", agent_node("research", "research", ["research_report"]))
    g.add_node("gate_pain", gate_node("select_pain", "research", _build_pain, _apply_pain))
    g.add_node("persona_debate", agent_node("persona_debate", "research", ["persona_debate"]))
    g.add_node("gate_debate", gate_node("debate_decide", "research", _build_debate, _apply_debate))
    g.add_node("gap_analysis", agent_node("gap_analysis", "research", ["gap_questionnaire"]))
    g.add_node("gate_expert", gate_node("expert_decide", "research", _build_expert, _apply_expert))
    g.add_node("gate_evidence", gate_node("evidence", "research", _build_evidence, _apply_evidence))
    g.add_node("pm_mvp", agent_node("pm_mvp", "research", []))
    g.add_node("gate_mvp", gate_node("select_mvp", "research", _build_mvp, _apply_mvp))
    g.add_node("uiux_design", agent_node("uiux", "design", ["design_spec"], task="design", pre=_pre_spec, post=_post_uiux))
    g.add_node("gate_style", gate_node("select_style", "design", _build_style, _apply_style))
    g.add_node("uiux_finalize", agent_node("uiux", "design", ["design_spec"], task="finalize", pre=_pre_spec, post=_post_uiux))
    g.add_node("lookup", agent_node("lookup", "design", ["lookup_data"]))
    g.add_node("dev_build", agent_node("dev", "develop", ["poc_build"], task="build", post=_post_dev))
    g.add_node("verify", agent_node("verify", "verify", ["acceptance_report"], post=_after_verify, pre=_before_verify))
    g.add_node("uiux_revise", agent_node("uiux", "design", ["design_spec"], task="revise", pre=_before_revise, post=_post_uiux))
    g.add_node("dev_rebuild", agent_node("dev", "develop", ["poc_build"], task="build", pre=_pre_rebuild, post=_post_dev))
    g.add_node("triage_feedback", triage_feedback)
    g.add_node("dev_fix", agent_node("dev", "develop", ["poc_build"], task="fix", post=_post_dev))
    g.add_node("gate_trial", gate_node("trial", "verify", _build_trial, _apply_trial))
    g.add_node("deliver", deliver)

    g.add_edge(START, "pm_clarify")
    g.add_conditional_edges("pm_clarify", route_clarify, ["wait_message", "gate_brief"])
    g.add_edge("wait_message", "pm_clarify")
    g.add_conditional_edges("gate_brief", route_brief, ["pm_clarify", "research"])
    g.add_conditional_edges("research", route_research, ["gate_pain", "persona_debate", "pm_mvp"])
    g.add_conditional_edges("gate_pain", route_pain, ["persona_debate", "pm_mvp"])
    g.add_conditional_edges("persona_debate", route_after_persona, ["gate_debate", "pm_mvp"])
    g.add_conditional_edges("gate_debate", route_after_debate, ["gap_analysis", "pm_mvp"])
    g.add_edge("gap_analysis", "gate_expert")
    g.add_conditional_edges("gate_expert", route_after_expert, ["gate_evidence", "pm_mvp"])
    g.add_edge("gate_evidence", "pm_mvp")
    g.add_edge("pm_mvp", "gate_mvp")
    g.add_edge("gate_mvp", "uiux_design")
    g.add_edge("uiux_design", "gate_style")
    g.add_edge("gate_style", "uiux_finalize")
    g.add_conditional_edges("uiux_finalize", route_after_finalize, ["lookup", "dev_build"])
    g.add_conditional_edges("lookup", route_after_lookup, ["dev_build", "dev_rebuild"])
    g.add_edge("dev_build", "verify")
    g.add_conditional_edges("verify", route_verify, ["uiux_revise", "dev_fix", "gate_trial"])
    g.add_conditional_edges("uiux_revise", route_revise, ["dev_fix", "dev_rebuild", "lookup"])
    g.add_edge("dev_rebuild", "verify")
    g.add_edge("dev_fix", "verify")
    g.add_conditional_edges("gate_trial", route_trial, ["deliver", "triage_feedback", "uiux_revise", "dev_fix"])
    g.add_conditional_edges("triage_feedback", route_triage, ["pm_mvp", "uiux_revise", "dev_fix", "gate_trial"])
    g.add_edge("deliver", END)
    return g.compile(checkpointer=checkpointer)
