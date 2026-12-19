"""Screenshot tool: click/fill/select on a wrapper element (generated pages put data-testid on a full-width <div> around the
real <a>/<button>/<input>) must operate on the first interactive element INSIDE it, and say so in step["target"]."""
import json, shutil, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer, build_workspace
from pocrt.screenshot import run_steps

FIX = ROOT / "poc-runtime/fixtures"
V3 = ROOT / "poc-runtime/versions/prj_a7a41c5c15/v3"       # real user run (test4.db); only used when present


class ClickTarget(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        voice = json.loads((FIX / "voice_design_spec.json").read_text(encoding="utf-8"))
        voice["pages"][0]["components"].append({"type": "button", "label": "看紀錄", "to": "/records"})
        agent.build_poc(voice, project_id="v", store=cls.store, serve=False)
        agent.build_poc(json.loads((FIX / "coffee_design_spec.json").read_text(encoding="utf-8")), project_id="c", store=cls.store, serve=False)
        cls.u = lambda self, p: f"http://127.0.0.1:{self.srv.port}/preview/{p}/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def run_(self, project, steps, tag):
        r = run_steps(self.u(project), steps, Path(self.tmp.name) / tag, step_timeout_ms=4000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        return r

    def test_wrapper_div_click_hits_inner_link(self):
        # the wrapper <div data-testid="<slug>-button-N"> is as wide as the page; the <a> inside is small
        r = self.run_("v", [{"action": "goto", "value": "#/"}, {"action": "click", "selector": "[data-component=button]"},
                            {"action": "wait", "value": "200"}], "wrap")
        c = r["steps"][1]
        self.assertTrue(r["steps"][-1]["url"].endswith("#/records"))
        self.assertEqual((c["target"]["tag"], c["target"]["role"], c["target"]["name"], c["target"]["redirected"]), ("a", "link", "看紀錄", True))

    def test_testid_of_wrapper_works_too(self):
        first = self.run_("v", [{"action": "goto", "value": "#/"}], "g")["steps"][0]
        tid = next(c["scope"] for c in first["controls"] if c["name"] == "看紀錄")
        r = self.run_("v", [{"action": "goto", "value": "#/"}, {"action": "click", "selector": f"testid={tid}"}], "tid")
        self.assertTrue(r["steps"][-1]["url"].endswith("#/records"))

    def test_card_click_goes_to_detail_via_its_link(self):
        r = self.run_("c", [{"action": "goto", "value": "#/"}, {"action": "click", "selector": "testid=card"}, {"action": "wait", "value": "200"}], "card")
        self.assertIn("#/drink/", r["steps"][-1]["url"])
        self.assertEqual((r["steps"][1]["target"]["tag"], r["steps"][1]["target"]["redirected"]), ("a", True))

    def test_already_interactive_target_is_left_alone(self):
        r = self.run_("v", [{"action": "goto", "value": "#/"}, {"action": "click", "selector": "testid=voice-btn"},
                            {"action": "click", "selector": "role=link[name=看紀錄]"}], "self")
        for s in r["steps"][1:]:
            self.assertFalse(s["target"]["redirected"])
        self.assertEqual(r["steps"][1]["target"]["tag"], "button")

    def test_fill_on_wrapper_fills_first_input_and_plain_text_still_clicks(self):
        first = self.run_("v", [{"action": "goto", "value": "#/"}], "g2")["steps"][0]
        wrapper = '[data-component="form"]'
        r = self.run_("v", [{"action": "goto", "value": "#/"}, {"action": "fill", "selector": wrapper, "value": "測試藥"},
                            {"action": "assert_value", "selector": "input[name=title]", "value": "測試藥"}], "fill")
        self.assertEqual((r["steps"][1]["target"]["tag"], r["steps"][1]["target"]["redirected"]), ("input", True))
        r2 = self.run_("v", [{"action": "goto", "value": "#/"}, {"action": "click", "selector": "text=看紀錄"}, {"action": "wait", "value": "200"}], "text")
        self.assertTrue(r2["steps"][-1]["url"].endswith("#/records"))

    def test_no_interactive_child_falls_back_to_element_itself(self):
        r = self.run_("v", [{"action": "goto", "value": "#/"}, {"action": "click", "selector": "h1"}], "none")
        t = r["steps"][1]["target"]
        self.assertEqual((t["tag"], t["redirected"]), ("h1", False))

    @unittest.skipUnless((V3 / "src").is_dir(), "test4 v3 source not present")
    def test_real_run_test4_v3_popup_button_navigates(self):
        """prj_a7a41c5c15 v3 /popup: clicking testid=popup-button-4 used to hit empty space right of the button."""
        info = self.store.create("p4")
        for f in V3.rglob("*"):
            rel = f.relative_to(V3)
            if f.is_file() and not {"node_modules", "dist"} & set(rel.parts):
                (info.path / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(f, info.path / rel)
        self.assertTrue(build_workspace(info).ok)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/p4/{info.version}/",
                      [{"action": "goto", "value": "#/popup"}, {"action": "click", "selector": "testid=popup-button-4"}, {"action": "wait", "value": "300"}],
                      Path(self.tmp.name) / "v3", step_timeout_ms=4000)
        self.assertTrue(r["ok"], r)
        self.assertTrue(r["steps"][-1]["url"].endswith("#/analysis"), r["steps"][-1]["url"])


if __name__ == "__main__":
    unittest.main()
