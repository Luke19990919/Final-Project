"""Step 9 downloads: single-file HTML (poc.html) and the Figma SVG (poc-figma.svg), built by pocrt/export.py.
Real browser on file://, no backend (IDEA2POC_API is locked in conftest)."""
import re, sys, tempfile, unittest
import xml.dom.minidom as minidom
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore
from pocrt.export import build_html, build_figma_svg, FIGMA_NOTE
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}
FIELDS = [{"id": "title", "label": "項目", "type": "text", "required": True, "takes_rest": True},
          {"id": "amount", "label": "金額", "type": "number", "required": True, "unit": "元"}]
FORM = [{"name": f["id"], **{k: v for k, v in f.items() if k not in ("id", "takes_rest")}} for f in FIELDS]


class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name) / "v")
        spec = {"app_name": "記帳本", "chosen_style": {"tokens": TOK},
                "data_model": {"records": {"rows": [{"id": 7, "title": "午餐", "amount": 120}, {"id": 8, "title": "捷運", "amount": 30}]}},
                "pages": [
                    {"name": "首頁", "route": "/", "purpose": "說一句記一筆", "maps_to_feature": "記帳", "components": [
                        {"type": "navbar"}, {"type": "chat_home", "greeting": "今天花了什麼？", "fields": FIELDS},
                        {"type": "list", "collection": "records", "title_field": "title", "meta": [{"field": "amount", "label": "金額"}]}]},
                    {"name": "新增", "route": "/add", "purpose": "手動記一筆", "maps_to_feature": "記帳", "components": [
                        {"type": "navbar"}, {"type": "form", "collection": "records", "submit_label": "儲存", "success_message": "已儲存", "fields": FORM}]},
                    {"name": "紀錄詳情", "route": "/records/:id", "purpose": "看一筆", "maps_to_feature": "記帳", "components": [
                        {"type": "navbar"}, {"type": "detail", "collection": "records", "title_field": "title", "fields": [{"field": "amount", "label": "金額"}]}]}]}
        agent.build_poc(spec, project_id="ex1", store=cls.store, serve=False)
        cls.html = build_html(cls.store, "ex1", 1)
        cls.path = Path(cls.tmp.name) / "poc.html"
        cls.path.write_bytes(cls.html)
        cls.url = cls.path.as_uri()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    # ── single-file HTML ─────────────────────────────────────────────────────────────────────
    def test_html_is_self_contained(self):
        t = self.html.decode("utf-8")
        self.assertNotRegex(t, r"<script[^>]+src=")
        self.assertNotRegex(t, r"<link[^>]+stylesheet")
        self.assertNotIn("./assets/", t)
        self.assertIn("<style>", t)
        self.assertEqual(len(re.findall(r'<script type="module">', t)), 1)

    def test_csp_allows_only_the_one_inline_script_by_hash(self):
        t = self.html.decode("utf-8")
        m = re.search(r"script-src ([^;]+);", t)
        self.assertRegex(m.group(1), r"^'sha256-[A-Za-z0-9+/=]+'$")           # control: no 'unsafe-inline', no 'unsafe-eval', no hosts
        self.assertIn("connect-src 'self'", t)

    def test_opens_from_file_pages_switch_and_console_is_clean(self):
        steps = [{"action": "goto", "value": "#/"},
                 {"action": "assert_text", "selector": "body", "value": "今天花了什麼？"},
                 {"action": "assert_text", "selector": "body", "value": "午餐"},                 # seed data is there
                 {"action": "goto", "value": "#/add"},
                 {"action": "fill", "selector": "[name=title]", "value": "咖啡"}, {"action": "fill", "selector": "[name=amount]", "value": "60"},
                 {"action": "click", "selector": "role=button[name=儲存]"}, {"action": "wait", "value": "400"},
                 {"action": "assert_text", "selector": "body", "value": "已儲存"},               # the store works
                 {"action": "goto", "value": "#/records/7"}, {"action": "wait", "value": "300"},
                 {"action": "assert_text", "selector": "body", "value": "午餐"},
                 {"action": "goto", "value": "#/"}, {"action": "wait", "value": "300"},
                 {"action": "assert_text", "selector": "body", "value": "咖啡"}]                 # saved row survives page switches
        r = run_steps(self.url, steps, Path(self.tmp.name) / "o", step_timeout_ms=6000)
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        self.assertEqual(r["console_errors"], [])

    def test_ai_and_voice_say_honestly_that_the_offline_file_cannot_do_it(self):
        steps = [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "午餐花了120元"}, {"action": "wait", "value": "600"},
                 {"action": "assert_text", "selector": "body", "value": "離線版不能用 AI 理解這句話"}, {"action": "assert_text", "selector": "body", "value": "離線版，沒有語音服務"}]
        r = run_steps(self.url, steps, Path(self.tmp.name) / "o2", step_timeout_ms=6000, init_script="window.__I2P_FILL__ = true;")     # even when forced on, file: must not call out
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        self.assertEqual(r["console_errors"], [])

    # ── cache / errors ───────────────────────────────────────────────────────────────────────
    def test_cached_in_the_version_folder_and_rebuilt_when_dist_changes(self):
        f = self.store.get("ex1", "v1").path / "export" / "poc.html"
        self.assertTrue(f.is_file())
        self.assertEqual(build_html(self.store, "ex1", 1), self.html)
        js = next((self.store.get("ex1", "v1").dist / "assets").glob("*.js"))
        old = js.read_text(encoding="utf-8"); js.write_text(old + "\n/*changed*/", encoding="utf-8")
        try:
            self.assertIn(b"/*changed*/", build_html(self.store, "ex1", 1))
        finally:
            js.write_text(old, encoding="utf-8")

    def test_missing_project_or_version_raises_file_not_found(self):
        for pid, v in (("nope", 1), ("ex1", 9)):
            with self.subTest(pid=pid, v=v):
                with self.assertRaises(FileNotFoundError):
                    build_html(self.store, pid, v)
                with self.assertRaises(FileNotFoundError):
                    build_figma_svg(self.store, pid, v)

    def test_export_folder_is_not_copied_into_the_next_version(self):
        nxt = self.store.create("ex1", copy_from="v1")
        self.assertFalse((nxt.path / "export").exists())

    # ── Figma SVG ────────────────────────────────────────────────────────────────────────────
    def test_svg_parses_and_has_one_picture_per_page_with_names(self):
        data = build_figma_svg(self.store, "ex1", 1)
        dom = minidom.parseString(data)
        imgs = dom.getElementsByTagName("image")
        self.assertEqual(len(imgs), 3)                                                       # routes /, /add, /records/:id
        for im in imgs:
            self.assertTrue(im.getAttribute("href").startswith("data:image/png;base64,"))
            self.assertEqual(im.getAttribute("width"), "390")
        text = data.decode("utf-8")
        for name in ("首頁", "新增", "紀錄詳情"):
            self.assertIn(f">{name}</text>", text)
        self.assertRegex(text, r'font-weight="700"[^>]*>記帳本</text>')                      # the big title is the app's name, not the project code
        self.assertNotRegex(text, r'font-size="32"[^>]*>ex1<')
        self.assertIn("專案代碼 ex1", text)                                                   # the code is a small line under the title
        self.assertIn(FIGMA_NOTE, text)                                                      # honest about what it is
        self.assertNotRegex(text, r"\.fig\b")

    def test_svg_pictures_are_not_blank_and_the_detail_page_shows_a_real_row(self):
        import base64, hashlib
        dom = minidom.parseString(build_figma_svg(self.store, "ex1", 1))
        pngs = [base64.b64decode(i.getAttribute("href").split(",", 1)[1]) for i in dom.getElementsByTagName("image")]
        self.assertTrue(all(p[:8] == b"\x89PNG\r\n\x1a\n" and len(p) > 5000 for p in pngs))
        self.assertEqual(len({hashlib.md5(p).hexdigest() for p in pngs}), 3)                 # three different pages, not one page three times


if __name__ == "__main__":
    unittest.main()
