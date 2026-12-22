"""使用者貼上的截圖：/api/poc/fill 的 image（不落地）與問答 /messages、決定的 images（存專案資料夾、打包預設不帶）。AI 端一律假的。"""
import base64
import io
import json
import logging
import sys
import types
import zipfile

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.app import bundle, db, images, poc_fill, registry
from backend.app.main import app

PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 100
JPG = b"\xff\xd8\xff\xe0" + b"y" * 100
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"z" * 50


def url(raw=PNG, mime="image/png"):
    return f"data:{mime};base64," + base64.b64encode(raw).decode()


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "acc"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "att"))


# ---------------------------------------------------------------- 驗證
def test_parse_accepts_three_formats_and_rejects_the_rest():
    assert images.parse_data_url(url(JPG, "image/jpeg")) == ("image/jpeg", JPG)
    assert images.parse_data_url(url(WEBP, "image/webp"))[0] == "image/webp"
    for bad, code in [("data:image/gif;base64,AAAA", 422), ("data:text/html;base64,AAAA", 422), ("hello", 422),
                      (url(b"not a png"), 422), (url(PNG, "image/jpeg"), 422), ("data:image/png;base64,@@@@", 422)]:
        with pytest.raises(images.ImageError) as e:
            images.parse_data_url(bad)
        assert e.value.status == code and e.value.msg


def test_size_limit_is_decoded_bytes():
    ok = b"\x89PNG\r\n\x1a\n" + b"a" * (images.MAX_BYTES - 8)
    assert len(images.parse_data_url(url(ok))[1]) == images.MAX_BYTES
    with pytest.raises(images.ImageError) as e:
        images.parse_data_url(url(ok + b"a"))
    assert e.value.status == 413 and "1.5 MB" in e.value.msg


# ---------------------------------------------------------------- POST /api/poc/fill
@pytest.fixture
def fillc(monkeypatch):
    monkeypatch.delenv("LLM_MOCK", raising=False)
    monkeypatch.delenv("IDEA2POC_POC_FILL_CAP", raising=False)
    monkeypatch.setattr(poc_fill, "_lite_left", lambda: 500)
    db.init_db()
    seen = []
    mod = types.ModuleType("backend.agents.common.poc_fill")

    def fake(text, fields, today, lang, page=None, **kw):
        seen.append({"text": text, "kw": kw})
        return {"values": {"name": "從圖讀到"}, "heard": "h"}
    mod.fill_fields = fake
    monkeypatch.setitem(sys.modules, "backend.agents.common.poc_fill", mod)
    a = FastAPI()
    a.include_router(poc_fill.router)
    return TestClient(a), seen


FIELDS = [{"id": "name", "label": "藥名", "type": "text", "required": True}]


def test_fill_with_image_passes_bytes_to_ai_and_counts_against_cap(fillc, monkeypatch):
    c, seen = fillc
    r = c.post("/api/poc/fill", json={"text": "", "fields": FIELDS, "image": url()}).json()      # 只有圖、沒有字也可以
    assert r["source"] == "ai" and r["values"] == {"name": "從圖讀到"}
    assert seen[0]["kw"] == {"image": ("image/png", PNG)} and poc_fill.used_today() == 1
    c.post("/api/poc/fill", json={"text": "哈囉", "fields": FIELDS})                              # 沒圖：呼叫方式跟以前一樣，不多傳 image
    assert seen[1]["kw"] == {}
    monkeypatch.setenv("IDEA2POC_POC_FILL_CAP", "2")
    r = c.post("/api/poc/fill", json={"text": "x", "fields": FIELDS, "image": url()}).json()
    assert r["source"] == "off" and poc_fill.used_today() == 2 and len(seen) == 2             # 每日上限照算


def test_fill_image_when_ai_cannot_read_images_yet_returns_off_not_500(fillc):
    c, seen = fillc
    sys.modules["backend.agents.common.poc_fill"].fill_fields = lambda text, fields, today, lang, page=None: {"values": {"name": "x"}}
    r = c.post("/api/poc/fill", json={"text": "x", "fields": FIELDS, "image": url()})
    assert r.status_code == 200 and r.json()["source"] == "off" and r.json()["reason"] == "這次沒辦法看圖（AI 讀圖還沒接上）"
    assert poc_fill.used_today() == 0
    assert c.post("/api/poc/fill", json={"text": "x", "fields": FIELDS}).json()["source"] == "ai"      # 沒圖照常


def test_fill_rejects_bad_images_without_taking_a_slot(fillc):
    c, seen = fillc
    big = url(b"\x89PNG\r\n\x1a\n" + b"a" * images.MAX_BYTES)
    r = c.post("/api/poc/fill", json={"text": "x", "fields": FIELDS, "image": big})
    assert r.status_code == 413 and "1.5 MB" in r.json()["detail"]
    r = c.post("/api/poc/fill", json={"text": "x", "fields": FIELDS, "image": "data:image/gif;base64,AAAA"})
    assert r.status_code == 422
    assert seen == [] and poc_fill.used_today() == 0


def test_fill_image_not_logged_not_stored_and_usage_marks_image(fillc, caplog, tmp_path):
    c, seen = fillc
    from backend.app import usage
    def fake(text, fields, today, lang, page=None, **kw):
        usage.record_usage("gemini/gemini-3.5-flash-lite", 1, 1)
        return {"values": {"name": "x"}}
    sys.modules["backend.agents.common.poc_fill"].fill_fields = fake
    pid = db.create_project("t", "t", {})["id"]
    with caplog.at_level(logging.DEBUG):
        c.post("/api/poc/fill", json={"text": "x", "fields": FIELDS, "image": url(), "project_id": pid})
    assert base64.b64encode(PNG).decode() not in caplog.text
    with db.conn() as cc:
        rows = [dict(r) for r in cc.execute("SELECT agent FROM llm_usage WHERE project_id=?", (pid,))]
    assert rows == [{"agent": "poc_fill_img"}]
    assert not (tmp_path / "att").exists()                                                      # 不落地
    assert base64.b64encode(PNG) not in open(db.db_path(), "rb").read()


# ---------------------------------------------------------------- 問答
def _first_waiting(c):
    pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
    return pid


def test_message_images_saved_in_project_folder_and_state_has_only_refs(tmp_path, monkeypatch):
    seen = []
    orig = registry.FAKES["pm_clarify"]

    def spy(state):
        seen.append([m for m in state.get("messages", []) if m.get("role") == "user"][-1])
        return orig(state)
    monkeypatch.setitem(registry.FAKES, "pm_clarify", spy)
    with TestClient(app) as c:
        pid = _first_waiting(c)
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "看這張", "images": [url(), url(JPG, "image/jpeg")]}).json()
        um = [m for m in c.get(f"/api/projects/{pid}/messages").json() if m["role"] == "user"][-1]
        imgs = um["meta"]["images"]
        assert len(imgs) == 2 and {i["mime"] for i in imgs} == {"image/png", "image/jpeg"} and all(set(i) == {"name", "mime", "bytes", "url"} for i in imgs)
        r = c.get(imgs[0]["url"])
        assert r.status_code == 200 and r.content == PNG
        assert (tmp_path / "att" / pid / imgs[0]["name"]).read_bytes() == PNG
        assert "data:image" not in json.dumps(um)                                              # DB 裡沒有圖片位元組
        assert c.get(f"/api/projects/{pid}/attachments/..%2Fevil").status_code == 404
    assert seen[-1]["images"] == imgs and images.load(pid, imgs[0]["name"]) == ("image/png", PNG)


def test_bad_images_on_messages_do_not_consume_the_waiting_state(tmp_path):
    with TestClient(app) as c:
        pid = _first_waiting(c)
        for bad, code in [([url()] * 4, 422), (["data:image/gif;base64,AAAA"], 422),
                          ([url(b"\x89PNG\r\n\x1a\n" + b"a" * images.MAX_BYTES)], 413)]:
            r = c.post(f"/api/projects/{pid}/messages", json={"content": "x", "images": bad})
            assert r.status_code == code and r.json()["detail"]
        assert c.get(f"/api/projects/{pid}").json()["status"] == "waiting"                      # 還在等，可以重送
        assert not (tmp_path / "att").exists()
        assert c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "ok"}).status_code == 202


def test_decision_images_and_bundle_defaults_to_excluding_them(tmp_path):
    with TestClient(app) as c:
        pid = _first_waiting(c)
        for t in ("a", "b"):
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t, "images": [url()] if t == "a" else None}).json()
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "confirm_brief"
        s = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true",
                   json={"option_ids": ["revise"], "text": "改一下", "images": [url(JPG, "image/jpeg")]}).json()
        msgs = [m for m in c.get(f"/api/projects/{pid}/messages").json() if (m.get("meta") or {}).get("images")]
        assert len(msgs) == 2 and msgs[1]["meta"]["checkpoint_id"] == cp["id"]
        cpd = c.get(f"/api/projects/{pid}/full").json()["checkpoints"]
        assert all("images" not in json.dumps(x.get("user_decision") or x.get("decision") or {}) for x in cpd)   # 決定本身不存圖
        # 打包：預設不帶
        z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/projects/{pid}/export").content))
        man = json.loads(z.read("manifest.json"))
        assert man["attachments"] == "excluded" and man["attachment_count"] == 0 and not [n for n in z.namelist() if n.startswith("attachments/")]
        rows = [json.loads(x) for x in z.read("db/messages.jsonl").decode().splitlines()]
        im = [i for r in rows for i in (json.loads(r["meta"]).get("images") or [])]
        assert im and all(i["omitted"] is True and "url" not in i for i in im)
        # 明說才帶
        z2 = zipfile.ZipFile(io.BytesIO(c.get(f"/api/projects/{pid}/export?with_attachments=true").content))
        man2 = json.loads(z2.read("manifest.json"))
        assert man2["attachments"] == "included" and man2["attachment_count"] == 2
        data = z2.fp.getvalue()
        bundle.delete_project(pid)
        assert not (tmp_path / "att" / pid).exists()
        res = bundle.import_bundle(data)
        assert res["status"] == "imported" and len(list((tmp_path / "att" / pid).iterdir())) == 2


# ---------------------------------------------------------------- POST /api/projects 的 images
def test_create_project_with_images_attaches_them_to_first_message(tmp_path, monkeypatch):
    seen = []
    orig = registry.FAKES["pm_clarify"]

    def spy(state):
        seen.append(state["messages"][0])
        return orig(state)
    monkeypatch.setitem(registry.FAKES, "pm_clarify", spy)
    with TestClient(app) as c:
        r = c.post("/api/projects?wait=true", json={"idea": "我想做記帳", "options": {"fake_rejections": 0}, "images": [url(), url(JPG, "image/jpeg")]})
        assert r.status_code == 201
        pid = r.json()["id"]
        first = c.get(f"/api/projects/{pid}/messages").json()[0]
        imgs = first["meta"]["images"]
        assert first["role"] == "user" and first["content"] == "我想做記帳" and len(imgs) == 2
        assert c.get(imgs[0]["url"]).content == PNG and (tmp_path / "att" / pid / imgs[0]["name"]).exists()
        assert "data:image" not in json.dumps(first)
    assert seen[0]["images"] == imgs and images.load(pid, imgs[0]["name"]) == ("image/png", PNG)


def test_create_project_without_images_is_unchanged(tmp_path):
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
        first = c.get(f"/api/projects/{pid}/messages").json()[0]
        assert not first["meta"] and not (tmp_path / "att").exists()


def test_create_project_bad_images_leave_no_project(tmp_path):
    big = url(b"\x89PNG\r\n\x1a\n" + b"a" * images.MAX_BYTES)
    with TestClient(app) as c:
        for bad, code in [([big], 413), (["data:image/gif;base64,AAAA"], 422), ([url()] * 4, 422), ([url(b"nope")], 422)]:
            r = c.post("/api/projects", json={"idea": "x", "images": bad})
            assert r.status_code == code and r.json()["detail"]
        assert c.get("/api/projects").json() == [] and not (tmp_path / "att").exists()
