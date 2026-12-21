"""假的 POST /api/poc/fill：測 POC 的 AI 填欄位路徑用，不碰真模型、不花額度、不佔 8000。
FakeFillApi(handler)：handler(body) → dict（或 (status, dict)）；port=0 自動挑埠；有 CORS，瀏覽器測試也能用。"""
import json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeFillApi:
    def __init__(self, handler, delay=0.0):
        self.handler, self.delay, self.requests = handler, delay, []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def _cors(self):
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")

            def do_OPTIONS(self):
                self.send_response(204); self._cors(); self.end_headers()

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                outer.requests.append({"path": self.path, "body": body})
                if outer.delay: time.sleep(outer.delay)
                out = outer.handler(body)
                status, data = out if isinstance(out, tuple) else (200, out)
                raw = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
                self.send_response(status); self._cors(); self.send_header("Content-Type", "application/json"); self.end_headers()
                try: self.wfile.write(raw)
                except OSError: pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.server.shutdown(); self.server.server_close()
