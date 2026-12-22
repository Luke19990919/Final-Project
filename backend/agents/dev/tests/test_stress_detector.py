"""The stress detector (poc-runtime/screenshot/stress.mjs) must keep catching REAL defects of every class it is relaxed for.
Each relaxation has a positive control (same kind of text/element, but really broken -> reported) and a negative control (harmless -> not reported).
Also: the contrast fix only touches colours that fail 4.5, by the smallest step, and the pen.dev style tokens are left untouched."""
import functools, http.server, json, subprocess, tempfile, threading, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
from backend.agents.dev import codegen

HEAD = "<!doctype html><meta name=viewport content='width=device-width'><style>body{margin:0;font:16px sans-serif}</style><main>"
TOAST = ("<script>window.__i2pNotify=(m)=>{let t=document.querySelector('[data-testid=toast]');if(!t){t=document.createElement('div');t.setAttribute('data-testid','toast');document.body.appendChild(t)}"
         "t.textContent=m;t.style.cssText='position:fixed;left:20px;bottom:'+window.__toastBottom+'px;background:#123;color:#fff;padding:8px'}</script>")   # stands in for the template's toast
PAGES = {
    # negative: text that is merely scrolled out of an overflow-x:auto strip is not an overlap
    "scroll_ok": HEAD + "<div style='display:flex;gap:8px;width:300px'><div style='overflow-x:auto;white-space:nowrap;width:150px'>"
                 "<a>很長的連結一</a> <a>很長的連結二</a> <a>很長的連結三</a> <a>很長的連結四</a></div><button>語言</button></div><p>內容一</p><p>內容二</p><p>內容三</p></main>",
    # positive: two texts really on top of each other INSIDE a scroll container
    "scroll_overlap": HEAD + "<div style='overflow-x:auto;width:300px;height:60px;position:relative'><span style='position:absolute;left:10px;top:10px'>重疊的文字甲</span>"
                      "<span style='position:absolute;left:14px;top:12px'>重疊的文字乙</span></div><p>內容一</p><p>內容二</p><p>內容三</p></main>",
    # negative: a bottom dock floating over the page end is fine when the page can scroll past it
    "dock_ok": HEAD + "<div style='padding-bottom:120px'><p>內容一</p><p>內容二</p><button id=b>最後的按鈕</button></div>"
               "<div data-testid=chat-dock style='position:fixed;left:0;right:0;bottom:0;height:80px;background:#eee'>輸入列</div></main>",
    # positive: a fixed bar that covers a button that can never be scrolled away from it
    "bar_covers": HEAD + "<div style='height:1400px'><p>內容一</p><p>內容二</p></div><button style='position:fixed;bottom:10px;left:10px'>被蓋住的按鈕</button>"
                  "<div style='position:fixed;left:0;right:0;bottom:0;height:80px;background:#eee'>輸入列</div></main>",
    # positive: the page ends under a fixed dock (no bottom padding): the last button can never be scrolled clear of it
    "dock_hides_end": HEAD + "<div style='height:1400px'></div><div><p>內容一</p><p>內容二</p><button id=b style='margin-bottom:0'>最後的按鈕</button></div>"
                      "<div data-testid=chat-dock style='position:fixed;left:0;right:0;bottom:0;height:80px;background:#eee'>輸入列</div></main>",
    # negative: a tall page with enough room under its last button — and a short page with no fixed bar at all
    "no_bar": HEAD + "<div><p>內容一</p><p>內容二</p><button>最後的按鈕</button></div></main>",
    # positive: the toast lands on the help line of the fixed dock;  negative: it floats just above the dock
    "toast_on_dock": HEAD + "<div style='padding-bottom:140px'><p>內容一</p><p>內容二</p></div><div data-testid=chat-dock style='position:fixed;left:0;right:0;bottom:0;height:80px;background:#eee;display:flex;align-items:flex-end'>說明文字在這裡</div></main><script>window.__toastBottom=2</script>" + TOAST,
    "toast_above_dock": HEAD + "<div style='padding-bottom:200px'><p>內容一</p><p>內容二</p></div><div data-testid=chat-dock style='position:fixed;left:0;right:0;bottom:0;height:80px;background:#eee'>說明文字在這裡</div></main><script>window.__toastBottom=100</script>" + TOAST,
    # positive: at the end of the page the toast sits on the last paragraph (no room reserved)
    "toast_on_last_text": HEAD + "<p>內容一</p><div style='height:1400px'></div><p style='margin:0'>最後一段文字</p></main><script>window.__toastBottom=0</script>" + TOAST,
    # negative: truncate with an ellipsis is a deliberate shortening
    "ellipsis_ok": HEAD + "<div class=card style='width:120px;border:1px solid #999;padding:8px'><div style='white-space:nowrap;overflow:hidden;text-overflow:ellipsis'>這是一段很長很長很長很長的文字會被省略</div></div><p>內容一</p><p>內容二</p></main>",
    # positive: the same text cut off by overflow:hidden WITHOUT an ellipsis
    "clipped": HEAD + "<div style='width:120px;border:1px solid #999;padding:8px'><div style='white-space:nowrap;overflow:hidden'>這是一段很長很長很長很長的文字會被切掉</div></div><p>內容一</p><p>內容二</p></main>",
    # positive: text that sticks out of its card
    "escapes": HEAD + "<div class=poc-card style='width:120px;border:1px solid #999;padding:8px'><div style='white-space:nowrap'>NT$112,345,677,000</div></div><p>內容一</p><p>內容二</p></main>",
    # positive: page wider than the screen
    "wide": HEAD + "<div style='width:900px;background:#ddd'>很寬的內容</div><p>內容一</p><p>內容二</p></main>",
}


@functools.lru_cache(maxsize=None)
def _serve():
    d = Path(tempfile.mkdtemp())
    for k, v in PAGES.items():
        (d / f"{k}.html").write_text(v, encoding="utf-8")
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(d))
    h.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv.server_address[1]


def detect(page, vp=(390, 800)):
    payload = {"url": f"http://127.0.0.1:{_serve()}/{page}.html", "routes": ["/"], "viewports": [list(vp)], "brand": ""}
    p = subprocess.run(["node", str(ROOT / "poc-runtime/screenshot/stress.mjs")], input=json.dumps(payload), capture_output=True, text=True, cwd=ROOT / "poc-runtime/screenshot", timeout=90)
    assert p.returncode == 0, p.stderr[-400:]
    return sorted({d["type"] for d in json.loads(p.stdout)["results"][0]["defects"]})


class DetectorControls(unittest.TestCase):
    def test_a_toast_may_not_cover_text(self):
        self.assertIn("covered", detect("toast_on_dock"))                  # positive controls
        self.assertIn("covered", detect("toast_on_last_text"))
        self.assertNotIn("covered", detect("toast_above_dock"))            # negative control: above the dock, with room under the last text

    def test_the_end_of_the_page_must_clear_a_fixed_bottom_bar(self):
        self.assertIn("covered", detect("dock_hides_end"))                 # positive control: last button under the dock
        self.assertNotIn("covered", detect("dock_ok"))                     # 120px of room under the last button
        self.assertNotIn("covered", detect("no_bar"))

    def test_scrolled_out_text_is_not_an_overlap_but_real_overlap_inside_a_scroller_is(self):
        self.assertNotIn("overlap", detect("scroll_ok"))
        self.assertIn("overlap", detect("scroll_overlap"))

    def test_a_dock_over_a_scrollable_page_is_fine_but_a_bar_that_covers_a_button_is_not(self):
        self.assertNotIn("covered", detect("dock_ok"))
        self.assertIn("covered", detect("bar_covers"))

    def test_ellipsis_is_fine_but_cut_off_text_is_not(self):
        r = detect("ellipsis_ok")
        self.assertNotIn("clipped", r); self.assertNotIn("escapes_box", r)
        self.assertIn("clipped", detect("clipped"))

    def test_other_classes_are_still_caught(self):
        self.assertIn("escapes_box", detect("escapes"))
        self.assertIn("h_overflow", detect("wide"))


class ContrastFix(unittest.TestCase):
    def test_pen_dev_styles_are_left_alone(self):                         # UIUX's three styles: every text colour already passes 4.5
        for st in ("clean", "young", "warm"):
            f = ROOT / f"design/poc_skeletons/stress/catalog__top__{st}.design_spec.json"
            if not f.exists():
                self.skipTest("UIUX stress specs not present")
            w = []
            self.assertEqual(codegen.contrast_css(json.loads(f.read_text(encoding="utf-8"))["chosen_style"]["tokens"], w), "", st)
            self.assertEqual(w, [])

    def test_only_failing_colours_move_and_by_the_smallest_step(self):
        tok = {"bg": "#ffffff", "surface": "#ffffff", "primary": "#8B5CF6", "primary_fg": "#ffffff", "muted": "#5b7280", "success": "#15803d", "danger": "#b91c1c"}
        w = []
        css = codegen.contrast_css(tok, w)
        self.assertIn(".text-primary{", css); self.assertIn(".text-primary-fg{", css)
        for untouched in (".text-muted{", ".text-success{", ".text-danger{"):
            self.assertNotIn(untouched, css)
        import re
        n = tuple(int(x) for x in re.search(r"\.text-primary\{color:rgb\((\d+),(\d+),(\d+)\)", css).groups())
        r = codegen._ratio(n, (255, 255, 255))
        self.assertGreaterEqual(r, 4.5); self.assertLess(r, 4.7)               # just over the line: as close to the original colour as it can be
        self.assertTrue(w and "primary" in w[0])


if __name__ == "__main__":
    unittest.main()


class QuickMatrix(unittest.TestCase):
    """The whole template under the detector: pen.dev styles from UIUX's stress set (skipped when absent) + one invented dark palette, 2 viewports.
    The full 7 archetypes x 4 navs x 4 styles x 2 viewports run is a command (see stress_matrix.py), about 20 minutes."""
    def test_quick_set_has_no_defects(self):
        import sys
        sys.path.insert(0, str(Path(__file__).parent))
        import stress_matrix as m
        combos = [("catalog", "bottom_tabs", "clean"), ("chat_first", "top", "violet_dark"), ("dashboard", "sidebar", "warm"), ("feed", "none", "young")]
        combos = [c for c in combos if c[2] in m.STYLES]
        with tempfile.TemporaryDirectory() as d:
            rows = m.run(d, combos, [[390, 844], [1280, 800]], "extreme")
        bad = [(r["combo"], r["vp"], r["route"], x["type"], x["detail"]) for r in rows for x in r["defects"]]
        self.assertEqual(bad, [])
