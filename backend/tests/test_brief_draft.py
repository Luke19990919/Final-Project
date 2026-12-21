"""第 2 步：需求草稿列（程式組）、field_sources／assumptions（選填、向下相容）、選項 {label, desc}、略過後 start_now、short_title。"""
import pytest
from fastapi.testclient import TestClient

from backend.app import brief_draft, registry
from backend.app.main import app
from shared.schemas import ChatQuestion, IdeaBrief

BRIEF = {"title": "藥問就問", "one_liner": "長輩拿藥回家看不懂", "target_users": ["長輩自己"], "pain_points": ["藥名太像"],
         "must_have": ["拍藥袋找藥", "劑量提醒"], "constraints": ["POC 僅前端"],
         "acceptance_criteria": [{"id": "AC-1", "description": "拍一下就看到藥名", "type": "functional"}],
         "field_sources": {"target_users": "user", "pain_points": "ai_guess", "must_have": "ai_guess"},
         "assumptions": [{"id": "a1", "kind": "demand", "text": "長輩願意自己查", "source": "ai_guess"},
                         {"id": "a2", "kind": "alternative", "text": "問藥師、看藥袋", "source": "user"},
                         {"id": "a3", "kind": "alternative", "text": "請子女上網查", "source": "ai_guess"}]}


def test_schema_accepts_new_optional_fields_and_old_briefs():
    IdeaBrief(**BRIEF)
    IdeaBrief(title="x", one_liner="y")                                   # 舊格式：沒有 field_sources／assumptions
    with pytest.raises(Exception):
        IdeaBrief(title="x", one_liner="y", field_sources={"target_users": "robot"})
    with pytest.raises(Exception):
        IdeaBrief(title="x", one_liner="y", assumptions=[{"id": "a", "kind": "made_up", "text": "z"}])


def test_question_options_accept_strings_and_label_desc():
    q = ChatQuestion(id="q1", text="誰用？", options=["長輩自己", {"label": "子女", "desc": "幫爸媽拿藥"}], field="target_users")
    assert q.options[0] == "長輩自己" and q.options[1].label == "子女" and q.options[1].desc == "幫爸媽拿藥" and q.field == "target_users"
    assert ChatQuestion(id="q", text="t").field is None


def test_rows_come_from_the_brief_with_sources_and_missing_count():
    d = brief_draft.build(BRIEF)
    rows = {r["field"]: r for r in d["rows"]}
    assert [r["label"] for r in d["rows"]] == ["想解決的問題", "目標客群", "現有替代方案", "需求假設", "商業假設", "研究方法", "判定條件", "必要功能", "限制與假設"]
    assert rows["target_users"]["value"] == "長輩自己" and rows["target_users"]["source"] == "user"
    assert rows["pain_points"]["value"] == "藥名太像" and rows["pain_points"]["source"] == "ai_guess"
    assert rows["alternative"]["value"] == "問藥師、看藥袋；請子女上網查" and rows["alternative"]["source"] == "ai_guess"   # 有一筆是 AI 猜的 → 整列標 AI 推測
    assert rows["demand"]["source"] == "ai_guess" and rows["must_have"]["value"] == "拍藥袋找藥；劑量提醒"
    assert rows["business"]["value"] is None and rows["business"]["source"] is None and rows["decision_rule"]["value"] is None
    assert d["missing"] == 3                                              # 商業假設、研究方法、判定條件 還沒說
    old = brief_draft.build({"title": "x", "one_liner": "只有一句話"})       # 舊需求書：沒有來源資訊 → 不貼標籤、不亂猜
    assert all(r["source"] is None for r in old["rows"]) and {r["field"]: r["value"] for r in old["rows"]}["pain_points"] == "只有一句話"
    assert brief_draft.build(None)["missing"] == 9
    assert brief_draft.build(None)["quality_warnings"] == []
    assert brief_draft.build({"title": "x", "quality_warnings": ["第 4 條 AC 仍缺少測試字串", " "]})["quality_warnings"] == ["第 4 條 AC 仍缺少測試字串"]


@pytest.fixture
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "e"))


def test_confirm_brief_card_carries_draft_and_snapshot_has_short_title(_env):
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "我想做一個很長很長很長的原句描述", "options": {"fake_rejections": 0}}).json()
        pid = s["id"]
        assert s["short_title"] == s["title"]                              # 還沒有需求書：退回原句
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "confirm_brief" and s["short_title"] == "大學生二手教科書交換平台"    # 有需求書：用 brief.title
        d = cp["context"]["draft"]
        assert [r["field"] for r in d["rows"]][:2] == ["pain_points", "target_users"] and d["missing"] == 5     # 假資料沒有假設／研究方法：誠實顯示「還沒說」
        assert [x for x in c.get("/api/projects").json() if x["id"] == pid][0]["short_title"] == s["short_title"]


def test_start_now_and_skip_reach_the_agent(_env, monkeypatch):
    seen = []
    orig = registry.FAKES["pm_clarify"]

    def spy(state):
        pm = state.get("pm", {})
        seen.append({"start_now": pm.get("start_now"), "skipped": [x["id"] for x in pm.get("skipped") or []]})
        return orig(state)
    monkeypatch.setitem(registry.FAKES, "pm_clarify", spy)
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
        c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "", "answers": {"q1": "__skip__", "q2": "__skip__"}, "start_now": True})
    assert seen[-1] == {"start_now": True, "skipped": ["q1", "q2"]}


def test_start_now_goes_straight_to_the_brief_card(_env):
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "", "answers": {"q1": "__skip__", "q2": "__skip__"}, "start_now": True}).json()
        assert s["pending_checkpoint"]["kind"] == "confirm_brief" and s["pending_action"]["kind"] == "confirm_brief"


def test_questions_message_handles_label_desc_options_and_passes_draft(_env, monkeypatch):
    orig = registry.FAKES["pm_clarify"]
    draft = {"rows": [{"field": "target_users", "label": "目標客群", "value": None, "source": None, "editable": True}], "missing": 1}

    def new_format(state):
        out = orig(state)
        pm = out["pm"]
        pm["pending_questions"] = [{"id": "q1", "text": "誰用？", "options": [{"label": "長輩自己", "desc": "65 歲以上"}, "子女"], "field": "target_users"}]
        pm["draft"] = draft
        return out
    monkeypatch.setitem(registry.FAKES, "pm_clarify", new_format)
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x"}).json()["id"]
        m = [x for x in c.get(f"/api/projects/{pid}/messages").json() if x["role"] == "assistant"][-1]
        assert "誰用？（長輩自己 / 子女）" in m["content"] and m["meta"]["draft"] == draft and m["meta"]["questions"][0]["field"] == "target_users"


def test_ai_items_mark_the_row_as_ai_guess_and_are_listed():
    b = {"title": "t", "target_users": ["大學生", "研究生"], "must_have": ["刊登"], "field_sources": {"target_users": "user", "must_have": "user"},
         "ai_items": {"target_users": ["研究生"]}}
    rows = {r["field"]: r for r in brief_draft.build(b)["rows"]}
    assert rows["target_users"]["source"] == "ai_guess" and rows["target_users"]["ai_items"] == ["研究生"]
    assert rows["must_have"]["source"] == "user" and "ai_items" not in rows["must_have"]
