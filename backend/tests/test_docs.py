"""首頁／問答附文件（files）與網址（urls）：驗證、存檔、SSRF 防護、讀不到不編內容、打包預設不帶。網路一律假的。"""
import json
import socket

import pytest
from fastapi.testclient import TestClient

from backend.app import docs, images, registry
from backend.app.main import app


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("IDEA2POC_AGENTS", "fake")
    monkeypatch.setenv("IDEA2POC_DB", str(tmp_path / "t.db"))
    monkeypatch.setenv("POC_VERSIONS_DIR", str(tmp_path / "v"))
    monkeypatch.setenv("ACCEPTANCE_OUT_DIR", str(tmp_path / "acc"))
    monkeypatch.setenv("ATTACHMENTS_DIR", str(tmp_path / "att"))


HTML = ("<html><head><title>  同校二手書  交易 </title><style>.x{}</style><script>var secret=1</script></head>"
        "<body><h1>怎麼找書</h1><p>學生常在 FB 社團問書。</p></body></html>").encode()


def fake_get(pages):
    def _get(url, timeout=8.0):
        if url not in pages:
            raise OSError("down")
        return url, pages[url], "text/html|utf-8"
    return _get


# ---------------------------------------------------------------- files
def test_files_saved_and_state_has_refs_only(tmp_path, monkeypatch):
    seen = []
    orig = registry.FAKES["pm_clarify"]
    monkeypatch.setitem(registry.FAKES, "pm_clarify", lambda st: (seen.append(st["messages"][0]), orig(st))[1])
    with TestClient(app) as c:
        r = c.post("/api/projects?wait=true", json={"idea": "記帳", "options": {"fake_rejections": 0},
                                                   "files": [{"name": "dir/notes.md", "text": "# 訪談\n他說太麻煩"}, {"name": "a.CSV", "text": "x,y\n1,2"}]})
        assert r.status_code == 201
        pid = r.json()["id"]
        fs = c.get(f"/api/projects/{pid}/messages").json()[0]["meta"]["files"]
        assert [f["name"] for f in fs] == ["notes.md", "a.CSV"] and all(set(f) == {"id", "name", "bytes", "chars", "url"} for f in fs)
        assert c.get(fs[0]["url"]).text == "# 訪談\n他說太麻煩"
        assert "太麻煩" not in json.dumps(c.get(f"/api/projects/{pid}/messages").json()[0])      # 訊息裡沒有全文
    assert seen[0]["files"] == fs and docs.load_text(pid, fs[1]["id"]) == "x,y\n1,2" and docs.load_text(pid, "../x") is None


def test_files_validation_creates_no_project(tmp_path):
    big = "字" * (docs.MAX_FILE_BYTES // 3 + 10)            # UTF-8 每字 3 bytes
    cases = [([{"name": "a.pdf", "text": "x"}], 422), ([{"name": "a.docx", "text": "x"}], 422), ([{"name": "a.txt", "text": big}], 413),
             ([{"name": "a.txt", "text": "  "}], 422), ([{"name": "a.txt", "text": "x"}] * 4, 422)]
    with TestClient(app) as c:
        for files, code in cases:
            r = c.post("/api/projects", json={"idea": "x", "files": files})
            assert r.status_code == code and r.json()["detail"], files
        assert c.get("/api/projects").json() == [] and not (tmp_path / "att").exists()
    ok = "a" * docs.MAX_FILE_BYTES
    assert docs.parse_files([type("F", (), {"name": "a.txt", "text": ok})()])


# ---------------------------------------------------------------- urls
def test_url_fetched_title_and_text_only(monkeypatch, tmp_path):
    monkeypatch.setattr(docs, "_get", fake_get({"https://ex.test/a": HTML}))
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}, "urls": ["https://ex.test/a"]}).json()["id"]
        u = c.get(f"/api/projects/{pid}/messages").json()[0]["meta"]["urls"][0]
        assert u["ok"] and u["title"] == "同校二手書 交易" and u["chars"] > 5 and not u["truncated"] and u["reason"] == ""
        text = docs.load_text(pid, u["id"])
        assert "學生常在 FB 社團問書" in text and "secret" not in text and "var " not in text and "同校二手書 交易" in text.splitlines()[0]


def test_url_text_truncated_at_20000(monkeypatch):
    big = ("<html><title>t</title><body>" + "<p>" + "字" * 30000 + "</p></body></html>").encode()
    monkeypatch.setattr(docs, "_get", fake_get({"https://ex.test/big": big}))
    r = docs.read_url("https://ex.test/big")
    assert r["ok"] and r["truncated"] and len(r["text"]) == docs.MAX_URL_CHARS and r["chars"] == docs.MAX_URL_CHARS


def test_url_failure_is_honest_not_invented(monkeypatch):
    monkeypatch.setattr(docs, "_get", fake_get({}))
    with TestClient(app) as c:
        r = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}, "urls": ["https://down.test/x"]})
        assert r.status_code == 201                                                         # 讀不到不讓請求失敗
        u = c.get(f"/api/projects/{r.json()['id']}/messages").json()[0]["meta"]["urls"][0]
        assert u == {"url": "https://down.test/x", "ok": False, "title": "", "chars": 0, "truncated": False, "reason": "讀不到這個網址"}
    monkeypatch.setattr(docs, "_get", fake_get({"https://ex.test/e": b"<html><body><script>1</script></body></html>"}))
    assert not docs.read_url("https://ex.test/e")["ok"] and "沒有讀到文字" in docs.read_url("https://ex.test/e")["reason"]
    monkeypatch.setattr(docs, "_get", lambda *a, **k: ("u", b"\x89PNG", "image/png|"))
    assert not docs.read_url("https://ex.test/img")["ok"]


@pytest.mark.parametrize("ip", ["127.0.0.1", "10.1.2.3", "192.168.0.5", "172.16.0.1", "169.254.169.254", "0.0.0.0", "::1", "fe80::1", "fd00::1",
                                "::ffff:127.0.0.1", "224.0.0.1", "100.64.0.1"])
def test_internal_addresses_blocked_without_connecting(monkeypatch, ip):
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **k: [(0, 0, 0, "", (ip, port))])
    monkeypatch.setattr(docs, "_Pinned", lambda *a, **k: pytest.fail("不該連線"))
    r = docs.read_url("http://evil.test/")
    assert not r["ok"] and "不能讀取" in r["reason"]


def test_literal_and_localhost_urls_blocked_and_mixed_dns_blocked(monkeypatch):
    monkeypatch.setattr(docs, "_Pinned", lambda *a, **k: pytest.fail("不該連線"))
    for u in ["http://localhost/", "http://127.0.0.1:80/", "http://[::1]/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.1/", "http://0x7f.1/", "http://2130706433/"]:
        assert not docs.read_url(u)["ok"], u
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **k: [(0, 0, 0, "", ("8.8.8.8", port)), (0, 0, 0, "", ("10.0.0.1", port))])
    assert not docs.read_url("http://rebind.test/")["ok"]          # 只要有一個位址是內網就擋
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **k: [(0, 0, 0, "", ("8.8.8.8", port))])
    assert docs.resolve_public("pub.test", 80) == "8.8.8.8"
    assert docs.read_url("ftp://x.test/")["ok"] is False


def test_redirect_to_internal_is_blocked(monkeypatch):
    calls = []

    class Resp:
        status = 302
        def getheader(self, k, d=None): return "http://127.0.0.1/admin" if k == "Location" else d
        def read(self, n): return b""

    class Conn:
        def __init__(self, host, ip, port, tls, timeout): calls.append(ip)
        def request(self, *a, **k): pass
        def getresponse(self): return Resp()
        def close(self): pass
    monkeypatch.setattr(docs, "_Pinned", Conn)
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, **k: [(0, 0, 0, "", ("127.0.0.1" if host == "127.0.0.1" else "8.8.8.8", port))])
    r = docs.read_url("http://good.test/")
    assert not r["ok"] and calls == ["8.8.8.8"]                     # 第二跳（內網）沒有連


def test_bad_urls_rejected_422_before_creating_project(tmp_path):
    with TestClient(app) as c:
        for urls in (["file:///etc/passwd"], ["javascript:1"], ["notaurl"], ["https://a.test"] * 4):
            r = c.post("/api/projects", json={"idea": "x", "urls": urls})
            assert r.status_code == 422 and r.json()["detail"]
        assert c.get("/api/projects").json() == []


# ---------------------------------------------------------------- 問答、打包
def test_messages_accept_files_and_urls_and_bundle_excludes_by_default(monkeypatch, tmp_path):
    import io
    import zipfile
    monkeypatch.setattr(docs, "_get", fake_get({"https://ex.test/a": HTML}))
    with TestClient(app) as c:
        pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
        r = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "補充", "files": [{"name": "n.txt", "text": "私人內容ABC"}], "urls": ["https://ex.test/a"]})
        assert r.status_code == 202
        meta = [m for m in c.get(f"/api/projects/{pid}/messages").json() if m["role"] == "user"][-1]["meta"]
        assert meta["files"][0]["name"] == "n.txt" and meta["urls"][0]["ok"]
        bad = c.post(f"/api/projects/{pid}/messages", json={"content": "x", "files": [{"name": "a.pdf", "text": "x"}]})
        assert bad.status_code in (422, 409)
        z = zipfile.ZipFile(io.BytesIO(c.get(f"/api/projects/{pid}/export").content))
        assert not [n for n in z.namelist() if n.startswith("attachments/")] and "私人內容ABC" not in z.read("db/messages.jsonl").decode()
        rows = [json.loads(json.loads(x)["meta"]) for x in z.read("db/messages.jsonl").decode().splitlines()]
        om = [m for m in rows if m.get("files")][0]
        assert om["files"][0]["omitted"] is True and "url" not in om["files"][0] and om["urls"][0]["omitted"] is True and "attach_url" not in om["urls"][0]
        z2 = zipfile.ZipFile(io.BytesIO(c.get(f"/api/projects/{pid}/export?with_attachments=true").content))
        assert any(n.startswith("attachments/doc-") for n in z2.namelist()) and any(n.startswith("attachments/web-") for n in z2.namelist())


# ---------------------------------------------------------------- POC 下載端點
def _project_with_poc(c, tmp_path, version=1):
    pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
    return pid


def test_poc_downloads_404_without_poc(tmp_path):
    with TestClient(app) as c:
        pid = _project_with_poc(c, tmp_path)
        for path in ("poc.html", "poc-figma.svg"):
            r = c.get(f"/api/projects/{pid}/{path}")
            assert r.status_code == 404 and "還沒有產生 POC" in r.json()["detail"]
        assert c.get("/api/projects/nope/poc.html").status_code == 404


def test_poc_downloads_call_export_module_and_set_headers(tmp_path, monkeypatch):
    import sys
    import types
    from backend.app import db
    with TestClient(app) as c:
        pid = _project_with_poc(c, tmp_path)
        monkeypatch.setattr(db, "get_artifact", lambda p, t, v=None: {"version": 2} if t == "poc_build" else None)
        (tmp_path / "v" / pid / "v2").mkdir(parents=True)
        pkg = types.ModuleType("pocrt.export")
        calls = []
        pkg.build_html = lambda store, p, v: (calls.append(("html", p, v)), b"<html>ok</html>")[1]
        pkg.build_figma_svg = lambda store, p, v: (calls.append(("svg", p, v)), b"<svg/>")[1]
        from pathlib import Path
        root = str(Path(__file__).resolve().parents[2] / "poc-runtime")
        monkeypatch.syspath_prepend(root)
        import pocrt
        monkeypatch.setattr(pocrt, "export", pkg, raising=False)
        monkeypatch.setitem(sys.modules, "pocrt.export", pkg)
        r = c.get(f"/api/projects/{pid}/poc.html")
        assert r.status_code == 200 and r.content == b"<html>ok</html>" and r.headers["content-type"].startswith("text/html")
        assert 'filename="poc.html"' in r.headers["content-disposition"]
        r = c.get(f"/api/projects/{pid}/poc-figma.svg")
        assert r.content == b"<svg/>" and r.headers["content-type"] == "image/svg+xml" and 'filename="poc-figma.svg"' in r.headers["content-disposition"]
        assert calls == [("html", pid, 2), ("svg", pid, 2)]
        assert c.get(f"/api/projects/{pid}/poc.html?version=9").status_code == 404           # 沒有這一版
        pkg.build_html = lambda *a: (_ for _ in ()).throw(FileNotFoundError())
        assert c.get(f"/api/projects/{pid}/poc.html").status_code == 404
        pkg.build_html = lambda *a: (_ for _ in ()).throw(RuntimeError("secret path /x"))
        r = c.get(f"/api/projects/{pid}/poc.html")
        assert r.status_code == 500 and "secret" not in r.text
        pkg.build_html = lambda *a: (_ for _ in ()).throw(RuntimeError("這個 POC 被拆成多個程式區塊，目前不能匯出成單一檔案"))
        r = c.get(f"/api/projects/{pid}/poc.html")
        assert r.status_code == 500 and "拆成多個" in r.json()["detail"]                       # 白話訊息照給
        monkeypatch.delattr(pkg, "build_html")
        assert c.get(f"/api/projects/{pid}/poc.html").status_code == 503


# ---------------------------------------------------------------- pdf／docx
import base64
import io


def _pdf(text="Interview notes: customers say it is too slow") -> bytes:
    """程式產生最小的有文字層 PDF（Helvetica 一行字）。"""
    stream = f"BT /F1 12 Tf 50 700 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + b"".join(b"%010d 00000 n \n" % o for o in offs)
    return out + b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % (len(objs) + 1, x)


def _blank_pdf() -> bytes:
    from pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(200, 200)
    b = io.BytesIO()
    w.write(b)
    return b.getvalue()


def _docx(paras=("訪談紀錄", "他說每天要記帳太麻煩"), table=(("項目", "金額"), ("午餐", "80"))) -> bytes:
    import docx
    d = docx.Document()
    for p in paras:
        d.add_paragraph(p)
    if table:
        t = d.add_table(rows=len(table), cols=2)
        for i, row in enumerate(table):
            for j, v in enumerate(row):
                t.cell(i, j).text = v
    b = io.BytesIO()
    d.save(b)
    return b.getvalue()


def _f(name, raw):
    return type("F", (), {"name": name, "text": None, "data": base64.b64encode(raw).decode()})()


def test_pdf_and_docx_text_extracted_and_saved(tmp_path):
    with TestClient(app) as c:
        r = c.post("/api/projects?wait=true", json={"idea": "記帳", "options": {"fake_rejections": 0}, "files": [
            {"name": "訪談.pdf", "data": base64.b64encode(_pdf()).decode()},
            {"name": "紀錄.DOCX", "data": "data:application/octet-stream;base64," + base64.b64encode(_docx()).decode()}]})
        assert r.status_code == 201, r.text
        pid = r.json()["id"]
        fs = c.get(f"/api/projects/{pid}/messages").json()[0]["meta"]["files"]
        assert [f["name"] for f in fs] == ["訪談.pdf", "紀錄.DOCX"] and all("truncated" not in f for f in fs)
        assert "too slow" in docs.load_text(pid, fs[0]["id"])
        t = docs.load_text(pid, fs[1]["id"])
        assert "每天要記帳太麻煩" in t and "午餐 | 80" in t
        assert "too slow" not in json.dumps(c.get(f"/api/projects/{pid}/messages").json()[0])    # 訊息只有參照


def test_pdf_without_text_layer_says_so_and_invents_nothing(tmp_path):
    with TestClient(app) as c:
        r = c.post("/api/projects", json={"idea": "x", "files": [{"name": "scan.pdf", "data": base64.b64encode(_blank_pdf()).decode()}]})
        assert r.status_code == 422 and "沒有文字層" in r.json()["detail"] and "掃描" in r.json()["detail"]
        assert c.get("/api/projects").json() == [] and not (tmp_path / "att").exists()


@pytest.mark.parametrize("name,raw", [("a.pdf", b"hello not a pdf"), ("a.pdf", b"%PDF-1.4\ngarbage"), ("a.docx", b"not a zip"),
                                      ("a.docx", b"PK\x03\x04broken"), ("a.pdf", b"")])
def test_broken_pdf_docx_422_white_language(name, raw):
    with TestClient(app) as c:
        r = c.post("/api/projects", json={"idea": "x", "files": [{"name": name, "data": base64.b64encode(raw).decode()}]})
        assert r.status_code == 422 and ("壞了" in r.json()["detail"] or "沒有" in r.json()["detail"])
        assert c.get("/api/projects").json() == []


def test_binary_missing_data_bad_base64_and_old_doc():
    with TestClient(app) as c:
        for f, word in [({"name": "a.pdf", "text": "x"}, "格式不對"), ({"name": "a.docx", "data": "!!!"}, "壞了"),
                        ({"name": "old.doc", "data": base64.b64encode(b"x").decode()}, "舊版 Word")]:
            r = c.post("/api/projects", json={"idea": "x", "files": [f]})
            assert r.status_code == 422 and word in r.json()["detail"], f


def test_binary_too_big_413_before_decoding():
    big = base64.b64encode(b"%PDF-" + b"0" * (docs.MAX_BINARY_BYTES + 10)).decode()
    with TestClient(app) as c:
        r = c.post("/api/projects", json={"idea": "x", "files": [{"name": "big.pdf", "data": big}]})
        assert r.status_code == 413 and "5 MB" in r.json()["detail"]
        assert c.get("/api/projects").json() == []


def test_extracted_text_truncated_to_200kb_and_flagged():
    long = ["字" * 100] * 3000                                 # ≈ 900 KB UTF-8
    out = docs.parse_files([_f("long.docx", _docx(paras=long, table=None))])
    assert len(out[0]["text"].encode("utf-8")) <= docs.MAX_TEXT_BYTES and out[0]["truncated"] is True
    refs = docs.save_files("prj_x", out)
    assert refs[0]["truncated"] is True
    assert docs.parse_files([_f("s.pdf", _pdf())])[0]["truncated"] is False


def test_encrypted_pdf_is_refused():
    from pypdf import PdfReader, PdfWriter
    w = PdfWriter(clone_from=PdfReader(io.BytesIO(_pdf())))
    w.encrypt("pw")
    b = io.BytesIO()
    w.write(b)
    with pytest.raises(docs.DocError) as e:
        docs.parse_files([_f("lock.pdf", b.getvalue())])
    assert e.value.status == 422 and "密碼" in e.value.msg


# ---------------------------------------------------------------- 決定卡（POST …/decision）也能附檔與網址
def _at_brief_gate(c):
    pid = c.post("/api/projects?wait=true", json={"idea": "x", "options": {"fake_rejections": 0}}).json()["id"]
    s = None
    for t in ("a", "b"):
        s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": t}).json()
    cp = s["pending_checkpoint"]
    assert cp["kind"] == "confirm_brief"
    return pid, cp["id"]


def test_decision_with_files_and_urls_attach_to_the_decision_message(monkeypatch):
    seen = []
    orig = registry.FAKES["pm_clarify"]
    monkeypatch.setitem(registry.FAKES, "pm_clarify", lambda st: (seen.append(list(st["messages"])), orig(st))[1])
    monkeypatch.setattr(docs, "_get", fake_get({"https://ex.test/a": HTML}))
    with TestClient(app) as c:
        pid, cid = _at_brief_gate(c)
        r = c.post(f"/api/projects/{pid}/checkpoints/{cid}/decision?wait=true", json={
            "option_ids": ["revise"], "text": "照附件改",
            "files": [{"name": "訪談.pdf", "data": base64.b64encode(_pdf()).decode()}, {"name": "n.txt", "text": "筆記內容"}],
            "urls": ["https://ex.test/a"]})
        assert r.status_code == 202, r.text
        m = [m for m in c.get(f"/api/projects/{pid}/messages").json() if (m.get("meta") or {}).get("checkpoint_id") == cid][0]
        assert m["content"] == "照附件改" and [f["name"] for f in m["meta"]["files"]] == ["訪談.pdf", "n.txt"] and m["meta"]["urls"][0]["ok"]
        assert "too slow" in docs.load_text(pid, m["meta"]["files"][0]["id"])
        cpd = json.dumps(c.get(f"/api/projects/{pid}/full").json()["checkpoints"])
        assert "too slow" not in cpd and "筆記內容" not in cpd                       # 決定本身不存全文
    mine = [u for batch in seen for u in batch if u.get("role") == "user" and u.get("content") == "照附件改"]
    assert mine and mine[0]["files"][0]["name"] == "訪談.pdf" and mine[0]["urls"][0]["ok"]       # Agent 讀得到的那則 user 訊息帶參照


@pytest.mark.parametrize("extra,code", [
    ({"files": [{"name": "scan.pdf", "data": "BLANK"}]}, 422),
    ({"files": [{"name": "old.doc", "data": "eA=="}]}, 422),
    ({"files": [{"name": "a.txt", "text": "x"}], "urls": ["ftp://x.test/a"]}, 422),
    ({"files": [{"name": "a.txt", "text": "字" * (docs.MAX_FILE_BYTES // 3 + 10)}]}, 413),
])
def test_bad_attachment_on_decision_sends_nothing_at_all(tmp_path, extra, code):
    if extra.get("files") and extra["files"][0].get("data") == "BLANK":
        extra["files"][0]["data"] = base64.b64encode(_blank_pdf()).decode()
    with TestClient(app) as c:
        pid, cid = _at_brief_gate(c)
        r = c.post(f"/api/projects/{pid}/checkpoints/{cid}/decision", json={"option_ids": ["revise"], "text": "改", **extra})
        assert r.status_code == code and r.json()["detail"]
        assert c.get(f"/api/projects/{pid}").json()["status"] == "waiting"               # 還在等，沒被吃掉
        assert c.get(f"/api/projects/{pid}/checkpoints").json()[-1]["status"] == "pending"
        assert not [m for m in c.get(f"/api/projects/{pid}/messages").json() if (m.get("meta") or {}).get("checkpoint_id") == cid]
        assert not (tmp_path / "att" / pid).exists()
        ok = c.post(f"/api/projects/{pid}/checkpoints/{cid}/decision?wait=true", json={"option_ids": ["revise"], "text": "改"})
        assert ok.status_code == 202                                                         # 修好再送可以
