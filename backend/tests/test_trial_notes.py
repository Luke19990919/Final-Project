import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend.app import contracts, registry, trial_notes
from backend.app.main import app
from shared.schemas import TrialNotes


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "versions"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "evidence"))


def _meta(tmp_path, pid, gaps):
    d = tmp_path / "versions" / pid / "v1"
    d.mkdir(parents=True, exist_ok=True)
    (d / "poc_meta.json").write_text(json.dumps({"vocabulary_gaps": gaps}))


POC = {"version": 1, "preview_url": "http://127.0.0.1:4173/preview/p1/v1/", "source_path": "",
       "features_implemented": ["刊登書籍", "搜尋", "拍照辨識", "語音輸入"]}
BRIEF = {"constraints": ["POC 僅前端", "POC 以模擬方式呈現：語音輸入：按麥克風會填入標示「模擬」的示範內容"]}
DESIGN = {"pages": [{"name": "掃描頁", "components": ["搜尋框", {"type": "photo_capture"}, {"type": "voice_input"}, {"type": "ai_result"}]}]}
ACC = {"results": [
    {"criterion_id": "AC-1", "status": "pass", "note": ""},
    {"criterion_id": "SMOKE-1", "status": "pass", "note": "works｜刊登按鈕｜"},
    {"criterion_id": "SMOKE-2", "status": "fail", "note": "no_effect｜匯出按鈕｜按了沒有任何變化"},
    {"criterion_id": "SMOKE-3", "status": "fail", "note": "dead_link｜查看紀錄連結｜"},
    {"criterion_id": "SMOKE-4", "status": "fail", "note": "error｜送出表單｜"},
    {"criterion_id": "SMOKE-5", "status": "fail", "note": "nav_only_action｜儲存｜只換頁"},
    {"criterion_id": "SMOKE-6", "status": "fail", "note": "fake_page｜匯出成 PDF｜只有文字和換頁按鈕"},
]}


def test_build_three_lists_and_smoke_rate(tmp_path):
    _meta(tmp_path, "p1", [{"page": "掃描頁", "kind": "custom", "name": "拍照辨識", "description": "還不能真的辨識", "acceptance_ids": ["AC-3"]},
                           {"page": "首頁", "kind": "未知元件類型", "name": "", "description": ""}])
    n = trial_notes.build("p1", POC, BRIEF, DESIGN, ACC)
    TrialNotes(**n)                                                          # 通過嚴格 schema（extra=forbid）
    ni = {i["name"]: i for i in n["not_implemented"]}
    assert ni["拍照辨識"]["source"] == "custom_gap" and ni["拍照辨識"]["page"] == "掃描頁" and "辨識" in ni["拍照辨識"]["detail"]
    assert ni["首頁"]["source"] == "vocabulary_gap"                          # 沒有 name 就用頁名
    assert ni["匯出按鈕"]["source"] == "no_effect" and ni["查看紀錄連結"]["source"] == "dead_link" and ni["送出表單"]["source"] == "error"
    assert "儲存" not in ni                                                    # nav_only_action 不列入尚未實作
    sim = {i["name"]: i for i in n["simulated"]}
    assert sim["語音輸入"]["source"] == "constraint" and "模擬" in sim["語音輸入"]["detail"]
    assert sim["拍照／掃描辨識"]["source"] == "component" and sim["AI 產生的結果"]["page"] == "掃描頁"
    assert "語音輸入" not in {s["name"] for s in sim.values() if s["source"] == "component"}   # constraint 已涵蓋，不重複
    assert [u["name"] for u in n["usable"]] == ["刊登書籍", "搜尋"]            # 已列在②③的名稱不重複放進①
    assert ni["匯出成 PDF"]["source"] == "fake_page"                          # 頁面層級問題進尚未實作，但不計入可用率分母
    assert n["smoke"] == {"works": 1, "total": 5}
    ids = [i["id"] for k in ("usable", "not_implemented", "simulated") for i in n[k]]
    assert len(ids) == len(set(ids))


def test_build_with_nothing_is_valid_and_smoke_null():
    n = trial_notes.build("nope", None, None, None, None)
    assert n == TrialNotes().model_dump(mode="json") and n["smoke"] is None


def test_smoke_without_outcome_falls_back_to_status():
    r = trial_notes.parse_smoke([{"criterion_id": "SMOKE-1", "status": "pass", "note": "首頁按鈕"},
                                 {"criterion_id": "SMOKE-2", "status": "fail", "note": "刪除"}, {"criterion_id": "AC-1", "status": "pass"}])
    assert [(x["outcome"], x["label"]) for x in r] == [("works", "首頁按鈕"), ("no_effect", "刪除")]


def test_verify_contract_accepts_smoke_entries_but_not_unknown_ac():
    s = {"idea_brief": {"acceptance_criteria": [{"id": "AC-1"}]}, "poc_build": {"version": 1}}
    base = {"poc_version": 1, "verdict": "fail", "round": 1}
    ok = {**base, "results": [{"criterion_id": "AC-1", "status": "pass"}, {"criterion_id": "SMOKE-1", "status": "fail", "owner": "dev", "note": "no_effect｜x"}]}
    s["acceptance_report"] = ok
    assert "acceptance_report" in contracts.validate("verify", None, s, ["acceptance_report"], 0)
    s["acceptance_report"] = {**base, "results": [{"criterion_id": "AC-1", "status": "pass"}, {"criterion_id": "AC-9", "status": "pass"}], "verdict": "pass"}
    with pytest.raises(contracts.ContractError):
        contracts.validate("verify", None, s, ["acceptance_report"], 0)


def _to_trial(c, **opts):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0, **opts}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    for body in ({"option_ids": ["approve"]}, {"option_ids": ["mvp-1"]}, None):
        body = body or {"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]}
        s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
    return pid, s


def test_trial_checkpoint_context_carries_trial_notes_and_readme_has_lists(tmp_path, monkeypatch):
    orig = registry.FAKES["verify"]

    def with_smoke(state):
        out = orig(state)
        out["acceptance_report"]["results"] += [{"criterion_id": "SMOKE-1", "status": "pass", "note": "works｜搜尋按鈕｜"},
                                                {"criterion_id": "SMOKE-2", "status": "fail", "owner": "dev", "note": "no_effect｜匯出｜按了沒反應"}]
        out["acceptance_report"]["verdict"] = "fail"
        return out
    # 驗收退回只在第一次用 fake_rejections；這裡讓每輪都帶 SMOKE，第 3 輪升級給使用者
    monkeypatch.setitem(registry.FAKES, "verify", with_smoke)
    with TestClient(app) as c:
        pid, s = _to_trial(c)
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "trial"
        n = TrialNotes(**cp["context"]["trial_notes"])                          # 驗證過 schema
        assert n.smoke and n.smoke.total == 2 and n.smoke.works == 1
        assert [i.name for i in n.not_implemented] == ["匯出"] and n.not_implemented[0].source == "no_effect"
        assert n.usable                                                          # fake POC 有 features_implemented
        # ZIP README 也有三份清單
        ver = c.get(f"/api/projects/{pid}/artifacts/poc_build").json()["version"]
        d = tmp_path / "versions" / pid / f"v{ver}" / "dist"
        d.mkdir(parents=True)
        (d / "index.html").write_text("<html></html>")
        z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/projects/{pid}/deliverable.zip").content))
        readme = z.read(f"idea2poc_{pid}/README.md").decode()
        assert "## 試用前請知道" in readme and "1/2 項可正常使用" in readme
        rep = z.read(f"idea2poc_{pid}/驗收報告.md").decode()
        assert "需求驗收條件" in rep and "需求驗收條件" in readme and "功能巡檢 2 項中 1 項有問題" in readme
        assert "## 功能巡檢" in rep and "| 匯出 |" in rep and "| SMOKE-" not in rep    # 巡檢另列一節、不混進驗收條件表
        assert "可以試用的功能" in readme and "尚未實作的功能" in readme and "匯出" in readme and "以模擬方式呈現" in readme


def test_fake_switches_produce_visible_trial_notes():
    """Dev A 做畫面用：options.fake_smoke＋fake_simulated 的 fake 專案，trial 卡就有三份清單與 3/6 可用率。"""
    with TestClient(app) as c:
        pid, s = _to_trial(c, fake_smoke=True, fake_simulated=True)
        n = TrialNotes(**s["pending_checkpoint"]["context"]["trial_notes"])
        assert n.smoke and (n.smoke.works, n.smoke.total) == (3, 6)
        assert {i.source for i in n.not_implemented} == {"no_effect", "dead_link", "error", "fake_page"}
        assert [i.name for i in n.simulated] == ["語音輸入", "拍照／掃描辨識"]
        assert s["pending_checkpoint"]["context"]["acceptance_verdict"] == "unknown"
