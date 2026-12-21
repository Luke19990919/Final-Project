"""第 3 步：研究後的「採納痛點」關卡 select_pain（多選＋文字；數字全由程式從 research_report 算；預設開，options.pain_gate=false 或 IDEA2POC_PAIN_GATE=0 可關）。"""
import pytest
from fastapi.testclient import TestClient

from backend.app import registry
from backend.app.main import app

pytestmark = pytest.mark.pain_gate


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "e"))


def _to_brief(c, **opts):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0, **opts}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    return pid, s


def _decide(c, pid, s, ids, text=""):
    cp = s["pending_checkpoint"]
    return c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ids, "text": text}).json()


def test_gate_sits_between_research_and_mvp_with_program_computed_counts():
    seen = []
    orig = registry.FAKES["pm_mvp"]

    def spy(state):
        seen.append((state.get("selected_pain_points"), state.get("pain_note"), state.get("selected_pain_ids")))
        return orig(state)
    registry.FAKES["pm_mvp"] = spy
    try:
        with TestClient(app) as c:
            pid, s = _to_brief(c)
            s = _decide(c, pid, s, ["approve"])
            cp = s["pending_checkpoint"]
            assert cp["kind"] == "select_pain" and cp["multi_select"] and cp["allow_text"] and cp["stage"] == "research"
            assert s["pending_action"]["kind"] == "select_pain" and s["status_label"] == "0→1・等你確認痛點"
            ctx = cp["context"]
            assert ctx["default_selected"] == [o["id"] for o in cp["options"]] == ["pain-1", "pain-2", "pain-3"]     # 預設全選（畫面勾好）
            p1, p3 = ctx["pain_points"][0], ctx["pain_points"][2]
            assert p1["evidence_count"] == 1 and p1["by_source"] == {"爬蟲": 1, "搜尋": 0, "AI推測": 0} and p1["quotes"][0]["url"]
            assert p1["frequency_estimate"] == 42 and p1["frequency_label"] == "AI 估計"                              # 模型估的數字要標 AI 估計
            assert p3["evidence_count"] == 0 and p3["unsupported"] is True and p3["quotes"] == [] and p3["rationale"].startswith("AI 推測：")   # 沒佐證就是沒有，不補 AI推測 證據
            assert cp["options"][0]["description"] == "1 則引用：爬蟲1"
            s = _decide(c, pid, s, ["pain-1", "pain-3"], "老人家尤其怕麻煩")
            assert s["pending_checkpoint"]["kind"] == "select_mvp"
            said = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json() if m["role"] == "assistant"][-3:]
            assert any("2 個" in m and "另外 1 個先不做" in m and "老人家尤其怕麻煩" in m for m in said)
    finally:
        registry.FAKES["pm_mvp"] = orig
    assert seen[0][0] == ["教科書太貴、只用一學期", "面交時間地點難協調"] and seen[0][1] == "老人家尤其怕麻煩" and seen[0][2] == ["pain-1", "pain-3"]   # pm_mvp 讀得到被採納的痛點與 id


def test_gate_must_pick_at_least_one_and_valid_ids():
    with TestClient(app) as c:
        pid, s = _to_brief(c)
        s = _decide(c, pid, s, ["approve"])
        cp = s["pending_checkpoint"]
        assert c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision", json={"option_ids": []}).status_code == 422
        assert c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision", json={"option_ids": ["pain-9"]}).status_code == 422


def test_option_false_skips_the_gate_and_default_is_on(monkeypatch):
    with TestClient(app) as c:
        pid, s = _to_brief(c, pain_gate=False)
        s = _decide(c, pid, s, ["approve"])
        assert s["pending_checkpoint"]["kind"] == "select_mvp"
    from backend.app import graph        # 研究報告沒有痛點（契約本來就不允許）時也不會停在空的關卡
    assert graph.route_research({"s": {"research_report": {"pain_points": []}}}) == "pm_mvp"
    assert graph.route_research({"s": {"research_report": {"pain_points": [{"summary": "x"}]}}}) == "gate_pain"       # 測試把環境變數設成 1
    monkeypatch.delenv("IDEA2POC_PAIN_GATE")
    assert graph.route_research({"s": {"research_report": {"pain_points": [{"summary": "x"}]}}}) == "gate_pain"        # 預設開
    monkeypatch.setenv("IDEA2POC_PAIN_GATE", "0")
    assert graph.route_research({"s": {"research_report": {"pain_points": [{"summary": "x"}]}}}) == "pm_mvp"
    assert graph.route_research({"s": {"options": {"pain_gate": True}, "research_report": {"pain_points": [{"summary": "x"}]}}}) == "gate_pain"
    assert graph.route_research({"s": {"options": {"pain_gate": False}, "research_report": {"pain_points": [{"summary": "x"}]}}}) == "pm_mvp"


def test_pain_gate_can_be_reopened():
    with TestClient(app) as c:
        pid, s = _to_brief(c)
        s = _decide(c, pid, s, ["approve"])
        pain = s["pending_checkpoint"]
        s = _decide(c, pid, s, ["pain-1"])
        assert s["pending_checkpoint"]["kind"] == "select_mvp"
        prev = c.get(f"/api/projects/{pid}/checkpoints/{pain['id']}/reopen-preview").json()
        assert prev["blocked_reason"] in (None, "") and prev["rerun_stages"]
        r = c.post(f"/api/projects/{pid}/checkpoints/{pain['id']}/reopen?wait=true", json={"acknowledge_cost": True}).json()
        assert r["pending_checkpoint"]["kind"] == "select_pain" and r["pending_checkpoint"]["id"] != pain["id"]
