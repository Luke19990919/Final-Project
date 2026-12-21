"""search.button_label / filter.apply_label: an optional submit-style button with the exact label; results stay applied; absent = unchanged."""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#CFE9EA", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "12px"}
ROWS = [{"id": 1, "name": "A101", "building": "教學大樓"}, {"id": 2, "name": "B202", "building": "圖書館"}, {"id": 3, "name": "A103", "building": "教學大樓"}]


def spec(search, flt):
    return {"app_name": "測試", "chosen_style": {"tokens": TOK}, "layout": {"archetype": "catalog", "nav": "top", "variants": {}}, "data_model": {"rooms": {"rows": ROWS}},
            "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar"}, search, flt, {"type": "card_grid", "collection": "rooms", "title_field": "name"}]}]}


class ApplyButtons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.store = VersionStore(Path(cls.tmp.name)); cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        for k, (a, b) in {"with": ({"type": "search", "button_label": "查詢"}, {"type": "filter", "field": "building", "apply_label": "套用篩選"}),
                          "without": ({"type": "search"}, {"type": "filter", "field": "building"})}.items():
            assert agent.build_poc(spec(a, b), project_id=k, store=cls.store, serve=False)["status"] == "success", k

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def run_(self, k, steps):
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{k}/v1/", [{"action": "goto", "value": "#/?drawer=closed"}] + steps, Path(self.tmp.name) / k, step_timeout_ms=5000)
        self.assertEqual(r["console_errors"], [])
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        return r

    def test_buttons_exist_apply_and_keep_results(self):
        self.run_("with", [{"action": "click", "selector": "role=button[name=教學大樓]"}, {"action": "click", "selector": "role=button[name=套用篩選]"},
                           {"action": "assert_visible", "selector": "[data-testid=apply-status]"}, {"action": "assert_count", "selector": "testid=card", "value": "2"},
                           {"action": "fill", "selector": "input[aria-label=搜尋]", "value": "A101"}, {"action": "click", "selector": "role=button[name=查詢]"},
                           {"action": "assert_count", "selector": "testid=card", "value": "1"}, {"action": "assert_visible", "selector": "[data-testid=apply-status]"}])

    def test_absent_labels_change_nothing(self):
        self.run_("without", [{"action": "assert_count", "selector": "[data-testid=search-apply], [data-testid=filter-apply]", "value": "0"},
                              {"action": "click", "selector": "role=button[name=教學大樓]"}, {"action": "assert_count", "selector": "testid=card", "value": "2"}])


if __name__ == "__main__":
    unittest.main()
