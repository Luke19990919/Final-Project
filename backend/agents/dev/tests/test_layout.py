"""design_spec.layout: archetype / nav / variants. Unknown values fall back to today's look; each variant really renders."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}
ROWS = [{"id": 1, "title": "降血壓藥", "date": "2026-12-24", "time": "08:00", "lat": 25.04, "lng": 121.5},
        {"id": 2, "title": "維他命", "date": "2026-12-24", "time": "20:00", "lat": 25.05, "lng": 121.55},
        {"id": 3, "title": "回診", "date": "2026-12-28", "time": "09:30", "lat": 25.03, "lng": 121.52}]
FIELDS = [{"name": f"f{i}", "label": f"欄位{i}", "type": "text", "required": i == 1} for i in range(1, 5)]


def spec(layout=None, **extra):
    s = {"app_name": "測試", "chosen_style": {"tokens": TOK}, "data_model": {"items": {"rows": ROWS}},
         "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [
                       {"type": "navbar"}, {"type": "hero", "title": "歡迎", "subtitle": "副標", "cta": {"label": "開始", "to": "/form"}},
                       {"type": "card_grid", "collection": "items", "title_field": "title", "meta": [{"field": "date", "label": "日期"}, {"field": "time", "label": "時間"}]},
                       {"type": "list", "collection": "items", "title_field": "title", "subtitle_field": "date"}]},
                   {"name": "表單", "route": "/form", "purpose": "p", "maps_to_feature": "g", "components": [
                       {"type": "navbar"}, {"type": "form", "collection": "items", "submit_label": "儲存", "success_message": "已儲存", "fields": FIELDS}]}]}
    if layout is not None:
        s["layout"] = layout
    s.update(extra)
    return s


class NormalizeLayout(unittest.TestCase):
    def test_missing_or_unknown_falls_back(self):
        w = []
        self.assertEqual(codegen.normalize_layout({}, w), {"archetype": "catalog", "nav": "top", "variants": {}})
        r = codegen.normalize_layout({"layout": {"archetype": "x", "nav": "y", "variants": {"card_grid": "zzz", "list": "timeline", "nope": "a"}}}, w)
        self.assertEqual(r, {"archetype": "catalog", "nav": "top", "variants": {"list": "timeline"}})
        self.assertEqual(len(w), 4)


class Rendered(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def run_layout(self, pid, layout, steps, viewport=(1280, 800)):
        agent.build_poc(spec(layout), project_id=pid, store=self.store, serve=False)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{pid}/v1/", [{"action": "goto", "value": "#/"}] + steps, Path(self.tmp.name) / pid, viewport=viewport, step_timeout_ms=6000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    def test_default_is_unchanged(self):
        self.run_layout("d", None, [{"action": "assert_count", "selector": "[data-testid=tabbar]", "value": "0"},
                                    {"action": "assert_count", "selector": "[data-archetype=catalog]", "value": "1"},
                                    {"action": "assert_count", "selector": "[data-variant=grid]", "value": "1"}])

    def test_bottom_tabs_sidebar_and_none(self):
        self.run_layout("bt", {"archetype": "feed", "nav": "bottom_tabs"}, [{"action": "assert_visible", "selector": "[data-testid=tabbar]"},
                                                                           {"action": "click", "selector": "[data-testid=tabbar] >> text=表單"}, {"action": "assert_visible", "selector": "form"}])
        self.run_layout("sb", {"archetype": "dashboard", "nav": "sidebar"}, [{"action": "assert_count", "selector": "[data-nav=sidebar]", "value": "1"},
                                                                            {"action": "assert_count", "selector": "[data-testid=tabbar]", "value": "0"}])
        self.run_layout("no", {"nav": "none"}, [{"action": "assert_count", "selector": "[data-testid=navbar] a[href='#/form']", "value": "0"}])

    def test_card_grid_and_hero_variants(self):
        self.run_layout("cv", {"archetype": "dashboard", "variants": {"card_grid": "compact", "list": "timeline", "hero": "split"}},
                        [{"action": "assert_count", "selector": "[data-variant=compact]", "value": "1"}, {"action": "assert_count", "selector": "[data-variant=split]", "value": "1"},
                         {"action": "assert_count", "selector": "[data-view=timeline]", "value": "1"}])
        self.run_layout("fv", {"archetype": "feed"}, [{"action": "assert_count", "selector": "[data-variant=feed]", "value": "1"}, {"action": "assert_count", "selector": "[data-variant=minimal]", "value": "1"}])

    def test_dashboard_home_has_summary_numbers_from_the_demo_data(self):
        s = spec({"archetype": "dashboard"})
        s["data_model"]["items"]["rows"] = [{"id": 1, "title": "甲", "price": 100, "kind": "A"}, {"id": 2, "title": "乙", "price": 250, "kind": "A"}, {"id": 3, "title": "丙", "price": 400, "kind": "B"}]
        s["pages"][0]["components"][2]["meta"] = [{"field": "price", "label": "金額"}]
        agent.build_poc(s, project_id="stat", store=self.store, serve=False)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/stat/v1/", [
            {"action": "goto", "value": "#/"},
            {"action": "assert_text", "selector": "[data-testid=stat-cards]", "value": "金額合計"}, {"action": "assert_text", "selector": "[data-testid=stat-cards]", "value": "750"},
            {"action": "assert_text", "selector": "[data-testid=stat-cards]", "value": "3筆"},
            {"action": "assert_text", "selector": "[data-testid=stat-note]", "value": "示範資料"},
            {"action": "assert_count", "selector": "[data-testid=stat-card]", "value": "4"}], Path(self.tmp.name) / "stat", step_timeout_ms=6000)       # count, sum, kind A=2, kind B=1
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        files, _, _, _ = codegen.generate_full(spec({"archetype": "catalog"}))
        self.assertNotIn("StatCards collection", files["src/generated/pages/Page0.jsx"])                     # only dashboards get the row

    def test_summary_cards_never_show_raw_english_field_names(self):
        s = spec({"archetype": "dashboard"})
        s["data_model"]["items"]["rows"] = [{"id": 1, "title": "甲", "price": 100, "trade": "可賣可換"}, {"id": 2, "title": "乙", "price": 250, "trade": "只賣"}, {"id": 3, "title": "丙", "price": 90, "trade": "可賣可換"}]
        agent.build_poc(s, project_id="stat2", store=self.store, serve=False)       # no label for price or trade anywhere
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/stat2/v1/", [{"action": "goto", "value": "#/"},
                      {"action": "assert_text", "selector": "[data-testid=stat-cards]", "value": "可賣可換"}], Path(self.tmp.name) / "stat2", step_timeout_ms=6000)
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        txt = Path(self.tmp.name, "stat2")
        html = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/stat2/v1/", [{"action": "goto", "value": "#/"}, {"action": "assert_count", "selector": "[data-testid=stat-card]", "value": "3"}], txt, step_timeout_ms=6000)
        self.assertEqual([(x["action"], x["error"]) for x in html["steps"] if not x["ok"]], [])        # count + two categories (no price card, no 'trade：' prefix)
        bad = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/stat2/v1/", [{"action": "goto", "value": "#/"}, {"action": "assert_text", "selector": "[data-testid=stat-cards]", "value": "trade"}], txt, step_timeout_ms=1500)
        self.assertFalse(all(x["ok"] for x in bad["steps"]))

    def test_dashboard_without_numeric_fields_shows_only_counts(self):
        self.run_layout("stat0", {"archetype": "dashboard"}, [{"action": "assert_text", "selector": "[data-testid=stat-cards]", "value": "3筆"}, {"action": "assert_text", "selector": "[data-testid=stat-cards]", "value": "示範資料"}])

    def test_calendar_view_lists_the_selected_day(self):
        self.run_layout("cal", {"archetype": "calendar", "variants": {"list": "calendar"}}, [
            {"action": "assert_visible", "selector": "[data-testid=cal-month]"},
            {"action": "assert_text", "selector": "[data-testid=cal-sel]", "value": "12月24日（2 筆）"},
            {"action": "click", "selector": "[data-testid=cal-day][aria-label^='12月28日']"},
            {"action": "assert_text", "selector": "[data-testid=cal-sel]", "value": "12月28日（1 筆）"},
            {"action": "click", "selector": "[data-testid=cal-day][aria-label='12月26日']"},
            {"action": "assert_visible", "selector": "[data-testid=cal-empty]"}])

    def test_map_view_is_labelled_schematic_and_pins_select_rows(self):
        self.run_layout("map", {"archetype": "map_list"}, [
            {"action": "assert_text", "selector": "[data-testid=map-note]", "value": "示意地圖"},
            {"action": "assert_count", "selector": "[data-testid=map-pin]", "value": "6"},       # card_grid and list both render a map
            {"action": "click", "selector": "[data-testid=map-pin] >> nth=1"},
            {"action": "assert_count", "selector": "[data-selected=true]", "value": "1"}])

    def test_stepped_form_checks_each_step_and_submits_at_the_end(self):
        self.run_layout("st", {"archetype": "wizard"}, [
            {"action": "goto", "value": "#/form"},
            {"action": "assert_text", "selector": "[data-testid=form-steps]", "value": "第 1 步，共 2 步"},
            {"action": "click", "selector": "[data-testid=form-next]"},                           # f1 is required and empty -> stays
            {"action": "assert_text", "selector": "[role=alert]", "value": "請填寫欄位1"},
            {"action": "fill", "selector": "input[name=f1]", "value": "甲"},
            {"action": "click", "selector": "[data-testid=form-next]"},
            {"action": "assert_text", "selector": "[data-testid=form-steps]", "value": "第 2 步，共 2 步"},
            {"action": "fill", "selector": "input[name=f3]", "value": "丙"},
            {"action": "click", "selector": "role=button[name=儲存]"},
            {"action": "assert_visible", "selector": "[data-testid=toast]"}])

    def test_wizard_progress_follows_the_nav_order(self):
        self.run_layout("wz", {"archetype": "wizard"}, [{"action": "assert_text", "selector": "[data-testid=wizard-progress]", "value": "步驟 1 / 2"}])


if __name__ == "__main__":
    unittest.main()
