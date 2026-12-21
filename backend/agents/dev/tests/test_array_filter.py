"""prj_0cc1abfc6f: a filter on an array field (tags) crashed codegen (unhashable list) and could not filter at runtime."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

SPEC = json.loads((ROOT / "poc-runtime/fixtures/translate_design_spec.json").read_text(encoding="utf-8"))


class Distinct(unittest.TestCase):
    def test_arrays_are_flattened_and_nothing_can_crash(self):
        rows = [{"t": ["科技", "職場英文"]}, {"t": ["科技"]}, {"t": []}, {"t": None}, {"t": 3}, {"t": {"a": 1}}, {"t": [["x"], {"y": 1}, "  效率 "]}, {"other": 1}, "junk"]
        self.assertEqual(codegen._distinct(rows, "t"), sorted(["科技", "職場英文", "3", "效率"]))
        self.assertEqual(codegen._distinct([], "t"), [])

    def test_codegen_of_array_filter_does_not_raise_and_infers_collection(self):
        files, _, warnings, _ = codegen.generate_full(SPEC)
        page = next(v for k, v in files.items() if "Page3" in k)            # /history
        self.assertIn('field="tags"', page)
        self.assertIn('"科技"', page); self.assertIn('"效率"', page)            # options inferred though the filter has no collection

    def test_filter_on_a_field_nobody_has_warns_instead_of_failing_silently(self):
        spec = json.loads(json.dumps(SPEC))
        for p in spec["pages"]:
            for c in p["components"]:
                if isinstance(c, dict) and c.get("type") == "filter":
                    c["field"] = "nonexistent"
        _, _, warnings, _ = codegen.generate_full(spec)
        self.assertTrue(any("nonexistent" in w and "選項是空的" in w for w in warnings))


class RuntimeFilter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        spec = json.loads(json.dumps(SPEC))
        spec["data_model"]["history"]["rows"].append({"id": 3, "title": "Deadline", "translation": "截止日", "ai_explanation": "x", "tags": ["效率", "職場英文"], "date": "2027-06-02", "emoji": "⏰"})
        cls.b = agent.build_poc(spec, project_id="tr", store=store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/tr/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def test_build_succeeds_without_stub_pages(self):
        self.assertEqual(self.b["status"], "success")
        self.assertFalse(any("占位頁" in n for n in self.b["known_limitations"]))

    def test_history_filter_by_array_tag(self):
        r = run_steps(self.url, [
            {"action": "goto", "value": "#/history"},
            {"action": "assert_count", "selector": "testid=card", "value": "3"},
            {"action": "click", "selector": "role=button[name=職場英文]"},
            {"action": "assert_count", "selector": "testid=card", "value": "1"},
            {"action": "assert_text", "value": "Deadline"},
            {"action": "click", "selector": "role=button[name=效率]"},
            {"action": "assert_count", "selector": "testid=card", "value": "2"},      # 2 rows contain 效率 (one has two tags)
            {"action": "click", "selector": "role=button[name=科技]"},
            {"action": "assert_count", "selector": "testid=card", "value": "1"},
            {"action": "screenshot", "note": "filtered"},
            {"action": "click", "selector": "role=button[name=全部]"},
            {"action": "assert_count", "selector": "testid=card", "value": "3"},
            {"action": "fill", "selector": "input[aria-label=搜尋]", "value": "職場英文"},                  # search hits values inside the array too
            {"action": "assert_count", "selector": "testid=card", "value": "1"}], Path(self.tmp.name) / "s", step_timeout_ms=4000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])

    def test_array_values_are_shown_as_capsule_chips(self):
        """AC-9: every tag is its own rounded, outlined, spaced capsule (not glued text) on cards, lists and detail."""
        r = run_steps(self.url, [{"action": "goto", "value": "#/history"},
                                 {"action": "assert_count", "selector": "testid=chip", "value": "4"},                # 1 + 1 + 2 tags on 3 cards
                                 {"action": "screenshot", "note": "chips"}], Path(self.tmp.name) / "d", step_timeout_ms=4000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])                                                                      # valid DOM nesting
        self.assertNotIn("效率職場英文", r["steps"][0]["visible_text"])
        self.assertEqual(r["steps"][1]["ok"], True)          # 4 separate chip elements (one per tag), see the screenshot for the look

    def test_card_meta_label_never_wraps_but_long_values_do(self):
        ui = (ROOT / "poc-runtime/template/src/lib/ui.jsx").read_text(encoding="utf-8")
        line = next(l for l in ui.split("\n") if "whitespace-nowrap shrink-0" in l and "{m.label" in l and "</dt>" in l)
        self.assertIn("whitespace-nowrap", line); self.assertIn("shrink-0", line); self.assertIn("break-words", line)

    def test_chip_style_is_the_themed_capsule(self):
        import subprocess
        ui = (ROOT / "poc-runtime/template/src/lib/ui.jsx").read_text(encoding="utf-8")
        self.assertIn("rounded-full", ui.split("export const CHIP =")[1].split("\n")[0])
        self.assertIn("border-accent", ui.split("export const CHIP =")[1].split("\n")[0])
        self.assertIn("gap-1.5", ui.split("export function Chips")[1].split("\n")[2])

    def test_tag_added_at_runtime_appears_in_the_filter_and_filters(self):
        """prj_0cc1abfc6f AC-2 / AC-8: add 職場英文 with tag_editor -> the filter lists it at once -> clicking it leaves only that record."""
        spec = json.loads(json.dumps(SPEC))
        for p in spec["pages"]:
            if p["route"] == "/tags":
                p["components"] = [c for c in p["components"] if not (isinstance(c, dict) and c.get("type") == "custom")]
        store = VersionStore(Path(self.tmp.name))
        agent.build_poc(spec, project_id="tr2", store=store, serve=False)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/tr2/v1/", [
            {"action": "goto", "value": "#/tags"},
            {"action": "assert_count", "selector": "role=button[name=職場英文]", "value": "0"},
            {"action": "fill", "selector": 'input[aria-label="Machine Learning 的新標籤"]', "value": "職場英文"},
            {"action": "click", "selector": "role=button[name=新增標籤：Machine Learning]"},
            {"action": "assert_count", "selector": "[data-filter=tags] >> role=button[name=職場英文]", "value": "1"},      # pill appeared immediately
            {"action": "click", "selector": "[data-filter=tags] >> role=button[name=職場英文]"},
            {"action": "assert_count", "selector": "testid=tag-row", "value": "1"},
            {"action": "assert_text", "value": "Machine Learning"}], Path(self.tmp.name) / "rt", step_timeout_ms=4000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])

    def test_tags_page_filter_and_search_also_work(self):
        r = run_steps(self.url, [{"action": "goto", "value": "#/tags"}, {"action": "assert_count", "selector": "testid=tag-row", "value": "3"},
                                 {"action": "click", "selector": "role=button[name=職場英文]"}, {"action": "assert_count", "selector": "testid=tag-row", "value": "1"}],
                      Path(self.tmp.name) / "t", step_timeout_ms=4000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])


if __name__ == "__main__":
    unittest.main()
