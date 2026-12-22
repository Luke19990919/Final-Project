"""驗收結果每項帶原因類別（cause）：程式算 cause_counts；「沒有進展」把關只看 poc 類；舊資料（沒有 cause）照 poc 看。"""
import pytest

from backend.app import contracts, graph

BRIEF_ACS = [{"id": f"AC-{i}", "description": "d", "type": "functional"} for i in (1, 2, 3, 4)]


@pytest.fixture(autouse=True)
def _db(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))


def _verify(results):
    s = {"project_id": "p", "idea_brief": {"title": "t", "one_liner": "x", "acceptance_criteria": BRIEF_ACS},
         "poc_build": {"version": 1}, "acceptance_report": {"poc_version": 1, "verdict": "fail", "results": results}}
    return contracts.validate("verify", None, s, ["acceptance_report"], 0)["acceptance_report"]


def test_cause_counts_are_program_computed_and_old_data_counts_as_poc():
    a = _verify([
        {"criterion_id": "AC-1", "status": "pass", "cause": "tool"},                 # 通過項的 cause 一律清掉
        {"criterion_id": "AC-2", "status": "fail", "owner": "dev", "cause": "tool"},
        {"criterion_id": "AC-3", "status": "unknown", "cause": "ai_unavailable"},
        {"criterion_id": "AC-4", "status": "fail", "owner": "dev"}])                 # 舊資料沒有 cause → poc
    assert a["cause_counts"] == {"poc": 1, "tool": 1, "ai_unavailable": 1, "template_limit": 0}
    assert a["results"][0]["cause"] is None and a["results"][3].get("cause") is None


def test_schema_reads_old_reports_without_cause():
    from shared.schemas.models import AcceptanceReport
    r = AcceptanceReport(project_id="p", version=1, created_by="verify", created_at="2026-12-22T00:00:00", poc_version=1, verdict="fail",
                         results=[{"criterion_id": "AC-1", "status": "fail", "owner": "dev"}])
    assert r.cause_counts == {} and r.results[0].cause is None
    with pytest.raises(Exception):
        AcceptanceReport(project_id="p", version=1, created_by="verify", created_at="2026-12-22T00:00:00", poc_version=1, verdict="fail",
                         results=[{"criterion_id": "AC-1", "status": "fail", "owner": "dev", "cause": "bogus"}])


def _decide(results, hist_ids=None, applied=True):
    s = {"round": 2, "fail_hist": [{"round": 1, "ids": hist_ids, "stalled": False}] if hist_ids else [], "_fix_applied": applied,
         "idea_brief": {"acceptance_criteria": BRIEF_ACS}, "acceptance_report": {"verdict": "fail", "results": results, "round": 2},
         "poc_build": {"version": 1}, "project_id": "p"}
    ar = s["acceptance_report"]
    fails = [r for r in ar["results"] if r["status"] == "fail" and graph._fixable(r)]
    graph._decide_after_verify(s, ar, fails)
    return s


def test_only_poc_fails_drive_no_progress():
    # AC-2 一直是 tool 類 404：就算每輪都在，也不算「修正沒有進展」，更不派人修
    res = [{"criterion_id": "AC-2", "status": "fail", "owner": "dev", "cause": "tool"}]
    s = _decide(res, hist_ids=["AC-2"])
    assert s["_verify_next"] == "gate_trial" and "no_progress" not in s
    # poc 類同樣連兩輪 → 才改派（第一次）
    res = [{"criterion_id": "AC-2", "status": "fail", "owner": "dev", "cause": "poc"}]
    assert _decide(res, hist_ids=["AC-2"])["_verify_next"] == "uiux_revise"
    # tool + poc 混在一起：只看 poc 那條
    res = [{"criterion_id": "AC-2", "status": "fail", "owner": "dev", "cause": "tool"},
           {"criterion_id": "AC-3", "status": "fail", "owner": "dev"}]
    s = _decide(res, hist_ids=["AC-3"])
    assert s["fail_hist"][-1]["ids"] == ["AC-3"] and s["_verify_next"] == "uiux_revise"
