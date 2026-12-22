"""POST /_fill on the preview server: the same-origin hop to the backend's POST /api/poc/fill (like /_tts). The POC's CSP is connect-src 'self',
so the page cannot call the backend directly, and the backend address is never written into a generated POC. Keys, daily caps and quotas stay in the backend.
Whatever goes wrong here (backend not running, slow, bad answer) is answered 200 {"source": "off", "reason": …}: the POC then uses its built-in rules."""
from __future__ import annotations
import json, os, re, urllib.error, urllib.request

MAX_BODY = 2_000_000                 # text-only requests are tiny (the page sends <16 KB); room for one picture (the page shrinks it to <1 MB, base64 adds a third)
MAX_TEXT_BODY = 16384
TIMEOUT_IMAGE_S = 24.0               # the backend gives the model longer for a picture; the page gives up at 20 s
_IMG = re.compile(r"^data:image/(jpeg|png|webp);base64,[A-Za-z0-9+/=\s]+$")
TIMEOUT_S = 9.5                      # the backend gives the model 8 s; the page gives up at 8 s on its own
_PID = re.compile(r"/preview/([A-Za-z0-9_.-]+)/")


def _off(reason: str) -> tuple[int, dict, bytes]:
    return 200, {"Content-Type": "application/json; charset=utf-8"}, json.dumps({"values": {}, "records": [], "missing": [], "heard": "", "source": "off", "reason": reason}, ensure_ascii=False).encode()


class FillProxy:
    def __init__(self, backend: str | None = None):
        self.backend = (backend or os.environ.get("IDEA2POC_API") or "http://127.0.0.1:8000").rstrip("/")

    def too_big(self) -> tuple[int, dict, bytes]:
        return _off("圖片太大（縮小後仍超過 1 MB），請換一張")

    def handle(self, body: bytes, referer: str = "") -> tuple[int, dict, bytes]:
        try:
            req = json.loads(body or b"{}")
            if not isinstance(req, dict) or not req.get("fields"):
                return _off("沒有可以填的欄位")
        except ValueError:
            return _off("請求格式不對")
        img = req.get("image")
        if img is not None:
            if not (isinstance(img, str) and _IMG.match(img)):
                return _off("圖片格式不支援（請用 PNG、JPG 或 WebP）")
        elif len(body or b"") > MAX_TEXT_BODY:
            return _off("請求太大")
        if not req.get("project_id"):
            m = _PID.search(referer or "")
            if m:
                req["project_id"] = m.group(1)
        try:
            r = urllib.request.Request(f"{self.backend}/api/poc/fill", data=json.dumps(req, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(r, timeout=TIMEOUT_IMAGE_S if img else TIMEOUT_S) as resp:
                data = resp.read(262144)
            out = json.loads(data)
            if not isinstance(out, dict):
                return _off("後端回應格式不對")
            return 200, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(out, ensure_ascii=False).encode()
        except urllib.error.HTTPError as e:
            if e.code in (413, 422):                                                  # the backend's own plain-words detail (picture too big / not a picture) is for the user
                try:
                    d = json.loads(e.read(4096)).get("detail")
                    if isinstance(d, str) and d.strip():
                        return _off(d.strip()[:120])
                except Exception:
                    pass
            return _off(f"後端回 {e.code}")
        except Exception:
            return _off("連不上後端")
