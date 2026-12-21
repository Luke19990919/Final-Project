"""Style previews: real screenshots from real builds, computed (never invented) metrics. No model call."""
import json, sys, tempfile, unittest, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import style_previews as sp
from pocrt import VersionStore, PreviewServer

FIX = ROOT / "poc-runtime/fixtures"
WARM = {"primary": "#C2410C", "primary_fg": "#FFFFFF", "bg": "#FFF4E8", "ink": "#2B1A0E", "font_size": "22px"}
DARK = {"primary": "#FFD23F", "primary_fg": "#101114", "bg": "#101114", "ink": "#FFD23F", "font_size": "24px"}


def store_versions(d):
    return [p.name for p in Path(d).glob("*/v*")]


class Metrics(unittest.TestCase):
    def test_contrast_matches_wcag(self):
        self.assertEqual(sp.contrast("#000000", "#FFFFFF"), 21.0)
        self.assertEqual(sp.contrast("#FFFFFF", "#FFFFFF"), 1.0)
        self.assertIsNone(sp.contrast("red", "#FFFFFF"))

    def test_only_computable_metrics_are_returned(self):
        m = sp.metrics_for(WARM)
        self.assertEqual(m["body_px"], 22); self.assertGreater(m["contrast"], 12); self.assertGreater(m["button_contrast"], 4.5)
        self.assertEqual(sp.metrics_for({"ink": "#000"}).get("button_contrast"), None)        # no primary -> no invented number
        self.assertEqual(sp.metrics_for({}), {})

    def test_key_screens_prefer_the_spec_then_home_first(self):
        spec = {"pages": [{"route": "/a", "name": "A", "components": [{}]}, {"route": "/", "name": "首頁", "components": [{}]}, {"route": "/b", "name": "B", "components": []}]}
        self.assertEqual([s["route"] for s in sp.key_screens(spec)], ["/", "/a"])
        spec["key_screens"] = [{"route": "/b", "name": "核心"}]
        self.assertEqual(sp.key_screens(spec), [{"route": "/b", "name": "核心"}])


class Build(unittest.TestCase):
    def test_two_options_give_real_screenshots_served_from_the_preview_url(self):
        spec = json.loads((FIX / "tools_design_spec.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            store = VersionStore(Path(d)); srv = PreviewServer(Path(d), port=0).start()
            try:
                out = sp.build_style_previews(spec, [{"id": "warm", "label": "暖陽大字", "preview": WARM}, {"id": "dark", "label": "夜讀高對比", "preview": DARK}],
                                              "demo", store=store, base_url=f"http://127.0.0.1:{srv.port}")
                self.assertEqual(set(out), {"warm", "dark"})
                for oid, r in out.items():
                    self.assertNotIn("error", r, r); self.assertEqual(len(r["screens"]), 3)
                    for s in r["screens"]:
                        data = urllib.request.urlopen(s["image_url"], timeout=10).read()
                        self.assertTrue(data.startswith(b"\x89PNG") and len(data) > 3000, s)
                a = urllib.request.urlopen(out["warm"]["screens"][0]["image_url"]).read(); b = urllib.request.urlopen(out["dark"]["screens"][0]["image_url"]).read()
                self.assertNotEqual(a, b)                                                   # different styles -> different pictures
                self.assertEqual(out["dark"]["metrics"]["body_px"], 24)
            finally:
                srv.stop()
        self.assertEqual(store.list_versions("demo"), [])                                    # the real project's versions are untouched

    def test_time_limit_skips_pictures_but_keeps_the_proposal(self):
        spec = json.loads((FIX / "tools_design_spec.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            out = sp.build_style_previews(spec, [{"id": "a", "preview": WARM}, {"id": "b", "preview": DARK}], "demo", store=VersionStore(Path(d)), time_limit=0)
            self.assertEqual(store_versions(d), [])                                         # nothing was built
        for r in out.values():
            self.assertEqual((r["screens"], r["timed_out"], r.get("error")), ([], True, None))
            self.assertIn("contrast", r["metrics"])                                          # numbers from tokens are still there

    def test_rebuild_one_option_after_a_tweak(self):
        spec = json.loads((FIX / "tools_design_spec.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as d:
            store = VersionStore(Path(d)); srv = PreviewServer(Path(d), port=0).start()
            try:
                base = f"http://127.0.0.1:{srv.port}"
                first = sp.rebuild_style_preview(spec, {"id": "a", "label": "暖陽大字", "preview": WARM}, "demo", store=store, base_url=base)
                bigger = sp.rebuild_style_preview(spec, {"id": "a", "label": "暖陽大字", "preview": dict(WARM, font_size="26px")}, "demo", store=store, base_url=base)
            finally:
                srv.stop()
        self.assertEqual((len(first["screens"]), len(bigger["screens"])), (3, 3))
        self.assertEqual(bigger["metrics"]["body_px"], 26)
        self.assertNotEqual(first["screens"][0]["image_url"], bigger["screens"][0]["image_url"])     # a new build -> a new URL

    def test_failure_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as d:
            out = sp.build_style_previews({"pages": []}, [{"id": "x", "preview": WARM}], "demo", store=VersionStore(Path(d)), base_url="http://127.0.0.1:1")
        self.assertEqual(out["x"]["screens"], [])


if __name__ == "__main__":
    unittest.main()
