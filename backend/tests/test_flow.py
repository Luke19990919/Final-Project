import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


@pytest.fixture(autouse=True)
def _fake_env(monkeypatch, tmp_path):
    """每個測試獨立 DB、強制假 Agent（不污染同一 process 的其他測試）。"""
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))


def test_full_flow_with_gates_and_reject_loop():
    with TestClient(app) as c:
        def snap(r):
            assert r.status_code < 300, r.text
            return r.json()
        s = snap(c.post("/api/projects?wait=true", json={"idea": "大學生二手教科書交換平台"}))
        pid = s["id"]
        assert s["waiting_for"]["type"] == "message"
        # 非等待狀態送決定要被擋
        assert c.post(f"/api/projects/{pid}/checkpoints/x/decision", json={"option_ids": ["a"]}).status_code == 404
        s = snap(c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "同校"}))
        s = snap(c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "面交"}))
        kinds = []
        for body in [{"option_ids": ["approve"]}, {"option_ids": ["mvp-1", "mvp-2"]},
                     {"option_ids": ["*first*"]}, {"option_ids": ["accept"]}]:
            cp = s["pending_checkpoint"]
            if body["option_ids"] == ["*first*"]:
                assert any(o["recommended"] and o["preview"] for o in cp["options"])
                body = {"option_ids": [cp["options"][0]["id"]]}
            kinds.append(cp["kind"])
            assert s["status"] == "waiting"
            s = snap(c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json=body))
        assert kinds == ["confirm_brief", "select_mvp", "select_style", "trial"]
        assert s["status"] == "delivered"
        assert c.get(f"/api/projects/{pid}/artifacts/poc_build").json()["version"] == 2   # 退回一輪 → 兩版
        assert c.get(f"/api/projects/{pid}/artifacts/acceptance_report?version=1").json()["verdict"] == "fail"


def test_escalate_after_3_rounds():
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 9}}).json()
        pid = s["id"]
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
        for body in [{"option_ids": ["approve"]}, {"option_ids": ["mvp-1"]}, {"option_ids": ["*first*"]}]:
            if body["option_ids"] == ["*first*"]:
                body = {"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]}
            s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "trial" and cp["context"]["escalated"] and s["round"] == 3
        assert {"back_uiux", "back_dev"} <= {o["id"] for o in cp["options"]}


def _to_research(c):
    s = c.post("/api/projects?wait=true", json={"idea": "x"}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    return pid, s


def test_bad_output_fails_then_retry(monkeypatch):
    from backend.app import registry
    good = registry.FAKES["research"]

    def bad(state):
        state = good(state)
        state["research_report"]["pain_points"] = []
        state["idea_brief"] = {**state["idea_brief"], "pain_points": []}      # 需求書也沒有痛點可以降級才會失敗
        return state
    monkeypatch.setitem(registry.FAKES, "research", bad)
    with TestClient(app) as c:
        pid, s = _to_research(c)
        s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true",
                   json={"option_ids": ["approve"]}).json()
        assert s["status"] == "failed" and "pain_points" in s["error"]
        assert c.get(f"/api/projects/{pid}/artifacts/research_report").status_code == 404   # 髒資料沒存
        t = [x for x in c.get(f"/api/projects/{pid}/tasks").json() if x["status"] == "failed"][0]
        assert t["error_kind"] == "validation"
        monkeypatch.setitem(registry.FAKES, "research", good)
        s = c.post(f"/api/projects/{pid}/retry?wait=true").json()
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "select_mvp"
        opts = s["pending_checkpoint"]["options"]
        assert opts[0]["recommended"] is True


def test_duplicate_decision_once_and_timeout_and_budget(monkeypatch):
    from backend.app import registry
    with TestClient(app) as c:
        pid, s = _to_research(c)
        cid = s["pending_checkpoint"]["id"]
        body = {"option_ids": ["approve"]}
        r1 = c.post(f"/api/projects/{pid}/checkpoints/{cid}/decision?wait=true", json=body)
        r2 = c.post(f"/api/projects/{pid}/checkpoints/{cid}/decision?wait=true", json=body)
        assert r1.status_code == 202 and r2.status_code == 202 and r2.json()["id"] == pid
        assert c.post(f"/api/projects/{pid}/checkpoints/{cid}/decision", json={"option_ids": ["revise"], "text": "x"}).status_code == 409
        assert len([m for m in c.get(f"/api/projects/{pid}/checkpoints").json() if m["kind"] == "confirm_brief"]) == 1

    # timeout
    import time
    orig_pm = registry.FAKES["pm_clarify"]
    monkeypatch.setenv("IDEA2POC_TIMEOUT_PM_CLARIFY", "0.2")
    monkeypatch.setitem(registry.FAKES, "pm_clarify", lambda st: (time.sleep(1), st)[1])
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x"}).json()
        assert s["status"] == "failed" and "未回應" in s["error"]
        t = c.get(f"/api/projects/{s['id']}/tasks").json()[0]
        assert t["error_kind"] == "timeout"

    # budget
    monkeypatch.delenv("IDEA2POC_TIMEOUT_PM_CLARIFY")
    monkeypatch.setitem(registry.FAKES, "pm_clarify", orig_pm)
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"budget_usd": 0.01}}).json()
        from backend.app import db
        db.add_usage(s["id"], "pm", "m", 10, 10, 0.02)
        s = c.post(f"/api/projects/{s['id']}/messages?wait=true", json={"content": "a"}).json()
        assert s["status"] == "failed" and "預算" in s["error"]
        assert c.get(f"/api/projects/{s['id']}/usage").json()["budget"]["exceeded"] is True


def test_evidence_rewrite_and_route(tmp_path, monkeypatch):
    from backend.app import files
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path))
    shot = tmp_path / "prj_x" / "v1" / "r1" / "AC-1" / "a.png"
    shot.parent.mkdir(parents=True)
    shot.write_bytes(b"png")
    rep = {"results": [{"evidence_screenshot": str(shot)}, {"evidence_screenshot": "/etc/passwd"}]}
    files.rewrite_evidence("prj_x", rep)
    assert rep["results"][0]["evidence_screenshot"] == "/api/projects/prj_x/evidence/v1/r1/AC-1/a.png"
    assert rep["results"][1]["evidence_screenshot"] == "/etc/passwd"
    assert files.resolve("prj_x", "v1/r1/AC-1/a.png") and files.resolve("prj_x", "../../../etc/passwd") is None


def test_fake_fail_injection():
    with TestClient(app) as c:
        assert c.post("/api/projects", json={"idea": "x", "options": {"fake_fail": {"stage": "nope"}}}).status_code == 422
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {
            "fake_fail": [{"stage": "develop", "times": 2, "kind": "timeout"}, {"stage": "research", "kind": "validation"}]}}).json()
        pid = s["id"]
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
        def decide(body):
            return c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
        s = decide({"option_ids": ["approve"]})
        assert s["status"] == "failed" and "[fake_fail]" in s["error"] and s["stage"] == "research"
        s = c.post(f"/api/projects/{pid}/retry?wait=true").json()
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "select_mvp"
        s = decide({"option_ids": ["mvp-1"]})
        s = decide({"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]})
        assert s["status"] == "failed" and s["stage"] == "develop"
        s = c.post(f"/api/projects/{pid}/retry?wait=true").json()
        assert s["status"] == "failed"                       # times=2：第二次還會失敗
        s = c.post(f"/api/projects/{pid}/retry?wait=true").json()
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "trial" or s["round"] >= 1
        kinds = [t["error_kind"] for t in c.get(f"/api/projects/{pid}/tasks").json() if t["status"] == "failed"]
        assert kinds == ["validation", "timeout", "timeout"]


def test_reopen_decision_flow():
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()
        pid = s["id"]
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()

        def decide(body):
            return c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
        s = decide({"option_ids": ["approve"]})
        mvp_cp = s["pending_checkpoint"]["id"]
        s = decide({"option_ids": ["mvp-1"]})
        s = decide({"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]})
        s = decide({"option_ids": ["accept"]})
        assert s["status"] == "delivered"
        from backend.app import db
        db.add_usage(pid, "uiux", "m", 1, 1, 0.5, task_id=[t for t in db.list_tasks(pid) if t["stage"] == "design"][0]["id"])

        # 預覽：會重跑 design/develop/verify，預估花費取過去該階段實際花費
        pv = c.get(f"/api/projects/{pid}/checkpoints/{mvp_cp}/reopen-preview").json()
        assert [r["stage"] for r in pv["rerun_stages"]] == ["design", "develop", "verify"]
        assert pv["estimated_cost_usd"] == 0.5 and "design_spec" in pv["will_mark_stale"] and not pv["blocked_reason"]
        # 必須確認過成本
        assert c.post(f"/api/projects/{pid}/checkpoints/{mvp_cp}/reopen", json={}).status_code == 422
        r_ = c.post(f"/api/projects/{pid}/checkpoints/{mvp_cp}/reopen?wait=true",
                    json={"acknowledge_cost": True, "reason": "想多選一個功能"})
        assert r_.status_code < 300, r_.text
        s = r_.json()
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "select_mvp"
        assert s["pending_checkpoint"]["id"] != mvp_cp and s["stage"] == "research"
        assert set(s["stale_artifacts"]) == {"design_spec", "poc_build", "acceptance_report"}
        cps = {x["id"]: x for x in c.get(f"/api/projects/{pid}/checkpoints").json()}
        assert cps[mvp_cp]["superseded"] and cps[s["pending_checkpoint"]["id"]]["reopened_from"] == mvp_cp
        assert sum(1 for x in cps.values() if x["kind"] in ("select_style", "trial") and x["superseded"]) == 2
        # 重新決定 → 下游重跑，新版交接物不是 stale、版本續編
        s = decide({"option_ids": ["mvp-1", "mvp-2"]})
        assert s["pending_checkpoint"]["kind"] == "select_style" and "design_spec" not in s["stale_artifacts"]
        assert c.get(f"/api/projects/{pid}/artifacts/design_spec").json()["version"] == 3   # design, finalize, 重跑 design
        arts = c.get(f"/api/projects/{pid}/artifacts").json()
        assert any(a["type"] == "design_spec" and a["version"] == 1 and a["stale"] for a in arts)
        # 重複撤回已作廢的把關點 → 409
        assert c.post(f"/api/projects/{pid}/checkpoints/{mvp_cp}/reopen", json={"acknowledge_cost": True}).status_code == 409
        # 預算用完不准撤回
        s = decide({"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]})
        s = decide({"option_ids": ["accept"]})
        new_mvp = [x for x in c.get(f"/api/projects/{pid}/checkpoints").json() if x["kind"] == "select_mvp" and not x["superseded"]][0]["id"]
        db.update_project(pid, options={"fake_rejections": 0, "budget_usd": 0.1})
        r = c.post(f"/api/projects/{pid}/checkpoints/{new_mvp}/reopen", json={"acknowledge_cost": True})
        assert r.status_code == 409 and "預算" in r.json()["detail"]


def test_budget_provider_is_single_source(monkeypatch):
    from backend.app import budget, db as _db
    monkeypatch.setenv("IDEA2POC_BUDGET_USD", "3")
    with TestClient(app):
        p = _db.create_project("x", "x", {})
        assert budget.provider(p["id"]) == (3.0, 0.0)
        _db.update_project(p["id"], options={"budget_usd": 1.5})
        _db.add_usage(p["id"], "pm", "m", 1, 1, 0.25)
        assert budget.provider(p["id"]) == (1.5, 0.25)


def test_llm_budget_exception_maps_to_budget_kind(monkeypatch):
    from backend.app import registry

    class BudgetExceeded(RuntimeError):      # 同名例外（模擬 agents.common.llm.BudgetExceeded）
        pass

    def boom(state):
        raise BudgetExceeded("over the cap")
    monkeypatch.setitem(registry.FAKES, "pm_clarify", boom)
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x"}).json()
        assert s["status"] == "failed"
        assert c.get(f"/api/projects/{s['id']}/tasks").json()[0]["error_kind"] == "budget"
        from backend.app import db as _db
        assert any(e["type"] == "budget_exceeded" for e in _db.events_after(s["id"], 0))


def test_restart_marks_running_projects_failed_and_retry_resumes(tmp_path):
    from backend.app import db as _db
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x"}).json()
        pid = s["id"]
        _db.update_project(pid, status="running", waiting_for=None)   # 模擬後端在執行中被殺掉
    with TestClient(app) as c:                                        # 重啟
        s = c.get(f"/api/projects/{pid}").json()
        assert s["status"] == "failed" and "後端重啟" in s["error"]
        s = c.post(f"/api/projects/{pid}/retry?wait=true").json()
        assert s["status"] == "waiting" and s["waiting_for"]["type"] == "message"


def test_fake_rejection_only_before_first_trial(monkeypatch):
    """fake_rejections=1：第一次驗收退回一次；交付後撤回 MVP 重做，不會再被指定退回（時間軸只有 1 次退回）。"""
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 1}}).json()
        pid = s["id"]
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()

        def decide(body):
            return c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
        s = decide({"option_ids": ["approve"]})
        mvp_cp = s["pending_checkpoint"]["id"]
        s = decide({"option_ids": ["mvp-1"]})
        s = decide({"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]})
        s = decide({"option_ids": ["accept"]})
        assert s["status"] == "delivered"

        def fails():
            return [a for a in c.get(f"/api/projects/{pid}/artifacts").json()
                    if a["type"] == "acceptance_report"
                    and c.get(f"/api/projects/{pid}/artifacts/acceptance_report?version={a['version']}").json()["verdict"] == "fail"]
        assert len(fails()) == 1
        r = c.post(f"/api/projects/{pid}/checkpoints/{mvp_cp}/reopen?wait=true", json={"acknowledge_cost": True})
        assert r.status_code < 300
        s = r.json()
        s = decide({"option_ids": ["mvp-1", "mvp-2"]})
        s = decide({"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]})
        assert s["pending_checkpoint"]["kind"] == "trial" and s["round"] == 1       # 一次通過，沒有再退回
        assert len(fails()) == 1


def test_fake_fail_rate_limit_and_quota_kinds():
    with TestClient(app) as c:
        for kind in ("rate_limit", "quota", "unavailable"):
            s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {
                "fake_fail": {"stage": "clarify", "times": 1, "kind": kind}}}).json()
            assert s["status"] == "failed" and "[fake_fail]" in s["error"]
            t = [x for x in c.get(f"/api/projects/{s['id']}/tasks").json() if x["status"] == "failed"][0]
            assert t["error_kind"] == kind
            from backend.app import db as _db
            ev = [e for e in _db.events_after(s["id"], 0) if e["type"] == "agent_failed"][0]["data"]
            assert ev["kind"] == kind and ev["retryable"] is True
            assert ("per day" in s["error"]) == (kind == "quota")
            s = c.post(f"/api/projects/{s['id']}/retry?wait=true").json()
            assert s["status"] == "waiting"            # times=1：重試就成功
