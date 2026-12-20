"""外殼用的派生欄位：snapshot.mode／status_label／pending_action（等你回答／等你決定），GET /projects 每筆都有。"""
from fastapi.testclient import TestClient

from backend.app.main import app


def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "e"))


def test_pending_action_follows_the_flow(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()
        pid = s["id"]
        assert s["mode"] == "0to1"
        a = s["pending_action"]                                            # 等你回答：第 1 題，共 2 題
        assert a["type"] == "answer" and a["kind"] == "clarify" and a["label"] == "等你回答" and a["index"] == 1 and a["total"] == 2
        assert a["checkpoint_id"] is None and a["question"] == "主要使用者是哪一群人？" and s["status_label"] == "0→1・等你回覆"
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
        a = s["pending_action"]                                            # 等你決定：confirm_brief
        assert a["type"] == "decide" and a["kind"] == "confirm_brief" and a["label"] == "等你決定"
        assert a["checkpoint_id"] == s["pending_checkpoint"]["id"] and a["index"] is None and s["status_label"] == "0→1・等你確認需求"
        lst = [x for x in c.get("/api/projects").json() if x["id"] == pid][0]  # 清單每筆都有（膠囊找第一個非 null 的）
        assert lst["pending_action"] == a and lst["status_label"] == s["status_label"]
        cp = s["pending_checkpoint"]
        s = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ["approve"]}).json()
        assert s["pending_action"]["kind"] == "select_mvp" and s["status_label"] == "0→1・等你選方案"
        while s["pending_checkpoint"]:                                      # 一路答到交付
            cp = s["pending_checkpoint"]
            ids = {"select_mvp": [cp["options"][0]["id"]], "select_style": [cp["options"][0]["id"]], "trial": ["accept"]}.get(cp["kind"], ["approve"])
            s = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ids}).json()
        assert s["status"] == "delivered" and s["pending_action"] is None and s["status_label"] == "0→1・已結案"


def test_running_project_has_stage_label_and_no_action(monkeypatch, tmp_path):
    _env(monkeypatch, tmp_path)
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"idea": "x", "options": {}}).json()["id"]
        s = c.get(f"/api/projects/{pid}").json()
        assert s["mode"] == "0to1" and isinstance(s["status_label"], str) and s["status_label"].startswith("0→1・")
        assert s["status"] != "waiting" or s["pending_action"] is not None
