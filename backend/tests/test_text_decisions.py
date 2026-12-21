"""把關點「選項＋補充文字」不能丟掉文字：確認需求（approve＋文字＝要求修改）、選 MVP（文字成為一條使用者補充）、試用接受（＋文字＝調整要求）。"""
import pytest
from fastapi.testclient import TestClient

from backend.app import registry
from backend.app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "versions"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "evidence"))


def _start(c, **opts):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0, **opts}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    return pid, s


def _decide(c, pid, s, ids, text=""):
    cp = s["pending_checkpoint"]
    return c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ids, "text": text}).json()


def test_approve_brief_with_text_is_treated_as_revise_and_card_says_so():
    seen = []
    orig = registry.FAKES["pm_clarify"]

    def spy(state):
        seen.append(state.get("user_feedback"))
        return orig(state)
    registry.FAKES["pm_clarify"] = spy
    try:
        with TestClient(app) as c:
            pid, s = _start(c)
            assert s["pending_checkpoint"]["kind"] == "confirm_brief" and s["pending_checkpoint"]["context"]["revision"] is None
            s = _decide(c, pid, s, ["approve"], "AI 輸出的文字要用語音唸出來")
            cp = s["pending_checkpoint"]
            assert cp["kind"] == "confirm_brief"                                           # 沒有直接往下走：再確認一次
            assert "補充已經加進需求書" in cp["question"] and cp["context"]["revision"]["source"] == "approve_with_text"
            assert "AI 輸出的文字要用語音唸出來" in seen                                    # PM Agent 收到補充文字
            msgs = c.get(f"/api/projects/{pid}/messages").json()
            assert any("補充" in m["content"] and m["role"] == "assistant" for m in msgs)
            s = _decide(c, pid, s, ["approve"])                                            # 第二次單純確認 → 進研究
            assert s["pending_checkpoint"]["kind"] == "select_mvp"
    finally:
        registry.FAKES["pm_clarify"] = orig


def test_approve_brief_without_text_or_blank_text_goes_on():
    with TestClient(app) as c:
        pid, s = _start(c)
        s = _decide(c, pid, s, ["approve"], "   ")
        assert s["pending_checkpoint"]["kind"] == "select_mvp"


def test_mvp_text_becomes_a_user_note_scope_item():
    got = {}
    orig = registry.FAKES["uiux"]

    def spy(state):
        got.setdefault("mvp", state.get("selected_mvp"))
        return orig(state)
    registry.FAKES["uiux"] = spy
    try:
        with TestClient(app) as c:
            pid, s = _start(c)
            s = _decide(c, pid, s, ["approve"])
            s = _decide(c, pid, s, ["mvp-1"], "請加上語音朗讀")
            assert s["pending_checkpoint"]["kind"] == "select_style"
        notes = [m for m in got["mvp"] if m.get("user_note")]
        assert len(notes) == 1 and notes[0]["description"] == "請加上語音朗讀" and any(not m.get("user_note") for m in got["mvp"])
    finally:
        registry.FAKES["uiux"] = orig


def test_trial_accept_with_text_goes_to_triage_not_delivered():
    with TestClient(app) as c:
        pid, s = _start(c, fake_triage="fix")
        for ids in (["approve"], ["mvp-1"], None):
            s = _decide(c, pid, s, ids or [s["pending_checkpoint"]["options"][0]["id"]])
        assert s["pending_checkpoint"]["kind"] == "trial"
        s = _decide(c, pid, s, ["accept"], "首頁的按鈕再大一點")
        assert s["status"] != "delivered"
        msgs = c.get(f"/api/projects/{pid}/messages").json()
        assert any("當成調整要求" in m["content"] for m in msgs)
        assert any(m["role"] == "assistant" and "修正" in m["content"] for m in msgs)       # 分流有處理（fix）
        s = c.get(f"/api/projects/{pid}").json()
        # 之後再單純接受就會交付
        if s.get("pending_checkpoint") and s["pending_checkpoint"]["kind"] == "trial":
            s = _decide(c, pid, s, ["accept"])
            assert s["status"] == "delivered"


def test_new_feature_selected_from_feedback_becomes_an_ac_in_new_brief_version():
    with TestClient(app) as c:
        pid, s = _start(c, fake_triage="new_feature", fake_triage_at=["/"])
        for ids in (["approve"], ["mvp-1"], None):
            s = _decide(c, pid, s, ids or [s["pending_checkpoint"]["options"][0]["id"]])
        assert s["pending_checkpoint"]["kind"] == "trial"
        v0 = c.get(f"/api/projects/{pid}/artifacts/idea_brief").json()
        s = _decide(c, pid, s, ["revise"], "首頁要像 ChatGPT 可以對話")
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "select_mvp" and any(o["id"] == "mvp-new-1" for o in cp["options"])
        s = _decide(c, pid, s, ["mvp-new-1"])
        v1 = c.get(f"/api/projects/{pid}/artifacts/idea_brief").json()
        assert v1["version"] > v0["version"]
        new = [a for a in v1["acceptance_criteria"] if a.get("source") == "feedback"]
        assert len(new) == 1 and new[0]["description"] and new[0]["type"] in ("functional", "visual") and new[0]["maps_to_feature"] == "首頁要像 ChatGPT 可以對話"[:40]
        assert "「首頁要像 ChatGPT 可以對話」" not in new[0]["description"]               # 原話不放進「」（#1 會把「」內當畫面測試字串）
        assert len(v1["acceptance_criteria"]) == len(v0["acceptance_criteria"]) + 1 and new[0]["id"] not in {a["id"] for a in v0["acceptance_criteria"]}
        assert any("驗收條件" in m["content"] and new[0]["id"] in m["content"] for m in c.get(f"/api/projects/{pid}/messages").json())
        assert s["pending_checkpoint"]["kind"] == "select_style" or s["status"] in ("waiting", "delivered")
        # 驗收報告也要涵蓋這條 AC（fake verify 逐條判定，contracts 要求全覆蓋）
        s = c.get(f"/api/projects/{pid}").json()
        while s["status"] == "waiting" and s["pending_checkpoint"]["kind"] != "trial":
            s = _decide(c, pid, s, [s["pending_checkpoint"]["options"][0]["id"]])
        ar = c.get(f"/api/projects/{pid}/artifacts/acceptance_report").json()
        assert new[0]["id"] in {r["criterion_id"] for r in ar["results"]}


def test_select_style_accepts_text_and_records_style_note(monkeypatch):
    from backend.app import db
    with TestClient(app) as c:
        pid, s = _start(c)
        s = _decide(c, pid, s, ["approve"])
        s = _decide(c, pid, s, ["mvp-1"])
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "select_style" and cp["allow_text"] is True and "style_previews" not in cp["context"]     # 預設不建真預覽
        sid = cp["options"][0]["id"]
        s = _decide(c, pid, s, [sid], "字再大一點")
        msgs = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json()]
        assert any("並要求調整：字再大一點" in m for m in msgs)
        assert s["pending_checkpoint"]["kind"] == "trial" or s["status"] in ("waiting", "delivered")                 # 沒有多一個關卡、沒有重跑風格提案


def test_select_style_previews_wiring(monkeypatch):
    from backend.app import graph
    calls = []

    def fake(spec, options, pid, base_url=None, **k):
        assert k.get("time_limit")
        calls.append((pid, [o["id"] for o in options], base_url))
        return {options[0]["id"]: {"preview_url": "u", "screens": [{"route": "/", "name": "首頁", "image_url": "u/_style/1.png"}], "metrics": {"contrast": 7.1}},
                options[1]["id"]: {"preview_url": None, "screens": [], "metrics": {}, "error": "這個提案的原型沒有建置成功"}}
    import types, sys
    mod = types.ModuleType("backend.agents.dev.style_previews")
    mod.build_style_previews = fake
    monkeypatch.setitem(sys.modules, "backend.agents.dev.style_previews", mod)
    monkeypatch.setenv("IDEA2POC_STYLE_PREVIEWS", "1")
    with TestClient(app) as c:
        pid, s = _start(c)
        s = _decide(c, pid, s, ["approve"])
        s = _decide(c, pid, s, ["mvp-1"])
        sp = s["pending_checkpoint"]["context"]["style_previews"]
        assert len(calls) == 1 and calls[0][0] == pid and len(sp) == 3
        first = next(iter(sp.values()))
        assert first["screens"][0]["image_url"] == "u/_style/1.png" and first["metrics"] == {"contrast": 7.1} and first["error"] is None
        assert any(v["error"] for v in sp.values())
    assert graph.style_previews_on({"options": {"style_previews": False}}) is False


def test_style_previews_timeout_does_not_block_and_marks_no_screenshot(monkeypatch):
    import sys, time, types
    def slow(*a, **k):
        time.sleep(8)
        return {}
    mod = types.ModuleType("backend.agents.dev.style_previews")
    mod.build_style_previews = slow
    monkeypatch.setitem(sys.modules, "backend.agents.dev.style_previews", mod)
    monkeypatch.setenv("IDEA2POC_STYLE_PREVIEWS", "1")
    monkeypatch.setenv("STYLE_PREVIEWS_TIMEOUT", "0.3")
    with TestClient(app) as c:
        pid, s = _start(c)
        s = _decide(c, pid, s, ["approve"])
        t0 = time.time()
        s = _decide(c, pid, s, ["mvp-1"])
        sp = s["pending_checkpoint"]["context"]["style_previews"]
        assert time.time() - t0 < 7 and sp and all(v["error"] == "這個提案還沒有實際截圖" and v["screens"] == [] for v in sp.values())
