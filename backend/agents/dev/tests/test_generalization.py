"""Topic-independence checks: the template must not hardcode text from the textbook demo.
Run: PYTHONPATH=. python3 -m unittest backend.agents.dev.tests.test_generalization -v"""
import json, re, unittest
from pathlib import Path
from backend.agents.dev import codegen

ROOT = Path(__file__).resolve().parents[4]
FIX = ROOT / "poc-runtime/fixtures"
# fixtures that deliberately contain an honest gap / fake feature (used by test_quality_components and test_audit)
GAP_FIXTURES = {"tools_design_spec.json", "fake_design_spec.json", "translate_design_spec.json"}


def vocab_specs():
    return [f for f in sorted(FIX.glob("*_design_spec.json")) if f.name not in GAP_FIXTURES]


class Generalization(unittest.TestCase):
    def test_template_has_no_topic_specific_defaults(self):
        ui = (ROOT / "poc-runtime/template/src/lib/ui.jsx").read_text(encoding="utf-8")
        for word in ("上架中", "待回覆", "書", "交換"):
            self.assertNotIn(word, ui, f"template hardcodes {word!r}")

    def test_all_fixtures_generate_without_warnings(self):
        for f in vocab_specs():
            _, feats, warns = codegen.generate(json.loads(f.read_text(encoding="utf-8")))
            self.assertEqual([w for w in warns if not w.startswith(codegen.STYLE_NOTE)], [], f.name); self.assertTrue(feats)

    def _page_with(self, spec, ctype):
        for i, p in enumerate(spec["pages"]):
            for c in p["components"]:
                if isinstance(c, dict) and c.get("type") == ctype:
                    return i, c
        self.fail(f"no {ctype} component in spec")

    def test_status_only_when_spec_says_so(self):
        spec = json.loads((FIX / "petsitting_design_spec.json").read_text(encoding="utf-8"))
        i, form = self._page_with(spec, "form")
        form.pop("default_status", None)
        files, _, _ = codegen.generate(spec)
        self.assertIn("defaultStatus={undefined}", files[f"src/generated/pages/Page{i}.jsx"])

    def test_non_string_attributes_are_valid_jsx(self):
        # regression: record_id=1 used to be emitted as `recordId=1` (invalid JSX) and silently became a stub page
        spec = json.loads((FIX / "coffee_design_spec.json").read_text(encoding="utf-8"))
        i, detail = self._page_with(spec, "detail")
        detail["record_id"] = 1
        files, _, _ = codegen.generate(spec)
        src = "".join(files[k] for k in files if k.endswith(".jsx"))
        self.assertIn("recordId={1}", src); self.assertNotRegex(src, r"=\d")

    def test_unsupported_content_produces_warnings_not_errors(self):
        spec = json.loads((FIX / "petsitting_design_spec.json").read_text(encoding="utf-8"))
        i, lst = self._page_with(spec, "list")
        lst["row_actions"] = [{"label": "x", "kind": "explode"}]
        spec["data_model"]["sitters"]["rows"][0]["image"] = "https://example.com/a.png"
        _, _, warns = codegen.generate(spec)
        self.assertTrue(any("explode" in w for w in warns)); self.assertTrue(any("外部網址" in w for w in warns))

    def test_date_field_type_is_passed_through(self):
        spec = json.loads((FIX / "petsitting_design_spec.json").read_text(encoding="utf-8"))
        i, _ = self._page_with(spec, "form")
        files, _, _ = codegen.generate(spec)
        self.assertIn('"type": "date"', files[f"src/generated/pages/Page{i}.jsx"])


if __name__ == "__main__":
    unittest.main()


class CustomPhase0(unittest.TestCase):
    def test_custom_and_unknown_become_placeholders_and_gap_records(self):
        spec = json.loads((FIX / "petsitting_design_spec.json").read_text(encoding="utf-8"))
        comps = spec["pages"][0]["components"]
        comps += [{"type": "custom", "name": "寵物體重計算機", "description": "輸入體重算每日價格", "acceptance_ids": ["AC-9"]},
                  {"type": "carousel", "name": "輪播"}, "地圖"]
        files, _, warns, gaps = codegen.generate_full(spec)
        self.assertEqual([(g["kind"], g["name"]) for g in gaps],
                         [("自訂元件", "寵物體重計算機"), ("未知元件類型", "carousel"), ("字串元件", "地圖")])
        self.assertEqual(gaps[0]["acceptance_ids"], ["AC-9"]); self.assertEqual(gaps[0]["page"], spec["pages"][0]["name"])
        self.assertEqual(sum("[詞彙表缺口]" in w for w in warns), 3)
        self.assertIn("CustomPlaceholder", files["src/generated/pages/Page0.jsx"])
        self.assertEqual(codegen.generate(spec)[2], warns)                    # 3-tuple API unchanged

    def test_no_gaps_for_vocabulary_specs(self):
        for f in vocab_specs():
            self.assertEqual(codegen.generate_full(json.loads(f.read_text(encoding="utf-8")))[3], [], f.name)
