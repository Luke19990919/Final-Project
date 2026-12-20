"""國語／台語: gate on first open, navbar switch, Taiwanese text with an honest Mandarin voice, honest mic note, automation presets 國語."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps
from pocrt.audit import audit_poc

REPLY = "聽到您身體好一點了，真好！記得按時吃藥。"
NAN = "聽著你身體較好矣，真好！記得按時食藥。"
NO_SR = "for (const k of ['SpeechRecognition','webkitSpeechRecognition']) Object.defineProperty(window,k,{value:undefined,configurable:true})"


def spec(lang=True, auto=None):
    s = json.loads((ROOT / "poc-runtime/fixtures/tools_design_spec.json").read_text(encoding="utf-8"))
    for p in s["pages"]:
        for c in p["components"]:
            if isinstance(c, dict) and c.get("type") == "navbar" and lang and p["route"] == "/":
                c["lang_switch"] = True
            if isinstance(c, dict) and c.get("type") == "ai_result" and p["route"] == "/companion2":
                c["replies"][0]["text_nan"] = NAN; c["default_reply_nan"] = "我有聽著。"
                if auto is not None:
                    c["speak"] = {"auto": auto}
    return s


class Lang(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); st = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        agent.build_poc(spec(), project_id="l", store=st, serve=False)
        agent.build_poc(spec(lang=False), project_id="nol", store=st, serve=False)
        agent.build_poc(spec(auto=False), project_id="manual", store=st, serve=False)
        cls.u = lambda cls, p: f"http://127.0.0.1:{cls.srv.port}/preview/{p}/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def run_(self, pid, steps, tag, **kw):
        r = run_steps(self.u(pid), steps, Path(self.tmp.name) / tag, step_timeout_ms=3000, init_script=NO_SR, **kw)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        return r

    def test_codegen_flag_only_when_asked(self):
        self.assertIn("LANG = true", codegen.generate(spec())[0]["src/generated/App.jsx"])
        self.assertIn("LANG = false", codegen.generate(spec(lang=False))[0]["src/generated/App.jsx"])

    def test_automation_skips_the_gate_by_default(self):
        r = self.run_("l", [{"action": "goto", "value": "#/"}, {"action": "assert_visible", "selector": "testid=navbar"},
                            {"action": "assert_count", "selector": "testid=lang-gate", "value": "0"}], "auto")
        self.assertNotIn("請選擇語言", r["steps"][0]["visible_text"])

    def test_gate_when_the_run_is_about_the_gate(self):
        r = self.run_("l", [{"action": "goto", "value": ""}, {"action": "assert_visible", "selector": "testid=lang-gate"},
                            {"action": "click", "selector": "testid=lang-option-nan"}, {"action": "assert_visible", "selector": "testid=navbar"},
                            {"action": "assert_visible", "selector": "[data-testid=lang-switch-nan][aria-pressed=true]"},
                            {"action": "goto", "value": "#/companion2"}, {"action": "click", "selector": "testid=lang-switch-zh"},
                            {"action": "assert_visible", "selector": "[data-testid=lang-switch-zh][aria-pressed=true]"}], "gate", default_lang=None)
        self.assertEqual(r["console_errors"], [])

    def test_choice_is_remembered_after_reload(self):
        self.run_("l", [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=lang-option-nan"},
                        {"action": "goto", "value": ""}, {"action": "assert_visible", "selector": "[data-testid=lang-switch-nan][aria-pressed=true]"}], "mem", default_lang=None)

    def test_no_language_feature_without_the_flag(self):
        self.run_("nol", [{"action": "goto", "value": ""}, {"action": "assert_count", "selector": "testid=lang-switch", "value": "0"}], "nol", default_lang=None)

    def test_taiwanese_text_mandarin_voice_and_honest_notes(self):
        r = self.run_("l", [{"action": "goto", "value": "#/companion2"}, {"action": "click", "selector": "testid=lang-switch-nan"},
                            {"action": "click", "selector": "role=button[name=按住說話]"},
                            {"action": "assert_text", "value": NAN}, {"action": "assert_text", "value": "台語語音尚未支援，先用國語念"},
                            {"action": "assert_text", "value": "台語語音辨識尚未支援，請用國語說或直接打字"}], "nan")
        self.assertEqual(r["steps"][-1]["spoken"][-1], REPLY)                         # the voice reads the Mandarin sentence, never the Taiwanese text
        self.assertNotIn(NAN, " ".join(r["steps"][-1]["spoken"]))

    def test_mandarin_shows_the_original_text_and_no_taiwanese_notes(self):
        r = self.run_("l", [{"action": "goto", "value": "#/companion2"}, {"action": "click", "selector": "role=button[name=按住說話]"},
                            {"action": "assert_text", "value": REPLY}], "zh")
        self.assertNotIn("台語語音", r["steps"][-1]["visible_text"])

    def test_speak_auto_false_waits_for_replay(self):
        r = self.run_("manual", [{"action": "goto", "value": "#/companion2"}, {"action": "click", "selector": "role=button[name=按住說話]"},
                                 {"action": "assert_text", "value": REPLY}, {"action": "click", "selector": "testid=ai-replay"}], "manual")
        self.assertEqual(r["steps"][-2].get("spoken") or [], [])                      # nothing spoken by itself
        self.assertEqual(r["steps"][-1]["spoken"], [REPLY])

    def test_audit_runs_with_the_gate_preset_and_still_finds_the_switch(self):
        a = audit_poc(self.u("l"), spec=spec(), time_limit=40)
        self.assertNotIn("error", a); self.assertEqual(a["fake_feature_pages"], [])
        self.assertTrue(any(c["label"] in ("國語", "台語") for c in a["controls"]))


if __name__ == "__main__":
    unittest.main()
