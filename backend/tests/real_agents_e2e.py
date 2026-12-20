"""（內層測試，由 test_real_agents.py 在子程序執行，環境隔離）
原作者：AI 工程師（agents/common/tests/test_e2e_real_agents.py），已併入並由架構師維護。

End to end: 4 real agents (#0, #1, #2, #3) + real acceptance (Dev B's run_steps screenshots) through the architect's API, from creation to delivery.
LLM_MOCK=1 (no API key needed); the POC really builds with vite and really runs in headless Chromium.

Run: cd backend && uv run python -m pytest -m slow -q -s tests/test_real_agents.py
Needs: node, the poc-runtime/.deps node_modules, and Playwright chromium (Dev B installs them; skipped when missing).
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


_TMP = Path(tempfile.mkdtemp(prefix="e2e-"))
os.environ.update({
    "LLM_MOCK": "1",
    "IDEA2POC_DB": str(_TMP / "t.db"),
    "LLM_USAGE_LOG": str(_TMP / "usage.jsonl"),
    "RESEARCH_CACHE_DIR": str(_TMP / "rcache"),
    "ACCEPTANCE_OUT_DIR": str(_TMP / "acceptance"),
    "POC_VERSIONS_DIR": str(_TMP / "versions"),   # do not write into Dev B's versions/
    "POC_PREVIEW_PORT": str(_free_port()),                    # do not use the already-running 4173 (it serves a different folder)
})

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import registry  # noqa: E402
from backend.app.main import app  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (_REPO / "poc-runtime" / ".deps").exists(),
    reason="needs node + poc-runtime/.deps (Dev B's build environment)")


def test_inner_full_flow_real_agents_to_delivery(monkeypatch):
    monkeypatch.setenv("IDEA2POC_AGENTS", "auto")
    monkeypatch.setenv("LLM_MOCK", "1")
    for key in ("pm_clarify", "pm_mvp", "research", "uiux", "dev", "verify"):
        assert registry.get_agent(key)[1], f"{key} is still using fake data"

    with TestClient(app) as c:
        def ok(r):
            assert r.status_code < 300, r.text
            return r.json()

        s = ok(c.post("/api/projects?wait=true", json={"idea": "大學生二手教科書交換平台"}))
        pid = s["id"]
        turns = 1
        while not s.get("pending_checkpoint"):
            assert s["status"] == "waiting" and s["waiting_for"]["type"] == "message", s
            s = ok(c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "同校、面交、用課名找書"}))
            turns += 1
        assert turns <= 5

        seen = []
        for _ in range(8):
            cp = s.get("pending_checkpoint")
            if s["status"] == "delivered" or not cp:
                break
            seen.append(cp["kind"])
            if cp["kind"] == "select_mvp":
                assert any(o.get("recommended") for o in cp["options"])
                # select all: the UIUX mock output is fixed to cover all 4 Demo features
                body = {"option_ids": [o["id"] for o in cp["options"]]}
            elif cp["kind"] == "trial":
                body = {"option_ids": ["accept"]}
            else:  # confirm_brief: approve; select_style: first option
                body = {"option_ids": ["approve"] if cp["kind"] == "confirm_brief" else [cp["options"][0]["id"]]}
            s = ok(c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json=body))

        assert s["status"] == "delivered", (s.get("error"), [t for t in ok(c.get(f"/api/projects/{pid}/tasks")) if t.get("error")] if s["status"] == "failed" else s, seen)
        assert seen[:4] == ["confirm_brief", "select_mvp", "select_style", "trial"], seen
        assert seen[-1] == "trial"

        def art(t):
            a = ok(c.get(f"/api/projects/{pid}/artifacts/{t}"))
            return a.get("data", a)

        build, rep = art("poc_build"), art("acceptance_report")
        assert build["preview_url"].startswith(f"http://127.0.0.1:{os.environ['POC_PREVIEW_PORT']}/")
        assert rep["poc_version"] == build["version"] and rep["round"] >= 1
        assert not ok(c.get(f"/api/projects/{pid}"))["stale_artifacts"]
        usage = ok(c.get(f"/api/projects/{pid}/usage"))
        assert usage["budget"]["exceeded"] is False
        criteria = {x["id"] for x in art("idea_brief")["acceptance_criteria"]}
        assert {r["criterion_id"] for r in rep["results"] if not r["criterion_id"].startswith("SMOKE-")} == criteria
        # feature audit (SMOKE-n, one per checked control, works included): the good textbook POC has no broken control
        smoke = [r for r in rep["results"] if r["criterion_id"].startswith("SMOKE-")]
        assert smoke and all(r["status"] == "pass" and r["note"].startswith("works｜") for r in smoke), smoke
        # acceptance really took screenshots, and the architect's evidence route can serve them
        shots = [r["evidence_screenshot"] for r in rep["results"] if r.get("evidence_screenshot")]
        assert len(shots) == len(criteria), rep
        img = c.get(shots[0]) if shots[0].startswith("/api/") else None
        assert img is None or (img.status_code == 200 and img.content[:4] == b"\x89PNG"), shots[0]
        assert list((_TMP / "acceptance").rglob("*.png")), "no screenshots produced"

        # research and acceptance both push progress (SSE agent_progress)
        from backend.app import db
        prog = [e["data"] for e in db.events_after(pid, 0) if e["type"] == "agent_progress"]
        msgs = [p["message"] if isinstance(p, dict) else str(p) for p in prog]
        assert any("蒐集資料" in m or "示範資料" in m for m in msgs), msgs
        assert any("驗收 1/" in m for m in msgs), msgs
        print("\n".join(msgs))
