"""USER-FB：修正回饋變成必查的驗收條件；沒有真的改變行為（或只有宣稱資料來源的文字）不能判通過。"""
from backend.app import feedback_guard as fg, graph

BRIEF = {"acceptance_criteria": [{"id": "AC-1", "description": "x", "type": "functional"},
                                 {"id": "AC-2", "description": "回饋", "type": "functional", "source": "feedback"}]}


def _s(applied, src=None, lookup=None, kind="fix"):
    return {"idea_brief": BRIEF, "feedback_log": [{"kind": kind, "targets": ["dev"], "closed": False}], "_fix_applied": applied,
            "poc_build": {"source_path": src}, "lookup_data": lookup,
            "acceptance_report": {"verdict": "pass", "results": [{"criterion_id": "AC-1", "status": "pass"}, {"criterion_id": "AC-2", "status": "pass", "note": "已滿足"}]}}


def test_unapplied_fix_cannot_pass():
    s = _s(False)
    assert fg.guard(s) == ["AC-2"]
    r = {x["criterion_id"]: x for x in s["acceptance_report"]["results"]}
    assert r["AC-2"]["status"] == "fail" and r["AC-2"]["owner"] == "dev" and r["AC-1"]["status"] == "pass"
    assert s["acceptance_report"]["verdict"] == "fail"


def test_applied_fix_stays_pass_and_non_fix_rounds_untouched():
    assert fg.guard(_s(True)) == []
    assert fg.guard(_s(False, kind="new_feature")) == []


def test_fake_source_claim_fails_unless_lookup_data_backs_it(tmp_path):
    (tmp_path / "App.tsx").write_text("<p>資料已從衛福部爬取</p>", "utf-8")
    assert fg.guard(_s(True, str(tmp_path))) == ["AC-2"]
    assert fg.guard(_s(True, str(tmp_path), {"status": "ok"})) == []
    (tmp_path / "App.tsx").write_text("<p>示範版沒有查到資料</p>", "utf-8")
    assert fg.guard(_s(True, str(tmp_path))) == []


def test_fix_acs_added_once_from_feedback(monkeypatch, tmp_path):
    from backend.app import db
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    db.init_db()
    pid = db.create_project("x", "x", {})["id"]
    s = {"project_id": pid, "idea_brief": {"title": "t", "acceptance_criteria": [{"id": "AC-1", "description": "a", "type": "functional"}], "must_have": ["m"]},
         "feedback_triage": {"targets": ["dev"]}}
    graph._fix_acs(s, [{"kind": "fix", "targets": ["dev"], "quote": "藥品要能查副作用"}])
    graph._fix_acs(s, [{"kind": "fix", "targets": ["dev"], "quote": "藥品要能查副作用"}])
    acs = s["idea_brief"]["acceptance_criteria"]
    assert [a["id"] for a in acs] == ["AC-1", "AC-2"] and acs[1]["source"] == "feedback" and "藥品要能查副作用" in acs[1]["description"]
    assert "「" not in acs[1]["description"] and "不算通過" in acs[1]["description"]
