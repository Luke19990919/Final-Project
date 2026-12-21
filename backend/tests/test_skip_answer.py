"""第 2 步「略過」：answers 的值是 "__skip__"＝還沒說，不是答案；#0 看到的是 pm.skipped，不是 pm.answers。"""
from fastapi.testclient import TestClient

from backend.app import registry
from backend.app.main import app


def test_skipped_question_is_not_an_answer(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    seen = []
    orig = registry.FAKES["pm_clarify"]

    def spy(state):
        pm = state.get("pm", {})
        seen.append({"answers": dict(pm["answers"]) if pm.get("answers") is not None else None, "skipped": list(pm.get("skipped") or [])})
        return orig(state)
    monkeypatch.setitem(registry.FAKES, "pm_clarify", spy)
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "", "answers": {"q1": "同校大學生", "q2": "__skip__"}}).json()
        msgs = c.get(f"/api/projects/{pid}/messages").json()
        um = [m for m in msgs if m["role"] == "user"][-1]
        assert um["meta"] == {"skipped": ["q2"]} and um["content"] == "同校大學生" and "__skip__" not in um["content"]
        # 全部略過也會往下走（不卡在等回答），內容是「（略過）」
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "", "answers": {"q3": "__skip__"}}).json()
        um = [m for m in c.get(f"/api/projects/{pid}/messages").json() if m["role"] == "user"][-1]
        assert um["content"] == "（略過）" and um["meta"] == {"skipped": ["q3"]}
        assert s["pending_checkpoint"] and s["pending_checkpoint"]["kind"] == "confirm_brief"
    last = [x for x in seen if x["skipped"]]
    assert last[0]["answers"] == {"q1": "同校大學生"} and last[0]["skipped"] == [{"id": "q2", "text": "書本要怎麼交換？"}]
    assert last[1]["answers"] == {} and last[1]["skipped"][0]["id"] == "q3"


def test_multi_select_answers_are_joined_for_old_agents_and_kept_as_list(monkeypatch, tmp_path):
    """複選：answers[qid] 給 [選項文字…]。pm.answers 裡同一題是「、」串起的字串（舊 Agent 照讀），原始清單在 pm.answers_multi；空清單＝略過。"""
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    seen = []
    orig = registry.FAKES["pm_clarify"]

    def spy(state):
        pm = state.get("pm", {})
        seen.append({"answers": dict(pm["answers"]) if pm.get("answers") is not None else None, "multi": dict(pm.get("answers_multi") or {}),
                     "skipped": [x["id"] for x in pm.get("skipped") or []]})
        return orig(state)
    monkeypatch.setitem(registry.FAKES, "pm_clarify", spy)
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
        c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "", "answers": {"q1": ["同校大學生", "研究生"], "q2": [], "q3": "自由文字"}})
        um = [m for m in c.get(f"/api/projects/{pid}/messages").json() if m["role"] == "user"][-1]
        assert um["content"] == "同校大學生、研究生；自由文字" and um["meta"]["answers_multi"] == {"q1": ["同校大學生", "研究生"]} and um["meta"]["skipped"] == ["q2"]
    last = [x for x in seen if x["skipped"]][0]
    assert last["answers"] == {"q1": "同校大學生、研究生", "q3": "自由文字"} and last["multi"] == {"q1": ["同校大學生", "研究生"]}
