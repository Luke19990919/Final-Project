"""首頁「＋」附的文件（.txt／.md／.csv 文字）與網址（後端抓純文字）：驗證、存進專案資料夾、之後讀回。

- files：前端讀檔後送 [{name, text}]；≤3 個、每個 ≤200 KB（UTF-8 位元組）、只收 .txt／.md／.csv。
- urls：≤3 個 http／https 網址，後端抓標題與正文純文字，截在 20000 字。**防 SSRF**：每一跳（含轉址）都先解析主機名，
  只要有任何一個位址是內網／本機／連結本機／保留／多播（含 IPv6 與 IPv4-mapped）就不連；連線時固定連到驗證過的 IP
  （不再讓 OS 重新解析，避免 DNS rebinding）；只開 80／443；逾時 8 秒；最多轉址 3 次；只讀 ≤1 MB；只收 text/html、text/plain。
  讀不到就老實記成 ok=false＋白話原因，不編內容；不讓整個請求失敗。
文字內容存 <ATTACHMENTS_DIR>/<pid>/doc-<12hex>.txt（檔案）、web-<12hex>.txt（網頁）；訊息只留參照（不含全文）。
"""
from __future__ import annotations

import base64
import concurrent.futures as cf
import html
import http.client
import io
import ipaddress
import re
import socket
import ssl
import uuid
from html.parser import HTMLParser
from pathlib import Path
from typing import Optional
from urllib.parse import urljoin, urlsplit

from . import images

MAX_FILES, MAX_URLS = 3, 3
MAX_FILE_BYTES = 200 * 1024
ALLOWED_EXT = (".txt", ".md", ".csv", ".pdf", ".docx")
BINARY_EXT = (".pdf", ".docx")
MAX_BINARY_BYTES = 5 * 1024 * 1024          # pdf／docx 原檔（base64 解碼後）上限
MAX_TEXT_BYTES = 200 * 1024                 # 抽出的文字存下來的上限（超過就截斷並標 truncated）
MAX_URL_CHARS = 20000
FETCH_TIMEOUT = 8.0
MAX_BODY = 1_000_000
MAX_REDIRECTS = 3
NAME_RE = re.compile(r"^(?:doc|web)-[0-9a-f]{12}\.txt$")

R_UNREADABLE = "讀不到這個網址"


class DocError(ValueError):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


# ---------------------------------------------------------------- 文件
def _cut(text: str) -> tuple[str, bool]:
    """文字超過 200 KB（UTF-8）就截斷到上限內（不切壞字），回 (文字, 是否截斷)。"""
    b = text.encode("utf-8")
    if len(b) <= MAX_TEXT_BYTES:
        return text, False
    return b[:MAX_TEXT_BYTES].decode("utf-8", "ignore"), True


def extract_pdf(raw: bytes, name: str) -> str:
    try:
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(raw))
        if r.is_encrypted:
            raise DocError(422, f"「{name}」有密碼保護，讀不了；請解除密碼後再附")
        parts, size = [], 0
        for pg in r.pages:
            t = (pg.extract_text() or "").strip()
            if t:
                parts.append(t)
                size += len(t)
            if size > MAX_TEXT_BYTES:        # 夠多了，不用把整本讀完
                break
    except DocError:
        raise
    except Exception:
        raise DocError(422, f"「{name}」打不開，檔案可能壞了，請重新選擇")
    text = "\n\n".join(parts).replace("\x00", "")
    if not text.strip():
        raise DocError(422, f"「{name}」這份 PDF 沒有文字層（可能是掃描檔），讀不到內容")
    return text


def extract_docx(raw: bytes, name: str) -> str:
    try:
        import docx
        d = docx.Document(io.BytesIO(raw))
        parts = [p.text for p in d.paragraphs if p.text.strip()]
        for t in d.tables:
            for row in t.rows:
                cells = [c.text.strip() for c in row.cells]
                if any(cells):
                    parts.append(" | ".join(cells))
    except Exception:
        raise DocError(422, f"「{name}」打不開，檔案可能壞了，請重新選擇")
    text = "\n".join(parts).replace("\x00", "")
    if not text.strip():
        raise DocError(422, f"「{name}」這份 Word 裡沒有讀到文字")
    return text


def parse_files(files: Optional[list]) -> list[dict]:
    files = files or []
    if len(files) > MAX_FILES:
        raise DocError(422, f"一次最多附 {MAX_FILES} 個文件")
    out = []
    for f in files:
        name = Path(str(getattr(f, "name", "") or "").replace("\\", "/")).name[:80]
        text, data = getattr(f, "text", None), getattr(f, "data", None)
        if not name:
            raise DocError(422, "文件格式不對，請重新選擇")
        low = name.lower()
        if low.endswith(".doc"):
            raise DocError(422, f"「{name}」是舊版 Word（.doc），讀不了；請另存成 .docx 再附")
        if not low.endswith(ALLOWED_EXT):
            raise DocError(422, f"「{name}」不是支援的格式，目前能附 .txt、.md、.csv、.pdf、.docx")
        truncated = False
        if low.endswith(BINARY_EXT):
            if not isinstance(data, str):
                raise DocError(422, "文件格式不對，請重新選擇")
            if len(data) > MAX_BINARY_BYTES * 4 // 3 + 16:          # 還沒解碼就先擋，免得吃記憶體
                raise DocError(413, f"「{name}」太大了（上限 {MAX_BINARY_BYTES // 1024 // 1024} MB），請縮小或只附重點頁")
            if data.startswith("data:"):
                data = data.split(",", 1)[-1]
            try:
                raw = base64.b64decode(data, validate=False)
            except Exception:
                raise DocError(422, f"「{name}」打不開，檔案可能壞了，請重新選擇")
            if len(raw) > MAX_BINARY_BYTES:
                raise DocError(413, f"「{name}」太大了（{len(raw) // 1024 // 1024} MB，上限 {MAX_BINARY_BYTES // 1024 // 1024} MB），請縮小或只附重點頁")
            if low.endswith(".pdf"):
                if not raw.lstrip()[:5] == b"%PDF-":
                    raise DocError(422, f"「{name}」打不開，檔案可能壞了，請重新選擇")
                text = extract_pdf(raw, name)
            else:
                if raw[:2] != b"PK":
                    raise DocError(422, f"「{name}」打不開，檔案可能壞了，請重新選擇")
                text = extract_docx(raw, name)
            text, truncated = _cut(text)
        else:
            if not isinstance(text, str):
                raise DocError(422, "文件格式不對，請重新選擇")
            text = text.replace("\x00", "")
            n = len(text.encode("utf-8"))
            if n > MAX_FILE_BYTES:
                raise DocError(413, f"「{name}」太大了（{n // 1024} KB，上限 200 KB），請縮小或只貼重點")
            if not text.strip():
                raise DocError(422, f"「{name}」是空的")
        out.append({"name": name, "text": text, "truncated": truncated})
    return out


def _write(pid: str, prefix: str, text: str) -> tuple[str, str]:
    d = images.attach_dir() / pid
    d.mkdir(parents=True, exist_ok=True)
    fid = f"{prefix}-{uuid.uuid4().hex[:12]}"
    (d / f"{fid}.txt").write_text(text, encoding="utf-8")
    return fid, f"/api/projects/{pid}/attachments/{fid}.txt"


def save_files(pid: str, parsed: list[dict]) -> list[dict]:
    out = []
    for f in parsed:
        fid, url = _write(pid, "doc", f["text"])
        ref = {"id": fid, "name": f["name"], "bytes": len(f["text"].encode("utf-8")), "chars": len(f["text"]), "url": url}
        if f.get("truncated"):
            ref["truncated"] = True
        out.append(ref)
    return out


def load_text(pid: str, fid: str) -> Optional[str]:
    """給 Agent 讀文件或網頁文字：fid 是參照裡的 id（doc-… 或 web-…）；檔案不在（例如匯入的包沒帶）回 None，請當作沒有。"""
    name = f"{fid}.txt"
    if not NAME_RE.match(name):
        return None
    p = images.attach_dir() / pid / name
    return p.read_text(encoding="utf-8") if p.is_file() else None


# ---------------------------------------------------------------- 網址
def parse_urls(urls: Optional[list]) -> list[str]:
    urls = [u.strip() for u in (urls or []) if isinstance(u, str) and u.strip()]
    if len(urls) > MAX_URLS:
        raise DocError(422, f"一次最多附 {MAX_URLS} 個網址")
    for u in urls:
        p = urlsplit(u)
        if p.scheme not in ("http", "https") or not p.hostname or len(u) > 2000:
            raise DocError(422, f"「{u[:60]}」不是有效的網址（要以 http:// 或 https:// 開頭）")
    return urls


def _is_public(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_global and not (a.is_multicast or a.is_loopback or a.is_link_local or a.is_private or a.is_reserved or a.is_unspecified)


def resolve_public(host: str, port: int) -> Optional[str]:
    """解析主機名；全部位址都是公開位址才回第一個 IP，否則 None（含解析失敗）。"""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return None
    ips = [i[4][0] for i in infos]
    return ips[0] if ips and all(_is_public(i) for i in ips) else None


class _Blocked(Exception):
    pass


class _Pinned(http.client.HTTPConnection):
    """連到驗證過的 IP（不重新解析）；https 時用原主機名做 SNI 與憑證檢查。"""
    def __init__(self, host: str, ip: str, port: int, tls: bool, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._ip, self._tls = ip, tls

    def connect(self):
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host) if self._tls else sock


def _get(url: str, timeout: float = FETCH_TIMEOUT) -> tuple[str, bytes, str]:
    """→ (最後網址, 內容, content-type)；任何失敗丟例外。每一跳都重新驗證。"""
    import time
    deadline = time.monotonic() + timeout
    for _ in range(MAX_REDIRECTS + 1):
        p = urlsplit(url)
        port = p.port or (443 if p.scheme == "https" else 80)
        if p.scheme not in ("http", "https") or port not in (80, 443) or not p.hostname:
            raise _Blocked()
        ip = resolve_public(p.hostname, port)
        if not ip:
            raise _Blocked()
        left = max(0.5, deadline - time.monotonic())
        conn = _Pinned(p.hostname, ip, port, p.scheme == "https", left)
        try:
            conn.request("GET", (p.path or "/") + (f"?{p.query}" if p.query else ""),
                         headers={"Host": p.netloc, "User-Agent": "Mozilla/5.0 (compatible; Idea2POC-reader)", "Accept": "text/html,text/plain;q=0.9",
                                  "Accept-Language": "zh-TW,zh;q=0.9,en;q=0.5", "Accept-Encoding": "identity"})
            r = conn.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urljoin(url, r.getheader("Location"))
                continue
            if r.status != 200:
                raise OSError(f"http {r.status}")
            ctype = (r.getheader("Content-Type") or "").split(";")[0].strip().lower()
            data = r.read(MAX_BODY + 1)[:MAX_BODY]
            return url, data, ctype + "|" + (re.search(r"charset=([\w-]+)", r.getheader("Content-Type") or "", re.I) or [None, ""])[1]
        finally:
            conn.close()
    raise OSError("too many redirects")


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "template", "svg", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self._in_title, self._skip, self.parts = "", False, 0, []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self._in_title = True
        elif tag in self.SKIP:
            self._skip += 1
        elif tag in ("p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr", "section", "article"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in self.SKIP and self._skip:
            self._skip -= 1

    def handle_data(self, d):
        if self._in_title:
            self.title += d
        elif not self._skip:
            self.parts.append(d)


def _decode(data: bytes, charset: str) -> str:
    for enc in ([charset] if charset else []) + ["utf-8", "big5", "latin-1"]:
        try:
            return data.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return data.decode("utf-8", "ignore")


def extract(data: bytes, ctype_charset: str) -> tuple[str, str]:
    """→ (標題, 純文字)；只收 text/html、text/plain，其他丟 ValueError。"""
    ctype, _, charset = ctype_charset.partition("|")
    if ctype not in ("text/html", "text/plain", "application/xhtml+xml", ""):
        raise ValueError("not text")
    raw = _decode(data, charset)
    if ctype == "text/plain":
        return "", raw
    if not charset:                                  # HTML 自己宣告編碼
        m = re.search(rb"charset=[\"']?([\w-]+)", data[:2048], re.I)
        if m:
            raw = _decode(data, m.group(1).decode())
    p = _Text()
    p.feed(raw)
    text = html.unescape("".join(p.parts))
    text = re.sub(r"[ \t\u3000]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text).strip()
    return re.sub(r"\s+", " ", p.title).strip()[:200], text


def read_url(url: str) -> dict:
    """抓一個網址 → {url, ok, title, chars, truncated, reason, text}（text 不放進訊息，只拿去存檔）。永遠不丟例外、不編內容。"""
    base = {"url": url, "ok": False, "title": "", "chars": 0, "truncated": False, "reason": R_UNREADABLE, "text": ""}
    try:
        final, data, ct = _get(url)
        title, text = extract(data, ct)
    except _Blocked:
        return {**base, "reason": "這個網址指向內部或不允許的位址，為了安全不能讀取"}
    except Exception:  # noqa: BLE001
        return base
    if not text.strip():
        return {**base, "reason": "這個網頁沒有讀到文字內容（可能要登入或靠程式才會顯示）"}
    trunc = len(text) > MAX_URL_CHARS
    return {**base, "ok": True, "url": url, "title": title, "chars": min(len(text), MAX_URL_CHARS), "truncated": trunc, "reason": "", "text": text[:MAX_URL_CHARS]}


def fetch_all(pid: str, urls: list[str]) -> list[dict]:
    """同時抓多個網址（總共約 ≤ 8 秒），文字存進專案資料夾；回訊息用的參照（不含全文）：
    {url, ok, title, chars, truncated, reason, id, attach_url}；讀不到的沒有 id。"""
    if not urls:
        return []
    with cf.ThreadPoolExecutor(max_workers=len(urls)) as ex:
        res = list(ex.map(read_url, urls))
    out = []
    for r in res:
        ref = {k: r[k] for k in ("url", "ok", "title", "chars", "truncated", "reason")}
        if r["ok"]:
            fid, aurl = _write(pid, "web", f"{r['title']}\n{r['url']}\n\n{r['text']}" if r["title"] else f"{r['url']}\n\n{r['text']}")
            ref |= {"id": fid, "attach_url": aurl}
        out.append(ref)
    return out
