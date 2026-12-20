"""（內層測試，由 test_real_agents.py 在子程序執行）live 模式＋REJECT_ONCE（ACCEPTANCE_STUB）：
第 1 輪驗收 AC-2 退回 → 修正 → 通過 → 交付 → 撤回 MVP 把關 → 重新交付；整個專案「退回只有 1 次」。
（REJECT_ONCE 只對「第一次試用把關之前」的驗收生效；撤回重做後 acceptance_first_run=False，stub 不得再生效。）"""
import json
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


_TMP = Path(tempfile.mkdtemp(prefix="e2e-rejectonce-"))
os.environ.update({
    "LLM_MOCK": "1", "IDEA2POC_AGENTS": "auto", "IDEA2POC_DB": str(_TMP / "t.db"),
    "LLM_USAGE_LOG": str(_TMP / "usage.jsonl"), "RESEARCH_CACHE_DIR": str(_TMP / "rcache"),
    "ACCEPTANCE_OUT_DIR": str(_TMP / "acceptance"), "POC_VERSIONS_DIR": str(_TMP / "versions"),
    "POC_PREVIEW_PORT": str(_free_port()),
    # 與 demo_up.sh 的 REJECT_ONCE=AC-2 產生的值相同
    "ACCEPTANCE_STUB": json.dumps({"default": "pass", "fail": {"AC-2": {"owner": "dev", "rounds": [1]}}}),
})
os.environ.pop("IDEA2POC_MODE", None)

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import demo_record  # noqa: E402
from backend.app.main import app  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (_REPO / "poc-runtime" / ".deps").exists(),
    reason="needs node + poc-runtime/.deps (Dev B's build environment)")


def _reports(c, pid):
    out = []
    for a in c.get(f"/api/projects/{pid}/artifacts").json():
        if a["type"] == "acceptance_report":
            out.append(c.get(f"/api/projects/{pid}/artifacts/acceptance_report?version={a['version']}").json())
    return out


def test_inner_reject_once_then_reopen_has_only_one_rejection():
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"idea": demo_record.topic_idea("textbook"),
                                            "options": {"fake_rejections": 0}}).json()["id"]
        s = demo_record.drive(c, pid, say=lambda m: None)
        assert s["status"] == "delivered", s["error"]
        reps = _reports(c, pid)
        assert [r["verdict"] for r in reps] == ["fail", "pass"], [(r["round"], r["verdict"]) for r in reps]
        assert next(x for x in reps[0]["results"] if x["criterion_id"] == "AC-2")["status"] == "fail"

        mvp = [x for x in c.get(f"/api/projects/{pid}/checkpoints").json() if x["kind"] == "select_mvp"][0]
        r = c.post(f"/api/projects/{pid}/checkpoints/{mvp['id']}/reopen?wait=true", json={"acknowledge_cost": True})
        assert r.status_code < 300, r.text
        s = demo_record.drive(c, pid, say=lambda m: None)
        assert s["status"] == "delivered", s["error"]
        reps = _reports(c, pid)
        assert sum(r["verdict"] == "fail" for r in reps) == 1, [(r["round"], r["verdict"]) for r in reps]   # 只退回 1 次
        # 撤回後的驗收走真實判讀（stub 不再生效）：mock 下可能是 pass 或 unknown，但不會是被指定的 fail
        assert reps[-1]["verdict"] in ("pass", "unknown")
        assert len(reps) >= 3 and reps[-1]["poc_version"] >= 2
