"""PM 12/21 核准的降級清單：能照實降級的不讓專案失敗；沒有可用東西時才失敗，原因寫清楚。"""
import pytest

from backend.app import contracts

PAIN = [{"summary": "p", "evidence": [{"quote": "q", "source_type": "搜尋", "url": "https://x.test"}]}]
BRIEF = {"title": "t", "one_liner": "記帳小幫手", "must_have": ["記帳"], "pain_points": ["太麻煩"],
         "acceptance_criteria": [{"id": "AC-1", "description": "d", "type": "functional"}]}


@pytest.fixture(autouse=True)
def _db(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))


def v(key, task, s, outputs, prev=0):
    s.setdefault("project_id", "p")
    return contracts.validate(key, task, s, outputs, prev)


def test_must_have_empty_filled_and_marked_ai_guess():
    s = {"idea_brief": {**BRIEF, "must_have": []}}
    b = v("pm_clarify", None, s, ["idea_brief"])["idea_brief"]
    assert b["must_have"] == ["記帳小幫手"] and b["field_sources"]["must_have"] == "ai_guess" and b["ai_items"]["must_have"] == ["記帳小幫手"]
    assert b["quality_warnings"]
    with pytest.raises(contracts.ContractError):          # 一句話描述也是空的：沒有東西可以補，維持失敗
        v("pm_clarify", None, {"idea_brief": {**BRIEF, "must_have": [], "one_liner": "", "title": ""}}, ["idea_brief"])


def test_questions_truncated_and_zero_goes_on():
    q = [{"id": f"q{i}", "text": f"問{i}", "options": []} for i in range(5)]
    s = {"awaiting_user": True, "pm": {"pending_questions": q}}
    v("pm_clarify", None, s, ["idea_brief"])
    assert len(s["pm"]["pending_questions"]) == 3
    s = {"awaiting_user": True, "pm": {"pending_questions": []}, "idea_brief": BRIEF}
    v("pm_clarify", None, s, ["idea_brief"])
    assert s["awaiting_user"] is False


def test_pain_points_empty_degrade_to_brief_unsupported():
    s = {"idea_brief": BRIEF, "research_report": {"pain_points": [], "competitors": [{"name": n} for n in "ABC"], "mvp_suggestions": [{"id": "mvp-1", "title": "x"}]}}
    r = v("research", None, s, ["research_report"])["research_report"]
    assert r["pain_points"][0]["unsupported"] is True and r["pain_points"][0]["evidence"] == []
    assert any("未經研究驗證" in w for w in r["warnings"])
    s = {"idea_brief": {**BRIEF, "pain_points": []}, "research_report": {"pain_points": [], "competitors": [], "mvp_suggestions": [{"id": "m", "title": "x"}]}}
    with pytest.raises(contracts.ContractError):
        v("research", None, s, ["research_report"])


def test_pain_without_evidence_is_unsupported_not_faked():
    s = {"idea_brief": BRIEF, "research_report": {"pain_points": [{"summary": "p"}, *PAIN], "competitors": [{"name": n} for n in "ABC"], "mvp_suggestions": [{"id": "m", "title": "x"}]}}
    p = v("research", None, s, ["research_report"])["research_report"]["pain_points"]
    assert p[0]["unsupported"] is True and p[0]["evidence"] == [] and p[1]["unsupported"] is False


def test_mvp_candidates_fall_back():
    s = {"idea_brief": BRIEF, "research_report": {"mvp_suggestions": [{"id": "mvp-1", "title": "記帳", "priority": "must"}]}, "mvp_candidates": []}
    out = contracts.validate("pm_mvp", None, {**s, "project_id": "p"}, [], 0)
    s2 = {**s, "project_id": "p"}
    contracts.degrade("pm_mvp", None, s2, 0)
    assert s2["mvp_candidates"][0]["id"] == "mvp-1"
    s3 = {"idea_brief": BRIEF, "research_report": {}, "mvp_candidates": []}
    contracts.degrade("pm_mvp", None, s3, 0)
    assert s3["mvp_candidates"][0]["title"] == "記帳"
    assert out == {}


def test_triage_summary_default():
    s = {"feedback_triage": {"kind": "fix", "targets": ["dev"], "summary": " "}}
    contracts.degrade("pm_triage", None, s, 0)
    assert s["feedback_triage"]["summary"]


def test_empty_personas_skip_validation_steps():
    s = {"persona_debate": {"personas": [], "questions": [], "hypotheses": []}, "research_report": {}}
    d = v("persona_debate", None, s, ["persona_debate"])["persona_debate"]
    assert s["validation"] == "skipped" and "略過第 4～6 步" in d["skipped_reason"]


def test_empty_style_options_use_presets_and_empty_pages_fail_clearly():
    spec = {"pages": [{"name": "首頁", "purpose": "p", "maps_to_feature": "f", "components": [], "states": [], "copy": {}}], "style_options": []}
    d = v("uiux", "design", {"design_spec": spec}, ["design_spec"])["design_spec"]
    assert len(d["style_options"]) == 3 and any("預設" in w["detail"] and w["plain"] for w in d["warnings"])
    with pytest.raises(contracts.ContractError) as e:
        v("uiux", "design", {"design_spec": {"pages": [], "style_options": []}}, ["design_spec"])
    assert "沒有設計出任何頁面" in str(e.value)


def test_verify_fills_unknown_and_recomputes_verdict_and_round():
    s = {"idea_brief": {**BRIEF, "acceptance_criteria": [{"id": "AC-1", "description": "a", "type": "functional"}, {"id": "AC-2", "description": "b", "type": "functional"}]},
         "poc_build": {"version": 1}, "acceptance_report": {"poc_version": 1, "round": 9, "verdict": "pass", "results": [{"criterion_id": "AC-1", "status": "pass"}]}}
    a = v("verify", None, s, ["acceptance_report"], prev=0)["acceptance_report"]
    assert {r["criterion_id"]: r["status"] for r in a["results"]} == {"AC-1": "pass", "AC-2": "unknown"}
    assert a["verdict"] == "unknown" and a["round"] == 1
    s["acceptance_report"] = {"poc_version": 2, "round": 1, "verdict": "pass", "results": [{"criterion_id": "AC-1", "status": "pass"}, {"criterion_id": "AC-2", "status": "pass"}]}
    with pytest.raises(contracts.ContractError) as e:      # poc_version 不符維持失敗
        v("verify", None, s, ["acceptance_report"])
    assert "poc_version" in str(e.value)


def test_flow_skips_validation_steps_when_no_personas(monkeypatch, tmp_path):
    """整條流程：validation=on 但 AI 沒產出任何 persona → 不失敗，直接到 MVP 選擇。"""
    from fastapi.testclient import TestClient

    from backend.app import registry
    from backend.app.main import app
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    good = registry.FAKES["persona_debate"]

    def empty(state):
        state = good(state)
        state["persona_debate"]["personas"] = []
        state["persona_debate"]["questions"] = []
        state["persona_debate"]["hypotheses"] = []
        return state
    monkeypatch.setitem(registry.FAKES, "persona_debate", empty)
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0, "validation": "on"}}).json()
        pid = s["id"]
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
        r = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json={"option_ids": ["approve"]})
        s = r.json()
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "select_mvp"
        assert "略過第 4～6 步" in c.get(f"/api/projects/{pid}/artifacts/persona_debate").json()["skipped_reason"]
