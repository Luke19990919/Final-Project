"""（內層測試，由 test_real_agents.py 在子程序執行）真 Agent＋LLM_MOCK：試用回饋分流（真的 pm.triage／pm.mvp／#2／#3／驗收）。
fix：不重選 MVP／風格，走 triage→(revise)→build|fix→verify→再回試用；new_feature：回到選 MVP，且選項標題逐字引用原話。"""
import os
import shutil
import tempfile
import time
from pathlib import Path

import pytest

def _free_port() -> int:
    """每次挑一個空的預覽埠：固定埠會跟其他 session／其他測試同時跑時互相佔用。"""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_TMP = Path(tempfile.mkdtemp(prefix="e2e-triage-"))
os.environ.update({
    "LLM_MOCK": "1", "IDEA2POC_AGENTS": "auto", "IDEA2POC_DB": str(_TMP / "t.db"),
    "LLM_USAGE_LOG": str(_TMP / "usage.jsonl"), "RESEARCH_CACHE_DIR": str(_TMP / "rcache"),
    "ACCEPTANCE_OUT_DIR": str(_TMP / "acceptance"), "POC_VERSIONS_DIR": str(_TMP / "versions"),
    "POC_PREVIEW_PORT": str(_free_port()),
})
for k in ("IDEA2POC_MODE", "ACCEPTANCE_STUB"):
    os.environ.pop(k, None)

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import db, demo_record  # noqa: E402
from backend.app.agent_interface import AgentFn  # noqa: E402,F401
from backend.app.main import app  # noqa: E402
from backend.app.registry import get_agent  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (_REPO / "poc-runtime" / ".deps").exists(),
    reason="needs node + poc-runtime/.deps (Dev B's build environment)")


def _to_trial(c):
    """跑到第一次試用把關就停（demo_record.drive 會自動接受試用，所以自己走）。"""
    pid = c.post("/api/projects", json={"idea": demo_record.topic_idea("textbook"),
                                        "options": {"fake_rejections": 0}}).json()["id"]
    t0 = time.time()
    while time.time() - t0 < 600:
        s = c.get(f"/api/projects/{pid}").json()
        assert s["status"] != "failed", s["error"]
        if s["status"] == "waiting":
            if s["waiting_for"]["type"] == "message":
                msgs = c.get(f"/api/projects/{pid}/messages").json()
                qs = next((m["meta"]["questions"] for m in reversed(msgs) if (m.get("meta") or {}).get("questions")), [])
                ans = {q["id"]: ((lambda o: o["label"] if isinstance(o, dict) else o)(q["options"][0]) if q.get("options") else "都可以") for q in qs}
                c.post(f"/api/projects/{pid}/messages", json={"content": "；".join(ans.values()) or "好", "answers": ans})
            else:
                cp = s["pending_checkpoint"]
                if cp["kind"] == "trial":
                    return pid, cp
                rec = [o["id"] for o in cp["options"] if o.get("recommended")]
                ids = (["approve"] if cp["kind"] == "confirm_brief" else rec or [o["id"] for o in cp["options"]]
                       if cp["kind"] == "select_mvp" else rec[:1] or [cp["options"][0]["id"]])
                c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision", json={"option_ids": ids})
        time.sleep(0.4)
    raise TimeoutError(pid)


def _wait(c, pid, want_kinds=("trial", "select_mvp"), deadline=300):
    t0 = time.time()
    while time.time() - t0 < deadline:
        s = c.get(f"/api/projects/{pid}").json()
        assert s["status"] != "failed", s["error"]
        if s["status"] == "waiting" and s["pending_checkpoint"] and s["pending_checkpoint"]["kind"] in want_kinds:
            return s
        time.sleep(0.4)
    raise TimeoutError(pid)


def test_inner_real_triage_module_is_used():
    fn, real = get_agent("pm_triage")
    assert real and fn.__module__ == "backend.agents.pm.triage"


def test_inner_fix_path_skips_mvp_and_style():
    with TestClient(app) as c:
        pid, cp = _to_trial(c)
        kinds0, n0 = [x["kind"] for x in db.list_checkpoints(pid)], len(db.list_tasks(pid))
        v0 = c.get(f"/api/projects/{pid}/artifacts/poc_build").json()["version"]
        fb = "搜尋框的字太小，按鈕顏色跟背景分不太出來"
        c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision", json={"option_ids": ["revise"], "text": fb})
        s = _wait(c, pid, ("trial", "select_mvp"))
        assert s["pending_checkpoint"]["kind"] == "trial", s["pending_checkpoint"]["kind"]       # 回到試用，沒有重選 MVP
        labels = [t["task"] for t in db.list_tasks(pid)][n0:]
        assert labels[0] == "triage" and labels[-1] == "verify" and "pm_mvp" not in labels and "design" not in labels, labels
        assert any(x in labels for x in ("fix", "build")), labels
        assert [x["kind"] for x in db.list_checkpoints(pid)] == kinds0 + ["trial"]
        assert c.get(f"/api/projects/{pid}/artifacts/poc_build").json()["version"] > v0
        ft = db.list_tasks(pid)[n0]
        assert ft["status"] == "done"
        msgs = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json()]
        assert any("修正現有功能" in m for m in msgs)
        reps = [c.get(f"/api/projects/{pid}/artifacts/acceptance_report?version={a['version']}").json()
                for a in c.get(f"/api/projects/{pid}/artifacts").json() if a["type"] == "acceptance_report"]
        assert all(r["verdict"] != "fail" for r in reps)          # 沒有 stub、acceptance_first_run=False：不會被指定退回
        assert c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision",
                      json={"option_ids": ["accept"]}).status_code < 300
        t0 = time.time()
        while c.get(f"/api/projects/{pid}").json()["status"] != "delivered" and time.time() - t0 < 60:
            time.sleep(0.4)
        assert c.get(f"/api/projects/{pid}").json()["status"] == "delivered"


def test_inner_new_feature_path_returns_to_mvp_with_verbatim_option():
    with TestClient(app) as c:
        pid, cp = _to_trial(c)
        fb = "希望可以直接用信用卡付款買書"
        c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision", json={"option_ids": ["revise"], "text": fb})
        s = _wait(c, pid, ("trial", "select_mvp"))
        assert s["pending_checkpoint"]["kind"] == "select_mvp"
        assert any(fb in o["label"] for o in s["pending_checkpoint"]["options"]), [o["label"] for o in s["pending_checkpoint"]["options"]]
        msgs = [m["content"] for m in c.get(f"/api/projects/{pid}/messages").json()]
        new = [m for m in msgs if "我判斷這是新功能" in m]
        assert new and "撤回" not in new[-1]
