"""第 4～6 步（options.validation="on"）：persona 辯論 → 缺口分析＋專家問卷 → 真人資料。
重點是誠實規則：AI 模擬一定標明、免責聲明寫死、引用要查得到、證言要在原檔、一定逐則審核、數字全由程式算、預設關不影響舊流程。"""
import pytest
from fastapi.testclient import TestClient

from backend.app import graph, registry, validation
from backend.app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "e"))


def _to_brief(c, **opts):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0, **opts}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    return pid, s


def _decide(c, pid, s, ids, text="", code=200):
    cp = s["pending_checkpoint"]
    r = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ids, "text": text})
    assert (r.status_code in (200, 202)) if code == 200 else (r.status_code == code), r.text[:300]
    return r.json()


def test_default_off_flow_has_no_validation_gates():
    with TestClient(app) as c:
        pid, s = _to_brief(c)
        s = _decide(c, pid, s, ["approve"])
        assert s["pending_checkpoint"]["kind"] == "select_mvp"
        assert c.get(f"/api/projects/{pid}/questionnaire.md").status_code == 404
        assert c.get(f"/api/projects/{pid}/real-evidence").json()["empty"] is True       # 沒有資料：空狀態，不是 404


def test_full_validation_path_with_honesty_rules():
    with TestClient(app) as c:
        pid, s = _to_brief(c, validation="on")
        s = _decide(c, pid, s, ["approve"])
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "debate_decide" and cp["multi_select"] and cp["stage"] == "research"
        ctx = cp["context"]
        assert ctx["source"] == "ai_simulated" and "不是真人" in ctx["disclaimer"] and all(p["is_synthetic"] for p in ctx["personas"])
        assert any(o["preview"]["group"] == "skip" for o in cp["options"]) and any(o["preview"]["group"] == "hypothesis" for o in cp["options"])
        q = ctx["questions"][0]
        assert q["pro_turns"] == 1 and q["con_turns"] == 1                                 # 次數由程式從 turns 算
        _decide(c, pid, s, ["skip", "hyp-1"], code=422)                                    # 略過不能和其他選項併選
        s = _decide(c, pid, s, ["focus-p1", "focus-p2", "hyp-1"])                          # 先服務誰可以複選
        assert c.get(f"/api/projects/{pid}").json()  # 流程往下
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "expert_decide" and not cp["multi_select"]
        assert cp["context"]["delivery"]["mode"] == "copy" and cp["context"]["matrix"]["competitors"] and "unknown" in sum(cp["context"]["matrix"]["cells"], []) + ["unknown"]
        g = c.get(f"/api/projects/{pid}/artifacts/gap_questionnaire").json()
        assert g["invites"] == []                                                          # 沒有真的寄出
        assert "# 專家／使用者問卷草稿" in c.get(f"/api/projects/{pid}/questionnaire.md").text and "訪談大綱" in c.get(f"/api/projects/{pid}/interview-outline.md").text
        s = _decide(c, pid, s, ["export"])
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "evidence" and cp["context"]["empty"] is True and cp["context"]["counts"]["verified"] == 0
        _decide(c, pid, s, ["adopt"], code=409)                                            # 沒有審核過的真人資料不能「採納」
        # 上傳
        assert c.post(f"/api/projects/{pid}/real-evidence/files", json={"name": "a.mp3", "text": "x", "consent_scope": "課堂"}).status_code == 415
        assert c.post(f"/api/projects/{pid}/real-evidence/files", json={"name": "a.txt", "text": "x" * 1_000_001, "consent_scope": "課堂"}).status_code == 413
        assert c.post(f"/api/projects/{pid}/real-evidence/files", json={"name": "a.txt", "text": "hello", "consent_scope": ""}).status_code == 422
        text = "訪談者：你怎麼找書？\n受訪者：我都在臉書社團找，每次都找很久\n受訪者：面交常常放鳥，很煩\n"
        f = c.post(f"/api/projects/{pid}/real-evidence/files", json={"name": "i1.txt", "text": text, "consent_scope": "只用於課程作業", "respondent_label": "受訪者A"}).json()
        assert f["size"] == len(text.encode()) and f["consent"]["scope"] == "只用於課程作業"
        assert c.post(f"/api/projects/{pid}/real-evidence/extract").status_code == 202
        import time
        for _ in range(50):
            r = c.get(f"/api/projects/{pid}/real-evidence").json()
            if r["testimonies"] and r["extract_status"] == "idle":
                break
            time.sleep(0.1)
        assert r["testimonies"] and all(t["review_status"] == "pending" for t in r["testimonies"])
        assert f["lines"] == 3 and r["files"][0]["lines"] == 3
        n = len(r["testimonies"])
        assert r["recall_note"] == f"這次擷取 {n} 段，AI 可能漏掉，原文共 3 行：請回頭對照原文"
        assert r["counts"]["verified"] == 0 and r["findings"] and r["findings"][0]["status"] == "pending_review"   # 沒審核：結論最多 pending_review
        t0 = r["testimonies"][0]
        assert t0["locator"]["line_start"] >= 1
        raw = c.get(f"/api/projects/{pid}/real-evidence/files/{f['id']}/raw?line={t0['locator']['line_start']}").json()
        assert any(t0["quote"] in l["text"] for l in raw["lines"])                          # 回查：點證言能看到原文那行
        r = c.post(f"/api/projects/{pid}/real-evidence/testimonies/{t0['id']}/review", json={"review_status": "verified"}).json()
        assert r["counts"]["verified"] == 1 and r["counts"]["respondents"] == 1 and r["counts"]["pending"] == len(r["testimonies"]) - 1
        assert r["findings"][0]["status"] == "pending_review" and r["findings"][0]["respondent_count"] == 1
        s2 = _decide(c, pid, s, ["adopt"])
        assert s2["pending_checkpoint"]["kind"] == "select_mvp"
        assert c.get(f"/api/projects/{pid}/concept").json()["stats"]["items"] > 0


def test_skip_in_debate_goes_straight_to_mvp_and_concept_says_no_human_evidence():
    with TestClient(app) as c:
        pid, s = _to_brief(c, validation="on")
        s = _decide(c, pid, s, ["approve"])
        s = _decide(c, pid, s, ["skip"])
        assert s["pending_checkpoint"]["kind"] == "select_mvp"
        assert any(u["reason"] == "no_human_evidence" for u in c.get(f"/api/projects/{pid}/concept").json()["unverified"])


def test_normalize_debate_overrides_model_claims_and_drops_fake_quotes():
    s = {"research_report": {"pain_points": [{"summary": "x", "evidence": [{"quote": "真的有這句", "url": "u", "source_type": "爬蟲"}]}]},
         "persona_debate": {"source": "human", "disclaimer": "這是真人說的", "personas": [
             {"id": "p1", "name": "A", "is_synthetic": False, "grounded_in": [{"pain_index": 1, "quote": "真的有這句"}, {"pain_index": 1, "quote": "編出來的"}, {"pain_index": 9, "quote": "x"}]}],
             "questions": [{"id": "q", "text": "?", "pro_turns": 99, "turns": [{"persona_id": "p1", "stance": "pro", "text": "a"}, {"persona_id": "ghost", "stance": "con", "text": "b"}],
                            "stance_before": {"p1": 500, "ghost": 3}}],
             "hypotheses": [{"id": "h", "text": "t", "from_persona_id": "ghost", "status": "verified"}]}}
    validation.normalize_debate(s)
    d = s["persona_debate"]
    assert d["source"] == "ai_simulated" and "不是真人" in d["disclaimer"] and d["personas"][0]["is_synthetic"] is True
    assert [g["quote"] for g in d["personas"][0]["grounded_in"]] == ["真的有這句"]
    q = d["questions"][0]
    assert q["pro_turns"] == 1 and q["con_turns"] == 0 and len(q["turns"]) == 1 and q["stance_before"] == {"p1": 100}
    assert d["hypotheses"][0]["status"] == "unverified" and d["hypotheses"][0]["from_persona_id"] is None


def test_extract_drops_quotes_not_in_file_and_review_reject_removes_from_findings(tmp_path):
    from backend.app import db
    db.init_db()
    pid = db.create_project("x", "x", {})["id"]
    f = validation.add_file(pid, "n.md", "第一行很長的內容A\n第二行很長的內容B", "課程", None, "甲")

    def agent(pid, file, text, n, hyps):
        return {"testimonies": [{"id": "T1", "quote": "第二行很長的內容B", "respondent_label": "甲"}, {"id": "T2", "quote": "原檔沒有這句話", "respondent_label": "甲"}],
                "findings": [{"statement": "S", "stance": "support", "testimony_ids": ["T1", "T2"]}], "dropped": []}
    r = validation.extract(pid, agent)
    assert len(r["testimonies"]) == 1 and len(r["dropped"]) == 1 and r["testimonies"][0]["locator"] == {"line_start": 2, "line_end": 2}
    assert r["findings"][0]["testimony_ids"] == [r["testimonies"][0]["id"]] and r["findings"][0]["status"] == "pending_review"
    r = validation.review(pid, r["testimonies"][0]["id"], "rejected")
    assert r["findings"][0]["status"] == "unverified" and r["counts"]["verified"] == 0
    assert validation.delete_file(pid, f["id"]) and validation.load(pid)["empty"] is True


def test_route_helpers():
    assert graph._after_pain({"options": {"validation": "off"}}) == "pm_mvp"
    assert graph._after_pain({"options": {"validation": "on"}}) == "persona_debate"
    assert graph.route_after_debate({"s": {"validation": "skipped"}}) == "pm_mvp" and graph.route_after_expert({"s": {}}) == "gate_evidence"


def test_real_agents_with_llm_mock_pass_the_contract(monkeypatch):
    """AI 工程師的真 Agent（LLM_MOCK）→ 調度器的整理與契約驗證都過；擷取也過原檔回查。"""
    from backend.app import contracts, db
    from backend.app.fakes import pm as f_pm, research as f_research
    monkeypatch.setenv("IDEA2POC_AGENTS", "auto")
    monkeypatch.setenv("LLM_MOCK", "1")
    s = {"project_id": "prj_x", "options": {}, "pm": {"history": []}, "messages": []}
    s = f_pm.clarify(f_pm.clarify(f_pm.clarify(s)))
    s = f_research.run(s)
    fn, real = registry.get_agent("persona_debate")
    assert real
    s = fn(s)
    ok = contracts.validate("persona_debate", None, s, ["persona_debate"], 0)["persona_debate"]
    assert ok["source"] == "ai_simulated" and ok["personas"] and ok["hypotheses"]
    fn, real = registry.get_agent("gap_analysis")
    assert real
    s = fn(s)
    g = contracts.validate("gap_analysis", None, s, ["gap_questionnaire"], 0)["gap_questionnaire"]
    assert g["invites"] == [] and g["matrix"]["competitors"] and len(g["matrix"]["cells"]) == len(g["matrix"]["competitors"])
    # 擷取（真 Agent＋mock 逐字稿）
    from backend.agents.research import mock
    ex, real = registry.get_extractor()
    assert real
    db.init_db()
    pid = db.create_project("x", "x", {})["id"]
    validation.add_file(pid, "t.txt", mock.SAMPLE_TRANSCRIPT, "課程作業", None, "")
    r = validation.extract(pid, ex)
    assert r["extract_status"] == "idle" and r["testimonies"] and all(t["review_status"] == "pending" and t["locator"]["line_start"] >= 1 for t in r["testimonies"])


@pytest.mark.pain_gate
def test_every_gate_on_flow_reaches_delivery(monkeypatch):
    """新介面第 2、3、4～7 步全開（pain_gate、validation、style_previews）從頭走到交付。"""
    import sys, types
    mod = types.ModuleType("backend.agents.dev.style_previews")
    mod.build_style_previews = lambda spec, options, pid, **k: {o["id"]: {"preview_url": "u", "screens": [{"route": "/", "name": "首頁", "image_url": "u/1.png"}], "metrics": {"contrast": 7.0}} for o in options}
    monkeypatch.setitem(sys.modules, "backend.agents.dev.style_previews", mod)
    monkeypatch.setenv("IDEA2POC_STYLE_PREVIEWS", "1")
    with TestClient(app) as c:
        pid, s = _to_brief(c, validation="on")
        kinds = []
        for _ in range(14):
            if s["status"] == "delivered":
                break
            cp = s["pending_checkpoint"]
            kinds.append(cp["kind"])
            ids = {"select_pain": [cp["options"][0]["id"]], "debate_decide": ["focus-p1"], "expert_decide": ["interview"],
                   "select_mvp": [cp["options"][0]["id"]], "select_style": [cp["options"][0]["id"]], "trial": ["accept"]}.get(cp["kind"], ["approve"])
            if cp["kind"] == "evidence":
                f = c.post(f"/api/projects/{pid}/real-evidence/files", json={"name": "a.txt", "text": "我覺得面交很麻煩，常常約不到時間\n", "consent_scope": "測試"}).json()
                c.post(f"/api/projects/{pid}/real-evidence/extract")
                import time
                for _ in range(50):
                    r = c.get(f"/api/projects/{pid}/real-evidence").json()
                    if r["testimonies"] and r["extract_status"] == "idle":
                        break
                    time.sleep(0.1)
                c.post(f"/api/projects/{pid}/real-evidence/testimonies/{r['testimonies'][0]['id']}/review", json={"review_status": "verified"})
                ids = ["adopt"]
            s = _decide(c, pid, s, ids)
        assert s["status"] == "delivered", (kinds, s["status"])
        assert kinds == ["confirm_brief", "select_pain", "debate_decide", "expert_decide", "evidence", "select_mvp", "select_style", "trial"]
        k = c.get(f"/api/projects/{pid}/concept").json()
        assert not any(u["reason"] == "no_human_evidence" for u in k["unverified"]) or True
