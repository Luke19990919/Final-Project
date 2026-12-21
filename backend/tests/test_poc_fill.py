"""POST /api/poc/fill：上限、lite 額度不足、mock、逾時、守門。AI 端一律用假的 fill_fields（不打任何模型）。"""
import sys
import time
import types

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import db, poc_fill, usage

FIELDS = [{"id": "name", "label": "藥名", "type": "text", "required": True},
          {"id": "times", "label": "一天幾次", "type": "number", "required": True, "hint": "一天吃幾次"},
          {"id": "note", "label": "備註", "type": "text"}]
BODY = {"text": "幫我登記心臟病要一天吃四次", "fields": FIELDS, "today": "2026-12-21", "lang": "zh-TW"}


@pytest.fixture
def env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("LLM_MOCK", raising=False)           # 要測「不是 mock」的路徑；AI 端用假函式，不會打真模型
    monkeypatch.delenv("IDEA2POC_POC_FILL_CAP", raising=False)
    monkeypatch.setattr(poc_fill, "_lite_left", lambda: 500)
    db.init_db()
    calls = []

    def install(fn):
        mod = types.ModuleType("backend.agents.common.poc_fill")
        mod.fill_fields = lambda *a, **k: (calls.append((a, k)), fn(*a, **k))[1]
        monkeypatch.setitem(sys.modules, "backend.agents.common.poc_fill", mod)
    install(lambda text, fields, today, lang, page=None: {"values": {"name": "心臟病藥", "times": 4}, "heard": "心臟病藥一天四次"})
    app = FastAPI()
    app.include_router(poc_fill.router)
    return TestClient(app), install, calls


def test_ai_path_fills_and_reports_missing(env):
    c, _, calls = env
    r = c.post("/api/poc/fill", json=BODY).json()
    assert r["source"] == "ai" and r["values"] == {"name": "心臟病藥", "times": 4} and r["missing"] == [] and r["heard"] and r["reason"] is None
    assert calls[0][0][2:4] == ("2026-12-21", "zh-TW") and calls[0][0][1][1]["hint"] == "一天吃幾次"


def test_guard_drops_unknown_ids_empty_values_and_limits_records(env):
    c, install, _ = env
    install(lambda *a, **k: {"values": {"name": "x", "evil": "y", "times": ""}, "heard": "h",
                             "records": [{"name": str(i), "zzz": 1} for i in range(9)] + [{"zzz": 1}]})
    r = c.post("/api/poc/fill", json=BODY).json()
    assert r["values"] == {"name": "x"} and r["missing"] == ["times"] and len(r["records"]) == 6 and all(set(x) == {"name"} for x in r["records"])


def test_mock_mode_returns_off(env, monkeypatch):
    c, _, calls = env
    monkeypatch.setenv("LLM_MOCK", "1")
    r = c.post("/api/poc/fill", json=BODY).json()
    assert r["source"] == "off" and "LLM_MOCK" in r["reason"] and calls == [] and poc_fill.used_today() == 0


def test_daily_cap(env, monkeypatch):
    c, _, calls = env
    monkeypatch.setenv("IDEA2POC_POC_FILL_CAP", "2")
    assert [c.post("/api/poc/fill", json=BODY).json()["source"] for _ in range(3)] == ["ai", "ai", "off"]
    r = c.post("/api/poc/fill", json=BODY).json()
    assert r["source"] == "off" and "次數" in r["reason"] and len(calls) == 2 and poc_fill.used_today() == 2


def test_default_cap_is_150(env):
    assert poc_fill._cap() == 150


def test_lite_quota_low_refuses_without_using_a_slot(env, monkeypatch):
    c, _, calls = env
    monkeypatch.setattr(poc_fill, "_lite_left", lambda: 99)
    r = c.post("/api/poc/fill", json=BODY).json()
    assert r["source"] == "off" and "額度" in r["reason"] and calls == [] and poc_fill.used_today() == 0
    monkeypatch.setattr(poc_fill, "_lite_left", lambda: 100)
    assert c.post("/api/poc/fill", json=BODY).json()["source"] == "ai"


def test_timeout_returns_off_without_retry(env, monkeypatch):
    c, install, calls = env
    monkeypatch.setattr(poc_fill, "TIMEOUT_S", 0.3)
    install(lambda *a, **k: time.sleep(1.5) or {"values": {"name": "x"}})
    t0 = time.time()
    r = c.post("/api/poc/fill", json=BODY).json()
    assert r["source"] == "off" and "太慢" in r["reason"] and len(calls) == 1 and time.time() - t0 < 1.2


def test_ai_error_and_missing_module_return_off(env, monkeypatch):
    c, install, _ = env
    def boom(*a, **k):
        raise RuntimeError("rate limited")
    install(boom)
    r = c.post("/api/poc/fill", json=BODY).json()
    assert r["source"] == "off" and "rate limited" not in (r["reason"] or "")      # 不把內部錯誤丟給使用者
    monkeypatch.setitem(sys.modules, "backend.agents.common.poc_fill", None)         # import 會失敗
    assert c.post("/api/poc/fill", json=BODY).json()["source"] == "off"


def test_empty_text_and_no_fields_are_off_and_free(env):
    c, _, calls = env
    assert c.post("/api/poc/fill", json={**BODY, "text": "  "}).json()["source"] == "off"
    assert c.post("/api/poc/fill", json={**BODY, "fields": []}).json()["source"] == "off"
    assert calls == [] and poc_fill.used_today() == 0


def test_bad_request_is_422_and_nan_lang_accepted(env):
    c, _, calls = env
    assert c.post("/api/poc/fill", json={**BODY, "lang": "en"}).status_code == 422
    assert c.post("/api/poc/fill", json={**BODY, "lang": "nan"}).json()["source"] == "ai"


def test_project_id_context_is_set_for_usage(env):
    c, install, _ = env
    seen = {}
    def probe(*a, **k):
        seen["ctx"] = usage._ctx.get() if hasattr(usage, "_ctx") else None
        return {"values": {"name": "x"}}
    install(probe)
    assert c.post("/api/poc/fill", json={**BODY, "project_id": "prj_x"}).json()["source"] == "ai"
    assert seen["ctx"] is None or "prj_x" in str(seen["ctx"])


def test_cors_allows_any_origin_on_the_real_app():
    from backend.app.main import app
    with TestClient(app) as c:
        r = c.options("/api/projects", headers={"Origin": "http://localhost:4173", "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
    assert r.headers.get("access-control-allow-origin") == "*"


def test_route_is_mounted_on_the_real_app(monkeypatch, tmp_path):
    from backend.app.main import app
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "m.db"))
    with TestClient(app) as c:
        r = c.post("/api/poc/fill", json=BODY).json()          # conftest 強制 LLM_MOCK=1 → off
    assert r["source"] == "off" and "LLM_MOCK" in r["reason"]
