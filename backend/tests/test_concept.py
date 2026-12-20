"""第 7 步概念書端點：唯讀、0 次 LLM、不編造（沒資料的段落標 unverified／not_generated，來源標清楚）。"""
from fastapi.testclient import TestClient

from backend.app import concept
from backend.app.main import app


def _walk(c, until):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    for kind, ids in until:
        cp = s["pending_checkpoint"]
        assert cp["kind"] == kind
        s = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ids or [cp["options"][0]["id"]]}).json()
    return pid, s


def test_concept_before_and_after_choosing_mvp(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x"}).json()["id"]
        assert c.get(f"/api/projects/{pid}/concept").status_code == 404             # 還沒有需求書
        pid, s = _walk(c, [("confirm_brief", ["approve"])])
        assert s["pending_checkpoint"]["kind"] == "select_mvp"
        k = c.get(f"/api/projects/{pid}/concept").json()                              # 還沒選 MVP
        sec = {x["id"]: x for x in k["sections"]}
        assert [x["id"] for x in k["sections"]] == ["one_liner", "audience", "value", "feasibility", "roadmap", "mvp", "risks"]
        assert sec["feasibility"]["status"] == "not_generated" and sec["risks"]["status"] == "not_generated" and not sec["risks"]["items"]
        assert k["built_from"]["mvp_selected"] is None and sec["mvp"]["status"] == "partial"
        assert any(i["text"] == "研究報告建議（還沒選）" for i in sec["mvp"]["items"])
        w = {f["key"]: f for f in k["five_w1h"]}
        assert w["when"]["text"] is None and w["where"]["text"] is None and w["who"]["text"] and sec["one_liner"]["status"] == "partial"   # 沒有的格子不編造
        assert {g["group"] for g in sec["roadmap"]["items"]} == {"must", "should", "could"}
        assert any(u["reason"] == "no_human_evidence" for u in k["unverified"])       # 沒有真人資料：一定要明說
        assert any(u["reason"] == "ai_guess" and "沒有真實引用" in u["text"] for u in k["unverified"])   # 假研究報告有一個 AI 推測的痛點
        assert any(u["reason"] == "open_question" for u in k["unverified"])
        s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json={"option_ids": ["mvp-1", "mvp-2"]}).json()
        k = c.get(f"/api/projects/{pid}/concept").json()
        sec = {x["id"]: x for x in k["sections"]}
        assert sec["mvp"]["status"] == "ready" and k["built_from"]["mvp_selected"] == ["刊登書籍", "依課程／書名搜尋"]
        kinds = {(i["kind"], i["label"]) for i in sec["mvp"]["items"] if i["kind"] in ("do", "dont")}
        assert ("do", "刊登書籍") in kinds and ("dont", "預約面交") in kinds and ("dont", "以書換書配對") in kinds
        assert k["stats"]["items"] == sum(len(x["items"]) for x in k["sections"])
        assert k["stats"]["human_verified"] == 0 and k["stats"]["ai_simulated"] == 0       # 沒有真人／模擬資料就是 0，不會被湊數


def test_ai_guess_fields_and_simulated_personas_are_labelled(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    from backend.app import db
    db.init_db()
    pid = db.create_project("x", "x", {})["id"]
    db.save_artifact(pid, "idea_brief", {"title": "t", "one_liner": "o", "target_users": ["長輩"], "pain_points": ["看不懂"], "must_have": ["拍藥袋"],
                                         "acceptance_criteria": [], "field_sources": {"target_users": "ai_guess", "must_have": "user"},
                                         "assumptions": [{"id": "a1", "kind": "demand", "text": "長輩願意自己查", "source": "ai_guess"}]}, "pm")
    db.save_artifact(pid, "persona_debate", {"source": "ai_simulated", "personas": [{"id": "p1", "name": "獨居阿姨", "role": "68 歲", "background": "一天吃三種藥"}]}, "research")
    k = concept.build(pid)
    sec = {x["id"]: x for x in k["sections"]}
    assert [(i["text"], i["source"]) for i in sec["audience"]["items"]] == [("長輩", "ai_guess"), ("68 歲：一天吃三種藥", "ai_simulated")]
    reasons = [(u["reason"], u["text"]) for u in k["unverified"]]
    assert ("simulated", "Persona 辯論是 AI 模擬的，不是真人說的") in reasons and any(r == "ai_guess" and "長輩願意自己查" in t for r, t in reasons)
    assert k["stats"]["ai_simulated"] == 1
