"""Agent 產出的資料守門員：不合格 → 節點 failed（可 retry），髒資料不會進 DB 或流向下游。
先過 Pydantic（shared/schemas），再過跨欄位的語意檢查。收集所有問題一次回報。"""
from __future__ import annotations

from pydantic import ValidationError

from shared.schemas import ARTIFACT_MODELS, ChatQuestion

from . import feedback_guard, lookup, validation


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


def degrade_research(s: dict) -> None:
    """研究輸出不夠時降級交出、不讓專案失敗（PM 12/21 核准）：競品不足 3 家 → warnings 照實寫（0 家也交出，不編競品）；
    MVP 建議是空的 → 由需求書必要功能組成（source=brief_features）並帶 warnings。
    連需求書的必要功能都沒有才維持失敗（後面的檢查擋）。Agent 已經自己寫了同類警告就不重複寫。"""
    r = s.get("research_report")
    if not isinstance(r, dict):
        return
    w = [x for x in (r.get("warnings") or []) if isinstance(x, str)]
    comps = r.get("competitors")
    n = len(comps) if isinstance(comps, list) else 0
    if n < 3 and not any("競品" in x or "可比較" in x for x in w):
        w.append("這次沒有找到競品" if n == 0 else f"這次只找到 {n} 家競品（目標 3 家以上），競品比較可能不完整")
    if not r.get("mvp_suggestions"):
        feats = [f.strip() for f in ((s.get("idea_brief") or {}).get("must_have") or []) if isinstance(f, str) and f.strip()]
        if feats:
            r["mvp_suggestions"] = [{"id": f"mvp-{i}", "title": f, "rationale": "研究沒有產出 MVP 建議，這是需求書列的必要功能", "priority": "must",
                                     "pain_refs": [], "source": "brief_features"} for i, f in enumerate(feats[:8], 1)]
            if not any("MVP" in x for x in w):
                w.append("研究沒有產出 MVP 建議，這裡改用需求書的必要功能當選項")
    raw = r.get("differentiators")
    diffs = [d for d in raw if isinstance(d, dict) and str(d.get("feature") or "").strip()] if isinstance(raw, list) else []
    for i, d in enumerate(diffs, 1):
        d["id"] = str(d.get("id") or "").strip() or f"diff-{i}"
        if not d.get("evidence"):
            d["evidence"] = []
            d["unsupported"] = True                                       # 沒有佐證就照實標，不補 AI 推測冒充
    r["differentiators"] = diffs
    if not diffs and not any("差異化" in x for x in w):
        w.append("這次沒有整理出差異化重點，只能列出各家現有做法的優缺點")
    ids = {d["id"] for d in diffs}
    for m in r.get("mvp_suggestions") or []:
        if isinstance(m, dict):
            ref = m.get("differentiator_ref")
            if ref and ref not in ids:
                m["differentiator_ref"] = None                           # 指到不存在的差異化重點：不留壞的指向
                if m.get("source") == "differentiator":
                    m["source"] = "research"
            elif ref and not m.get("source"):
                m["source"] = "differentiator"
    r["warnings"] = list(dict.fromkeys(w))


_NO_PAIN_NOTE = "研究沒有找到佐證，以下是需求摘要裡的痛點（未經研究驗證）"


def _w(d: dict, key: str, msg: str) -> None:
    d[key] = list(dict.fromkeys([*(x for x in (d.get(key) or []) if isinstance(x, str)), msg]))


def degrade(key: str, task: str | None, s: dict, prev_round: int) -> None:
    """各節點輸出不夠時，照實降級（標明來源、寫 warnings），不編造內容；降級後仍不可用的才交給後面的檢查報失敗。"""
    b = s.get("idea_brief") if isinstance(s.get("idea_brief"), dict) else None
    if key == "pm_clarify":
        pm = s.get("pm") if isinstance(s.get("pm"), dict) else {}
        if s.get("awaiting_user") and isinstance(pm.get("pending_questions"), list):
            qs = pm["pending_questions"]
            if len(qs) > 3:
                pm["pending_questions"] = qs[:3]                          # 一輪最多 3 題：多的截掉，下一輪再問
            elif not qs:
                s["awaiting_user"] = False                                # 沒有問題要問＝往下走（沒有需求書時後面會報「缺少 idea_brief」）
        if b and not b.get("must_have"):
            seed = str(b.get("one_liner") or b.get("title") or "").strip()
            if seed:                                                      # 一句話描述是使用者說的；把它當唯一的必要功能，標 AI 補的
                b["must_have"] = [seed]
                b.setdefault("ai_items", {})["must_have"] = [seed]
                b.setdefault("field_sources", {})["must_have"] = "ai_guess"
                _w(b, "quality_warnings", "必要功能是空的，暫用一句話描述當唯一必要功能，請確認或補充")
    elif key == "research":
        r = s.get("research_report")
        if isinstance(r, dict):
            degrade_research(s)
            pains = r.get("pain_points")
            if not pains and b:
                bp = [str(x).strip() for x in (b.get("pain_points") or []) if str(x).strip()]
                if bp:
                    r["pain_points"] = [{"summary": x, "frequency": 1, "evidence": [], "unsupported": True} for x in bp]
                    _w(r, "warnings", _NO_PAIN_NOTE)
            for p in r.get("pain_points") or []:
                if isinstance(p, dict) and not p.get("evidence"):
                    p["unsupported"] = True                               # 沒有佐證就是沒有；不補 AI推測 冒充證據
    elif key == "pm_mvp":
        c = s.get("mvp_candidates")
        if not isinstance(c, list) or not c:
            sug = (s.get("research_report") or {}).get("mvp_suggestions") or []
            if sug:
                s["mvp_candidates"] = [{"id": x["id"], "title": x["title"], "description": x.get("rationale", ""), "recommended": x.get("priority") == "must",
                                        "recommend_reason": "核心痛點，建議納入" if x.get("priority") == "must" else None}
                                       for x in sug if isinstance(x, dict) and x.get("id") and x.get("title")]
            if not s.get("mvp_candidates") and b:
                feats = [str(f).strip() for f in b.get("must_have") or [] if str(f).strip()]
                s["mvp_candidates"] = [{"id": f"mvp-{i}", "title": f, "description": "需求書列的必要功能（PM 沒有產出選項）", "recommended": True,
                                        "recommend_reason": "需求書的必要功能"} for i, f in enumerate(feats[:8], 1)]
    elif key == "pm_triage":
        t = s.get("feedback_triage")
        if isinstance(t, dict) and not str(t.get("summary") or "").strip():
            t["summary"] = {"fix": "我判斷這是要修正現有功能，已交給對應的人處理", "new_feature": "我判斷這是新功能需求，會回到功能範圍重新確認",
                            "new_capability": "我判斷這需要新的能力，會先確認這個 POC 做不做得到"}.get(t.get("kind"), "已收到你的回饋，正在處理")
    elif key == "persona_debate":
        d = s.get("persona_debate")
        if isinstance(d, dict) and not [p for p in d.get("personas") or [] if isinstance(p, dict)]:
            why = "AI 這次沒有產出可用的模擬使用者，所以略過第 4～6 步驗證（persona 辯論、缺口分析、真人資料）"
            d["skipped_reason"] = why
            s["validation"] = "skipped"
            s["validation_skipped_reason"] = why
    elif key == "uiux":
        d = s.get("design_spec")
        if isinstance(d, dict) and task == "design" and not d.get("style_options"):
            from .fakes.uiux import _styles                                # 與假 #2 同一份預設（UIUX 的 STYLE_PRESETS）
            d["style_options"] = _styles()
            d["warnings"] = [*(d.get("warnings") or []), {"plain": "風格是系統預設的 3 組，不是為這個點子設計的", "kind": "fixed",
                                                         "detail": "（內部檢查）#2 沒有提出風格選項，改用預設的 3 組風格"}]
    elif key == "verify":
        a = s.get("acceptance_report")
        if isinstance(a, dict) and isinstance(a.get("results"), list):
            crit = [c["id"] for c in (b or {}).get("acceptance_criteria", []) if isinstance(c, dict) and c.get("id")]
            got = {r.get("criterion_id") for r in a["results"] if isinstance(r, dict)}
            for cid in crit:
                if cid not in got:                                        # 漏驗的條件＝未知，不是通過
                    a["results"].append({"criterion_id": cid, "status": "unknown", "evidence_screenshot": None, "owner": None,
                                         "note": "驗收沒有回報這一條，視為未知（不是通過）"})
            st = {r.get("status") for r in a["results"] if isinstance(r, dict)}
            a["verdict"] = "fail" if "fail" in st else "unknown" if "unknown" in st else "pass"      # 由結果重算，不信任模型填的
            a["round"] = prev_round + 1


def validate(key: str, task: str | None, s: dict, outputs: list[str], prev_round: int) -> dict[str, dict]:
    """回傳 {artifact_type: 驗證後 dict}；有問題 raise ContractError。"""
    problems: list[str] = []
    ok: dict[str, dict] = {}
    if key == "persona_debate":
        validation.normalize_debate(s)         # 先整理（寫死免責聲明、查引用、算次數），再驗證存檔
    elif key == "gap_analysis":
        validation.normalize_gap(s)
    elif key == "lookup":
        lookup.normalize(s)
    elif key == "verify":
        feedback_guard.guard(s)                 # 使用者回饋的驗收條件：沒有真的改變行為就不能判通過

    degrade(key, task, s, prev_round)           # 模型輸出不夠時能照實降級就降級（PM 12/21 核准），只有連一份可用的東西都沒有才往下失敗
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
            problems.append("idea_brief.must_have 不可為空，一句話描述也是空的，沒有東西可以補")
    elif key == "pm_mvp":
        c = s.get("mvp_candidates")
        if not isinstance(c, list) or not c or not all(isinstance(x, dict) and x.get("id") and x.get("title") for x in c):
            problems.append("mvp_candidates 必須是非空的 [{id,title,description}]（研究的 MVP 建議與需求書必要功能都是空的，沒有東西可以退回）")
        elif _dups([x["id"] for x in c]):
            problems.append("mvp_candidates id 重複")
    elif key == "pm_triage":
        t = s.get("feedback_triage")
        if not isinstance(t, dict):
            problems.append("缺少 feedback_triage（dict）")
        else:
            if t.get("kind") not in ("fix", "new_feature", "new_capability"):
                problems.append("feedback_triage.kind 必須是 fix｜new_feature｜new_capability")
            tg = t.get("targets") or []
            if t.get("kind") == "fix" and (not tg or not set(tg) <= {"uiux", "dev"}):
                problems.append("kind=fix 時 feedback_triage.targets 必須是 ['uiux','dev'] 的非空子集")
            if not str(t.get("summary") or "").strip():
                problems.append("feedback_triage.summary 不可為空（要告訴使用者判斷理由）")
            for i, it in enumerate(t.get("items") or []):       # 選填：一則回饋拆成多項
                if not isinstance(it, dict) or it.get("kind") not in ("fix", "new_feature", "new_capability"):
                    problems.append(f"feedback_triage.items[{i}].kind 必須是 fix｜new_feature｜new_capability")
                elif it["kind"] == "fix" and (not it.get("targets") or not set(it["targets"]) <= {"uiux", "dev"}):
                    problems.append(f"feedback_triage.items[{i}] kind=fix 時 targets 必須是 ['uiux','dev'] 的非空子集")
            if t.get("kind") == "fix" and t.get("items") and not any(i.get("kind") == "fix" for i in t["items"]):
                problems.append("kind=fix 但 items 裡沒有任何 fix 項目")
    elif key == "research" and "research_report" in ok:
        r = ok["research_report"]
        if not r["pain_points"]:
            problems.append("research_report.pain_points 不可為空（研究沒有痛點，需求書也沒有痛點可以降級）")
        if not r["mvp_suggestions"]:
            problems.append("research_report.mvp_suggestions 不可為空，需求書也沒有必要功能可以降級（把關 2 靠它出選項）")
        elif _dups([m["id"] for m in r["mvp_suggestions"]]):
            problems.append("mvp_suggestions id 重複")
    elif key == "persona_debate" and "persona_debate" in ok:
        d = ok["persona_debate"]
        if _dups([x["id"] for x in d["personas"]]) or _dups([x["id"] for x in d["hypotheses"]]) or _dups([x["id"] for x in d["questions"]]):
            problems.append("persona_debate 的 persona／question／hypothesis id 重複")
    elif key == "gap_analysis" and "gap_questionnaire" in ok:
        if _dups([x["id"] for x in ok["gap_questionnaire"]["gaps"]] + [x["id"] for x in ok["gap_questionnaire"]["questions"]]):
            problems.append("gap_questionnaire 的 gap／question id 重複")
    elif key == "uiux" and "design_spec" in ok:
        d = ok["design_spec"]
        if not d["pages"]:
            problems.append("design_spec.pages 不可為空（#2 沒有設計出任何頁面，沒有東西可以退回，無法開發）")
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
        if set(got) - crit:
            problems.append(f"acceptance_report 含不存在的條件：{sorted(set(got) - crit)}")
        for r in a["results"]:
            if r["status"] == "fail" and not r["owner"]:
                problems.append(f"{r['criterion_id']} fail 必須標 owner（uiux|dev）")
        counts = {"poc": 0, "tool": 0, "ai_unavailable": 0, "template_limit": 0}   # 程式算，不信模型填的
        for r in a["results"]:
            if r["status"] == "pass":
                r["cause"] = None
            else:
                counts[r.get("cause") or "poc"] += 1
        a["cause_counts"] = counts
        pv = (s.get("poc_build") or {}).get("version")
        if pv is not None and a["poc_version"] != pv:
            problems.append(f"acceptance_report.poc_version={a['poc_version']} 與目前 POC 版本 {pv} 不符")
    if problems:
        raise ContractError(key if not task else f"{key}:{task}", problems)
    return ok
