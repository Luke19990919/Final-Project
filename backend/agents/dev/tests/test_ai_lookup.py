"""ai_lookup: 名稱欄位旁的「AI 查詢」鈕，資料是 build 前查好的 lookup_data（有出處連結和日期）；執行時不連網。"""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}
SRC = [{"url": "https://example.org/a", "title": "官方說明", "retrieved_at": "2026-12-20"}]
DATA = {"status": "partial", "searched_at": "2026-12-20", "disclaimer": "僅供參考，請以醫師、藥師說明為準", "note": "", "not_found": ["火星藥"],
        "items": [{"plan_id": "p1", "subject": "維他命C", "aliases": ["維生素C", "Vitamin C"], "topics": {
                       "side": {"found": True, "text": "過量可能腸胃不適", "sources": SRC}, "avoid": {"found": False, "text": "", "sources": []}}},
                  {"plan_id": "p1", "subject": "鈣片", "aliases": [], "topics": {"side": {"found": True, "text": "便秘", "sources": SRC}}},
                  {"plan_id": "p1", "subject": "火星藥", "aliases": [], "topics": {"side": {"found": False, "text": "", "sources": []}}}]}


def spec():
    return {"app_name": "藥安顧", "chosen_style": {"tokens": TOK},
            "lookup_plan": [{"id": "p1", "domain": "medical", "subjects": ["維他命C", "鈣片", "火星藥"], "topics": [{"key": "side", "label": "副作用"}, {"key": "avoid", "label": "禁忌"}]}],
            "pages": [{"name": "新增", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [
                {"type": "navbar"}, {"type": "ai_lookup", "plan_id": "p1"},
                {"type": "form", "collection": "meds", "submit_label": "儲存", "success_message": "ok", "fields": [
                    {"name": "name", "label": "藥名", "type": "text", "required": True}, {"name": "side", "label": "副作用", "type": "text"}, {"name": "avoid", "label": "禁忌", "type": "text"}]}]}]}


class Sanitize(unittest.TestCase):
    def test_topics_without_a_link_and_date_become_not_found(self):
        w = []
        bad = {"status": "ok", "items": [{"plan_id": "p1", "subject": "X", "topics": {"side": {"found": True, "text": "憑空寫的", "sources": []},
                                                                                     "avoid": {"found": True, "text": "有網址沒日期", "sources": [{"url": "https://a.b", "title": "t"}]},
                                                                                     "ok": {"found": True, "text": "好", "sources": SRC}}}]}
        out = codegen.sanitize_lookup(bad, w)
        t = out["items"][0]["topics"]
        self.assertEqual((t["side"]["found"], t["side"]["text"]), (False, ""))
        self.assertFalse(t["avoid"]["found"]); self.assertTrue(t["ok"]["found"])
        self.assertTrue(any("2 筆缺少出處" in x for x in w), w)

    def test_no_data_becomes_an_honest_off_record(self):
        self.assertEqual(codegen.sanitize_lookup(None, [])["status"], "off")


class InThePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        cls.b = agent.build_poc(spec(), project_id="lk", store=cls.store, serve=False, lookup_data=DATA)
        agent.build_poc(spec(), project_id="lk0", store=cls.store, serve=False)               # no data supplied

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def go(self, pid, steps):
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{pid}/v1/", [{"action": "goto", "value": "#/"}] + steps, Path(self.tmp.name) / pid, step_timeout_ms=5000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    def test_build_ok_and_data_file_is_part_of_the_poc(self):
        self.assertEqual(self.b["status"], "success")
        p = Path(self.b["source_path"])
        self.assertTrue((p / "public/data/lookup_data.json").exists() and (p / "src/generated/lookup_data.json").exists())
        self.assertEqual(json.loads((p / "src/generated/lookup_data.json").read_text(encoding="utf-8"))["items"][0]["subject"], "維他命C")

    def test_found_fills_the_fields_with_sources_and_disclaimer(self):
        r = self.go("lk", [{"action": "fill", "selector": "form input[name=name]", "value": "維生素C"}, {"action": "click", "selector": "[data-testid=ai-lookup-btn]"},
                           {"action": "assert_value", "selector": "form input[name=side]", "value": "過量可能腸胃不適"},
                           {"action": "assert_value", "selector": "form input[name=avoid]", "value": ""},                                  # not found: left empty
                           {"action": "assert_visible", "selector": "[data-testid=ai-lookup-source]"}])
        t = r["steps"][-1]["visible_text"]
        self.assertIn("擷取日期 2026-12-20", t); self.assertIn("禁忌：示範版沒有查到資料", t); self.assertIn("僅供參考，請以醫師、藥師說明為準", t)

    def test_unknown_name_says_what_it_can_look_up(self):
        r = self.go("lk", [{"action": "fill", "selector": "form input[name=name]", "value": "阿斯匹靈"}, {"action": "click", "selector": "[data-testid=ai-lookup-btn]"}])
        t = r["steps"][-1]["visible_text"]
        self.assertIn("示範版沒有查到「阿斯匹靈」的資料", t); self.assertIn("示範版只查得到：維他命C、鈣片", t); self.assertNotIn("火星藥、", t)

    def test_empty_name_asks_for_a_name(self):
        r = self.go("lk", [{"action": "click", "selector": "[data-testid=ai-lookup-btn]"}])
        self.assertIn("請先在「藥名」欄位輸入名稱", r["steps"][-1]["visible_text"])

    def test_no_data_is_stated_honestly(self):
        r = self.go("lk0", [{"action": "fill", "selector": "form input[name=name]", "value": "維他命C"}, {"action": "click", "selector": "[data-testid=ai-lookup-btn]"},
                            {"action": "assert_value", "selector": "form input[name=side]", "value": ""}])
        t = r["steps"][-1]["visible_text"]
        self.assertIn("沒有開啟「建置前查資料」", t); self.assertIn("示範版沒有查到資料", t)


if __name__ == "__main__":
    unittest.main()
