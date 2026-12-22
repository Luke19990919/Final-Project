"""失敗要說得出哪一步、哪個 Agent、為什麼（專案 GET 的 failure），批次跑測器要保留失敗證據、可 --replay。"""
import json

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.tests import real_ideas_batch as b


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))


def _fail_at_research(c, kind="validation"):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_fail": {"stage": "research", "kind": kind}}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json={"option_ids": ["approve"]}).json()
    return pid, s


def test_failure_names_step_agent_and_reason():
    with TestClient(app) as c:
        pid, s = _fail_at_research(c)
        f = s["failure"]
        assert s["status"] == "failed" and f["stage"] == "research" and f["stage_label"] == "研究"
        assert f["agent"] and f["step"] and f["kind"] == "validation" and f["retryable"] is True
        assert "研究" in f["message"] and "[fake_fail]" in f["detail"] and "Traceback" in f["traceback"] and f["failed_at"]
        s = c.post(f"/api/projects/{pid}/retry?wait=true").json()
        assert s["failure"] is None                         # 重試成功後沒有 failure


def test_quota_and_budget_not_retryable():
    with TestClient(app) as c:
        _, s = _fail_at_research(c, "quota")
        assert s["failure"]["kind"] == "quota" and s["failure"]["retryable"] is False


def test_batch_preserves_failed_evidence_and_replays(tmp_path, monkeypatch):
    with TestClient(app) as c:
        pid, _ = _fail_at_research(c)
        info = b.preserve_failure(c, pid, tmp_path)
        d = tmp_path / "failed" / pid
        assert info["failure"]["agent"] and "preserve_error" not in info
        for n in ("failure.json", "tasks.json", "events.json", "artifacts.json", "llm_calls.json", "batch.db", "replay.txt"):
            assert (d / n).is_file(), n
        ev = json.loads((d / "events.json").read_text("utf-8"))
        assert any(e["type"] == "agent_failed" and "Traceback" in (e["data"].get("traceback") or "") for e in ev)
        assert any(e["type"] == "agent_output_rejected" or e["type"] == "agent_failed" for e in ev)
        row = {"tag": "01", "title": "t", "project_id": pid, "status": "failed", "criteria": "0/0", "failure": info["failure"], "failed_dir": str(d)}
        md = b.table_md([row], False)
        assert "失敗細節" in md and pid in md


def test_llm_raw_saved_truncated_redacted_and_exported(tmp_path):
    from backend.app import db, usage
    with TestClient(app) as c:
        pid, _ = _fail_at_research(c)
        usage.set_context(pid, "research", None)
        usage.sink({"project_id": pid, "agent": "research", "model": "gemini/x-lite", "ok": False, "error": "bad json",
                    "raw_output": "壞掉的JSON " + "字" * 30000 + " key=AIzaSyA1234567890abcdefghijklmnop"})
        usage.sink({"project_id": pid, "agent": "research", "model": "gemini/x-lite", "ok": True, "raw_output": '{"ok": 1}'})
        raws = db.list_llm_raw(pid)
        assert len(raws) == 2 and len(raws[0]["output"]) <= db.RAW_LIMIT and "AIza" not in raws[0]["output"]
        info = b.preserve_failure(c, pid, tmp_path)
        files = sorted(p.name for p in (tmp_path / "failed" / pid / "llm_raw").iterdir())
        assert len(files) == 2 and any("FAILED" in f for f in files) and "preserve_error" not in info
        # 每個專案只留最後 RAW_KEEP 筆
        for i in range(db.RAW_KEEP + 5):
            db.add_llm_raw(pid, "a", "m", True, "", f"o{i}")
        assert len(db.list_llm_raw(pid)) == db.RAW_KEEP


def test_trial_notes_auto_fixed_shows_plain_only():
    from backend.app import trial_notes
    d = {"warnings": [{"plain": "驗收要的「查詢」按鈕是系統補的", "detail": "（本地補救）AC-1", "kind": "fixed"},
                      {"plain": "有一頁的字可能偏小", "detail": "（C2）", "kind": "unresolved"},
                      {"plain": "", "detail": "（內部檢查）出錯", "kind": "internal"},
                      "（內部檢查）舊字串", "舊的工程句",
                      {"plain": "驗收要的「查詢」按鈕是系統補的", "detail": "重複", "kind": "fixed"}]}
    assert trial_notes.auto_fixed(d) == [{"text": "驗收要的「查詢」按鈕是系統補的", "kind": "fixed"}, {"text": "有一頁的字可能偏小", "kind": "unresolved"}]
    assert trial_notes.auto_fixed(None) == []


def test_design_warnings_accept_legacy_strings():
    from shared.schemas import DesignSpec
    w = DesignSpec(**{"pages": [], "style_options": [], "warnings": ["（內部檢查）x", "（AC 覆蓋）y", {"plain": "p", "kind": "fixed"}]}).warnings
    assert [(x.plain, x.kind) for x in w] == [("", "internal"), ("", ""), ("p", "fixed")] and w[1].detail == "（AC 覆蓋）y"


def test_json_invalid_record_keeps_raw_but_not_counted_as_call():
    from backend.app import db, usage
    with TestClient(app) as c:
        pid, _ = _fail_at_research(c)
        n0 = len(db.usage_summary(pid)["calls"])
        usage.sink({"project_id": pid, "agent": "research", "model": "gemini/x-lite", "ok": True, "raw_output": "{壞"})
        usage.sink({"project_id": pid, "agent": "research", "model": "gemini/x-lite", "tag": "json_invalid", "error": "JSON 解析失敗", "raw_output": "{壞"})
        assert len(db.usage_summary(pid)["calls"]) == n0 + 1                       # 補送那筆不算呼叫
        raws = db.list_llm_raw(pid)[-2:]
        assert [bool(r["ok"]) for r in raws] == [True, False] and raws[1]["error"] == "JSON 解析失敗"


def test_failed_project_keeps_poc_source_and_screenshots(tmp_path, monkeypatch):
    v, a = tmp_path / "versions", tmp_path / "acc"
    monkeypatch.setenv("POC_VERSIONS_DIR", str(v))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(a))
    with TestClient(app) as c:
        pid, _ = _fail_at_research(c)
        (v / pid / "v1" / "src").mkdir(parents=True)
        (v / pid / "v1" / "src" / "App.tsx").write_text("x", "utf-8")
        (v / pid / "v1" / "node_modules" / "m").mkdir(parents=True)
        (a / pid / "v1" / "r1").mkdir(parents=True)
        (a / pid / "v1" / "r1" / "AC-1.png").write_bytes(b"png")
        b.preserve_failure(c, pid, tmp_path / "out")
        d = tmp_path / "out" / "failed" / pid
        assert (d / "poc_versions" / "v1" / "src" / "App.tsx").is_file() and (d / "acceptance" / "v1" / "r1" / "AC-1.png").is_file()
        assert not (d / "poc_versions" / "v1" / "node_modules").exists()


def test_step_deadline_escaping_agent_shows_as_timeout_and_retryable(monkeypatch):
    """agent 沒接住 StepDeadline、丟出來 → 失敗頁 kind=timeout、可重試（不是 exception）。"""
    from backend.agents.common import llm
    from backend.app import registry
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")

    def boom(state):
        raise llm.StepDeadline("步驟時限快到（剩 3 秒），未再呼叫模型")
    monkeypatch.setitem(registry.FAKES, "pm_clarify", boom)
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x"}).json()
        assert s["status"] == "failed" and s["failure"]["kind"] == "timeout" and s["failure"]["retryable"] is True
        assert "步驟時限" in s["failure"]["detail"] and "等太久" in s["failure"]["message"]
        t = [x for x in c.get(f"/api/projects/{s['id']}/tasks").json() if x["status"] == "failed"][0]
        assert t["error_kind"] == "timeout"


def test_credit_exhausted_shows_as_billing_and_not_retryable(monkeypatch):
    """Claude 預付額度用完（llm.CreditExhausted, error_kind=billing）→ 失敗頁 kind=billing、不可重試、白話要加值（不是「程式出錯」）。"""
    from backend.agents.common import llm
    from backend.app import registry
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")

    def boom(state):
        raise llm.CreditExhausted(llm.CREDIT_MSG)
    monkeypatch.setitem(registry.FAKES, "pm_clarify", boom)
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "x"}).json()
        f = s["failure"]
        assert s["status"] == "failed" and f["kind"] == "billing" and f["retryable"] is False
        assert "加值" in f["message"] and "程式出錯" not in f["message"]
        t = [x for x in c.get(f"/api/projects/{s['id']}/tasks").json() if x["status"] == "failed"][0]
        assert t["error_kind"] == "billing"
