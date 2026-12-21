"""audit.mjs finds every control by a stable data-audit-id, not by 'the Nth element': when filling the first field changes the page
(buttons added in front of the second field, others removed), the second field is still filled correctly; a field that vanished is skipped, never an error."""
import functools, http.server, sys, tempfile, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from pocrt.audit import audit_poc

PAGE = """<!doctype html><meta charset=utf-8><main><h1>測試</h1>
<button id=b0>最前面的按鈕</button>
<input name=first aria-label="第一格">
<div id=slot></div>
<input name=second aria-label="第二格">
<input name=third aria-label="第三格">
<script>
document.querySelector('[name=first]').addEventListener('input', () => {
  document.getElementById('b0').remove()                                   // one element in front disappears ...
  const s = document.getElementById('slot'); s.innerHTML = '<button>新出現一</button><button>新出現二</button><button>新出現三</button>'   // ... three appear before the next field
  document.querySelector('[name=third]').remove()                          // and a later field goes away entirely
})
</script></main>"""


class StableLocators(unittest.TestCase):
    def test_fields_after_a_dom_change_are_filled_correctly_and_removed_ones_are_skipped(self):
        d = Path(tempfile.mkdtemp()); (d / "index.html").write_text(PAGE, encoding="utf-8")
        h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(d)); h.log_message = lambda *a, **k: None
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = audit_poc(f"http://127.0.0.1:{srv.server_address[1]}/index.html", routes=[{"pattern": "/", "visit": "/"}], default_lang=None, time_limit=30)
        finally:
            srv.shutdown()
        self.assertNotIn("error", r, r.get("error"))
        by = {c["label"]: c for c in r["controls"] if c["kind"] == "field"}
        self.assertEqual(by["第一格"]["outcome"], "works")
        self.assertEqual(by["第二格"]["outcome"], "works", by["第二格"]["detail"])             # position-based lookup used to hit a button here
        self.assertIn(by["第三格"]["outcome"], ("works", "skipped"))                          # removed by then: skipped (not an error)
        self.assertFalse([c for c in r["controls"] if c["outcome"] == "error"], [(c["label"], c["detail"]) for c in r["controls"] if c["outcome"] == "error"])


if __name__ == "__main__":
    unittest.main()
