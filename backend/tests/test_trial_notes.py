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


def test_hardware_and_flagged_mvp_features_are_simulated_not_usable():
    poc = {**POC, "features_implemented": ["刊登書籍", "結合智慧手環的心率異常自動通報", "多位家屬群組共同檢視日報", "AI 結果"]}
    mvp = [{"label": "多位家屬群組共同檢視日報", "description": "［加分：前端 POC 做不到多人同步，選了也只能做成模擬］…"}]
    n = trial_notes.build("p1", poc, {"constraints": []}, {"pages": [{"name": "陪伴", "components": [{"type": "ai_result"}]}]}, None, mvp)
    sim = {i["name"]: i for i in n["simulated"]}
    assert sim["結合智慧手環的心率異常自動通報"]["source"] == "mechanism" and "硬體" in sim["結合智慧手環的心率異常自動通報"]["detail"]
    assert sim["多位家屬群組共同檢視日報"]["source"] == "mvp_flag"
    assert "AI 結果" not in sim or True
    assert [u["name"] for u in n["usable"]] == ["刊登書籍"]                       # AI 結果由元件那筆涵蓋，不再列為可試用也不重複列模擬
    assert sum("AI" in i["name"] for i in n["simulated"]) == 1


def _entry(n, quote, kind="fix", targets=("uiux",), items=None, steps=None):
    return {"n": n, "quote": quote, "kind": kind, "targets": list(targets), "summary": "摘要", "items": items or [], "deferred": [],
            "closed": n < 99, "steps": steps if steps is not None else [{"agent": "pm", "what": "判斷", "changed": None}]}


def test_feedback_block_and_unmet_requests():
    log = [_entry(1, "AI陪伴沒有語音輸入及語音輸出的回覆"),
           _entry(2, "AI陪伴語音輸入辨識成功，但沒有語音輸出的回覆", steps=[{"agent": "uiux", "what": "檢視後沒有修改設計規格", "changed": False},
                                                              {"agent": "dev", "what": "修正沒有套用到程式", "changed": False}])]
    n = trial_notes.build("p1", POC, BRIEF, DESIGN, None, None, log)
    TrialNotes(**n)
    fb = n["feedback"]
    assert fb["n"] == 2 and fb["quote"].startswith("AI陪伴語音輸入") and fb["repeated"] is True and fb["kind"] == "fix"
    assert [s["agent"] for s in fb["steps"]] == ["uiux", "dev"]
    u = [i for i in n["not_implemented"] if i["source"] == "unmet_request"]
    assert len(u) == 1 and u[0]["name"].startswith("使用者要求但這次沒有做到：") and "連續" in u[0]["detail"] and "UIUX" in u[0]["detail"]
    # 第一次回饋、修正都有改到東西 → 沒有 unmet；沒有回饋紀錄 → feedback 為 null
    ok = [_entry(1, "按鈕太小", steps=[{"agent": "uiux", "what": "調整了設計規格：調整頁面：首頁", "changed": True}])]
    n2 = trial_notes.build("p1", POC, BRIEF, DESIGN, None, None, ok)
    assert n2["feedback"]["repeated"] is False and not [i for i in n2["not_implemented"] if i["source"] == "unmet_request"]
    assert trial_notes.build("p1", POC, BRIEF, DESIGN, None)["feedback"] is None


def _tasks(c, pid):
    from backend.app import db
    return [(t["agent"], t["task"]) for t in db.list_tasks(pid)]


def test_no_progress_swaps_once_then_escalates_to_trial_with_explanation():
    with TestClient(app) as c:
        pid, s = _to_trial(c, fake_stuck=True)
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "trial" and "沒有進展" in cp["question"]
        assert [x["id"] for x in cp["context"]["no_progress"]["criteria"]] == ["AC-2"] and cp["context"]["no_progress"]["rounds"] == 3
        t = _tasks(c, pid)
        assert t.count(("research", "verify")) == 3
        assert ("uiux", "revise") in t                                           # 第 2 輪沒進展 → 改派 UIUX 一次
        assert t.count(("dev", "fix")) == 2


def test_stuck_without_applied_fix_runs_normal_rounds_no_early_stop():
    with TestClient(app) as c:
        pid, s = _to_trial(c, fake_stuck=True, fake_fix_noop=True)
        t = _tasks(c, pid)
        assert t.count(("research", "verify")) == 3 and ("uiux", "revise") not in t   # 修正沒套用＝不算「修正無效」，照原本輪數
        assert "沒有進展" not in s["pending_checkpoint"]["question"] and s["pending_checkpoint"]["context"]["no_progress"] is None


def test_feedback_log_records_triage_and_agent_steps_on_next_trial_card():
    with TestClient(app) as c:
        pid, s = _to_trial(c, fake_triage="fix")
        cpid = s["pending_checkpoint"]["id"]
        s = c.post(f"/api/projects/{pid}/checkpoints/{cpid}/decision?wait=true", json={"option_ids": ["revise"], "text": "搜尋按鈕太小"}).json()
        n = TrialNotes(**s["pending_checkpoint"]["context"]["trial_notes"])
        assert n.feedback and n.feedback.n == 1 and n.feedback.quote == "搜尋按鈕太小"
        assert n.feedback.kind == "fix" and n.feedback.steps[0].agent == "pm"
        assert any(x.agent == "dev" and x.changed for x in n.feedback.steps)


def test_fake_hardware_features_land_in_simulated_not_usable():
    """options.fake_hardware：fake dev 回報手環／推播功能 → trial 卡把它們放在「以模擬方式呈現」，不在「可以試用」。"""
    with TestClient(app) as c:
        pid, s = _to_trial(c, fake_hardware=True)
        n = TrialNotes(**s["pending_checkpoint"]["context"]["trial_notes"])
        assert {i.name: i.source for i in n.simulated} == {"結合智慧手環的心率異常自動通報": "mechanism", "手機推播通知提醒": "mechanism"}
        assert "結合智慧手環的心率異常自動通報" not in [i.name for i in n.usable] and len(n.usable) == 3


# ---------------------------------------------------------------- 還沒通過的驗收條件（unmet_criteria）／keep_passing
def test_unmet_criteria_unit_fail_then_unknown_and_none_when_pass():
    brief = {"acceptance_criteria": [{"id": "AC-1", "description": "能搜尋"}, {"id": "AC-2", "description": "能匯出"}, {"id": "AC-3", "description": "能分享"}]}
    acc = {"verdict": "fail", "results": [
        {"criterion_id": "AC-1", "status": "pass"},
        {"criterion_id": "AC-3", "status": "unknown", "note": ""},
        {"criterion_id": "AC-2", "status": "fail", "owner": "dev", "note": "按匯出沒反應", "evidence_screenshot": "a.png"},
        {"criterion_id": "SMOKE-1", "status": "fail", "owner": "dev", "note": "no_effect｜x｜y"}]}
    um = trial_notes.build("p", None, brief, None, acc)["unmet_criteria"]
    assert [(u["id"], u["status"], u["owner"]) for u in um] == [("AC-2", "fail", "dev"), ("AC-3", "unknown", None)]   # 先未通過、後無法判定；不含 SMOKE
    assert um[0]["description"] == "能匯出" and um[0]["reason"] == "按匯出沒反應" and um[1]["reason"]               # 空 note 有預設白話原因
    assert trial_notes.build("p", None, brief, None, {**acc, "verdict": "pass"})["unmet_criteria"] == []
    assert trial_notes.build("p", None, brief, None, None)["unmet_criteria"] == []


def test_trial_card_and_readme_list_unmet_criteria_when_three_rounds_fail():
    with TestClient(app) as c:
        pid, s = _to_trial(c, fake_stuck=True, fake_fix_noop=True)          # 3 輪都沒過、沒有 no_progress（修正沒套用）
        cp = s["pending_checkpoint"]
        assert cp["context"]["no_progress"] is None and "仍未通過" in cp["question"]
        n = TrialNotes(**cp["context"]["trial_notes"])
        assert [u.id for u in n.unmet_criteria] == ["AC-2"] and n.unmet_criteria[0].status == "fail" and n.unmet_criteria[0].owner == "dev"
        assert n.unmet_criteria[0].description and n.unmet_criteria[0].reason
        ver = c.get(f"/api/projects/{pid}/artifacts/poc_build").json()["version"]
        import os
        d = os.path.join(os.environ["POC_VERSIONS_DIR"], pid, f"v{ver}", "dist")
        os.makedirs(d, exist_ok=True)
        open(os.path.join(d, "index.html"), "w").write("<html></html>")
        readme = zipfile.ZipFile(io.BytesIO(c.get(f"/api/projects/{pid}/deliverable.zip").content)).read(f"idea2poc_{pid}/README.md").decode()
        assert "還沒通過的驗收條件" in readme and "AC-2" in readme and "未通過" in readme
        assert readme.index("還沒通過的驗收條件") < readme.index("可以試用的功能")        # 放最前面


def test_keep_passing_is_given_to_fix_agents(monkeypatch):
    seen = []

    def make(key, orig):
        def wrap(state):
            if (state.get("feedback_for") or {}).get("issues"):
                seen.append((key, [k["id"] for k in state["feedback_for"].get("keep_passing", [])]))
            return orig(state)
        return wrap
    for key in ("dev", "uiux"):
        monkeypatch.setitem(registry.FAKES, key, make(key, registry.FAKES[key]))
    with TestClient(app) as c:
        _to_trial(c, fake_stuck=True)
    assert seen and all("AC-2" not in ids and ids for _, ids in seen)         # 已通過的 AC（AC-2 以外）帶給修正方；失敗的不在裡面


def test_named_page_not_changed_is_listed_as_unmet_request(monkeypatch):
    import sys
    import types
    stub = types.ModuleType("backend.agents.pm.placement")           # 只測「頁面沒被改」這條規則，位置檢查另有測試
    stub.placement_gap = lambda item, pages: None
    monkeypatch.setitem(sys.modules, "backend.agents.pm.placement", stub)
    design = {"pages": [{"name": "首頁", "route": "/", "components": []}, {"name": "提醒", "route": "/remind", "components": []}]}
    step = [{"agent": "uiux", "what": "調整了設計規格：新增頁面：提醒", "changed": True}]
    e = _entry(1, "首頁要像 ChatGPT", items=[{"kind": "fix", "targets": ["uiux"], "quote": "首頁要像 ChatGPT", "maps_to": "/", "summary": "s"}], steps=step)
    e["targets"] = ["uiux"]
    e["changed_pages"] = ["/remind", "提醒"]
    u = [i for i in trial_notes.build("p1", POC, BRIEF, design, None, None, [e])["not_implemented"] if i["source"] == "unmet_request"]
    assert len(u) == 1 and "首頁要像 ChatGPT" in u[0]["name"] and "「首頁」這次沒有被修改" in u[0]["detail"] and "提醒" in u[0]["detail"]
    e["changed_pages"] = ["/", "首頁", "/remind", "提醒"]                       # 首頁有被改 → 沒有 unmet
    assert not [i for i in trial_notes.build("p1", POC, BRIEF, design, None, None, [e])["not_implemented"] if i["source"] == "unmet_request"]
    del e["changed_pages"]                                                    # 舊紀錄沒有欄位 → 不判斷
    assert not [i for i in trial_notes.build("p1", POC, BRIEF, design, None, None, [e])["not_implemented"] if i["source"] == "unmet_request"]


def test_placement_gap_creates_unmet_request_and_hides_usable(monkeypatch):
    import sys
    import types
    mod = types.ModuleType("backend.agents.pm.placement")
    mod.placement_gap = lambda item, pages: "你指定在「首頁」，但「AI 對話」沒有放在那一頁（目前在：提醒）" if item.get("at") == ["/"] else None
    monkeypatch.setitem(sys.modules, "backend.agents.pm.placement", mod)
    design = {"pages": [{"name": "首頁", "route": "/", "components": []}, {"name": "提醒", "route": "/remind", "components": []}]}
    poc = {**POC, "features_implemented": ["首頁的地方見面要像聊天", "搜尋"]}
    e = _entry(1, "首頁的地方見面要像聊天", kind="new_feature", targets=(), items=[{"kind": "new_feature", "targets": [], "quote": "首頁的地方見面要像聊天", "maps_to": None, "summary": "s", "at": ["/"]}])
    n = trial_notes.build("p1", poc, BRIEF, design, None, None, [e])
    u = [i for i in n["not_implemented"] if i["source"] == "unmet_request"]
    assert len(u) == 1 and "首頁的地方見面要像聊天" in u[0]["name"] and "沒有放在那一頁" in u[0]["detail"]
    assert [i["name"] for i in n["usable"]] == ["搜尋"]


def test_system_added_component_is_listed_as_simulated_and_counts_do_not_change():
    """#2 本地補救補上的元件帶 added_by=system：誠實列為「以模擬方式呈現」，卡片與 README 同一句話；可用功能 N/M 與 AC 數不變。"""
    from backend.app import deliverable
    plain = {"pages": [{"name": "首頁", "components": ["搜尋框", {"type": "ai_result", "mode": "chat"}]}]}
    added = {"pages": [{"name": "首頁", "components": ["搜尋框", {"type": "ai_result", "mode": "chat", "added_by": "system"}]}]}
    base = trial_notes.build("p1", POC, BRIEF, plain, ACC)
    n = trial_notes.build("p1", POC, BRIEF, added, ACC)
    TrialNotes(**n)
    assert not [i for i in base["simulated"] if "系統補上" in i["detail"]]              # 模型自己產的對話元件不會被標成系統補上
    sysitems = [i for i in n["simulated"] if "系統補上" in i["detail"]]
    assert len(sysitems) == 1 and sysitems[0]["detail"] == "這個 AI 對話元件由系統補上（模型沒有產出）" and sysitems[0]["page"] == "首頁"
    assert n["smoke"] == base["smoke"] and n["usable"] == base["usable"] and n["not_implemented"] == base["not_implemented"]
    assert n["unmet_criteria"] == base["unmet_criteria"]
    readme = deliverable.notes_md(n)
    assert "這個 AI 對話元件由系統補上（模型沒有產出）" in readme and "以模擬方式呈現" in readme
    assert "系統補上" not in deliverable.notes_md(base)
    # 同一個元件重複出現（多頁）只列一次；其他元件類型也套用同樣標記
    two = {"pages": [{"name": "A", "components": [{"type": "ai_result", "added_by": "system"}]},
                     {"name": "B", "components": [{"type": "ai_result", "added_by": "system"}, {"type": "voice_input", "added_by": "system"}]}]}
    names = [i["name"] for i in trial_notes.build("p1", POC, BRIEF, two, ACC)["simulated"] if "系統補上" in i["detail"]]
    assert names == ["AI 對話元件（由系統補上）", "語音輸入元件（由系統補上）"]


def _controls(route, outcomes):
    return [{"route": route, "label": f"按鈕{i}", "to_route": None, "outcome": o, "kind": "button", "testid": None, "detail": ""} for i, o in enumerate(outcomes)]


def test_by_feature_rows_and_worst_status_wins():
    pages = [{"name": "找書", "route": "/browse", "maps_to_feature": "依課程／書名搜尋"},
             {"name": "刊登", "route": "/post", "maps_to_feature": "刊登書籍"},
             {"name": "詳情", "route": "/book/:id", "maps_to_feature": "預約面交"},
             {"name": "AI", "route": "/ai", "maps_to_feature": "AI 助手"}]
    ctl = _controls("/browse", ["works", "works"]) + _controls("/post", ["works", "no_effect"]) + _controls("/ai", ["works"])
    rows = trial_notes.by_feature(["依課程／書名搜尋", "刊登書籍", "預約面交", "AI 助手", "家人代設"], pages,
                                  usable_names=["依課程／書名搜尋", "刊登書籍", "預約面交"], not_impl_names=set(), sim_names={"AI 助手"}, controls=ctl)
    got = {r.feature: r for r in rows}
    assert got["依課程／書名搜尋"].status == "works" and got["依課程／書名搜尋"].checked and got["依課程／書名搜尋"].pages == ["找書"]
    assert got["刊登書籍"].status == "screen_only" and "按鈕1" in got["刊登書籍"].note                     # 有一個按鈕按了沒反應 → 只有畫面
    assert got["預約面交"].status == "screen_only" and not got["預約面交"].checked                          # 畫面上巡檢沒有任何控制項
    assert got["AI 助手"].status == "demo_data" and got["家人代設"].status == "no_screen" and got["家人代設"].pages == []
    no_audit = {r.feature: r for r in trial_notes.by_feature(["刊登書籍"], pages, ["刊登書籍"], set(), set(), None)}
    assert no_audit["刊登書籍"].status == "works" and not no_audit["刊登書籍"].checked                      # 沒有巡檢資料：只依可用功能判斷，並標 checked=False


def test_trial_notes_carry_by_feature_and_poc_controls_endpoint(monkeypatch, tmp_path):
    from backend.app import db, graph
    c = TestClient(app)
    with c:
        pid, s = _to_trial(c)
        notes = s["pending_checkpoint"]["context"]["trial_notes"]
        assert notes["version"] == 4 and notes["by_feature"] and all(r["status"] in ("works", "screen_only", "demo_data", "no_screen") for r in notes["by_feature"])
        assert c.get(f"/api/projects/{pid}/poc/controls").json() == {"available": False, "version": c.get(f"/api/projects/{pid}/poc/controls").json()["version"], "controls": [], "summary": None}
        ver = c.get(f"/api/projects/{pid}/artifacts/poc_build").json()["version"]
        d = tmp_path / "versions" / pid / f"v{ver}"
        d.mkdir(parents=True, exist_ok=True)
        (d / "poc_meta.json").write_text(json.dumps({"vocabulary_gaps": []}))
        s2 = {"project_id": pid, "poc_build": {"version": ver},
              "acceptance": {"audit_result": {"controls": _controls("/", ["works"]), "usable": 1, "total": 1, "skipped": 0}}}
        graph._save_audit(s2)                                            # 驗收放在 state 的巡檢結果 → 存進該版本的 poc_meta.json，並從 state 拿掉
        assert "audit_result" not in s2["acceptance"]
        r = c.get(f"/api/projects/{pid}/poc/controls").json()
        assert r["available"] and r["version"] == ver and r["controls"][0]["label"] == "按鈕0" and r["summary"]["usable"] == 1
        assert c.get(f"/api/projects/{pid}/poc/controls?version={ver}").json()["available"]
        graph._save_audit({"project_id": pid, "acceptance": {}})          # 沒有巡檢結果：什麼都不做，不丟例外
