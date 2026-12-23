"""Static preview server: http://127.0.0.1:4173/preview/<project_id>/<version>/  (serves versions/*/*/dist)."""
from __future__ import annotations
import os, re, threading, urllib.error, urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .paths import PREVIEW_HOST, PREVIEW_PORT, VERSIONS_DIR
from .ttsd import DynamicTts
from .fillproxy import FillProxy, MAX_BODY
from .askproxy import AskProxy, MAX_BODY as ASK_MAX

_ROUTE = re.compile(r"^/preview/([A-Za-z0-9_.-]+)/(v\d+)(/.*)?$")


def preview_url(project_id: str, version: str, host=PREVIEW_HOST, port=PREVIEW_PORT) -> str:
    return f"http://{host}:{port}/preview/{project_id}/{version}/"


def make_handler(root: Path, tts: DynamicTts | None = None, fill: FillProxy | None = None, ask: AskProxy | None = None):
    class H(SimpleHTTPRequestHandler):
        def translate_path(self, path):
            path = path.split("?", 1)[0].split("#", 1)[0]
            m = _ROUTE.match(path)
            if not m:
                return str(root / "__none__")
            pid, ver, rest = m.group(1), m.group(2), (m.group(3) or "/")
            dist = (root / pid / ver / "dist").resolve()
            target = (dist / rest.lstrip("/")).resolve()
            if dist not in target.parents and target != dist:
                return str(root / "__none__")
            return str(target / "index.html" if target.is_dir() else target)

        def do_GET(self):
            m = _ROUTE.match(self.path.split("?", 1)[0])
            if m and not m.group(3):                      # /preview/p/v1  -> add trailing slash
                self.send_response(301); self.send_header("Location", self.path.split("?")[0] + "/"); self.end_headers(); return
            super().do_GET()

        def do_POST(self):
            # POST /_tts {text, lang} -> audio/wav | 503 {fallback}; see pocrt/ttsd.py. Nothing else accepts POST.
            route = self.path.split("?", 1)[0]
            if route == "/_fill" and fill is not None:                # POST /_fill -> backend POST /api/poc/fill (see pocrt/fillproxy.py); always 200, source "off" when it cannot be answered
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                if n > MAX_BODY:
                    self.close_connection = True                       # the oversized body is not read
                    status, headers, data = fill.too_big()
                else:
                    status, headers, data = fill.handle(self.rfile.read(n) if n > 0 else b"", self.headers.get("Referer") or "")
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if route == "/_ask" and ask is not None:                  # POST /_ask -> backend POST /api/poc/ask (see pocrt/askproxy.py); always 200, source "off" when it cannot be answered
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    n = 0
                if n > ASK_MAX:
                    self.close_connection = True
                    status, headers, data = ask.too_big()
                else:
                    status, headers, data = ask.handle(self.rfile.read(n) if n > 0 else b"", self.headers.get("Referer") or "")
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if route != "/_tts" or tts is None:
                self.send_response(404); self.end_headers(); return
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            body = self.rfile.read(n) if 0 < n <= 4096 else b""
            status, headers, data = tts.handle(body)
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            # allow embedding in the main product's iframe
            super().end_headers()

        def log_message(self, *a):
            pass
    return H


class PreviewServer:
    def __init__(self, root: Path | None = None, host=PREVIEW_HOST, port=PREVIEW_PORT, tts_cache: Path | None = None, fill_backend: str | None = None):
        self.fill = FillProxy(fill_backend)
        self.ask = AskProxy(fill_backend)
        self.root, self.host, self.port = Path(root or VERSIONS_DIR), host, port
        self.httpd = None
        # sentence-speech cache: <root>/.tts-cache/ — inside the (git-ignored) versions root but outside every <project>/<version> directory
        default = self.root / ".tts-cache"
        self.tts = DynamicTts(Path(os.environ.get("TTS_DYNAMIC_CACHE") or tts_cache or default))

    def start(self, background=True):
        self.root.mkdir(parents=True, exist_ok=True)
        self.httpd = ThreadingHTTPServer((self.host, self.port), make_handler(self.root, self.tts, self.fill, self.ask))
        self.port = self.httpd.server_address[1]          # real port when started with port=0
        if background:
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        else:
            self.httpd.serve_forever()
        return self

    def stop(self):
        if self.httpd:
            self.httpd.shutdown(); self.httpd.server_close()
        self.tts.close()


def _alive(host, port) -> bool:
    try:
        urllib.request.urlopen(f"http://{host}:{port}/preview/_/v0/", timeout=1)
    except urllib.error.HTTPError:
        return True          # server answered (404)
    except Exception:
        return False
    return True


def ensure_preview_server(root: Path | None = None) -> str:
    """Start the preview server in this process if nothing is listening yet. Returns base url."""
    if not _alive(PREVIEW_HOST, PREVIEW_PORT):
        PreviewServer(root).start()
    return f"http://{PREVIEW_HOST}:{PREVIEW_PORT}"


if __name__ == "__main__":
    print(f"serving {VERSIONS_DIR} on http://{PREVIEW_HOST}:{PREVIEW_PORT}/preview/<project>/<vN>/")
    PreviewServer().start(background=False)
