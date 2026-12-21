"""步驟截止時間（agent 每次呼叫 timeout 不超過步驟剩餘）、UIUX 修訂後規格沒變就不重產、dev_rebuild 帶上一版。"""
import time

from backend.app import graph, runner


def test_remaining_and_cap_inside_step(monkeypatch):
    monkeypatch.setenv("IDEA2POC_TIMEOUT_PM_CLARIFY", "30")
    seen = {}

    def agent(state):
        seen["rem"] = runner.remaining()
        seen["cap_big"] = runner.cap_timeout(120)
        seen["cap_small"] = runner.cap_timeout(5)
        seen["state_deadline"] = state["_step_deadline"] - time.time()
        return state
    out = runner.run_with_timeout(agent, {}, "pm_clarify")
    assert 28 < seen["rem"] <= 30 and seen["cap_big"] <= 30 and seen["cap_small"] == 5 and 28 < seen["state_deadline"] <= 30
    assert "_step_deadline" not in out and runner.remaining() is None and runner.cap_timeout(120) == 120      # 步驟外不限制


def test_cap_has_floor_when_deadline_passed(monkeypatch):
    monkeypatch.setenv("IDEA2POC_TIMEOUT_PM_CLARIFY", "0.01")
    res = {}

    def agent(state):
        time.sleep(0.05)
        res["cap"] = runner.cap_timeout(120)
        return state
    try:
        runner.run_with_timeout(agent, {}, "pm_clarify")
    except runner.AgentTimeout:
        pass
    time.sleep(0.1)
    assert res["cap"] == 1.0


SPEC = {"pages": [{"name": "首頁", "route": "/"}, {"name": "詳情", "route": "/d"}], "style_options": [], "layout": {"archetype": "list"}}


def test_spec_hash_ignores_stamps_and_warnings():
    a = {**SPEC, "version": 1, "created_at": "x", "project_id": "p", "warnings": []}
    b = {**SPEC, "version": 2, "created_at": "y", "project_id": "p", "warnings": [{"plain": "z"}]}
    assert graph._spec_hash(a) == graph._spec_hash(b)
    assert graph._spec_hash(a) != graph._spec_hash({**a, "pages": SPEC["pages"][:1]})


def test_revise_with_unchanged_spec_goes_dev_fix_and_reassigns_issues():
    s = {"design_spec": dict(SPEC), "task": "revise", "feedback_for": {"issues": [{"criterion_id": "AC-2", "owner": "uiux", "note": "n"}], "keep_passing": []}}
    graph._pre_spec(s)
    s["_pages_before"] = ["/", "/d", "/x"]               # 就算頁面簽名看起來不同（排序／命名差異），內容指紋相同就不重產
    graph._post_uiux(s)
    assert s["_spec_same"] is True and graph.route_revise({"s": s}) == "dev_fix"
    assert s["feedback_for"]["issues"][0]["owner"] == "dev" and "沒有需要修改" in s["feedback_for"]["issues"][0]["note"]


def test_revise_with_changed_pages_rebuilds():
    s = {"design_spec": dict(SPEC), "task": "revise", "feedback_for": {"issues": []}}
    graph._pre_spec(s)
    s["design_spec"] = {**SPEC, "pages": SPEC["pages"] + [{"name": "新頁", "route": "/n"}]}
    graph._post_uiux(s)
    assert s["_spec_same"] is False and graph.route_revise({"s": s}) == "dev_rebuild"


def test_dev_rebuild_always_carries_previous_build():
    s = {"poc_build": {"version": 2, "source_path": "/v/p/v2", "preview_url": "http://x"}, "acceptance_report": {"results": []}, "idea_brief": {}}
    graph._pre_rebuild(s)
    assert s["rebuild_from"] == {"version": 2, "source_path": "/v/p/v2", "preview_url": "http://x"} and s["keep_passing"] == []
    s["task"] = "build"
    graph._post_dev(s)
    assert "rebuild_from" not in s
