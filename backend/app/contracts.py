"""Agent 產出的資料守門員：不合格 → 節點 failed（可 retry），髒資料不會進 DB 或流向下游。
先過 Pydantic（shared/schemas），再過跨欄位的語意檢查。收集所有問題一次回報。"""
from __future__ import annotations

from pydantic import ValidationError

from shared.schemas import ARTIFACT_MODELS, ChatQuestion


class ContractError(ValueError):
    def __init__(self, node: str, problems: list[str]):
        self.node, self.problems = node, problems
        super().__init__(f"{node} 產出不合格（{len(problems)} 項）：" + "；".join(problems[:10]))


def _pyd(key: str, data, problems: list[str]) -> dict | None:
    try:
        d = {k: v for k, v in data.items() if k != "created_at"}
        return ARTIFACT_MODELS[key](**d).model_dump(mode="json")
    except ValidationError as e:
        for err in e.errors()[:8]:
            problems.append(f"{key}.{'.'.join(str(x) for x in err['loc'])}: {err['msg']}")
    except TypeError as e:
        problems.append(f"{key}: {e}")
    return None


def _dups(ids: list[str]) -> list[str]:
    return sorted({i for i in ids if ids.count(i) > 1})


def validate(key: str, task: str | None, s: dict, outputs: list[str], prev_round: int) -> dict[str, dict]:
    """回傳 {artifact_type: 驗證後 dict}；有問題 raise ContractError。"""
    problems: list[str] = []
    ok: dict[str, dict] = {}

    if key == "pm_clarify" and s.get("awaiting_user"):
        qs = (s.get("pm") or {}).get("pending_questions") or []
        if not qs:
            problems.append("awaiting_user=True 但 pm.pending_questions 是空的")
        if len(qs) > 3:
            problems.append(f"pm.pending_questions 一輪最多 3 題（收到 {len(qs)}）")
        for i, q in enumerate(qs):
            try:
                ChatQuestion(**q)
            except (ValidationError, TypeError) as e:
                problems.append(f"pm.pending_questions[{i}]: {str(e).splitlines()[0]}")
        if _dups([q.get("id") for q in qs if isinstance(q, dict)]):
            problems.append("pm.pending_questions id 重複")
        outputs = []
    for k in outputs:
        if not s.get(k):
            problems.append(f"缺少 {k}")
            continue
        v = _pyd(k, s[k], problems)
        if v is not None:
            ok[k] = v

    if key == "pm_clarify" and "idea_brief" in ok:
        ac = ok["idea_brief"]["acceptance_criteria"]
        if not ac:
            problems.append("idea_brief.acceptance_criteria 不可為空（驗收要照它驗）")
        if _dups([a["id"] for a in ac]):
            problems.append(f"acceptance_criteria id 重複：{_dups([a['id'] for a in ac])}")
        if not ok["idea_brief"]["must_have"]:
            problems.append("idea_brief.must_have 不可為空")
    elif key == "pm_mvp":
        c = s.get("mvp_candidates")
        if not isinstance(c, list) or not c or not all(isinstance(x, dict) and x.get("id") and x.get("title") for x in c):
            problems.append("mvp_candidates 必須是非空的 [{id,title,description}]")
        elif _dups([x["id"] for x in c]):
            problems.append("mvp_candidates id 重複")
    elif key == "pm_triage":
        t = s.get("feedback_triage")
        if not isinstance(t, dict):
            problems.append("缺少 feedback_triage（dict）")
        else:
            if t.get("kind") not in ("fix", "new_feature"):
                problems.append("feedback_triage.kind 必須是 fix｜new_feature")
            tg = t.get("targets") or []
            if t.get("kind") == "fix" and (not tg or not set(tg) <= {"uiux", "dev"}):
                problems.append("kind=fix 時 feedback_triage.targets 必須是 ['uiux','dev'] 的非空子集")
            if not str(t.get("summary") or "").strip():
                problems.append("feedback_triage.summary 不可為空（要告訴使用者判斷理由）")
            for i, it in enumerate(t.get("items") or []):       # 選填：一則回饋拆成多項
                if not isinstance(it, dict) or it.get("kind") not in ("fix", "new_feature"):
                    problems.append(f"feedback_triage.items[{i}].kind 必須是 fix｜new_feature")
                elif it["kind"] == "fix" and (not it.get("targets") or not set(it["targets"]) <= {"uiux", "dev"}):
                    problems.append(f"feedback_triage.items[{i}] kind=fix 時 targets 必須是 ['uiux','dev'] 的非空子集")
            if t.get("kind") == "fix" and t.get("items") and not any(i.get("kind") == "fix" for i in t["items"]):
                problems.append("kind=fix 但 items 裡沒有任何 fix 項目")
    elif key == "research" and "research_report" in ok:
        r = ok["research_report"]
        if len(r["competitors"]) < 3:
            problems.append(f"research_report.competitors 至少 3 家（收到 {len(r['competitors'])}）")
        if not r["pain_points"]:
            problems.append("research_report.pain_points 不可為空")
        if not r["mvp_suggestions"]:
            problems.append("research_report.mvp_suggestions 不可為空（把關 2 靠它出選項）")
        elif _dups([m["id"] for m in r["mvp_suggestions"]]):
            problems.append("mvp_suggestions id 重複")
        for i, p in enumerate(r["pain_points"]):
            if not p["evidence"]:
                problems.append(f"pain_points[{i}] 沒有 evidence（無來源要標 AI推測）")
    elif key == "uiux" and "design_spec" in ok:
        d = ok["design_spec"]
        if not d["pages"]:
            problems.append("design_spec.pages 不可為空")
        if task == "design":
            if not d["style_options"]:
                problems.append("design_spec.style_options 不可為空（把關 3 靠它出選項）")
            elif _dups([o["id"] for o in d["style_options"]]):
                problems.append("style_options id 重複")
        else:
            if not d["chosen_style"]:
                problems.append(f"task={task} 時 design_spec.chosen_style 必須填入（state.chosen_style）")
    elif key == "dev" and "poc_build" in ok:
        if not ok["poc_build"]["preview_url"].strip():
            problems.append("poc_build.preview_url 不可為空")
    elif key == "verify" and "acceptance_report" in ok:
        a = ok["acceptance_report"]
        crit = {c["id"] for c in (s.get("idea_brief") or {}).get("acceptance_criteria", [])}
        got = [r["criterion_id"] for r in a["results"] if not r["criterion_id"].startswith("SMOKE-")]   # SMOKE-n＝功能巡檢條目，不在需求書的驗收條件裡
        if crit - set(got):
            problems.append(f"acceptance_report 漏掉驗收條件：{sorted(crit - set(got))}")
        if set(got) - crit:
            problems.append(f"acceptance_report 含不存在的條件：{sorted(set(got) - crit)}")
        for r in a["results"]:
            if r["status"] == "fail" and not r["owner"]:
                problems.append(f"{r['criterion_id']} fail 必須標 owner（uiux|dev）")
        st = {r["status"] for r in a["results"]}
        expect = "fail" if "fail" in st else "unknown" if "unknown" in st else "pass"
        if a["verdict"] != expect:
            problems.append(f"verdict={a['verdict']} 與 results 不一致（應為 {expect}）")
        if a["round"] != prev_round + 1:
            problems.append(f"acceptance_report.round 應為 {prev_round + 1}（收到 {a['round']}）")
        pv = (s.get("poc_build") or {}).get("version")
        if pv is not None and a["poc_version"] != pv:
            problems.append(f"acceptance_report.poc_version={a['poc_version']} 與目前 POC 版本 {pv} 不符")
    if problems:
        raise ContractError(key if not task else f"{key}:{task}", problems)
    return ok
