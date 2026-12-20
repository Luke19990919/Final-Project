"""（內層測試，由 test_real_agents.py 在子程序執行）原作者：AI 工程師，已併入並由架構師維護。

Acceptance reject loop E2E (W3): 4 real agents + real build / screenshots; acceptance verdicts controlled by acceptance_stub.
  A. round 1 AC-2 fail (owner=dev) → back to #3 fix → v2 → round 2 pass → trial → delivered
  B. round 1 AC-6 fail (owner=uiux) → back to #2 revise → #3 rebuild → round 2 pass → delivered
  C. fail every round → after 3 rounds escalate to the user (trial checkpoint escalated, with back_uiux/back_dev options)

Run: cd backend && uv run python -m pytest -m slow -q
"""
import os
import shutil
import tempfile
from pathlib import Path

import pytest

def _free_port() -> int:
    """每次挑一個空的預覽埠：固定埠會跟其他 session／其他測試同時跑時互相佔用。"""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_TMP = Path(tempfile.mkdtemp(prefix="e2e-reject-"))
os.environ.update({
    "LLM_MOCK": "1",
    "IDEA2POC_AGENTS": "auto",
    "IDEA2POC_DB": str(_TMP / "t.db"),
    "LLM_USAGE_LOG": str(_TMP / "usage.jsonl"),
    "RESEARCH_CACHE_DIR": str(_TMP / "rcache"),
    "ACCEPTANCE_OUT_DIR": str(_TMP / "acceptance"),
    "POC_VERSIONS_DIR": str(_TMP / "versions"),
    "POC_PREVIEW_PORT": str(_free_port()),
})

from fastapi.testclient import TestClient  # noqa: E402

from backend.app.main import app  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (_REPO / "poc-runtime" / ".deps").exists(),
    reason="needs node + poc-runtime/.deps (Dev B's build environment)")


def _ok(r):
    assert r.status_code < 300, r.text
    return r.json()


def _drive_to_trial(c, stub: dict) -> tuple[str, dict]:
    """Create a project → answer questions → approve brief → select all MVP → pick the first style → stop at the trial checkpoint."""
    s = _ok(c.post("/api/projects?wait=true", json={"idea": "大學生二手教科書交換平台", "options": {"acceptance_stub": stub}}))
    pid = s["id"]
    while not s.get("pending_checkpoint"):
        assert s["status"] == "waiting", s
        s = _ok(c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "同校、面交"}))
    for _ in range(6):
        cp = s.get("pending_checkpoint")
        assert cp and s["status"] == "waiting", (s.get("status"), s.get("error"), _failed_tasks(c, pid))
        if cp["kind"] == "trial":
            return pid, s
        ids = {"confirm_brief": ["approve"], "select_mvp": [o["id"] for o in cp["options"]],
               "select_style": [cp["options"][0]["id"]]}[cp["kind"]]
        s = _ok(c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ids}))
    raise AssertionError("never reached the trial checkpoint")


def _failed_tasks(c, pid):
    return [t for t in _ok(c.get(f"/api/projects/{pid}/tasks")) if t.get("error")]


def _tasks(c, pid) -> list[tuple[str, str]]:
    return [(t["agent"], t["task"]) for t in _ok(c.get(f"/api/projects/{pid}/tasks"))]


def _art(c, pid, t, version=None):
    a = _ok(c.get(f"/api/projects/{pid}/artifacts/{t}" + (f"?version={version}" if version else "")))
    return a.get("data", a)


def test_a_dev_fail_then_fix_then_pass():
    with TestClient(app) as c:
        pid, s = _drive_to_trial(c, {"default": "pass", "fail": {"AC-2": {"owner": "dev", "rounds": [1]}}})
        cp = s["pending_checkpoint"]
        assert cp["context"]["escalated"] is False and cp["context"]["acceptance_verdict"] == "pass"
        r1, r2 = _art(c, pid, "acceptance_report", 1), _art(c, pid, "acceptance_report")
        assert r1["verdict"] == "fail" and r1["round"] == 1
        bad = [r for r in r1["results"] if r["status"] == "fail"]
        assert [(r["criterion_id"], r["owner"]) for r in bad] == [("AC-2", "dev")]
        assert r2["verdict"] == "pass" and r2["round"] == 2
        assert r2["poc_version"] == _art(c, pid, "poc_build")["version"] == 2
        assert _tasks(c, pid)[-4:] == [("dev", "build"), ("research", "verify"), ("dev", "fix"), ("research", "verify")]
        s = _ok(c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ["accept"]}))
        assert s["status"] == "delivered"


def test_b_uiux_fail_goes_back_to_uiux():
    with TestClient(app) as c:
        pid, s = _drive_to_trial(c, {"default": "pass", "fail": {"AC-6": {"owner": "uiux", "rounds": [1]}}})
        r1 = _art(c, pid, "acceptance_report", 1)
        assert [(r["criterion_id"], r["owner"]) for r in r1["results"] if r["status"] == "fail"] == [("AC-6", "uiux")]
        assert _art(c, pid, "acceptance_report")["verdict"] == "pass"
        assert _tasks(c, pid)[-4:] == [("research", "verify"), ("uiux", "revise"), ("dev", "fix"), ("research", "verify")]
        assert _art(c, pid, "design_spec")["version"] >= 2 and _art(c, pid, "poc_build")["version"] == 2


def test_c_three_fails_escalate_to_user():
    with TestClient(app) as c:
        pid, s = _drive_to_trial(c, {"default": "pass", "fail": {"AC-2": {"owner": "dev"}}})
        cp = s["pending_checkpoint"]
        assert cp["context"]["escalated"] is True and cp["context"]["acceptance_round"] == 3
        assert {"back_uiux", "back_dev"} <= {o["id"] for o in cp["options"]}
        assert _art(c, pid, "poc_build")["version"] == 3       # v1 + 2 fixes
        assert _art(c, pid, "acceptance_report")["verdict"] == "fail"
        assert [t for t in _tasks(c, pid) if t in (("dev", "fix"), ("research", "verify"))] == \
            [("research", "verify"), ("dev", "fix"), ("research", "verify"), ("dev", "fix"), ("research", "verify")]
