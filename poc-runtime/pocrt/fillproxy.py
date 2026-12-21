"""POST /_fill on the preview server: the same-origin hop to the backend's POST /api/poc/fill (like /_tts). The POC's CSP is connect-src 'self',
so the page cannot call the backend directly, and the backend address is never written into a generated POC. Keys, daily caps and quotas stay in the backend.
Whatever goes wrong here (backend not running, slow, bad answer) is answered 200 {"source": "off", "reason": …}: the POC then uses its built-in rules."""
from __future__ import annotations
import json, os, re, urllib.error, urllib.request

MAX_BODY = 16384
TIMEOUT_S = 9.5                      # the backend gives the model 8 s; the page gives up at 8 s on its own
_PID = re.compile(r"/preview/([A-Za-z0-9_.-]+)/")


def _off(reason: str) -> tuple[int, dict, bytes]:
    return 200, {"Content-Type": "application/json; charset=utf-8"}, json.dumps({"values": {}, "records": [], "missing": [], "heard": "", "source": "off", "reason": reason}, ensure_ascii=False).encode()


class FillProxy:
    def __init__(self, backend: str | None = None):
        self.backend = (backend or os.environ.get("IDEA2POC_API") or "http://127.0.0.1:8000").rstrip("/")

    def handle(self, body: bytes, referer: str = "") -> tuple[int, dict, bytes]:
        try:
            req = json.loads(body or b"{}")
            if not isinstance(req, dict) or not req.get("fields"):
                return _off("沒有可以填的欄位")
        except ValueError:
            return _off("請求格式不對")
        if not req.get("project_id"):
            m = _PID.search(referer or "")
            if m:
                req["project_id"] = m.group(1)
        try:
            r = urllib.request.Request(f"{self.backend}/api/poc/fill", data=json.dumps(req, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"}, method="POST")
            with urllib.request.urlopen(r, timeout=TIMEOUT_S) as resp:
                data = resp.read(262144)
            out = json.loads(data)
            if not isinstance(out, dict):
                return _off("後端回應格式不對")
            return 200, {"Content-Type": "application/json; charset=utf-8"}, json.dumps(out, ensure_ascii=False).encode()
        except urllib.error.HTTPError as e:
            return _off(f"後端回 {e.code}")
        except Exception:
            return _off("連不上後端")
