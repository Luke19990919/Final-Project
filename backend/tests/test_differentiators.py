"""ResearchReport.differentiators 與 MvpSuggestion.differentiator_ref 的契約降級。"""
from backend.app import contracts
from shared.schemas import ResearchReport


def _rr(**kw):
    base = {"keywords": [], "competitors": [{"name": f"c{i}"} for i in range(3)],
            "mvp_suggestions": [{"id": "mvp-1", "title": "a", "priority": "must"}]}
    base.update(kw)
    return base


def _run(r):
    s = {"research_report": r, "idea_brief": {"must_have": ["x"]}}
    contracts.degrade_research(s)
    return s["research_report"]


def test_missing_differentiators_gives_empty_list_and_warning():
    r = _run(_rr())
    assert r["differentiators"] == [] and any("差異化" in w for w in r["warnings"])


def test_ids_filled_unsupported_and_empty_feature_dropped():
    r = _run(_rr(differentiators=[{"feature": "A", "evidence": []}, {"feature": "  "},
                                  {"id": "diff-9", "feature": "B", "evidence": [{"quote": "q", "source_type": "搜尋", "url": "https://x"}]}]))
    d = r["differentiators"]
    assert [x["id"] for x in d] == ["diff-1", "diff-9"] and d[0]["unsupported"] is True and not d[1].get("unsupported")
    assert not any("差異化" in w for w in r["warnings"])


def test_mvp_ref_kept_or_cleared():
    r = _run(_rr(differentiators=[{"feature": "A"}], mvp_suggestions=[
        {"id": "mvp-1", "title": "a", "source": "differentiator", "differentiator_ref": "diff-1"},
        {"id": "mvp-2", "title": "b", "source": "differentiator", "differentiator_ref": "diff-7"},
        {"id": "mvp-3", "title": "c", "differentiator_ref": "diff-1"}]))
    m = r["mvp_suggestions"]
    assert m[0]["differentiator_ref"] == "diff-1" and m[0]["source"] == "differentiator"
    assert m[1]["differentiator_ref"] is None and m[1]["source"] == "research"
    assert m[2]["source"] == "differentiator"


def test_schema_accepts_fields():
    from shared.schemas.models import Differentiator, MvpSuggestion
    assert Differentiator(feature="f").which_competitors == []
    assert MvpSuggestion(id="m", title="t", source="differentiator", differentiator_ref="diff-1").differentiator_ref == "diff-1"


def test_mvp_option_preview_carries_origin():
    from backend.app.graph import _build_mvp
    cp = _build_mvp({"project_id": "p", "mvp_candidates": [
        {"id": "m1", "title": "a", "source": "differentiator", "differentiator_ref": "diff-2"}, {"id": "m2", "title": "b"}]})
    assert cp["options"][0]["preview"] == {"source": "differentiator", "differentiator_ref": "diff-2"} and cp["options"][1]["preview"] is None


# ---- select_mvp 勾了 AI 差異化選項 → 補 1 條 AC（source=differentiator）
def _state(monkeypatch, tmp_path, selected):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "d.db"))
    from backend.app import db
    db.init_db() if hasattr(db, "init_db") else None
    brief = {"title": "t", "one_liner": "o", "must_have": ["刊登"], "acceptance_criteria": [{"id": "AC-1", "description": "能刊登", "type": "functional"}]}
    s = {"project_id": "pd1", "idea_brief": brief, "selected_mvp": selected,
         "research_report": {"differentiators": [{"id": "diff-1", "feature": "以課程搜尋教科書"}]}, "design_spec": {"pages": [], "nav": []}}
    return s


def _install(monkeypatch, fn):
    import sys, types
    mod = types.ModuleType("backend.agents.pm.feedback_acs")
    mod.criterion_for_differentiator = fn
    monkeypatch.setitem(sys.modules, "backend.agents.pm.feedback_acs", mod)
    import backend.agents.pm as pm_pkg
    monkeypatch.setattr(pm_pkg, "feedback_acs", mod, raising=False)


def _saved(monkeypatch):
    from backend.app import graph
    saved = {}
    monkeypatch.setattr(graph.db, "save_artifact", lambda pid, t, d, by: saved.setdefault(t, {**d, "version": 2}))
    monkeypatch.setattr(graph.events, "emit", lambda *a, **k: None)
    monkeypatch.setattr(graph, "_say", lambda *a, **k: None)
    return graph, saved


def test_picked_differentiator_adds_ac(monkeypatch, tmp_path):
    _install(monkeypatch, lambda d, pages, nav: {"description": f"能用{d['feature']}", "type": "functional"})
    graph, saved = _saved(monkeypatch)
    s = _state(monkeypatch, tmp_path, [{"id": "mvp-9", "title": "x", "source": "differentiator", "differentiator_ref": "diff-1"}])
    graph._differentiator_acs(s)
    acs = saved["idea_brief"]["acceptance_criteria"]
    assert acs[-1] == {"id": "AC-2", "description": "能用以課程搜尋教科書", "type": "functional", "maps_to_feature": "以課程搜尋教科書", "source": "differentiator"}
    assert "以課程搜尋教科書" in saved["idea_brief"]["must_have"]
    saved.clear()
    s["idea_brief"] = {"title": "t", "one_liner": "o", "acceptance_criteria": acs}      # 再勾一次：不重複補
    graph._differentiator_acs(s)
    assert "idea_brief" not in saved


def test_not_picked_adds_nothing(monkeypatch, tmp_path):
    _install(monkeypatch, lambda d, pages, nav: {"description": "x", "type": "functional"})
    graph, saved = _saved(monkeypatch)
    graph._differentiator_acs(_state(monkeypatch, tmp_path, [{"id": "mvp-1", "title": "刊登", "source": "research"}, {"id": "user-note", "title": "n"}]))
    assert saved == {}


def test_ac_failure_records_warning_not_error(monkeypatch, tmp_path):
    def boom(d, pages, nav):
        raise RuntimeError("x")
    _install(monkeypatch, boom)
    graph, saved = _saved(monkeypatch)
    graph._differentiator_acs(_state(monkeypatch, tmp_path, [{"id": "m", "title": "x", "source": "differentiator", "differentiator_ref": "diff-1"}]))
    b = saved["idea_brief"]
    assert len(b["acceptance_criteria"]) == 1 and any("以課程搜尋教科書" in w and "沒有產生驗收條件" in w for w in b["quality_warnings"])


def test_ac_schema_accepts_differentiator_source():
    from shared.schemas.models import AcceptanceCriterion
    assert AcceptanceCriterion(id="AC-2", description="d", type="functional", source="differentiator").source == "differentiator"


def test_inexact_ac_still_added_with_warning_and_no_exact_key(monkeypatch, tmp_path):
    _install(monkeypatch, lambda d, pages, nav: {"description": "使用「X」：畫面要看得到結果", "type": "functional", "exact": False})
    graph, saved = _saved(monkeypatch)
    graph._differentiator_acs(_state(monkeypatch, tmp_path, [{"id": "m", "title": "x", "source": "differentiator", "differentiator_ref": "diff-1"}]))
    b = saved["idea_brief"]
    assert "exact" not in b["acceptance_criteria"][-1] and b["acceptance_criteria"][-1]["source"] == "differentiator"
    assert any("沒有具體的操作示範" in w for w in b["quality_warnings"])


def test_differentiator_demo_field():
    from shared.schemas.models import Differentiator
    d = Differentiator(feature="f", demo={"how": "say", "input": "你好", "expect": ["回覆"]})
    assert d.demo.how == "say" and Differentiator(feature="f").demo is None


def test_picked_differentiator_with_demo_becomes_concrete_ac_in_real_flow(monkeypatch, tmp_path):
    """不用假函式：假研究產生帶 demo 的差異化 → select_mvp 勾它 → graph 用真的 criterion_for_differentiator 補出具體操作的 AC。"""
    from fastapi.testclient import TestClient
    from backend.app.main import app
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "大學生二手教科書交換平台"}).json()
        pid = s["id"]
        for t in ("同校", "面交"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
        s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json={"option_ids": ["approve"]}).json()
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "select_mvp"
        opt = next(o for o in cp["options"] if (o.get("preview") or {}).get("differentiator_ref") == "diff-1")
        assert opt["preview"]["source"] == "differentiator"
        c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": [opt["id"]]})
        brief = c.get(f"/api/projects/{pid}/artifacts/idea_brief").json()
    ac = [a for a in brief["acceptance_criteria"] if a.get("source") == "differentiator"]
    assert len(ac) == 1 and "用語音說「我要找線性代數的課本」" in ac[0]["description"] and "「線性代數」" in ac[0]["description"]
    assert ac[0]["type"] == "functional" and ac[0]["maps_to_feature"] == "以『課程』為單位搜尋教科書" and "exact" not in ac[0]
    assert not any("沒有具體的操作示範" in w for w in brief.get("quality_warnings") or [])
