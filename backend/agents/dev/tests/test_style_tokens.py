"""Large-text style tokens: tokens.font_size reaches the POC and does not break the layout."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.audit import audit_poc

FIX = ROOT / "poc-runtime/fixtures"


def spec(size):
    s = json.loads((FIX / "tools_design_spec.json").read_text(encoding="utf-8"))
    s.setdefault("chosen_style", {"id": "x", "name": "x", "tokens": {}}).setdefault("tokens", {})["font_size"] = size
    return s


class FontSize(unittest.TestCase):
    def test_token_becomes_a_theme_variable(self):
        files, _, warns, _ = codegen.generate_full(spec("22px"))
        self.assertIn("--c-font-size: 22px;", files["src/generated/theme.css"])
        self.assertFalse([w for w in warns if "font_size" in w])

    def test_unsafe_or_out_of_range_sizes_are_ignored_with_a_warning(self):
        for bad in ("2px", "99px", "22", "22px;color:red", "1rem"):
            files, _, warns, _ = codegen.generate_full(spec(bad))
            self.assertNotIn("--c-font-size", files["src/generated/theme.css"], bad)
            self.assertTrue([w for w in warns if "font_size" in w], bad)

    def test_heading_weight_token(self):
        s = spec("22px"); s["chosen_style"]["tokens"]["font_weight_heading"] = "900"
        css = codegen.generate_full(s)[0]["src/generated/theme.css"]
        self.assertIn("--c-font-weight-heading: 900;", css); self.assertIn("h1, h2, h3 { font-weight: var(--c-font-weight-heading) !important; }", css)
        for bad in ("bold", "950", "9000", "900;x"):
            s["chosen_style"]["tokens"]["font_weight_heading"] = bad
            files, _, warns, _ = codegen.generate_full(s)
            self.assertNotIn("font-weight-heading", files["src/generated/theme.css"], bad); self.assertTrue([w for w in warns if "font_weight_heading" in w], bad)

    def test_template_scales_from_the_variable(self):
        self.assertIn("font-size: var(--c-font-size, 16px)", (ROOT / "poc-runtime/template/src/index.css").read_text(encoding="utf-8"))

    def test_24px_does_not_overflow_a_phone_screen(self):
        with tempfile.TemporaryDirectory() as d:
            store = VersionStore(Path(d)); srv = PreviewServer(Path(d), port=0).start()
            try:
                s = spec("24px")
                b = agent.build_poc(s, project_id="big", store=store, serve=False)
                r = audit_poc(f"http://127.0.0.1:{srv.port}/preview/big/{b['version']}/", spec=s, time_limit=40)
            finally:
                srv.stop()
        self.assertEqual([i for p in r["pages"] for i in p["issues"] if "overflow" in i], [])


if __name__ == "__main__":
    unittest.main()
