"""第 6 步「進行訪談」頁：GET /interview（大綱）、POST /interview/sessions（組逐字稿存成真人資料檔）、
決定卡的 interview 是「開頁面」不是決定（誤送回 422，不吃掉那張卡）。LLM_MOCK／fake agents，不打真模型。"""
import pytest
from fastapi.testclient import TestClient

from backend.app import validation
from backend.app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "e"))


def _decide(c, pid, s, ids, code=200):
    cp = s["pending_checkpoint"]
    r = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ids})
    assert (r.status_code in (200, 202)) if code == 200 else (r.status_code == code), r.text[:300]
    return r.json()


def _at_evidence(c):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0, "validation": "on"}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    s = _decide(c, pid, s, ["approve"])
    s = _decide(c, pid, s, ["skip"] if False else [o["id"] for o in s["pending_checkpoint"]["options"] if o["id"].startswith("focus") or o["id"].startswith("hyp")][:1])
    assert s["pending_checkpoint"]["kind"] == "expert_decide"
    s = _decide(c, pid, s, ["interview"])
    assert s["pending_checkpoint"]["kind"] == "evidence"
    return pid, s


def test_interview_page_data_and_expert_label():
    with TestClient(app) as c:
        pid, s = _at_evidence(c)
        cp = s["pending_checkpoint"]
        by = {o["id"]: o for o in cp["options"]}
        assert list(by) == ["adopt", "interview", "skip"] and by["interview"]["label"] == "進行訪談" and by["interview"]["preview"]["action"] == "open_page"
        assert cp["context"]["interview_page_url"] == f"/api/projects/{pid}/interview"
        page = c.get(cp["context"]["interview_page_url"]).json()
        assert page["questions"] and page["questions"][0]["id"] == "q1" and page["questions"][0]["text"]
        assert page["consent_suggestions"] and page["sessions"] == [] and "counts" in page
        md = c.get(f"/api/projects/{pid}/interview-outline.md").text
        assert all(q["text"] in md for q in page["questions"])                    # 題目和下載的大綱同一份


def test_interview_choice_is_not_a_decision_and_keeps_the_card():
    with TestClient(app) as c:
        pid, s = _at_evidence(c)
        cp = s["pending_checkpoint"]
        r = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision", json={"option_ids": ["interview"]})
        assert r.status_code == 422 and "訪談頁" in r.json()["detail"]
        now = c.get(f"/api/projects/{pid}").json()
        assert now["status"] == "waiting" and now["pending_checkpoint"]["id"] == cp["id"]       # 卡還在
        _decide(c, pid, now, ["skip"])                                                          # 之後仍可以正常決定


def test_session_builds_one_line_transcript_and_flows_into_extract_and_review():
    with TestClient(app) as c:
        pid, s = _at_evidence(c)
        qs = c.get(f"/api/projects/{pid}/interview").json()["questions"]
        body = {"respondent_label": "A01", "consent_scope": "只用於這個專案", "reviewer": "我自己", "notes": "受訪者有點趕時間",
                "answers": [{"question_id": qs[1]["id"], "answer": "我都在臉書社團找，\n每次都找很久", "input": "text"},
                            {"question_id": qs[0]["id"], "answer": "面交常常放鳥，很煩", "input": "voice"},
                            *([{"question_id": qs[2]["id"], "answer": "   "}] if len(qs) > 2 else [])]}
        r = c.post(f"/api/projects/{pid}/interview/sessions", json=body)
        assert r.status_code == 200, r.text
        f = r.json()
        assert f["source"] == "interview_form" and f["respondent_label"] == "A01" and f["consent"]["scope"] == "只用於這個專案" and f["name"] == "interview-A01.txt"
        text = c.get(f"/api/projects/{pid}/real-evidence/files/{f['id']}/raw").json()["text"]
        rows = text.splitlines()
        assert rows[0].startswith("訪談逐字稿｜受訪者：A01｜同意範圍：只用於這個專案")
        ans = [l for l in rows if l.startswith("受訪者答")]
        assert ans == ["受訪者答（語音轉文字，可能有錯字）：面交常常放鳥，很煩", "受訪者答：我都在臉書社團找， 每次都找很久"]      # 照題號排序、換行轉空白、語音標明
        assert rows[1] == "" and rows[2].startswith("訪談者問（Q1）") and "訪談者備註：受訪者有點趕時間" in rows
        assert not any("   " in l and l.startswith("受訪者答") for l in rows) and text.count("受訪者答") == 2         # 空白回答不收
        assert c.get(f"/api/projects/{pid}/interview").json()["sessions"][0] == {"file_id": f["id"], "respondent_label": "A01", "at": f["uploaded_at"], "answered": 2, "total": len(qs)}
        # 擷取（假擷取）：只引用「受訪者答」的內容，題目和備註不是證言
        assert c.post(f"/api/projects/{pid}/real-evidence/extract").status_code == 202
        import time
        for _ in range(100):
            rep = c.get(f"/api/projects/{pid}/real-evidence").json()
            if rep["testimonies"]:                       # 擷取在背景執行緒；狀態欄可能還沒翻成 running，所以等證言出現
                break
            time.sleep(0.1)
        quotes = [t["quote"] for t in rep["testimonies"]]
        assert quotes and all(q in text for q in quotes)
        assert not any(q.startswith(("訪談者問", "訪談者備註", "訪談逐字稿")) for q in quotes)
        assert "面交常常放鳥，很煩" in quotes and all(t["review_status"] == "pending" for t in rep["testimonies"])
        tid = rep["testimonies"][0]["id"]
        assert c.post(f"/api/projects/{pid}/real-evidence/testimonies/{tid}/review", json={"review_status": "verified"}).status_code == 200


@pytest.mark.parametrize("patch,code,word", [
    ({"respondent_label": "  "}, 422, "代號"), ({"respondent_label": "x" * 41}, 422, "太長"), ({"consent_scope": " "}, 422, "同意範圍"),
    ({"answers": []}, 422, "至少"), ({"answers": [{"question_id": "q1", "answer": " "}]}, 422, "至少"),
    ({"answers": [{"question_id": "q99", "answer": "x"}]}, 422, "找不到題目"),
    ({"answers": [{"question_id": "q1", "answer": "x"}, {"question_id": "q1", "answer": "y"}]}, 422, "重複"),
    ({"answers": [{"question_id": "q1", "answer": "x", "input": "mic"}]}, 422, "input"),
    ({"answers": [{"question_id": "q1", "answer": "字" * 400_000}]}, 413, "1 MB"),
])
def test_bad_sessions_are_refused_and_leave_nothing(patch, code, word):
    with TestClient(app) as c:
        pid, s = _at_evidence(c)
        body = {"respondent_label": "A01", "consent_scope": "專案內", "answers": [{"question_id": "q1", "answer": "好"}], **patch}
        r = c.post(f"/api/projects/{pid}/interview/sessions", json=body)
        assert r.status_code == code and word in r.json()["detail"], r.text[:200]
        assert c.get(f"/api/projects/{pid}/real-evidence").json()["files"] == []


def test_interview_404_before_outline_exists_and_default_flow_unchanged():
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
        assert c.get(f"/api/projects/{pid}/interview").status_code == 404
        assert c.post(f"/api/projects/{pid}/interview/sessions", json={"respondent_label": "A", "consent_scope": "x", "answers": [{"question_id": "q1", "answer": "x"}]}).status_code == 404


def test_plain_uploads_still_work_and_use_old_fake_extractor_rules():
    f = {"id": "ef-1", "respondent_label": "B"}
    out = validation.fake_extractor("p", f, "訪談者：你怎麼找書？\n受訪者：我都在臉書社團找\n", 1, [])
    assert [t["quote"] for t in out["testimonies"]] == ["訪談者：你怎麼找書？", "受訪者：我都在臉書社團找"]
