"""真 Agent 整合測試（slow）：#0、#1 研究、#2、#3（真的 vite build）、#1 驗收（真的 Playwright 截圖），
LLM_MOCK=1，透過 API 從建立專案跑到 delivered。

內層測試在 tests/real_agents_e2e.py，這裡用子程序執行它：POC_VERSIONS_DIR／POC_PREVIEW_PORT 等在 import 時讀取，
子程序可避免污染其他測試與 Dev B 的 versions/、已在跑的 :4173 預覽伺服器。
執行：cd backend && uv run python -m pytest -m slow -q -s
需要：node、poc-runtime/.deps、Playwright chromium（缺少時 skip）。
"""
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.slow


@pytest.mark.skipif(not shutil.which("node") or not (REPO / "poc-runtime" / ".deps").exists(),
                    reason="needs node + poc-runtime/.deps (Dev B's build environment)")
@pytest.mark.parametrize("name", ["real_agents_e2e.py", "real_agents_reject_loop_e2e.py", "real_agents_demo_bundle_e2e.py",
                                  "real_agents_reject_once_e2e.py", "real_agents_triage_e2e.py", "real_agents_deliverable_e2e.py"])
def test_real_agents_e2e_in_subprocess(name):
    """real_agents_e2e：4 隻真 Agent 跑到 delivered；reject_loop：驗收退回（dev／uiux）與 3 輪升級給使用者。"""
    inner = Path(__file__).with_name(name)
    r = subprocess.run([sys.executable, "-m", "pytest", "-q", "-s", "-p", "no:cacheprovider", "-o", "addopts=",
                        str(inner)], cwd=REPO / "backend", capture_output=True, text=True, timeout=1500,
                       env={**__import__("os").environ, "PYTHONPATH": str(REPO), "IDEA2POC_PAIN_GATE": "0"})
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
