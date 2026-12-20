"""LangGraph 調度圖：5 階段、4 個把關點、驗收退回分支（最多 3 輪）。

圖狀態只有一個 channel `s`（整份 ProjectState dict），Agent 可自由新增 key 不會被丟掉。
節點在 interrupt 恢復後會「從頭重跑」，所以 interrupt 之前不可有非冪等副作用。
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from shared.schemas import CheckpointDecision

from . import budget, contracts, db, events, faults, files, runner, trial_notes, usage
from .registry import AGENT_NAME, get_agent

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


def _questions_message(s: dict, agent: str) -> None:
    qs = s.get("pm", {}).get("pending_questions") or []
    if not (s.get("awaiting_user") and qs):
        return
    text = "\n".join(f"{i}. {q['text']}" + (f"（{ ' / '.join(q['options']) }）" if q.get("options") else "")
                     for i, q in enumerate(qs, 1))
    m = {"role": "assistant", "agent": agent, "content": text, "meta": {"questions": qs}}
    s.setdefault("messages", []).append(m)
    rec = db.add_message(s["project_id"], "assistant", text, agent, {"questions": qs})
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
        fn, is_real = get_agent(key)
        tid = db.start_task(pid, agent, label, stage, s.get("round", 0))
        usage.set_context(pid, agent, tid)
        events.emit(pid, "agent_started", {"agent": agent, "task": label, "real": is_real})
        n_msgs = len(s.get("messages", []))
        prev_round = s.get("round", 0)
        kind = "exception"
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
            elif getattr(e, "error_kind", None) in ("quota", "rate_limit", "unavailable"):     # llm.py 的 QuotaExceeded／RateLimited／服務端過載(503)
                kind = e.error_kind
            elif re.search(r"RateLimit|429|RESOURCE_EXHAUSTED|quota|Too Many Requests", f"{type(e).__name__} {e}", re.I):
                kind = "quota" if re.search(r"per.?day|daily", str(e), re.I) else "rate_limit"
            elif isinstance(e, budget.BudgetExceeded) or type(e).__name__ == "BudgetExceeded":   # 含 llm.py 的同名例外
                kind = "budget"
                if not isinstance(e, budget.BudgetExceeded):
                    events.emit(pid, "budget_exceeded", budget.status(pid))
            db.finish_task(tid, str(e), kind)
            events.emit(pid, "agent_failed", {"agent": agent, "task": label, "kind": kind, "error": str(e),
                                              "problems": getattr(e, "problems", None), "retryable": True})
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


def _after_verify(s: dict) -> None:
    ar = s["acceptance_report"]
    s["round"] = ar.get("round", s.get("round", 0) + 1)
    fails = [r for r in ar["results"] if r["status"] == "fail"]
    s["feedback_for"] = {"issues": fails, "keep_passing": _keep_passing(s)}
    db.update_project(s["project_id"], round=s["round"])
    _decide_after_verify(s, ar, fails)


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
    if not fails or ar["verdict"] != "fail":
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
    s.setdefault("messages", []).append({"role": "user", "content": val["content"]})
    qs = s.get("pm", {}).get("pending_questions") or []
    answers = val.get("answers") or ({qs[0]["id"]: val["content"]} if len(qs) == 1 else {"free_text": val["content"]})
    s.setdefault("pm", {})["answers"] = answers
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
        if decision["text"]:
            s.setdefault("messages", []).append({"role": "user", "content": decision["text"]})
        apply(s, cp, decision)
        return {"s": s}
    return node


def _opt(id_: str, label: str, desc: str = "", recommended: bool = False,
         reason: str | None = None, preview: dict | None = None) -> dict:
    return {"id": id_, "label": label, "description": desc, "recommended": bool(recommended),
            "recommend_reason": reason, "preview": preview}


def _build_brief(s: dict) -> dict:
    b = s["idea_brief"]
    return {"question": f"請確認需求摘要與驗收條件：「{b['title']}」", "multi_select": False,
            "options": [_opt("approve", "確認，開始研究", recommended=True, reason="需求與驗收條件已整理完成"), _opt("revise", "需要修改（請寫明修改處）")],
            "context": {"artifact": "idea_brief", "version": b["version"]}}


def _apply_brief(s: dict, cp: dict, d: dict) -> None:
    if d["option_ids"] == ["revise"]:
        s["pm"] = {**s.get("pm", {}), "answers": {"feedback": d["text"]}}
        s["user_feedback"] = d["text"]
        s["awaiting_user"] = False
        s["_brief_revise"] = True
    else:
        s["_brief_revise"] = False


def _build_mvp(s: dict) -> dict:
    return {"question": "請勾選這次 POC 要做的 MVP 功能範圍（可多選）", "multi_select": True,
            "options": [_opt(c["id"], c["title"], c.get("description", ""), c.get("recommended", False),
                      c.get("recommend_reason")) for c in s.get("mvp_candidates", [])],
            "context": {"artifact": "research_report"}}


def _apply_mvp(s: dict, cp: dict, d: dict) -> None:
    ids = set(d["option_ids"])
    s["selected_mvp"] = [c for c in s.get("mvp_candidates", []) if c["id"] in ids]


def _build_style(s: dict) -> dict:
    return {"question": "請選定介面風格", "multi_select": False, "allow_text": False,
            "options": [_opt(o["id"], o["name"], o.get("rationale", ""), o.get("recommended", False),
                        o.get("rationale") if o.get("recommended") else None, o.get("tokens") or None)
                        for o in s["design_spec"]["style_options"]],
            "context": {"artifact": "design_spec", "version": s["design_spec"]["version"]}}


def _apply_style(s: dict, cp: dict, d: dict) -> None:
    s["chosen_style"] = next(o for o in s["design_spec"]["style_options"] if o["id"] == d["option_ids"][0])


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
        if news:
            s["pending_new_features"] = [i.get("quote") for i in news]
            text += "另外你提到的「" + "」「".join(str(i.get("quote")) for i in news) + "」屬於新功能，這一輪不會處理，修正完成後可以再提出。"
    else:
        text = f"我判斷這是新功能：{t['summary']}。請在下方重新確認 MVP 範圍。"
    s.setdefault("messages", []).append({"role": "assistant", "agent": "pm", "content": text})
    events.emit(s["project_id"], "feedback_triaged", {"kind": t["kind"], "targets": t["targets"], "summary": t["summary"]})
    _log_feedback(s, quote, t["kind"], t["targets"], t["summary"], items,
                  [i.get("quote") for i in news] if t["kind"] == "fix" else [])


def _log_feedback(s: dict, quote: str, kind: str, targets: list, summary: str, items: list, deferred: list) -> None:
    """每則使用者回饋留一筆紀錄（試用卡「上次回饋的處理結果」用）：原話、分流結果，之後各 Agent 的動作由 _log_step 補進 steps。"""
    log = s.setdefault("feedback_log", [])
    for e in log:
        e["closed"] = True
    log.append({"n": len(log) + 1, "quote": quote, "kind": kind, "targets": list(targets), "summary": summary,
                "items": [{k: i.get(k) for k in ("kind", "targets", "quote", "maps_to", "summary")} for i in items],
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


def _pre_spec(s: dict) -> None:
    s["_pages_before"] = _page_sig(s.get("design_spec"))
    s["_pages_full_before"] = copy.deepcopy((s.get("design_spec") or {}).get("pages") or [])


def _post_uiux(s: dict) -> None:
    changed, text = _spec_diff(s.pop("_pages_full_before", None), s.get("design_spec"))
    task = s.get("task")
    if task == "revise":
        _log_step(s, "uiux", ("調整了設計規格：" + text) if changed else "檢視後沒有修改設計規格（頁面與元件都沒有變）", changed)
        if changed:
            s["_fix_applied"] = True
    else:
        _log_step(s, "uiux", ("產生設計規格：" + text) if changed else "重新確認設計規格", changed)


def _post_dev(s: dict) -> None:
    pb = s.get("poc_build") or {}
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
    if t["kind"] != "fix":
        return "pm_mvp"
    return "uiux_revise" if "uiux" in t["targets"] else "dev_fix"


def route_revise(gs: GraphState) -> str:
    """UIUX 改完規格後：頁面結構（頁面數／路由）變了 → 依新規格重新 build（patch 補不出整頁）；沒變 → 在現有程式上 patch fix。"""
    s = gs["s"]
    return "dev_fix" if _page_sig(s["design_spec"]) == s.get("_pages_before", _page_sig(s["design_spec"])) else "dev_rebuild"


# ---------------------------------------------------------------- 組圖
def build_graph(checkpointer):
    g = StateGraph(GraphState)
    g.add_node("pm_clarify", agent_node("pm_clarify", "clarify", ["idea_brief"]))
    g.add_node("wait_message", wait_message)
    g.add_node("gate_brief", gate_node("confirm_brief", "clarify", _build_brief, _apply_brief))
    g.add_node("research", agent_node("research", "research", ["research_report"]))
    g.add_node("pm_mvp", agent_node("pm_mvp", "research", []))
    g.add_node("gate_mvp", gate_node("select_mvp", "research", _build_mvp, _apply_mvp))
    g.add_node("uiux_design", agent_node("uiux", "design", ["design_spec"], task="design", pre=_pre_spec, post=_post_uiux))
    g.add_node("gate_style", gate_node("select_style", "design", _build_style, _apply_style))
    g.add_node("uiux_finalize", agent_node("uiux", "design", ["design_spec"], task="finalize", pre=_pre_spec, post=_post_uiux))
    g.add_node("dev_build", agent_node("dev", "develop", ["poc_build"], task="build", post=_post_dev))
    g.add_node("verify", agent_node("verify", "verify", ["acceptance_report"], post=_after_verify, pre=_before_verify))
    g.add_node("uiux_revise", agent_node("uiux", "design", ["design_spec"], task="revise", pre=_before_revise, post=_post_uiux))
    g.add_node("dev_rebuild", agent_node("dev", "develop", ["poc_build"], task="build", post=_post_dev))
    g.add_node("triage_feedback", triage_feedback)
    g.add_node("dev_fix", agent_node("dev", "develop", ["poc_build"], task="fix", post=_post_dev))
    g.add_node("gate_trial", gate_node("trial", "verify", _build_trial, _apply_trial))
    g.add_node("deliver", deliver)

    g.add_edge(START, "pm_clarify")
    g.add_conditional_edges("pm_clarify", route_clarify, ["wait_message", "gate_brief"])
    g.add_edge("wait_message", "pm_clarify")
    g.add_conditional_edges("gate_brief", route_brief, ["pm_clarify", "research"])
    g.add_edge("research", "pm_mvp")
    g.add_edge("pm_mvp", "gate_mvp")
    g.add_edge("gate_mvp", "uiux_design")
    g.add_edge("uiux_design", "gate_style")
    g.add_edge("gate_style", "uiux_finalize")
    g.add_edge("uiux_finalize", "dev_build")
    g.add_edge("dev_build", "verify")
    g.add_conditional_edges("verify", route_verify, ["uiux_revise", "dev_fix", "gate_trial"])
    g.add_conditional_edges("uiux_revise", route_revise, ["dev_fix", "dev_rebuild"])
    g.add_edge("dev_rebuild", "verify")
    g.add_edge("dev_fix", "verify")
    g.add_conditional_edges("gate_trial", route_trial, ["deliver", "triage_feedback", "uiux_revise", "dev_fix"])
    g.add_conditional_edges("triage_feedback", route_triage, ["pm_mvp", "uiux_revise", "dev_fix"])
    g.add_edge("deliver", END)
    return g.compile(checkpointer=checkpointer)
