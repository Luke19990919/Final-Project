"""feed / calendar homes are rebuilt (collection first, form folded into one button), and token-implied personality reaches theme.css."""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}
ROWS = [{"id": 1, "title": "降血壓藥", "owner": "王媽媽", "date": "2026-12-24"}, {"id": 2, "title": "回診", "owner": "李爸爸", "date": "2026-12-28"}]


def spec(arch):
    return {"app_name": "測試", "chosen_style": {"tokens": TOK}, "layout": {"archetype": arch, "nav": "top"}, "data_model": {"items": {"rows": ROWS}},
            "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [
                {"type": "navbar"}, {"type": "form", "collection": "items", "submit_label": "儲存", "success_message": "已儲存",
                 "fields": [{"name": "title", "label": "標題", "type": "text", "required": True}]},
                {"type": "card_grid", "collection": "items", "title_field": "title", "subtitle_field": "owner", "meta": [{"field": "date", "label": "日期"}]}]}]}


class Skeletons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        for a in ("feed", "calendar", "catalog"):
            agent.build_poc(spec(a), project_id=a, store=cls.store, serve=False)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def go(self, pid, steps, q=""):
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{pid}/v1/", [{"action": "goto", "value": f"#/{q}"}] + steps, Path(self.tmp.name) / (pid + q.replace("?", "_")), step_timeout_ms=5000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        return r

    def test_feed_posts_first_composer_folded(self):
        r = self.go("feed", [{"action": "assert_visible", "selector": "[data-testid=composer-open]"}, {"action": "assert_count", "selector": "[data-testid=feed-head]", "value": "2"},
                             {"action": "assert_count", "selector": "form input[name=title]:visible", "value": "0"},
                             {"action": "click", "selector": "[data-testid=composer-open]"}, {"action": "assert_visible", "selector": "form input[name=title]"}], "?composer=closed")
        order = r["steps"][1]["visible_text"]
        self.assertLess(order.index("發一則"), order.index("王媽媽"))

    def test_automation_starts_expanded_so_acceptance_can_fill_the_form(self):
        self.go("feed", [{"action": "fill", "selector": "form input[name=title]", "value": "你好"}])

    def test_calendar_month_grid_leads_and_form_is_one_button(self):
        self.go("calendar", [{"action": "assert_visible", "selector": "[data-view=calendar]"}, {"action": "assert_visible", "selector": "[data-testid=composer-open]"},
                             {"action": "click", "selector": "[data-testid=cal-day]:has-text('24')"}], "?composer=closed")

    def test_catalog_is_untouched(self):
        self.go("catalog", [{"action": "assert_count", "selector": "[data-testid=composer]", "value": "0"}, {"action": "assert_visible", "selector": "form input[name=title]"}])


def spec2():
    rows = [{"id": i, "title": f"事項{i}", "owner": n, "text": f"內文{i}", "ts": f"{i} 分鐘前", "date": f"2026-12-{20 + i}", "amount": 100 * i, "type": "支出" if i % 2 else "收入", "cat": "甲" if i < 3 else "乙"}
            for i, n in enumerate(["阿一", "阿二", "阿三", "阿四"], 1)]
    return {"app_name": "測試", "chosen_style": {"tokens": TOK}, "layout": {"archetype": "feed", "nav": "top"}, "data_model": {"items": {"rows": rows}},
            "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [
                {"type": "navbar"},
                {"type": "kpi", "items": [{"label": "支出合計", "collection": "items", "agg": "sum", "field": "amount", "where": {"type": "支出"}, "prefix": "NT$ ", "tone": "danger"},
                                          {"label": "結餘", "collection": "items", "agg": "net", "field": "amount", "by": "type", "plus": ["收入"], "minus": ["支出"], "prefix": "NT$ "},
                                          {"label": "筆數", "collection": "items", "agg": "count"}]},
                {"type": "chart", "kind": "donut", "title": "各分類", "collection": "items", "group_by": "cat", "agg": "sum", "field": "amount"},
                {"type": "chart", "kind": "bar", "title": "每日", "collection": "items", "group_by": "date", "agg": "sum", "field": "amount"},
                {"type": "card_grid", "collection": "items", "variant": "feed", "lead": True, "limit": 2, "title_field": "title", "avatar_field": "owner", "body_field": "text", "time_field": "ts"},
                {"type": "form", "collection": "items", "placement": "drawer", "drawer_label": "＋ 發佈", "submit_label": "發佈", "success_message": "ok",
                 "fields": [{"name": "title", "label": "標題", "type": "text", "required": True}]}]}]}


class NewComponents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        cls.b = agent.build_poc(spec2(), project_id="n", store=cls.store, serve=False)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def go(self, steps, q=""):
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/n/v1/", [{"action": "goto", "value": f"#/{q}"}] + steps, Path(self.tmp.name) / ("n" + q.replace("?", "_").replace("=", "")), step_timeout_ms=5000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    def test_built(self):
        self.assertEqual(self.b["status"], "success")

    def test_kpi_numbers_are_computed_from_the_data(self):
        r = self.go([{"action": "assert_count", "selector": "[data-testid=kpi-card]", "value": "3"}])
        t = r["steps"][0]["visible_text"]
        self.assertIn("NT$ 400", t)                  # 支出: items 1 and 3 -> 100 + 300
        self.assertIn("NT$ 200", t)                  # net: 收入 (200 + 400) - 支出 (100 + 300) = 200
        self.assertNotIn("amount", t)

    def test_demo_note_and_whole_dollar_average(self):
        sp = spec2(); sp["pages"][0]["components"][1]["items"].append({"label": "平均", "collection": "items", "agg": "avg", "field": "amount", "prefix": "NT$ "})
        agent.build_poc(sp, project_id="n2", store=self.store, serve=False)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/n2/v1/", [{"action": "goto", "value": "#/"}, {"action": "assert_visible", "selector": "[data-testid=kpi-note]"},
                      {"action": "assert_count", "selector": "[data-testid=chart-note]", "value": "2"}], Path(self.tmp.name) / "n2", step_timeout_ms=5000)
        self.assertEqual([s["error"] for s in r["steps"] if not s["ok"]], [])
        self.assertIn("NT$ 250", r["steps"][0]["visible_text"])             # (100+200+300+400)/4 = 250 -> no decimals

    def test_charts(self):
        self.go([{"action": "assert_count", "selector": "[data-testid=chart]", "value": "2"}, {"action": "assert_visible", "selector": "[data-kind=donut] svg"},
                 {"action": "assert_text", "selector": "[data-kind=donut]", "value": "甲"}])

    def test_feed_fields_and_limit(self):
        r = self.go([{"action": "assert_count", "selector": "[data-testid=feed-head]", "value": "2"}])       # limit 2
        t = r["steps"][0]["visible_text"]
        self.assertIn("阿一", t); self.assertIn("內文1", t); self.assertIn("1 分鐘前", t); self.assertNotIn("事項3", t)

    def test_drawer_is_mounted_closed_for_people_and_open_for_automation(self):
        self.go([{"action": "assert_visible", "selector": "form input[name=title]"}])                          # automation: open
        self.go([{"action": "assert_visible", "selector": "[data-testid=drawer-fab]"}, {"action": "assert_count", "selector": "form input[name=title]:visible", "value": "0"},
                 {"action": "click", "selector": "[data-testid=drawer-fab]"}, {"action": "assert_visible", "selector": "form input[name=title]"},
                 {"action": "click", "selector": "[data-testid=drawer-close]"}, {"action": "assert_visible", "selector": "[data-testid=drawer-fab]"}], "?drawer=closed")

    def test_unknown_placement_warns(self):
        s = spec2(); s["pages"][0]["components"][-1]["placement"] = "float"
        w = codegen.generate_full(s)[2]
        self.assertTrue(any("placement" in x for x in w), w)


class Subtitle(unittest.TestCase):
    def test_purpose_is_never_shown_and_copy_subtitle_is(self):
        tmp = tempfile.TemporaryDirectory()
        store = VersionStore(Path(tmp.name)); srv = PreviewServer(Path(tmp.name), port=0).start()
        try:
            a = spec("catalog"); a["pages"][0]["purpose"] = "支援點擊新增收支1200"; a["pages"][0]["copy"] = {"subtitle": "輕鬆記帳，一目了然"}
            b = spec("catalog"); b["pages"][0]["purpose"] = "支援點擊新增收支1200"
            for pid, sp in (("sa", a), ("sb", b)):
                agent.build_poc(sp, project_id=pid, store=store, serve=False)
            ra = run_steps(f"http://127.0.0.1:{srv.port}/preview/sa/v1/", [{"action": "goto", "value": "#/"}, {"action": "assert_visible", "selector": "[data-testid=page-subtitle]"}], Path(tmp.name) / "sa", step_timeout_ms=5000)
            rb = run_steps(f"http://127.0.0.1:{srv.port}/preview/sb/v1/", [{"action": "goto", "value": "#/"}, {"action": "assert_count", "selector": "[data-testid=page-subtitle]", "value": "0"},
                                                                       {"action": "assert_count", "selector": "main[data-purpose]", "value": "1"}], Path(tmp.name) / "sb", step_timeout_ms=5000)
            for r in (ra, rb):
                self.assertEqual([s_["error"] for s_ in r["steps"] if not s_["ok"]], [])
                self.assertNotIn("1200", r["steps"][0]["visible_text"])
            self.assertIn("輕鬆記帳，一目了然", ra["steps"][0]["visible_text"])
        finally:
            srv.stop(); tmp.cleanup()


class ChatDrawerAndBrand(unittest.TestCase):
    def test_chat_first_offers_the_drawer_as_a_chip_and_brand_is_not_repeated(self):
        tmp = tempfile.TemporaryDirectory()
        store = VersionStore(Path(tmp.name)); srv = PreviewServer(Path(tmp.name), port=0).start()
        try:
            sp = spec("chat_first"); sp["app_name"] = "小幫手"
            sp["pages"][0]["components"] = [{"type": "navbar", "title": "小幫手"}, {"type": "chat_home", "lead": True, "full": True, "fields": [{"id": "title", "label": "標題", "type": "text"}]},
                                            {"type": "form", "collection": "items", "placement": "drawer", "drawer_label": "手動填寫", "submit_label": "存", "success_message": "ok",
                                             "fields": [{"name": "title", "label": "標題", "type": "text"}]}]
            agent.build_poc(sp, project_id="cd", store=store, serve=False)
            r = run_steps(f"http://127.0.0.1:{srv.port}/preview/cd/v1/", [{"action": "goto", "value": "#/?drawer=closed"}, {"action": "wait", "value": "800"},
                          {"action": "assert_count", "selector": "[data-testid=nav-title]", "value": "0"}, {"action": "assert_count", "selector": "[data-testid=drawer-fab]:visible", "value": "0"},
                          {"action": "click", "selector": "[data-testid=chat-open-drawer]"}, {"action": "assert_visible", "selector": "form input[name=title]"}], Path(tmp.name) / "cd", step_timeout_ms=5000)
            self.assertEqual([(s_["action"], s_["error"]) for s_ in r["steps"] if not s_["ok"]], [])
            self.assertEqual(r["steps"][0]["visible_text"].count("小幫手"), 1)
        finally:
            srv.stop(); tmp.cleanup()


class Personality(unittest.TestCase):
    def test_tokens_already_written_by_uiux_imply_a_personality(self):
        sharp = codegen.personality_css({"radius": "0px", "shadow": "none"}, [])
        self.assertIn("border-width:2px", sharp); self.assertIn("border-radius:2px", sharp)
        soft = codegen.personality_css({"radius": "20px", "shadow": "0 2px 4px #000"}, [])
        self.assertIn("border-radius:9999px", soft); self.assertIn("border-color:transparent", soft)
        self.assertEqual(codegen.personality_css({"radius": "10px"}, []), "")            # nothing implied: unchanged look

    def test_explicit_keyword_wins_and_bad_value_warns(self):
        w = []
        css = codegen.personality_css({"card_style": "bold", "radius": "0px", "header": "neon"}, w)
        self.assertIn("4px 4px 0", css); self.assertNotIn("border-width:2px", css)
        self.assertEqual(len(w), 1)

    def test_centered_header(self):
        css = codegen.personality_css({"header": "centered"}, [])
        self.assertIn("font-size:1.5rem", css)
        self.assertIn("position:static", css)                          # a tall transparent sticky bar made page content slide under it
        for h in ("minimal", "centered"):
            self.assertNotIn("background:transparent", codegen.personality_css({"header": h}, []).split("nav[data-testid=navbar]>div")[0])

    def test_bottom_space_for_fixed_bars_survives_density(self):
        css = (ROOT / "poc-runtime/template/src/index.css").read_text(encoding="utf-8")
        for sel in ("tabbar", "drawer-fab", "chat-dock"):
            self.assertRegex(css, r"body:has\(\[data-testid=%s\]\) main \{ padding-bottom: [^;]*!important" % sel)      # density writes !important padding: these must too

    def test_confirm_label_only_on_pages_with_a_chat_home(self):
        css = (ROOT / "poc-runtime/template/src/index.css").read_text(encoding="utf-8")
        self.assertIn('.arch-chat_first:has(> [data-component="chat_home"]) > [data-component="form"]::before', css)


if __name__ == "__main__":
    unittest.main()
