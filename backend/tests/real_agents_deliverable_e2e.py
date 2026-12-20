"""（內層測試，由 test_real_agents.py 在子程序執行）真 Agent＋LLM_MOCK 跑完專案 → 下載成果包 → 解壓 → 照 README 開 POC。"""
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

import pytest

def _free_port() -> int:
    """每次挑一個空的預覽埠：固定埠會跟其他 session／其他測試同時跑時互相佔用（對方的 server 回 404、結束後連不上）。"""
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_TMP = Path(tempfile.mkdtemp(prefix="e2e-deliv-"))
os.environ.update({
    "LLM_MOCK": "1", "IDEA2POC_AGENTS": "auto", "IDEA2POC_DB": str(_TMP / "t.db"),
    "LLM_USAGE_LOG": str(_TMP / "usage.jsonl"), "RESEARCH_CACHE_DIR": str(_TMP / "rcache"),
    "ACCEPTANCE_OUT_DIR": str(_TMP / "acceptance"), "POC_VERSIONS_DIR": str(_TMP / "versions"),
    "POC_PREVIEW_PORT": str(_free_port()),
})
for k in ("IDEA2POC_MODE", "ACCEPTANCE_STUB"):
    os.environ.pop(k, None)

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import demo_record  # noqa: E402
from backend.app.main import app  # noqa: E402

_REPO = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(
    not shutil.which("node") or not (_REPO / "poc-runtime" / ".deps").exists(),
    reason="needs node + poc-runtime/.deps (Dev B's build environment)")


def test_inner_deliverable_zip_content_and_poc_opens(tmp_path):
    with TestClient(app) as c:
        pid = c.post("/api/projects", json={"idea": demo_record.topic_idea("textbook"),
                                            "options": {"fake_rejections": 0}}).json()["id"]
        s = demo_record.drive(c, pid, say=lambda m: None)
        assert s["status"] == "delivered", s["error"]
        r = c.get(f"/api/projects/{pid}/deliverable.zip")
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        assert f"idea2poc_{pid}_poc-v" in r.headers["content-disposition"]
        t0 = time.time()
        r = c.get(f"/api/projects/{pid}/deliverable.zip")
        print(f"\n[deliverable] {len(r.content) / 1024:.0f} KB，產生耗時 {time.time() - t0:.2f}s")
        zp = tmp_path / "d.zip"
        zp.write_bytes(r.content)

    z = zipfile.ZipFile(zp)
    names = z.namelist()
    for i in z.infolist():
        if not i.filename.endswith("/") and "/assets/" not in i.filename and "/src/" not in i.filename:
            print("  ", i.filename.split("/", 1)[1], f"({i.file_size}B)")
    top = f"idea2poc_{pid}/"
    assert all(n.startswith(top) for n in names)
    rel = {n[len(top):] for n in names}
    for must in ("README.md", "需求書.md", "研究報告.md", "驗收報告.md", "設計規格.json", "poc/dist/index.html", "poc/package.json"):
        assert must in rel, sorted(rel)[:30]
    assert any(n.startswith("screenshots/") and n.endswith(".png") for n in rel)
    # 不含敏感／內部檔案
    bad = [n for n in rel if re.search(r"(^|/)(\.env|node_modules)|\.(db|sqlite|log|pem|key)$|llm_usage|poc_meta|\.langgraph", n)]
    assert not bad, bad
    assert "node_modules" not in "".join(rel)
    # 驗收報告的截圖連結都指到存在的檔案
    acc = z.read(top + "驗收報告.md").decode()
    links = re.findall(r"\]\(screenshots/([^)]+)\)", acc)
    assert links and all(f"screenshots/{n}" in rel for n in links)
    # 檔名（含中文）UTF-8 旗標：zip 內的名稱可還原，且 flag bit 11 有設
    assert any(i.flag_bits & 0x800 for i in z.infolist() if not i.filename.isascii())

    # 解壓後照 README 的方式開 POC：python3 -m http.server 於 poc/dist
    out = tmp_path / "x"
    z.extractall(out)
    readme = (out / f"idea2poc_{pid}" / "README.md").read_text(encoding="utf-8")
    assert "python3 -m http.server" in readme and "poc/dist" in readme
    dist = out / f"idea2poc_{pid}" / "poc" / "dist"
    with socket.socket() as sk:
        sk.bind(("127.0.0.1", 0)); port = sk.getsockname()[1]
    srv = subprocess.Popen([sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"], cwd=dist,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(1.2)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(); pg = b.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("requestfailed", lambda q: errs.append("failed " + q.url))
            pg.goto(f"http://127.0.0.1:{port}/"); pg.wait_for_selector("#root *", timeout=15000)
            assert len(pg.locator("#root").inner_text().strip()) > 10
            assert not errs, errs
            b.close()
    finally:
        srv.terminate(); srv.wait(timeout=10)
