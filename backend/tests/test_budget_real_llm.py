"""預算統一的整合測試：真 #0（pm）＋真 llm.complete（LLM_MOCK，每次呼叫成本由 LLM_MOCK_COST_USD 注入）
超過專案預算 → 任務 failed(error_kind=budget)、SSE budget_exceeded；上限用後端的 options.budget_usd，不是 LLM_BUDGET_USD。"""
from fastapi.testclient import TestClient

from backend.app import db
from backend.app.main import app


def test_real_llm_calls_stop_at_project_budget(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "auto")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("LLM_MOCK_COST_USD", "1")
    monkeypatch.setenv("LLM_USAGE_LOG", str(tmp_path / "u.jsonl"))
    monkeypatch.setenv("LLM_BUDGET_USD", "100")          # 有 provider 時必須被忽略
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "大學生二手教科書交換平台",
                                                     "options": {"budget_usd": 2}}).json()
        pid = s["id"]
        for _ in range(8):                                # 一路回答，直到預算擋下
            if s["status"] != "waiting":
                break
            if s["waiting_for"]["type"] == "message":
                s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "同校、面交"}).json()
            else:
                break
        assert s["status"] == "failed", s
        assert "預算" in (s["error"] or "") or "budget" in (s["error"] or "").lower(), s["error"]
        failed = [t for t in c.get(f"/api/projects/{pid}/tasks").json() if t["status"] == "failed"][0]
        assert failed["error_kind"] == "budget"
        u = c.get(f"/api/projects/{pid}/usage").json()
        assert u["budget"]["limit_usd"] == 2.0 and u["budget"]["exceeded"] and u["total"]["cost_usd"] >= 2.0
        assert any(e["type"] == "budget_exceeded" for e in db.events_after(pid, 0))
        # 調高上限後可 retry 繼續
        db.update_project(pid, options={"budget_usd": 50, "fake_rejections": 0})
        s = c.post(f"/api/projects/{pid}/retry?wait=true").json()
        assert s["status"] in ("waiting", "running"), s["error"]
