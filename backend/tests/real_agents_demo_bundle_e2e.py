"""（內層測試，由 test_real_agents.py 在子程序執行）Demo 保險全流程，LLM_MOCK=1：
預錄（真 Agent、真 build、真截圖）→ 匯出 → 刪掉專案後從乾淨 DB／目錄匯入 → 預覽網址可開 →
回放模式擋寫入 → 改 live 後撤回一次（MVP 把關）→ 重新走到 delivered。"""
import os
import shutil
import tempfile
import urllib.request
import zipfile
from pathlib import Path

import pytest

def _free_port() -> int:
    """每次挑一個空的預覽埠：固定埠會跟其他 session／其他測試同時跑時互相佔用（對方的 server 回 404、結束後連不上）。"""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_TMP = Path(tempfile.mkdtemp(prefix="e2e-bundle-"))
os.environ.update({
    "LLM_MOCK": "1", "IDEA2POC_AGENTS": "auto",
    "IDEA2POC_DB": str(_TMP / "rec.db"), "LLM_USAGE_LOG": str(_TMP / "usage.jsonl"),
    "RESEARCH_CACHE_DIR": str(_TMP / "rcache"), "ACCEPTANCE_OUT_DIR": str(_TMP / "acceptance"),
    "POC_VERSIONS_DIR": str(_TMP / "versions"), "POC_PREVIEW_PORT": str(_free_port()),
})
os.environ.pop("IDEA2POC_MODE", None)

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import bundle, db, demo_record  # noqa: E402
from backend.app.main import app  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (_REPO / "poc-runtime" / ".deps").exists(),
    reason="needs node + poc-runtime/.deps (Dev B's build environment)")


def test_inner_record_export_import_replay_reopen():
    out = str(_TMP / "textbook.i2p.zip")
    rec = demo_record.record(demo_record.topic_idea("textbook"), out, say=lambda m: None)
    pid = rec["project_id"]
    names = zipfile.ZipFile(out).namelist()
    assert any(n.startswith("poc/v1/dist/") for n in names) and any(n.startswith("evidence/") and n.endswith(".png") for n in names)
    assert not any("node_modules" in n for n in names)

    # 乾淨環境：新 DB（含 LangGraph 檔）、並移除該專案的 POC／截圖目錄
    os.environ["IDEA2POC_DB"] = str(_TMP / "fresh.db")
    shutil.rmtree(_TMP / "versions" / pid)
    shutil.rmtree(_TMP / "acceptance" / pid)
    with TestClient(app) as c:
        assert c.get(f"/api/projects/{pid}").status_code == 404
        r = c.post("/api/projects/import", content=Path(out).read_bytes(), headers={"content-type": "application/zip"})
        assert r.status_code == 201 and r.json()["status"] == "imported" and r.json()["graph"], r.text
        s = c.get(f"/api/projects/{pid}").json()
        assert s["status"] == "delivered" and not s["stale_artifacts"]
        build = c.get(f"/api/projects/{pid}/artifacts/poc_build").json()
        with urllib.request.urlopen(build["preview_url"], timeout=10) as resp:          # 匯入後預覽可開
            assert resp.status == 200 and b"<html" in resp.read(2000).lower()
        rep = c.get(f"/api/projects/{pid}/artifacts/acceptance_report").json()
        shot = next(x["evidence_screenshot"] for x in rep["results"] if x.get("evidence_screenshot"))
        assert c.get(shot).content[:4] == b"\x89PNG"                                       # 截圖路由可服務
        assert any(e["type"] == "delivered" for e in db.events_after(pid, 0))

        # 回放模式：寫入全擋、撤回預覽寫明原因
        mvp = [x for x in c.get(f"/api/projects/{pid}/checkpoints").json() if x["kind"] == "select_mvp"][0]
        os.environ["IDEA2POC_MODE"] = "replay"
        assert c.get("/api/health").json()["mode"] == "replay"
        assert c.post(f"/api/projects/{pid}/checkpoints/{mvp['id']}/reopen", json={"acknowledge_cost": True}).status_code == 403
        assert "回放模式" in c.get(f"/api/projects/{pid}/checkpoints/{mvp['id']}/reopen-preview").json()["blocked_reason"]

        # live：撤回一次，重新決定，再走到 delivered
        os.environ["IDEA2POC_MODE"] = "live"
        pv = c.get(f"/api/projects/{pid}/checkpoints/{mvp['id']}/reopen-preview").json()
        assert not pv["blocked_reason"] and pv["rerun_stages"]
        r = c.post(f"/api/projects/{pid}/checkpoints/{mvp['id']}/reopen?wait=true", json={"acknowledge_cost": True, "reason": "demo"})
        assert r.status_code < 300, r.text
        s = r.json()
        assert s["status"] == "waiting" and s["pending_checkpoint"]["kind"] == "select_mvp" and s["stale_artifacts"]
        s = demo_record.drive(c, pid, say=lambda m: None)
        assert s["status"] == "delivered" and not s["stale_artifacts"], s
        assert c.get(f"/api/projects/{pid}/artifacts/poc_build").json()["version"] >= 2
