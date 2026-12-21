"""A bare number on a card/list row must carry its field name and unit (class: numeric field shown without meaning), in every slot a card shows a field."""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#CFE9EA", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "12px"}
FORM = {"type": "form", "collection": "logs", "submit_label": "存", "success_message": "ok", "fields": [
    {"name": "name", "label": "項目", "type": "text"}, {"name": "kcal", "label": "熱量", "type": "number", "unit": "大卡"},
    {"name": "weight", "label": "重量", "type": "number", "unit": "公斤"}, {"name": "count", "label": "次數", "type": "number"}]}
ROWS = [{"id": 1, "name": "深蹲", "kcal": 850, "weight": 60, "count": 12}]


def spec(comps):
    return {"app_name": "測試", "chosen_style": {"tokens": TOK}, "layout": {"archetype": "catalog", "nav": "top", "variants": {}}, "data_model": {"logs": {"rows": ROWS}},
            "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar"}] + comps}, {"name": "新增", "route": "/new", "purpose": "p", "maps_to_feature": "f", "components": [FORM]}]}


CASES = {   # slot -> (components, text that must appear)
    "subtitle": ([{"type": "card_grid", "collection": "logs", "title_field": "name", "subtitle_field": "kcal"}], "熱量 850 大卡"),
    "badge": ([{"type": "card_grid", "collection": "logs", "title_field": "name", "badge_field": "weight"}], "重量 60 公斤"),
    "meta_no_label": ([{"type": "card_grid", "collection": "logs", "title_field": "name", "meta": [{"field": "kcal"}]}], "熱量"),
    "meta_unit": ([{"type": "card_grid", "collection": "logs", "title_field": "name", "meta": [{"field": "kcal", "label": "熱量"}]}], "850 大卡"),
    "list_subtitle": ([{"type": "list", "collection": "logs", "title_field": "name", "subtitle_field": "weight"}], "重量 60 公斤"),
    "list_meta": ([{"type": "list", "collection": "logs", "title_field": "name", "meta": [{"field": "kcal"}]}], "熱量 850 大卡"),
    "no_unit_still_named": ([{"type": "card_grid", "collection": "logs", "title_field": "name", "subtitle_field": "count"}], "次數 12"),
}


class NumericLabels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.store = VersionStore(Path(cls.tmp.name)); cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        for k, (comps, _) in CASES.items():
            assert agent.build_poc(spec(comps), project_id=k, store=cls.store, serve=False)["status"] == "success", k

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def test_every_slot_names_its_number(self):
        for k, (_, want) in CASES.items():
            with self.subTest(k):
                r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{k}/v1/", [{"action": "goto", "value": "#/?drawer=closed"}, {"action": "wait", "value": "300"}], Path(self.tmp.name) / k, step_timeout_ms=5000)
                self.assertEqual(r["console_errors"], [])
                self.assertIn(want, r["steps"][-1]["visible_text"].replace("\n", " "))

    def test_non_numbers_are_not_touched(self):
        s = spec([{"type": "card_grid", "collection": "logs", "title_field": "name", "subtitle_field": "name"}])
        self.assertEqual(codegen._field_info(s)["kcal"], {"label": "熱量", "unit": "大卡"})


if __name__ == "__main__":
    unittest.main()
