import pytest
from fastapi.testclient import TestClient

from backend.app import demo_record, registry
from backend.app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "a"))
    monkeypatch.setattr(demo_record.time, "sleep", lambda s: None)


def test_classify_failure():
    c = demo_record.classify_failure
    assert c("litellm.RateLimitError: 429 RESOURCE_EXHAUSTED requests per minute") == "transient"
    assert c("429 You exceeded your current quota, limit: GenerateRequestsPerDayPerProjectPerModel") == "daily"
    assert c("agent 'dev' 超過 900 秒未回應") == "transient"
    assert c("research_report.pain_points 不可為空") == "fatal"


def test_rate_limit_failure_kind_and_record_resumes(monkeypatch, tmp_path):
    good = registry.FAKES["research"]
    calls = {"n": 0}

    def flaky(state):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("litellm.RateLimitError: 429 Too Many Requests (requests per minute)")
        return good(state)
    monkeypatch.setitem(registry.FAKES, "research", flaky)
    out = str(tmp_path / "x.i2p.zip")
    r = demo_record.record("大學生二手教科書交換平台", out, say=lambda m: None, backoff=0)
    assert calls["n"] == 2                           # 被限速一次 → 自動重試續跑，沒有整個失敗
    assert (tmp_path / "x.i2p.zip").exists()
    with TestClient(app) as c:
        kinds = [t["error_kind"] for t in c.get(f"/api/projects/{r['project_id']}/tasks").json() if t["status"] == "failed"]
        assert kinds == ["rate_limit"]


def test_daily_quota_stops_and_keeps_project(monkeypatch, tmp_path):
    def dead(state):
        raise RuntimeError("429 RESOURCE_EXHAUSTED: Quota exceeded for GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    monkeypatch.setitem(registry.FAKES, "research", dead)
    with pytest.raises(demo_record.QuotaExhausted) as e:
        demo_record.record("x", str(tmp_path / "y.i2p.zip"), say=lambda m: None, backoff=0)
    assert "--resume" in str(e.value)
    assert not (tmp_path / "y.i2p.zip").exists()
    pid = str(e.value).split("專案 ")[1].split(" ")[0]
    # 隔天額度恢復：--resume 從失敗處續錄
    monkeypatch.setitem(registry.FAKES, "research", __import__("backend.app.fakes.research", fromlist=["run"]).run)
    out = str(tmp_path / "z.i2p.zip")
    demo_record.record("", out, say=lambda m: None, resume=pid, backoff=0)
    assert (tmp_path / "z.i2p.zip").exists()


def test_retry_and_message_flip_status_before_responding(monkeypatch):
    """競態根因：POST /retry、/messages 回應時狀態必須已是 running，不能留著舊的 failed／waiting 給馬上輪詢的人讀。"""
    import threading
    from backend.app import orchestrator as O
    gate = threading.Event()
    monkeypatch.setattr(O.Orchestrator, "_drive", lambda self, pid, inp, cfg=None, reopened_from=None: gate.wait(5))
    seen = {}
    from backend.app import db
    monkeypatch.setattr(db, "update_project", lambda pid, **kw: seen.update(kw))
    o = O.Orchestrator.__new__(O.Orchestrator)
    from concurrent.futures import ThreadPoolExecutor
    o.pool = ThreadPoolExecutor(max_workers=1)
    for call in (lambda: o.retry("p"), lambda: o.resume("p", {})):
        seen.clear()
        f = call()
        assert seen.get("status") == "running" and seen.get("waiting_for") is None   # submit 之前就已寫入
        gate.set(); f.result(); gate.clear()
