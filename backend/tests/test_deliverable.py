import io
import re
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend.app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "versions"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "evidence"))


def _delivered(c):
    s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()
    pid = s["id"]
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    for body in ({"option_ids": ["approve"]}, {"option_ids": ["mvp-1"]}, None, {"option_ids": ["accept"]}):
        body = body or {"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]}
        s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
    assert s["status"] == "delivered"
    return pid


def _poc(tmp_path, pid, extra=None):
    root = tmp_path / "versions" / pid / "v1"
    (root / "dist" / "assets").mkdir(parents=True)
    (root / "src").mkdir()
    (root / "node_modules" / "x").mkdir(parents=True)
    files = {"dist/index.html": "<html></html>", "dist/assets/a.js": "console.log(1)", "src/main.jsx": "x", "package.json": "{}",
             "node_modules/x/i.js": "no", "poc_meta.json": "{}", ".env": "GEMINI_API_KEY=abc", "app.db": "db", "debug.log": "log"}
    files.update(extra or {})
    for rel, txt in files.items():
        (root / rel).write_text(txt)


def test_unknown_project_404_and_no_poc_409():
    with TestClient(app) as c:
        assert c.get("/api/projects/nope/deliverable.zip").status_code == 404
        s = c.post("/api/projects?wait=true", json={"idea": "x"}).json()
        r = c.get(f"/api/projects/{s['id']}/deliverable.zip")
        assert r.status_code == 409 and "還沒有 POC" in r.json()["detail"]


def test_zip_content_and_no_sensitive_files(tmp_path):
    with TestClient(app) as c:
        pid = _delivered(c)
        _poc(tmp_path, pid)
        r = c.get(f"/api/projects/{pid}/deliverable.zip")
        assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
        assert f"filename*=UTF-8''idea2poc_{pid}_poc-v1.zip" in r.headers["content-disposition"]
        rc = c.get(f"/api/projects/{pid}/deliverable.zip", headers={"Origin": "http://127.0.0.1:5173"})
        assert "content-disposition" in rc.headers["access-control-expose-headers"].lower()   # 跨來源前端才讀得到檔名
        z = zipfile.ZipFile(io.BytesIO(r.content))
        top = f"idea2poc_{pid}/"
        rel = {n[len(top):] for n in z.namelist()}
        assert {"README.md", "需求書.md", "研究報告.md", "驗收報告.md", "設計規格.json",
                "poc/dist/index.html", "poc/dist/assets/a.js", "poc/src/main.jsx", "poc/package.json"} <= rel
        assert not [n for n in rel if re.search(r"node_modules|\.env|\.db$|\.log$|poc_meta|llm_usage|langgraph", n)], rel
        assert any(i.flag_bits & 0x800 for i in z.infolist() if not i.filename.isascii())      # 中文檔名有 UTF-8 旗標
        readme = z.read(top + "README.md").decode()
        assert "python3 -m http.server" in readme and "POC 版本：v1" in readme and "驗收：" in readme
        assert "# 需求書" in z.read(top + "需求書.md").decode() and "驗收條件" in z.read(top + "需求書.md").decode()
        assert "競品" in z.read(top + "研究報告.md").decode()
        assert "驗收報告" in z.read(top + "驗收報告.md").decode()
        blob = b"".join(z.read(n) for n in z.namelist())
        assert b"GEMINI_API_KEY" not in blob and b"cost_usd" not in blob


def test_secret_in_poc_is_refused_without_echoing_it(tmp_path):
    secret = "AIza" + "x" * 35
    with TestClient(app) as c:
        pid = _delivered(c)
        _poc(tmp_path, pid, {"src/leak.js": f"const k='{secret}'"})
        r = c.get(f"/api/projects/{pid}/deliverable.zip")
        assert r.status_code == 409 and "疑似金鑰" in r.json()["detail"] and secret not in r.text


def test_download_allowed_in_replay_mode_and_before_delivery(tmp_path, monkeypatch):
    with TestClient(app) as c:
        pid = _delivered(c)
        _poc(tmp_path, pid)
        monkeypatch.setenv("IDEA2POC_MODE", "replay")
        assert c.get(f"/api/projects/{pid}/deliverable.zip").status_code == 200           # 只讀，回放模式可下載
    monkeypatch.delenv("IDEA2POC_MODE")
    with TestClient(app) as c:                                                            # 有 POC 但還沒交付（停在試用）也可下載
        s = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()
        pid = s["id"]
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
        for body in ({"option_ids": ["approve"]}, {"option_ids": ["mvp-1"]}, None):
            body = body or {"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]}
            s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
        assert s["pending_checkpoint"]["kind"] == "trial"
        _poc(tmp_path, pid)
        assert c.get(f"/api/projects/{pid}/deliverable.zip").status_code == 200


def test_missing_poc_files_409(tmp_path):
    with TestClient(app) as c:
        pid = _delivered(c)
        r = c.get(f"/api/projects/{pid}/deliverable.zip")
        assert r.status_code == 409 and "找不到 POC 檔案" in r.json()["detail"]
