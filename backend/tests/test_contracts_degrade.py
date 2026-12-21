"""模型輸出不夠時降級交出（PM 12/21 核准）：競品不足、MVP 建議為空都不讓專案失敗，並在 warnings 照實寫。"""
import pytest

from backend.app import contracts

BRIEF = {"title": "t", "one_liner": "o", "must_have": ["記帳", "查詢"], "acceptance_criteria": [{"id": "AC-1", "description": "d"}]}
PAIN = [{"summary": "p", "evidence": [{"quote": "q", "source_type": "AI推測"}]}]


def _run(rr, brief=BRIEF):
    s = {"project_id": "p", "idea_brief": brief, "research_report": rr}
    return contracts.validate("research", None, s, ["research_report"], 0)["research_report"]


def test_fewer_than_three_competitors_delivered_with_warning(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    r = _run({"pain_points": PAIN, "competitors": [{"name": "A"}], "mvp_suggestions": [{"id": "mvp-1", "title": "x"}]})
    assert len(r["competitors"]) == 1 and any("只找到 1 家" in w for w in r["warnings"])
    r = _run({"pain_points": PAIN, "competitors": [], "mvp_suggestions": [{"id": "mvp-1", "title": "x"}]})
    assert any("沒有找到競品" in w for w in r["warnings"])


def test_three_competitors_no_warning(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    r = _run({"pain_points": PAIN, "competitors": [{"name": n} for n in "ABC"], "mvp_suggestions": [{"id": "mvp-1", "title": "x"}]})
    assert not any("競品" in w for w in r["warnings"])


def test_empty_mvp_falls_back_to_brief_features(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    r = _run({"pain_points": PAIN, "competitors": [{"name": n} for n in "ABC"], "mvp_suggestions": []})
    assert [m["title"] for m in r["mvp_suggestions"]] == ["記帳", "查詢"]
    assert all(m["source"] == "brief_features" and m["priority"] == "must" for m in r["mvp_suggestions"])
    assert any("需求書的必要功能" in w for w in r["warnings"])


def test_empty_mvp_and_no_brief_features_still_fails(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    with pytest.raises(contracts.ContractError) as e:
        _run({"pain_points": PAIN, "competitors": [], "mvp_suggestions": []}, {**BRIEF, "must_have": []})
    assert "mvp_suggestions" in str(e.value)
