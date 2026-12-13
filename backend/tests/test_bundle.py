import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from backend.app import bundle, db
from backend.app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "a.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "versions"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "acc"))
    monkeypatch.delenv("IDEA2POC_MODE", raising=False)


def _delivered(c):
    pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
    s = c.get(f"/api/projects/{pid}").json()
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    for body in ({"option_ids": ["approve"]}, {"option_ids": ["mvp-1"]}, {"option_ids": ["*"]}, {"option_ids": ["accept"]}):
        if body["option_ids"] == ["*"]:
            body = {"option_ids": [s["pending_checkpoint"]["options"][0]["id"]]}
        s = c.post(f"/api/projects/{pid}/checkpoints/{s['pending_checkpoint']['id']}/decision?wait=true", json=body).json()
    assert s["status"] == "delivered"
    return pid


def _seed_files(tmp_path, pid):
    (tmp_path / "versions" / pid / "v1" / "dist").mkdir(parents=True)
    (tmp_path / "versions" / pid / "v1" / "dist" / "index.html").write_text("<html>poc</html>")
    (tmp_path / "versions" / pid / "v1" / "node_modules" / "x").mkdir(parents=True)
    (tmp_path / "versions" / pid / "v1" / "node_modules" / "x" / "big.js").write_text("nope")
    (tmp_path / "acc" / pid / "v1" / "AC-1").mkdir(parents=True)
    (tmp_path / "acc" / pid / "v1" / "AC-1" / "s.png").write_bytes(b"\x89PNG-fake")


def test_roundtrip_export_import_clean_db(monkeypatch, tmp_path):
    with TestClient(app) as c:
        pid = _delivered(c)
        _seed_files(tmp_path, pid)
        db.add_usage(pid, "pm", "m", 5, 6, 0.01, error="sk-should-not-leak-in-error-text-xxxxxxxx")
        z = c.get(f"/api/projects/{pid}/export")
        assert z.status_code == 200
        names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
        assert "manifest.json" in names and "poc/v1/dist/index.html" in names and "evidence/v1/AC-1/s.png" in names
        assert not any("node_modules" in n for n in names)
        orig_arts = c.get(f"/api/projects/{pid}/artifacts").json()
        orig_cps = c.get(f"/api/projects/{pid}/checkpoints").json()
    # 乾淨 DB／目錄
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "b.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "versions2"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "acc2"))
    with TestClient(app) as c:
        assert c.get(f"/api/projects/{pid}").status_code == 404
        r = c.post("/api/projects/import", content=z.content, headers={"content-type": "application/zip"})
        assert r.status_code == 201 and r.json()["status"] == "imported" and r.json()["graph"] is True
        assert c.post("/api/projects/import", content=z.content).json()["status"] == "skipped"
        s = c.get(f"/api/projects/{pid}").json()
        assert s["status"] == "delivered" and all(x["status"] == "done" for x in s["stages"])
        assert c.get(f"/api/projects/{pid}/artifacts").json() == orig_arts
        assert [x["id"] for x in c.get(f"/api/projects/{pid}/checkpoints").json()] == [x["id"] for x in orig_cps]
        assert (tmp_path / "versions2" / pid / "v1" / "dist" / "index.html").read_text() == "<html>poc</html>"
        assert c.get(f"/api/projects/{pid}/evidence/v1/AC-1/s.png").content == b"\x89PNG-fake"
        assert "usage" and c.get(f"/api/projects/{pid}/usage").json()["calls"][0]["error"] == ""
        assert any(e["type"] == "delivered" for e in db.events_after(pid, 0))
        # LangGraph 快照也在 → 撤回可用
        cp = [x for x in c.get(f"/api/projects/{pid}/checkpoints").json() if x["kind"] == "select_mvp"][0]
        r = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/reopen?wait=true", json={"acknowledge_cost": True})
        assert r.status_code < 300 and r.json()["pending_checkpoint"]["kind"] == "select_mvp", r.text
        # new-id：改寫 id，不帶快照
        r = c.post("/api/projects/import?new_id=true", content=z.content).json()
        assert r["project_id"] != pid and r["graph"] is False
        assert c.get(f"/api/projects/{r['project_id']}/artifacts/idea_brief").json()["project_id"] == r["project_id"]


def _zip(members: dict, manifest=None, symlink=None, compress=False) -> bytes:
    import hashlib
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED if compress else zipfile.ZIP_STORED) as z:
        man = manifest or {"format": bundle.FORMAT, "format_version": 1, "schema_version": "0.1.0", "project_id": "prj_evil",
                           "title": "t", "files": {k: hashlib.sha256(v).hexdigest() for k, v in members.items()}}
        z.writestr("manifest.json", json.dumps(man))
        for k, v in members.items():
            z.writestr(k, v)
        if symlink:
            zi = zipfile.ZipInfo(symlink)
            zi.external_attr = (0o120777 << 16)
            z.writestr(zi, "/etc/passwd")
    return buf.getvalue()


@pytest.mark.parametrize("label", ["slip", "abs", "symlink", "hash", "extra", "toobig", "notzip", "badformat", "badid"])
def test_malicious_bundles_rejected(label, monkeypatch):
    import hashlib
    good = {"db/project.json": b"{}"}
    if label == "slip":
        data = _zip({"../../evil.txt": b"x"})
    elif label == "abs":
        data = _zip({"/etc/evil.txt": b"x"})
    elif label == "symlink":
        data = _zip(good, symlink="poc/link")
    elif label == "hash":
        man = {"format": bundle.FORMAT, "format_version": 1, "schema_version": "0.1.0", "project_id": "p1",
               "files": {"db/project.json": "0" * 64}}
        data = _zip(good, manifest=man)
    elif label == "extra":
        man = {"format": bundle.FORMAT, "format_version": 1, "schema_version": "0.1.0", "project_id": "p1", "files": {}}
        data = _zip(good, manifest=man)
    elif label == "toobig":
        monkeypatch.setattr(bundle, "MAX_UNPACKED_BYTES", 3000)
        data = _zip({"poc/a": b"x" * 200000}, compress=True)   # zip bomb：壓縮後很小、解壓後超量
    elif label == "notzip":
        data = b"hello"
    elif label == "badformat":
        data = _zip(good, manifest={"format": "other", "format_version": 1, "files": {}})
    else:
        man = {"format": bundle.FORMAT, "format_version": 1, "schema_version": "0.1.0", "project_id": "../x",
               "files": {k: hashlib.sha256(v).hexdigest() for k, v in good.items()}}
        data = _zip(good, manifest=man)
    with TestClient(app) as c:
        r = c.post("/api/projects/import", content=data)
        assert r.status_code == 422, (label, r.text)
        assert db.list_projects() == []


def test_export_refuses_when_secret_found(tmp_path):
    with TestClient(app) as c:
        pid = _delivered(c)
        (tmp_path / "versions" / pid / "v1").mkdir(parents=True)
        (tmp_path / "versions" / pid / "v1" / "config.js").write_text('const k = "sk-ant-abcdefghijklmnopqrstuvwxyz123456"')
        r = c.get(f"/api/projects/{pid}/export")
        assert r.status_code == 409 and "金鑰" in r.json()["detail"]


def test_replay_mode_blocks_writes_and_preview(monkeypatch):
    with TestClient(app) as c:
        pid = _delivered(c)
        cp = [x for x in c.get(f"/api/projects/{pid}/checkpoints").json() if x["kind"] == "select_mvp"][0]
        monkeypatch.setenv("IDEA2POC_MODE", "replay")
        assert c.get("/api/health").json()["mode"] == "replay"
        for r in (c.post("/api/projects", json={"idea": "x"}),
                  c.post(f"/api/projects/{pid}/messages", json={"content": "x"}),
                  c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision", json={"option_ids": ["a"]}),
                  c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/reopen", json={"acknowledge_cost": True}),
                  c.post(f"/api/projects/{pid}/retry")):
            assert r.status_code == 403 and r.json()["detail"]["code"] == "replay_mode" and "回放模式" in r.json()["detail"]["message"]
        pv = c.get(f"/api/projects/{pid}/checkpoints/{cp['id']}/reopen-preview").json()
        assert "回放模式" in pv["blocked_reason"]
        assert c.get(f"/api/projects/{pid}").status_code == 200            # 讀取照常
