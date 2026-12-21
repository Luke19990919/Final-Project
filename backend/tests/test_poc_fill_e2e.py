"""串接測試：真的 FastAPI /api/poc/fill ← Dev B 的 PreviewServer(fill_backend=…) /_fill ← 打包好的 POC 頁面（window.__I2P_FILL__=true）。
只有 fill_fields 換成假的（不打任何模型）；其餘（路由、上限、Referer 帶專案、用量記帳、同源轉送、頁面存檔）都是真的。
標 browser：要開 Playwright chromium，CI 的 backend-browser job 跑。"""
import json
import socket
import sys
import tempfile
import threading
import time
import types
import urllib.request
from pathlib import Path

import pytest
import uvicorn
from fastapi import FastAPI

from backend.app import db, poc_fill, usage

pytestmark = pytest.mark.browser

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "poc-runtime"))
sys.path.insert(0, str(ROOT / "backend" / "agents" / "dev" / "tests"))
from backend.agents.dev import agent                      # noqa: E402
from pocrt import PreviewServer, VersionStore             # noqa: E402
from pocrt.screenshot import run_steps                    # noqa: E402
import test_ledger as L                                   # noqa: E402

LITE = "gemini/gemini-3.5-flash-lite"
ON = "window.__I2P_FILL__ = true;"


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Backend:
    """真的 uvicorn 上跑 poc_fill 的 router（和 main.py 掛的是同一個 router）。"""
    def __enter__(self):
        app = FastAPI()
        app.include_router(poc_fill.router)
        self.port = _free_port()
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=self.port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(0.05)
        self.url = f"http://127.0.0.1:{self.port}"
        return self

    def __exit__(self, *a):
        self.server.should_exit = True
        self.thread.join(5)


@pytest.fixture
def world(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.delenv("LLM_MOCK", raising=False)               # AI 路徑要走到 fill_fields；它被換成假的，不會打模型
    monkeypatch.delenv("IDEA2POC_POC_FILL_CAP", raising=False)
    monkeypatch.setattr(poc_fill, "_lite_left", lambda: 500)
    db.init_db()
    seen = []
    answer = {"fn": lambda f: {"values": {}, "heard": ""}}

    def fake_fill_fields(text, fields, today, lang, page=None):
        usage.record_usage(LITE, 30, 10)                       # 真的 fill_fields 透過 complete_json 的用量記錄也是走這裡（帶著 poc_fill 設的專案 context）
        seen.append({"text": text, "fields": fields, "today": today, "lang": lang, "page": page})
        return answer["fn"](fields)
    mod = types.ModuleType("backend.agents.common.poc_fill")
    mod.fill_fields = fake_fill_fields
    monkeypatch.setitem(sys.modules, "backend.agents.common.poc_fill", mod)
    spec = json.loads(json.dumps(L.SPEC))
    tmp = tempfile.TemporaryDirectory()
    agent.build_poc(spec, project_id="aif", store=VersionStore(Path(tmp.name) / "v"), serve=False)
    with Backend() as be:
        srv = PreviewServer(Path(tmp.name) / "v", port=0, fill_backend=be.url).start()
        try:
            yield types.SimpleNamespace(be=be, srv=srv, seen=seen, answer=answer, tmp=Path(tmp.name), url=f"http://127.0.0.1:{srv.port}/preview/aif/v1/")
        finally:
            srv.stop()
            tmp.cleanup()


def _say(w, text, extra, url=None, tag="t"):
    steps = [{"action": "goto", "value": "#/"}, {"action": "speak", "value": text}, {"action": "wait", "value": "1000"}, *extra]
    r = run_steps(url or w.url, steps, w.tmp / tag, step_timeout_ms=6000, init_script=ON)
    assert [(x["action"], x["error"]) for x in r["steps"] if not x["ok"]] == []
    return r


def _post(url, body, referer=""):
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(), headers={"Content-Type": "application/json", **({"Referer": referer} if referer else {})}, method="POST")
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read())


FIELDS = [{"id": "title", "label": "項目", "type": "text", "required": False}, {"id": "amount", "label": "金額", "type": "number", "required": True}]


def test_ai_records_saved_in_the_page_and_usage_goes_to_the_project(world):
    rec = lambda t: {"title": "降血壓藥", "amount": 1, "type": "支出", "category": "餐飲", "emoji": t}
    world.answer["fn"] = lambda fields: {"values": rec("08:00"), "records": [rec("08:00"), rec("12:30"), rec("18:30"), rec("21:30")], "heard": "降血壓藥一天四次"}
    r = _say(world, "降血壓藥一天四次三餐飯後跟睡前", [{"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓（共 4 筆）"}], tag="ai")
    assert r["console_errors"] == [] and len(world.seen) == 1 and world.seen[0]["lang"] == "zh-TW"
    calls = db.usage_summary("aif")["calls"]                                # ① project_id 一路帶到後端，用量記在該專案
    assert len(calls) == 1 and calls[0]["agent"] == "poc_fill" and "lite" in calls[0]["model"]
    from backend.tests.real_ideas_batch import count_calls
    assert count_calls("aif")["lite"] == 1                                  # 批次工具每點子的 lite 上限會算到這次
    assert poc_fill.used_today() == 1


def test_referer_carries_the_project_when_the_body_has_none(world):
    world.answer["fn"] = lambda fields: {"values": {"amount": 5}, "heard": "五元"}
    out = _post(f"http://127.0.0.1:{world.srv.port}/_fill", {"text": "五元", "fields": FIELDS, "today": "2026-12-21", "lang": "zh-TW"},
                referer=f"http://127.0.0.1:{world.srv.port}/preview/aif/v1/")
    assert out["source"] == "ai" and out["values"] == {"amount": 5}
    assert [c["agent"] for c in db.usage_summary("aif")["calls"]] == ["poc_fill"]


def test_backend_down_page_falls_back_to_rules_without_crashing(world):
    down = PreviewServer(world.tmp / "v", port=0, fill_backend="http://127.0.0.1:9").start()       # 沒有東西在聽
    try:
        r = _say(world, "11月薪水58000", [{"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝58000"}],
                 url=f"http://127.0.0.1:{down.port}/preview/aif/v1/", tag="down")
        assert r["console_errors"] == []
        out = _post(f"http://127.0.0.1:{down.port}/_fill", {"text": "x", "fields": FIELDS}, referer="")
        assert out["source"] == "off" and out["reason"]
    finally:
        down.stop()
    assert world.seen == []


def test_mock_mode_returns_off_and_page_uses_rules(world, monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    out = _post(f"http://127.0.0.1:{world.srv.port}/_fill", {"text": "五元", "fields": FIELDS, "today": "2026-12-21", "lang": "zh-TW"})
    assert out["source"] == "off" and "LLM_MOCK" in out["reason"]
    _say(world, "11月薪水58000", [{"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝58000"}], tag="mock")
    assert world.seen == [] and poc_fill.used_today() == 0 and db.usage_summary("aif")["calls"] == []
