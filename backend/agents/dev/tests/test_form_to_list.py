"""Class: form -> data -> list. Whatever variant shows the list (cards, list, compact, timeline, calendar, map) a record added by a form is visible at once,
even when the form has no field the variant needs (no date for a calendar); success_to /x/1 shows the NEW record; derived card values follow the data."""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#CFE9EA", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "12px"}
ROWS = [{"id": 1, "title": "舊的一筆", "date": "2027-05-01", "place": "甲地"}, {"id": 2, "title": "舊的二筆", "date": "2027-05-20", "place": "乙地"}]
VARIANTS = [("card_grid", None), ("card_grid", "compact"), ("card_grid", "calendar"), ("card_grid", "map"), ("list", None), ("list", "timeline"), ("list", "calendar"), ("list", "map")]


def spec(comp, form_fields, success_to="/logs"):
    return {"app_name": "測試", "chosen_style": {"tokens": TOK}, "layout": {"archetype": "catalog", "nav": "top", "variants": {}}, "data_model": {"logs": {"rows": ROWS}},
            "pages": [{"name": "日誌", "route": "/logs", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar"},
                       {"type": "form", "collection": "logs", "submit_label": "儲存", "success_message": "已儲存", "success_to": success_to, "fields": form_fields}, comp]}]}


FIELDS_NO_DATE = [{"name": "title", "label": "標題", "type": "text", "required": True}]
FIELDS_DATE_FAR = FIELDS_NO_DATE + [{"name": "date", "label": "日期", "type": "date"}]


class FormToList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.store = VersionStore(Path(cls.tmp.name)); cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def go(self, pid, steps):
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{pid}/v1/", [{"action": "goto", "value": "#/logs?drawer=closed"}] + steps, Path(self.tmp.name) / pid, step_timeout_ms=5000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    def test_new_record_is_visible_in_every_list_variant(self):
        for t, var in VARIANTS:
            for fname, fields, extra in (("nodate", FIELDS_NO_DATE, []), ("farday", FIELDS_DATE_FAR, [{"action": "fill", "selector": "input[name=date]", "value": "2027-09-09"}])):
                with self.subTest(f"{t}/{var}/{fname}"):
                    comp = {"type": t, "collection": "logs", "title_field": "title", **({"variant": var} if var else {}), **({"date_field": "date"} if var == "calendar" or t == "list" else {}), **({"place_field": "place"} if var == "map" else {})}
                    pid = f"v_{t}_{var}_{fname}"
                    self.assertEqual(agent.build_poc(spec(comp, fields), project_id=pid, store=self.store, serve=False)["status"], "success")
                    r = self.go(pid, [{"action": "fill", "selector": "input[name=title]", "value": "剛新增的標題"}] + extra + [{"action": "click", "selector": "role=button[name=儲存]"}, {"action": "wait", "value": "400"}])
                    self.assertIn("剛新增的標題", r["steps"][-1]["visible_text"])

    def test_success_to_literal_id_shows_the_new_record(self):
        sp = spec({"type": "list", "collection": "logs", "title_field": "title"}, FIELDS_NO_DATE, success_to="/card/1")
        sp["pages"].append({"name": "卡", "route": "/card/:id", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar"}, {"type": "detail", "collection": "logs", "title_field": "title", "fields": []}]})
        self.assertEqual(agent.build_poc(sp, project_id="sto", store=self.store, serve=False)["status"], "success")
        r = self.go("sto", [{"action": "fill", "selector": "input[name=title]", "value": "我自己填的"}, {"action": "click", "selector": "role=button[name=儲存]"}, {"action": "wait", "value": "400"}])
        t = r["steps"][-1]["visible_text"]
        self.assertIn("我自己填的", t); self.assertNotIn("舊的一筆", t)

    def test_derived_card_values_count_related_rows_and_compare(self):
        sp = spec({"type": "card_grid", "collection": "events", "title_field": "title", "variant": "compact", "badge_field": "status", "meta": [
            {"label": "名額上限", "field": "capacity"}, {"label": "已報名人數", "count_of": {"collection": "logs", "match": {"title": "title"}}},
            {"label": "狀態", "compare": {"left": {"count_of": {"collection": "logs", "match": {"title": "title"}}}, "right": "capacity", "if_ge": "額滿", "else": "可報名"}}]}, FIELDS_NO_DATE)
        sp["data_model"]["events"] = {"rows": [{"id": 1, "title": "甲活動", "capacity": 1}, {"id": 2, "title": "乙活動", "capacity": 5}]}
        sp["data_model"]["logs"] = {"rows": [{"id": 1, "title": "甲活動"}]}
        self.assertEqual(agent.build_poc(sp, project_id="der", store=self.store, serve=False)["status"], "success")
        r = self.go("der", [])
        t = r["steps"][0]["visible_text"].replace("\n", " ")
        self.assertIn("名額上限 1", t); self.assertIn("已報名人數 1", t); self.assertIn("已報名人數 0", t)           # compact shows EVERY listed field
        self.assertIn("狀態 額滿", t); self.assertIn("狀態 可報名", t)
        r = self.go("der", [{"action": "fill", "selector": "input[name=title]", "value": "乙活動"}, {"action": "click", "selector": "role=button[name=儲存]"}, {"action": "wait", "value": "300"}])
        self.assertIn("已報名人數 1", r["steps"][-1]["visible_text"].replace("\n", " "))                                   # follows the data


if __name__ == "__main__":
    unittest.main()
