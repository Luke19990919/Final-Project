"""試用回饋分流：修正現有功能（跳過選 MVP／風格）vs 新功能（回到選 MVP）；失敗退回原流程；頁面結構變了改走重新 build。"""
import pytest
from fastapi.testclient import TestClient

from backend.app import db
from backend.app.main import app


@pytest.fixture(autouse=True)
def _fake_env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))


def _to_trial(c, **opts):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0, **opts}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()

    cur = {}

    def decide(body):
        cur["s"] = c.post(f"/api/projects/{pid}/checkpoints/{(cur.get('s') or s)['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
        return cur["s"]
    s = decide({"option_ids": ["approve"]})
    s = decide({"option_ids": ["mvp-1"]})
    s = decide({"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]})
    assert s["pending_checkpoint"]["kind"] == "trial"
    return pid, s, decide


def _labels(pid):
    return [t["task"] for t in db.list_tasks(pid)]


def _kinds(pid):
    return [c["kind"] for c in db.list_checkpoints(pid)]


def test_trial_option_text_mentions_triage():
    with TestClient(app) as c:
        _, s, _ = _to_trial(c)
        revise = [o for o in s["pending_checkpoint"]["options"] if o["id"] == "revise"][0]
        assert "系統會判斷是修正還是新功能" in revise["label"]


def test_new_feature_goes_back_to_mvp():
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c)                              # fake_triage 預設 new_feature（舊行為）
        n = len(_labels(pid))
        s = decide({"option_ids": ["revise"], "text": "想要語音對話"})
        assert s["pending_checkpoint"]["kind"] == "select_mvp"
        assert _labels(pid)[n:n + 2] == ["triage", "pm_mvp"]
        msgs = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json()]
        new = [m for m in msgs if "新功能" in m and "MVP 範圍" in m]
        assert new and all("撤回" not in m for m in new)               # 判斷為新功能時，不叫使用者去撤回
        # 後端一定建立新的 select_mvp 把關點，也有推 checkpoint_created
        cps = [x for x in c.get(f"/api/projects/{pid}/checkpoints").json() if x["kind"] == "select_mvp"]
        assert len(cps) == 2 and cps[-1]["status"] == "pending" and not cps[-1]["superseded"]
        ev = [e for e in db.events_after(pid, 0) if e["type"] == "checkpoint_created" and e["data"]["kind"] == "select_mvp"]
        assert len(ev) == 2 and ev[-1]["data"]["id"] == cps[-1]["id"]
        assert s["waiting_for"] == {"type": "checkpoint", "checkpoint_id": cps[-1]["id"]}


def test_fix_skips_mvp_and_style_gates():
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="fix")
        kinds_before, n = _kinds(pid), len(_labels(pid))
        s = decide({"option_ids": ["revise"], "text": "搜尋框沒有反應"})
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "trial"
        assert _labels(pid)[n:] == ["triage", "revise", "fix", "verify"]       # 沒有 pm_mvp／design／finalize
        assert _kinds(pid) == kinds_before + ["trial"]                         # 沒有新的 select_mvp／select_style
        assert s["round"] == 1
        msgs = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json()]
        assert any("修正現有功能" in m and "如果你要的其實是新功能，請按「撤回這個決定」" in m for m in msgs)
        # 修正完還是能交付
        s = decide({"option_ids": ["accept"]})
        assert s["status"] == "delivered"


def test_fix_carries_user_words_to_agents(monkeypatch):
    from backend.app import registry
    seen = {}

    def spy(key):
        orig = registry.FAKES[key]

        def run(state):
            if state.get("task") in ("revise", "fix"):
                seen[state["task"]] = state.get("feedback_for")
            return orig(state)
        monkeypatch.setitem(registry.FAKES, key, run)
    spy("uiux"); spy("dev")
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="fix")
        decide({"option_ids": ["revise"], "text": "語音輸入頁沒有麥克風按鈕"})
    for task, owner in (("revise", "uiux"), ("fix", "dev")):
        fb = seen[task]
        assert fb["user_note"] == "語音輸入頁沒有麥克風按鈕"
        assert any(i["owner"] == owner and "麥克風" in i["note"] and i["status"] == "fail" for i in fb["issues"])


def test_fix_dev_only_skips_uiux_revise():
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="fix", fake_triage_targets=["dev"])
        n = len(_labels(pid))
        s = decide({"option_ids": ["revise"], "text": "按了沒反應"})
        assert _labels(pid)[n:] == ["triage", "fix", "verify"]


def test_page_structure_change_rebuilds_instead_of_patch():
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="fix", fake_revise_add_page=True)
        n = len(_labels(pid))
        s = decide({"option_ids": ["revise"], "text": "要有語音輸入頁"})
        assert _labels(pid)[n:] == ["triage", "revise", "build", "verify"]     # build（依新規格重產），不是 fix（patch）
        assert s["pending_checkpoint"]["kind"] == "trial"


def test_triage_failure_falls_back_to_mvp(monkeypatch):
    from backend.app import registry

    def boom(state):
        raise RuntimeError("503 UNAVAILABLE high demand")
    monkeypatch.setitem(registry.FAKES, "pm_triage", boom)
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="fix")
        s = decide({"option_ids": ["revise"], "text": "想要語音"})
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "select_mvp"   # 不卡住，走原流程
        msgs = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json()]
        assert any("沒辦法自動判斷" in m for m in msgs)


def test_bad_triage_output_is_rejected_then_falls_back(monkeypatch):
    from backend.app import registry
    monkeypatch.setitem(registry.FAKES, "pm_triage", lambda st: {**st, "feedback_triage": {"kind": "fix", "targets": [], "summary": ""}})
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c)
        s = decide({"option_ids": ["revise"], "text": "x"})
        assert s["pending_checkpoint"]["kind"] == "select_mvp"
        failed = [t for t in db.list_tasks(pid) if t["status"] == "failed"]
        assert failed and failed[-1]["task"] == "triage" and failed[-1]["error_kind"] == "validation"


def test_mixed_items_fix_now_new_feature_reported(monkeypatch):
    from backend.app import registry

    def mixed(st):
        st["feedback_triage"] = {"kind": "fix", "targets": ["dev"], "summary": "混合",
                                 "items": [{"kind": "fix", "targets": ["dev"], "quote": "按鈕沒反應", "maps_to": "/", "summary": "a"},
                                           {"kind": "new_feature", "targets": [], "quote": "信用卡付款", "maps_to": None, "summary": "b"}]}
        return st
    monkeypatch.setitem(registry.FAKES, "pm_triage", mixed)
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c)
        s = decide({"option_ids": ["revise"], "text": "按鈕沒反應，還要信用卡付款"})
        assert s["pending_checkpoint"]["kind"] == "trial"
        msgs = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json()]
        assert any("信用卡付款" in m and "這一輪不會處理" in m for m in msgs)


def test_reopen_preview_has_trial_scenarios_and_reopen_still_works():
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="fix")
        trial1 = s["pending_checkpoint"]["id"]
        s = decide({"option_ids": ["revise"], "text": "搜尋壞了"})
        pv = c.get(f"/api/projects/{pid}/checkpoints/{trial1}/reopen-preview").json()
        assert "rerun_stages" in pv and "estimated_cost_usd" in pv                    # 舊欄位保留
        sc = {x["choice"]: x for x in pv["scenarios"]}
        assert sc["fix"]["tasks"] == ["triage", "revise", "fix", "verify"] and sc["fix"]["human_gates"] == 0
        assert sc["new_feature"]["human_gates"] == 2 and "pm_mvp" in sc["new_feature"]["tasks"]
        assert sc["fix"]["never_run"] == []                                            # 這 4 種都跑過
        assert "design" not in sc["fix"]["never_run"]
        r = c.post(f"/api/projects/{pid}/checkpoints/{trial1}/reopen?wait=true", json={"acknowledge_cost": True})
        assert r.status_code < 300 and r.json()["pending_checkpoint"]["kind"] == "trial"
    # 非 trial 把關點沒有 scenarios
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c)
        mvp = [x for x in c.get(f"/api/projects/{pid}/checkpoints").json() if x["kind"] == "select_mvp"][0]["id"]
        assert c.get(f"/api/projects/{pid}/checkpoints/{mvp}/reopen-preview").json()["scenarios"] is None


def test_fix_then_acceptance_reject_loop_still_capped():
    """修正後驗收若又退回，仍受 3 輪上限（fake 驗收永遠退回 → 第 3 輪後交給使用者）。"""
    from backend.app import registry

    def always_fail(state):
        rnd = state.get("round", 0) + 1
        crit = state["idea_brief"]["acceptance_criteria"]
        res = [{"criterion_id": c["id"], "status": "fail" if i == 0 else "pass", "owner": "dev" if i == 0 else None, "note": ""} for i, c in enumerate(crit)]
        state["acceptance_report"] = {"poc_version": state["poc_build"]["version"], "results": res, "verdict": "fail", "round": rnd}
        return state
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="fix")
        registry.FAKES["verify"] = always_fail
        try:
            s = decide({"option_ids": ["revise"], "text": "x"})
        finally:
            from backend.app.fakes import research as f_research
            registry.FAKES["verify"] = f_research.verify
        assert s["pending_checkpoint"]["kind"] == "trial" and s["pending_checkpoint"]["context"]["escalated"] and s["round"] == 3


def test_new_capability_unsupported_is_honest_and_returns_to_trial():
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="new_capability", fake_capability="unsupported")
        n = len(_labels(pid))
        s = decide({"option_ids": ["revise"], "text": "幫我即時查股價"})
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "trial"
        assert _labels(pid)[n:] == ["triage"]                                  # 不交給 UIUX／Dev，也不重選 MVP
        msgs = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json()]
        assert any("POC 執行時不能連網，只能用模擬資料，並清楚標示是模擬的" in m for m in msgs)
        tn = s["pending_checkpoint"]["context"]["trial_notes"]
        assert any(i["name"].startswith("這個 POC 做不到：") and "原因：" in i["detail"] for i in tn["not_implemented"]), tn["not_implemented"]


def test_new_capability_web_lookup_goes_uiux_then_lookup_then_rebuild(monkeypatch):
    from backend.app import registry
    plan = [{"id": "lk1", "subjects": ["A"], "topics": [{"key": "副作用"}]}]
    orig = registry.FAKES["uiux"]

    def uiux(s):
        s = orig(s)
        if s.get("task") == "revise":
            s["design_spec"]["lookup_plan"] = plan
            s["design_spec"]["pages"][0]["components"].append({"type": "ai_lookup", "plan_id": "lk1"})
        return s
    monkeypatch.setitem(registry.FAKES, "uiux", uiux)
    with TestClient(app) as c:
        pid, s, decide = _to_trial(c, fake_triage="new_capability")
        n = len(_labels(pid))
        s = decide({"option_ids": ["revise"], "text": "藥品要能自動查副作用"})
        assert s["pending_checkpoint"]["kind"] == "trial"
        assert _labels(pid)[n:] == ["triage", "revise", "lookup", "build", "verify"]
        assert db.get_artifact(pid, "lookup_data")["status"] in ("offline", "ok", "partial", "failed")
        assert any(a.get("source") == "feedback" for a in db.get_artifact(pid, "idea_brief")["acceptance_criteria"])
