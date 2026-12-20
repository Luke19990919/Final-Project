"""llm_usage.fallback_from：503 過載換模型時，DB 要記「原本要用哪個模型」；舊資料庫自動補欄位。"""
import sqlite3

from backend.app import db, usage


def test_fallback_from_is_recorded_and_old_db_gets_the_column(monkeypatch, tmp_path):
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)           # 舊版資料庫：llm_usage 沒有 fallback_from
    c.executescript("CREATE TABLE llm_usage(id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, task_id INTEGER, agent TEXT, model TEXT,"
                    " tier TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, cost_usd REAL, latency_ms INTEGER, ok INTEGER, error TEXT, created_at TEXT);")
    c.commit(); c.close()
    monkeypatch.setenv("IDEA2POC_DB", str(path))
    db.init_db()
    assert "fallback_from" in {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(llm_usage)")}
    pid = db.create_project("x", "x", {})["id"]
    usage.sink({"project_id": pid, "agent": "uiux", "model": "gemini-3.5-flash-lite", "fallback_from": "gemini-3.8-flash", "tier": "strong", "ok": True})
    usage.sink({"project_id": pid, "agent": "uiux", "model": "gemini-3.8-flash", "tier": "strong", "ok": True})
    rows = db.usage_summary(pid)["calls"]
    assert [r["fallback_from"] for r in rows] == ["gemini-3.8-flash", ""] and rows[0]["model"] == "gemini-3.5-flash-lite"
