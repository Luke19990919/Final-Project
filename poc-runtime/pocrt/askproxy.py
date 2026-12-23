"""POST /_ask on the preview server: the same-origin hop to the backend's POST /api/poc/ask (like /_fill and /_tts). The POC's CSP is connect-src 'self',
so the page cannot call the backend directly. Keys, daily caps and the search live in the backend.
Whatever goes wrong here (backend not running, slow, bad answer) is answered 200 {"source": "off", "reason": …}: the POC then shows its demo reply and says why.
The question can be about health: it is never written to a log here."""
from __future__ import annotations
import json, os, re, urllib.error, urllib.request

MAX_BODY = 4096
TIMEOUT_S = 24.0                      # the backend gives the model + search 20 s; the page gives up at 22 s on its own
_PID = re.compile(r"/preview/([A-Za-z0-9_.-]+)/")


def _off(reason: str) -> tuple[int, dict, bytes]:
    return 200, {"Content-Type": "application/json; charset=utf-8"}, json.dumps({"source": "off", "reason": reason}, ensure_ascii=False).encode()


class AskProxy:
    def __init__(self, backend: str | None = None):
        self.backend = (backend or os.environ.get("IDEA2POC_API") or "http://127.0.0.1:8000").rstrip("/")

    def too_big(self) -> tuple[int, dict, bytes]:
        return _off("問題太長了，請縮短")

    def handle(self, body: bytes, referer: str = "") -> tuple[int, dict, bytes]:
        if len(body or b"") > MAX_BODY:
            return self.too_big()
        try:
            req = json.loads(body or b"{}")
            if not isinstance(req, dict) or not str(req.get("question") or "").strip():
                return _off("沒有問題可以問")
        except ValueError:
            return _off("請求格式不對")
        if not req.get("project_id"):
            m = _PID.search(referer or "")
            if m:
                req["project_id"] = m.group(1)
        try:
            r = urllib.request.Request(f"{self.backend}/api/poc/ask", data=json.dumps(req, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(r, timeout=TIMEOUT_S) as resp:
                data = resp.read(262144)
            out = json.loads(data)
            if not isinstance(out, dict):
                return _off("後端回應格式不對")
            return 200, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(out, ensure_ascii=False).encode()      # the whole answer, every field, as it came
        except urllib.error.HTTPError as e:
            if e.code in (413, 422):
                try:
                    d = json.loads(e.read(4096)).get("detail")
                    if isinstance(d, str) and d.strip():
                        return _off(d.strip()[:120])
                except Exception:
                    pass
            return _off(f"後端回 {e.code}")
        except Exception:
            return _off("連不上後端")
