"""POST /api/poc/ask 的守門：mock、每專案／全站每日上限、不用佔額度的題目、逾時、錯誤轉 off、額度退還、log 不記全文。
AI 那一半（backend.agents.common.poc_ask）用假模組代替，不打真模型。"""
import logging
import sys
import time
import types

import pytest
from fastapi.testclient import TestClient

from backend.app import poc_ask
from backend.app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "e"))
    monkeypatch.setenv("LLM_MOCK", "0")          # 預設開著 mock；這裡要走真路由，AI 端用假模組


def _fake(monkeypatch, **kw):
    m = types.ModuleType("backend.agents.common.poc_ask")
    calls = []

    def answer(question, *, lang, page, topic, project_id, today, speak=False, records_page=None, search_ok=False, search_page=None):
        calls.append({"search_page": search_page, "search_ok": search_ok, "speak": speak, "records_page": records_page, "question": question, "lang": lang, "page": page, "topic": topic, "project_id": project_id, "today": today})
        if "boom" in question:
            raise RuntimeError("secret internal detail")
        if "slow" in question:
            time.sleep(1.0)
        if "off" in question:
            return {"source": "off", "reason": "AI 暫時無法使用"}
        return {"source": "ai", "kind": "advice", "text": "多喝水", "say": "多喝水", "badge": "AI 建議", "points": [{"text": "多喝水", "source": 0}], "disclaimer": "僅供參考"}
    m.answer = answer
    m.kind_of = lambda q: "advice"
    m.needs_slot = kw.get("needs_slot", lambda pid, q, speak=False, search_ok=False: "free" not in q)
    monkeypatch.setitem(sys.modules, "backend.agents.common.poc_ask", m)
    return calls


def _post(c, q, **kw):
    r = c.post("/api/poc/ask", json={"question": q, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_mock_returns_off_without_calling_ai(monkeypatch):
    calls = _fake(monkeypatch)
    monkeypatch.setenv("LLM_MOCK", "1")
    with TestClient(app) as c:
        r = _post(c, "頭痛怎麼辦")
    assert r["source"] == "off" and "LLM_MOCK" in r["reason"] and calls == []


def test_answer_passes_through_and_context_is_sent(monkeypatch):
    calls = _fake(monkeypatch)
    with TestClient(app) as c:
        r = _post(c, "頭痛怎麼辦", project_id="prj_1", page="/ask", topic="x" * 200, today="2026-12-23", lang="nan")
    assert r["source"] == "ai" and r["text"] == "多喝水" and r["kind"] == "advice" and r["disclaimer"] == "僅供參考" and r["points"] == [{"text": "多喝水", "source": 0}]
    assert calls == [{"search_page": None, "search_ok": False, "speak": False, "records_page": None, "question": "頭痛怎麼辦", "lang": "nan", "page": "/ask", "topic": "x" * 80, "project_id": "prj_1", "today": "2026-12-23"}]


def test_question_trimmed_to_300_and_empty_is_off(monkeypatch):
    calls = _fake(monkeypatch)
    with TestClient(app) as c:
        _post(c, "字" * 500)
        assert _post(c, "   ")["reason"] == "沒有聽到問題"
    assert len(calls) == 1 and len(calls[0]["question"]) == 300


def test_project_cap_then_site_cap(monkeypatch):
    calls = _fake(monkeypatch)
    monkeypatch.setenv("IDEA2POC_POC_ASK_CAP_PROJECT", "2")
    monkeypatch.setenv("IDEA2POC_POC_ASK_CAP", "3")
    with TestClient(app) as c:
        assert [_post(c, "q", project_id="A")["source"] for _ in range(2)] == ["ai", "ai"]
        assert _post(c, "q", project_id="A")["reason"] == "這個 POC 今天的 AI 問答次數用完了"
        assert _post(c, "q", project_id="B")["source"] == "ai"                  # 另一個專案還有額度
        assert _post(c, "q", project_id="C")["reason"] == "今天的 AI 問答次數用完了"      # 全站 3 題用完
    assert len(calls) == 3 and poc_ask.used_today() == 3 and poc_ask.used_today("A") == 2


def test_caps_zero_refuse_all(monkeypatch):
    calls = _fake(monkeypatch)
    monkeypatch.setenv("IDEA2POC_POC_ASK_CAP", "0")
    with TestClient(app) as c:
        assert _post(c, "q")["source"] == "off"
    assert calls == []


def test_free_questions_do_not_use_a_slot_even_when_caps_are_used_up(monkeypatch):
    calls = _fake(monkeypatch)
    monkeypatch.setenv("IDEA2POC_POC_ASK_CAP_PROJECT", "0")
    with TestClient(app) as c:
        assert _post(c, "free 我今天吃了什麼", project_id="A")["source"] == "ai"
        assert _post(c, "要佔額度", project_id="A")["source"] == "off"
    assert len(calls) == 1 and poc_ask.used_today("A") == 0


def test_needs_slot_failure_is_treated_as_needing_one(monkeypatch):
    def bad(pid, q, speak=False, search_ok=False):
        raise RuntimeError("x")
    _fake(monkeypatch, needs_slot=bad)
    monkeypatch.setenv("IDEA2POC_POC_ASK_CAP", "0")
    with TestClient(app) as c:
        assert _post(c, "q")["source"] == "off"


def test_timeout_is_off_and_keeps_the_slot(monkeypatch):
    _fake(monkeypatch)
    monkeypatch.setattr(poc_ask, "TIMEOUT_S", 0.2)
    with TestClient(app) as c:
        r = _post(c, "slow one", project_id="A")
    assert r["source"] == "off" and "太慢" in r["reason"] and poc_ask.used_today("A") == 1


def test_error_becomes_plain_off_and_refunds_the_slot_without_leaking(monkeypatch):
    _fake(monkeypatch)
    with TestClient(app) as c:
        r = _post(c, "boom", project_id="A")
        assert r["source"] == "off" and "secret" not in str(r) and poc_ask.used_today("A") == 0 and poc_ask.used_today() == 0


def test_ai_side_off_is_passed_on_and_refunded(monkeypatch):
    _fake(monkeypatch)
    with TestClient(app) as c:
        r = _post(c, "off please", project_id="A")
    assert r["source"] == "off" and r["reason"] == "AI 暫時無法使用" and poc_ask.used_today("A") == 0


def test_malformed_or_empty_ai_answers_become_off(monkeypatch):
    m = _fake(monkeypatch)
    mod = sys.modules["backend.agents.common.poc_ask"]
    with TestClient(app) as c:
        mod.answer = lambda *a, **k: {"source": "ai", "text": "  "}
        assert _post(c, "q")["source"] == "off"
        mod.answer = lambda *a, **k: {"source": "ai", "kind": "weird", "text": "x"}
        assert _post(c, "q")["source"] == "off"
        mod.answer = lambda *a, **k: "not a dict"
        assert _post(c, "q")["source"] == "off"


def test_missing_ai_module_is_off(monkeypatch):
    monkeypatch.setitem(sys.modules, "backend.agents.common.poc_ask", None)      # 讓 import 丟 ImportError
    with TestClient(app) as c:
        r = _post(c, "q")
    assert r["source"] == "off" and "還沒有啟用" in r["reason"]


def test_log_has_length_and_kind_but_not_the_question(monkeypatch, caplog):
    _fake(monkeypatch)
    with caplog.at_level(logging.INFO, logger="backend.app.poc_ask"), TestClient(app) as c:
        _post(c, "我最近血壓很高怎麼辦", project_id="A")
        _post(c, "boom 我的病歷", project_id="A")
    text = caplog.text
    assert "len=" in text and "kind=advice" in text and "血壓" not in text and "病歷" not in text


def test_usage_context_recorded_as_poc_ask(monkeypatch):
    _fake(monkeypatch)
    seen = []
    monkeypatch.setattr(poc_ask.usage, "set_context", lambda pid, agent, tid: seen.append((pid, agent, tid)))
    with TestClient(app) as c:
        _post(c, "q", project_id="prj_9")
        _post(c, "q")                                     # 沒有 project_id 就不設
    assert seen == [("prj_9", "poc_ask", None)]


def test_speak_records_page_and_nan_fields_pass_through(monkeypatch):
    calls = _fake(monkeypatch)
    seen = []
    mod = sys.modules["backend.agents.common.poc_ask"]
    mod.needs_slot = lambda pid, q, speak=False, search_ok=False: (seen.append((speak, search_ok)), True)[1]
    orig = mod.answer
    mod.answer = lambda *a, **k: {**orig(*a, **k), "text_nan": "tâi-gí", "say_nan": "s", "disclaimer_nan": "d", "search_notice_nan": "n",
                                  "plain": "全文 https://x.test", "records_page": "我的紀錄", "collection": None, "searched_at": "2026-12-23"}
    with TestClient(app) as c:
        r = _post(c, "q", speak=True, records_page="我的紀錄", search_ok=True, search_page="問藥")
        bad = c.post("/api/poc/ask", json={"question": "q", "records_page": "x" * 21})
    assert calls[0]["speak"] is True and calls[0]["records_page"] == "我的紀錄" and calls[0]["search_ok"] is True and seen == [(True, True)]
    assert (r["text_nan"], r["say_nan"], r["disclaimer_nan"], r["search_notice_nan"], r["plain"], r["records_page"], r["collection"], r["searched_at"]) == \
        ("tâi-gí", "s", "d", "n", "全文 https://x.test", "我的紀錄", None, "2026-12-23")
    assert bad.status_code == 422                                 # records_page ≤20 字
    assert calls[0]["search_page"] == "問藥"
    with TestClient(app) as c:
        assert c.post("/api/poc/ask", json={"question": "q", "search_page": "x" * 21}).status_code == 422


def test_real_ai_module_own_data_question_needs_no_slot_and_no_model(monkeypatch):
    """接上 AI 工程師真的 poc_ask.py（不是假模組）：own_data 題不佔額度、不打模型。"""
    monkeypatch.delitem(sys.modules, "backend.agents.common.poc_ask", raising=False)
    monkeypatch.setenv("IDEA2POC_POC_ASK_CAP", "0")                    # 若佔額度會被擋成 off「次數用完」
    import backend.agents.common.poc_ask as real
    q = "我這個月花了多少"
    assert real.kind_of(q) == "own_data" and real.needs_slot("prj_x", q, False, False) is False
    with TestClient(app) as c:
        r = _post(c, q, project_id="prj_x")
    assert r["source"] in ("ai", "off") and "次數用完" not in (r["reason"] or "") and poc_ask.used_today("prj_x") == 0


def test_real_ai_module_lookup_without_search_ok_needs_no_slot_and_no_model(monkeypatch):
    """search_ok=false（規格沒開 search_notice）遇到查資料類問題：不上網、不呼叫模型、不佔額度。"""
    monkeypatch.delitem(sys.modules, "backend.agents.common.poc_ask", raising=False)
    monkeypatch.setenv("IDEA2POC_POC_ASK_CAP", "0")
    import backend.agents.common.poc_ask as real
    q = next((x for x in ("阿斯匹靈的副作用是什麼", "感冒藥可以和咖啡一起吃嗎", "布洛芬有什麼副作用") if real.kind_of(x) == "lookup"), None)
    assert q, "找不到會被分成 lookup 的題目"
    assert real.needs_slot("prj_y", q, False, False) is False
    with TestClient(app) as c:
        r = _post(c, q, project_id="prj_y")                      # search_ok 預設 false
    assert "次數用完" not in (r["reason"] or "") and poc_ask.used_today("prj_y") == 0 and not r["sources"]
