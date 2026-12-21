"""build 前查資料（ai_lookup）：計畫整理、誠實規則、圖上的接線、開關、trial_notes 分類。"""
import os

from backend.app import lookup, trial_notes
from backend.app.contracts import validate

PLAN = [{"id": "lk1", "subjects": ["Amlodipine", "Amlodipine", "b", "c", "d", "e", "f"], "topics": [{"key": "副作用", "label": "副作用"}, {"key": "食物禁忌"}]}]
DESIGN = {"lookup_plan": PLAN, "pages": [{"name": "查藥", "components": [{"type": "ai_lookup", "plan_id": "lk1"}]}]}
SRC = {"url": "https://example.org/a", "title": "x", "retrieved_at": "2026-12-20"}


def _s(raw):
    s = {"design_spec": DESIGN, "lookup_data": raw}
    lookup.normalize(s)
    return s["lookup_data"]


def test_plan_limits_and_medical_disclaimer():
    p = lookup.plan_of(DESIGN)
    assert p[0]["subjects"] == ["Amlodipine", "b", "c", "d", "e"]          # 去重、最多 5 個
    d = _s({})
    assert d["disclaimer"] == "僅供參考，請以醫師、藥師、獸醫師等專業人員說明為準" and d["status"] == "failed" and len(d["not_found"]) == 5


def test_honesty_no_source_means_not_found():
    d = _s({"items": [{"plan_id": "lk1", "subject": "Amlodipine", "aliases": ["脈優"],
                       "topics": {"副作用": {"found": True, "text": "頭暈", "sources": [SRC]},
                                  "食物禁忌": {"found": True, "text": "沒出處的編造", "sources": []}}}]})
    it = d["items"][0]
    assert it["topics"]["副作用"]["found"] and it["aliases"] == ["脈優"]
    assert it["topics"]["食物禁忌"] == {"found": False, "text": "", "sources": []}
    assert d["status"] == "partial" and "Amlodipine" not in d["not_found"] and "b" in d["not_found"] and d["searched_at"]


def test_off_and_fake_are_honest(monkeypatch):
    s = {"design_spec": DESIGN, "options": {"lookup": "off"}}
    from backend.app import registry
    fn, real = registry.get_agent("lookup", s)
    assert not real
    s = fn(s); lookup.normalize(s)
    assert s["lookup_data"]["status"] == "off" and not any(t["found"] for i in s["lookup_data"]["items"] for t in i["topics"].values())
    s2 = lookup.fake_lookup({"design_spec": DESIGN}); lookup.normalize(s2)
    assert s2["lookup_data"]["status"] == "offline"
    assert lookup.lookup_on({"options": {"lookup": "on"}}) and not lookup.lookup_on({"options": {"lookup": "off"}})
    monkeypatch.setenv("IDEA2POC_LOOKUP", "0")
    assert not lookup.lookup_on({})


def test_contract_validates_artifact():
    s = {"project_id": "p", "design_spec": DESIGN, "lookup_data": {}}
    assert "lookup_data" in validate("lookup", None, s, ["lookup_data"], 0)


def test_trial_notes_classification():
    ok = _s({"items": [{"plan_id": "lk1", "subject": "Amlodipine", "topics": {"副作用": {"found": True, "text": "頭暈", "sources": [SRC]}}}]})
    n = trial_notes.build("p", {}, {}, DESIGN, None, lookup_data=ok)
    assert [i["source"] for i in n["looked_up"]] == ["lookup"] and "b" in n["lookup_not_found"] and n["lookup_disclaimer"]
    assert not any(i["source"] == "lookup_empty" for i in n["not_implemented"]) and not n["simulated"]
    off = _s({"status": "offline"})
    n2 = trial_notes.build("p", {}, {}, DESIGN, None, lookup_data=off)
    assert not n2["looked_up"] and any(i["source"] == "lookup_empty" and "原因：" in i["detail"] and "沒有查到資料" in i["detail"] for i in n2["not_implemented"])
    for st in ("off", "failed"):
        n3 = trial_notes.build("p", {}, {}, DESIGN, None, lookup_data={"status": st, "items": [], "not_found": ["a"], "note": ""})
        assert any("原因：" in i["detail"] for i in n3["not_implemented"] if i["source"] == "lookup_empty")
    assert trial_notes.build("p", {}, {}, {"pages": []}, None)["lookup_not_found"] == []


def _flow(monkeypatch, tmp_path, **opts):
    from fastapi.testclient import TestClient
    from backend.app import registry
    from backend.app.main import app
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "e"))
    orig = registry.FAKES["uiux"]

    def uiux(s):
        s = orig(s)
        if s.get("task") == "finalize" and s.get("design_spec"):
            s["design_spec"]["lookup_plan"] = PLAN
            s["design_spec"]["pages"][0]["components"].append({"type": "ai_lookup", "plan_id": "lk1"})
        return s
    monkeypatch.setitem(registry.FAKES, "uiux", uiux)
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0, "pain_gate": False, **opts}}).json()
        pid = s["id"]
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
        for _ in range(8):
            if s["status"] == "delivered":
                break
            cp = s["pending_checkpoint"]
            ids = [cp["options"][0]["id"]] if cp["kind"] in ("select_mvp", "select_style") else ["accept"] if cp["kind"] == "trial" else ["approve"]
            r = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ids, "text": ""})
            s = r.json()
        from backend.app import db
        return s, db.get_artifact(pid, "lookup_data"), db.get_artifact(pid, "poc_build")


def test_flow_runs_lookup_between_design_and_build(monkeypatch, tmp_path):
    s, lk, _ = _flow(monkeypatch, tmp_path)
    assert s["status"] == "delivered" and lk["status"] == "offline" and lk["not_found"] and "醫師" in lk["disclaimer"]


def test_flow_lookup_off_still_leaves_an_honest_record(monkeypatch, tmp_path):
    s, lk, _ = _flow(monkeypatch, tmp_path, lookup="off")
    assert s["status"] == "delivered" and lk["status"] == "off"
