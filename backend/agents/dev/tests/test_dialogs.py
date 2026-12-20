"""Native window.confirm/alert/prompt: tools accept them like a user pressing OK and report them (step.dialogs / audit detail)."""
import functools, http.server, sys, tempfile, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from pocrt.screenshot import run_steps
from pocrt.audit import audit_poc

HTML = """<!doctype html><meta charset=utf-8><body><main><h1>清單</h1><ul id=l><li>紀錄一</li></ul>
<button id=d onclick="if (confirm('確定要刪除嗎？')) { document.getElementById('l').innerHTML = '' ; document.title='deleted' }">刪除紀錄</button>
<button onclick="alert('已通知');">通知我</button></main></body>"""


class Native(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        (Path(cls.tmp.name) / "index.html").write_text(HTML, encoding="utf-8")
        h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=cls.tmp.name)
        h.log_message = lambda *a, **k: None
        cls.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.httpd.server_address[1]}/"

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown(); cls.tmp.cleanup()

    def test_confirm_is_accepted_and_reported_on_the_step(self):
        r = run_steps(self.url, [{"action": "goto", "value": ""}, {"action": "click", "selector": "role=button[name=刪除紀錄]"},
                                 {"action": "assert_count", "selector": "li", "value": "0"}], Path(self.tmp.name) / "o", step_timeout_ms=3000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["steps"][1]["dialogs"], [{"type": "confirm", "message": "確定要刪除嗎？"}])
        self.assertNotIn("dialogs", r["steps"][0])                                   # field only when there was one

    def test_audit_counts_a_native_dialog_as_working(self):
        a = audit_poc(self.url)
        d = {c["label"]: c for c in a["controls"] if c["kind"] != "field"}
        self.assertEqual(d["刪除紀錄"]["outcome"], "works")
        self.assertIn("瀏覽器對話框", d["刪除紀錄"]["detail"])
        self.assertEqual(d["通知我"]["outcome"], "works")


if __name__ == "__main__":
    unittest.main()
