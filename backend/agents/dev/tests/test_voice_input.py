"""voice_input: the fallback (simulation) must always react and fill the target field; the real-speech path is
checked as far as a headless browser allows (API presence + graceful fallback), see poc-runtime/README.md."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

SPEC = json.loads((ROOT / "poc-runtime/fixtures/voice_design_spec.json").read_text(encoding="utf-8"))
SAMPLE = "降血壓藥和維他命C"


class TwoMics(unittest.TestCase):
    """prj_145f3f7bde AC-6: one form, several mics (name text + phone tel + email). Originally each filled its own field; now a page has ONE mic
    (several voice_input are merged) and the sentence fills every field it names, tel and email included."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        spec = json.loads(json.dumps(SPEC))
        comps = spec["pages"][0]["components"]
        comps[:] = [comps[0],
                    {"type": "form", "collection": "records", "submit_label": "儲存設定", "success_message": "已儲存", "fields": [
                        {"name": "name", "label": "長輩姓名", "type": "text", "required": True},
                        {"name": "phone", "label": "聯絡電話", "type": "tel", "required": True},
                        {"name": "mail", "label": "信箱", "type": "email"}]},
                    {"type": "voice_input", "target": "name", "sample_text": "王大明", "label": "語音帶入姓名"},
                    {"type": "voice_input", "target": "phone", "sample_text": "0912345678", "label": "語音帶入電話"},
                    {"type": "voice_input", "target": "mail", "sample_text": "a@b.co", "label": "語音帶入信箱"}]
        agent.build_poc(spec, project_id="two", store=store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/two/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def test_three_voice_inputs_become_one_mic_that_fills_all_three_fields(self):          # a page has ONE microphone; one sentence fills name, tel and email
        r = run_steps(self.url, [
            {"action": "goto", "value": "#/"},
            {"action": "assert_count", "selector": "[data-testid=voice-btn]", "value": "1"},
            {"action": "click", "selector": "[data-testid=voice-btn]"},
            {"action": "assert_value", "selector": "input[name=phone]", "value": "0912345678"},
            {"action": "assert_value", "selector": "input[name=mail]", "value": "a@b.co"},
            {"action": "click", "selector": "role=button[name=儲存設定]"}], Path(self.tmp.name) / "s", step_timeout_ms=5000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])


class VoiceInput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        cls.b = agent.build_poc(SPEC, project_id="v", store=cls.store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/v/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def shoot(self, steps, tag):
        r = run_steps(self.url, steps, Path(self.tmp.name) / tag, step_timeout_ms=9000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    FAKE_SR = """class FakeSR { start() { this.on = true; setTimeout(() => this.onaudiostart && this.onaudiostart(), 40);
      setTimeout(() => { if (this.on && this.onresult) this.onresult({ results: [[{ transcript: '我今天頭有點暈' }]] }) }, 120) }
      stop() { setTimeout(() => { this.on = false; this.onend && this.onend() }, 30) } abort() { this.on = false; this.onend && this.onend() } }
      window.SpeechRecognition = FakeSR; window.webkitSpeechRecognition = FakeSR"""

    def real(self, steps, tag):
        """Real-recognition path with a fake engine: navigator.webdriver hidden (fake_media) so the component does not simulate."""
        r = run_steps(self.url, steps, Path(self.tmp.name) / tag, step_timeout_ms=4000, fake_media=True, init_script=self.FAKE_SR)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        return r

    def failing(self, code, audio):
        return ("class FakeSR { start() { %s setTimeout(() => this.onerror && this.onerror({ error: '%s' }), 120) } stop() {} abort() {} }"
                " window.SpeechRecognition = FakeSR; window.webkitSpeechRecognition = FakeSR") % ("setTimeout(() => this.onaudiostart && this.onaudiostart(), 40);" if audio else "", code)

    def test_recognition_failures_say_the_real_reason(self):
        cases = [("network", False, "連不上"), ("not-allowed", False, "沒有麥克風權限"), ("audio-capture", False, "找不到可用的麥克風"),
                 ("no-speech", False, "沒有聽到聲音"), ("no-speech", True, "有收到聲音，但沒有辨識出內容"), ("weird-code", False, "weird-code")]
        for code, audio, want in cases:
            r = run_steps(self.url, [{"action": "goto", "value": "#/"}, {"action": "click", "selector": "testid=voice-btn"}, {"action": "wait", "value": "400"}],
                          Path(self.tmp.name) / f"fail-{code}-{audio}", step_timeout_ms=4000, fake_media=True, init_script=self.failing(code, audio))
            text = r["steps"][-1]["visible_text"]
            self.assertIn(want, text, f"{code}/{audio}")
            self.assertIn(f"錯誤代碼：{code}", text)          # the code is on screen so a failure can be told apart from 「沒填上」

    def test_hold_to_talk_releases_to_stop_and_fills(self):
        r = self.real([{"action": "goto", "value": "#/"}, {"action": "hold", "selector": "testid=voice-btn", "value": "700"},
                       {"action": "assert_value", "selector": "input[name=title]", "value": "我今天頭有點暈"}], "hold")
        self.assertIn("按住說話，放開就結束；也可以點一下開始、再點一下結束", r["steps"][0]["visible_text"])     # the text matches the behaviour
        self.assertIn("語音辨識完成", r["steps"][-1]["visible_text"])

    def test_tap_to_start_tap_again_to_stop(self):
        r = self.real([{"action": "goto", "value": "#/"}, {"action": "click", "selector": "testid=voice-btn"}, {"action": "wait", "value": "300"},
                       {"action": "assert_visible", "selector": "[data-listening=true]"},
                       {"action": "click", "selector": "testid=voice-btn"},
                       {"action": "assert_value", "selector": "input[name=title]", "value": "我今天頭有點暈"}], "tap")
        self.assertIn("聆聽中", r["steps"][2]["visible_text"])
        self.assertEqual(r["steps"][2]["inputs"][0]["value"], "")                      # nothing filled while still listening

    def test_builds_without_gap_or_stub(self):
        self.assertEqual(self.b["status"], "success")
        self.assertEqual(self.b["known_limitations"][2:], [])
        self.assertEqual(codegen.generate_full(SPEC)[3], [])           # no vocabulary gap

    def test_fallback_click_fills_target_with_sample_text_and_says_simulated(self):
        # headless Chromium has no microphone: whichever way the real path fails, the simulation must take over
        r = self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "click", "selector": "testid=voice-btn"},
            {"action": "wait", "selector": "text=模擬：", "note": "sim"},
            {"action": "assert_value", "selector": "input[name=title]", "value": SAMPLE},
            {"action": "screenshot", "value": "filled"},
        ], "fallback")
        self.assertIn("不是真的語音辨識", r["steps"][2]["visible_text"])
        self.assertIn("模擬模式", r["steps"][2]["visible_text"])        # the note sits NEXT to the button, not in its name

    def test_webdriver_click_fills_within_one_second(self):
        """Acceptance runs are automated (navigator.webdriver): the simulation must be immediate, not after a 6 s timer."""
        r = run_steps(self.url, [{"action": "goto", "value": "#/"}, {"action": "click", "selector": "testid=voice-btn"},
                                 {"action": "assert_value", "selector": "input[name=title]", "value": SAMPLE}],
                      Path(self.tmp.name) / "fast", step_timeout_ms=1000)
        self.assertEqual([s["error"] for s in r["steps"] if not s["ok"]], [])
        self.assertNotIn("語音由瀏覽器（Google）辨識", r["steps"][-1]["visible_text"])     # privacy line only for real recognition

    def test_filled_value_is_really_submitted(self):
        r = self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "click", "selector": "testid=voice-btn"},
            {"action": "assert_value", "selector": "input[name=title]", "value": SAMPLE},
            {"action": "click", "selector": "role=button[name=儲存紀錄]"},
            {"action": "wait", "value": "100", "note": "records"},
        ], "submit")
        self.assertIn(SAMPLE, r["steps"][-1]["visible_text"])           # React state got it, not just the DOM

    def test_inputs_and_dom_hash_fields(self):
        r = self.shoot([{"action": "goto", "value": "#/"}, {"action": "click", "selector": "testid=voice-btn"},
                        {"action": "assert_value", "selector": "input[name=title]", "value": SAMPLE}], "inputs")
        first, last = r["steps"][0], r["steps"][-1]
        self.assertNotEqual(first["dom_hash"], last["dom_hash"])          # a click that changes the page changes the hash
        inp = next(i for i in last["inputs"] if i["label"] == "title")
        self.assertEqual(inp["value"], SAMPLE)
        self.assertEqual(next(i for i in first["inputs"] if i["label"] == "title")["value"], "")

    def test_dom_hash_unchanged_when_click_does_nothing(self):
        r = self.shoot([{"action": "goto", "value": "#/records"}, {"action": "click", "selector": "text=血壓藥"}], "nochange")
        self.assertEqual(r["steps"][0]["dom_hash"], r["steps"][1]["dom_hash"])

    # ---- destination rules: last focused eligible field, same form only, textarea appends, auto-advance
    def test_initial_destination_is_spec_target_and_label_is_shown(self):
        r = self.shoot([{"action": "goto", "value": "#/"}, {"action": "assert_text", "value": "語音將填入：藥品"},
                        {"action": "assert_visible", "selector": "input[name=title]"}], "dest0")
        self.assertIn("語音將填入：藥品", r["steps"][1]["visible_text"])

    def test_focusing_second_field_then_mic_fills_second_field(self):
        r = self.shoot([{"action": "goto", "value": "#/"}, {"action": "click", "selector": "textarea[name=note]"},
                        {"action": "assert_text", "value": "語音將填入：備註"},
                        {"action": "click", "selector": "testid=voice-btn"},
                        {"action": "assert_value", "selector": "textarea[name=note]", "value": SAMPLE},
                        {"action": "assert_value", "selector": "input[name=title]", "value": ""}], "second")
        self.assertEqual(next(i for i in r["steps"][-1]["inputs"] if i["label"] == "title")["value"], "")

    def test_date_field_is_not_eligible_falls_back_to_default_target(self):
        self.shoot([{"action": "goto", "value": "#/"}, {"action": "click", "selector": "input[name=visit_date]"},
                    {"action": "assert_text", "value": "語音將填入：藥品"},       # label did not move to the date field
                    {"action": "click", "selector": "testid=voice-btn"},
                    {"action": "assert_value", "selector": "input[name=title]", "value": SAMPLE},
                    {"action": "assert_value", "selector": "input[name=visit_date]", "value": ""}], "date")

    def test_textarea_appends_with_newline_and_focus_advances_then_stays_when_all_filled(self):
        r = self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "click", "selector": "testid=voice-btn"},                                        # fills 藥品, advances to 備註
            {"action": "assert_value", "selector": "input[name=title]", "value": SAMPLE},
            {"action": "assert_visible", "selector": "textarea[name=note]:focus"},
            {"action": "assert_text", "value": "語音將填入：備註"},
            {"action": "click", "selector": "testid=voice-btn"},                                        # fills 備註; nothing empty left
            {"action": "assert_value", "selector": "textarea[name=note]", "value": SAMPLE},
            {"action": "assert_visible", "selector": "textarea[name=note]:focus"},                      # stays put
            {"action": "assert_text", "value": "語音將填入：備註"},
            {"action": "click", "selector": "testid=voice-btn"},                                        # append, not overwrite
            {"action": "assert_value", "selector": "textarea[name=note]", "value": SAMPLE + "\n" + SAMPLE},
            {"action": "assert_value", "selector": "input[name=title]", "value": SAMPLE},               # single-line field untouched
        ], "advance")
        self.assertTrue(r["steps"][-1]["ok"])

    def test_fields_outside_the_form_are_never_targets(self):
        # a search box on another page / the navbar must not receive the voice text: only fields of the same form qualify
        r = self.shoot([{"action": "goto", "value": "#/"}, {"action": "click", "selector": "testid=voice-btn"},
                        {"action": "wait", "value": "100"}], "scope")
        outside = [i for i in r["steps"][-1]["inputs"] if i["label"] not in ("title", "note", "visit_date")]
        self.assertEqual([i for i in outside if i["value"]], [])

    def test_target_is_outlined(self):
        r = self.shoot([{"action": "goto", "value": "#/"}, {"action": "wait", "value": "300"}], "outline")
        out = run_steps(self.url, [{"action": "goto", "value": "#/"}, {"action": "assert_visible", "selector": "input[name=title][style*=outline]"}],
                        Path(self.tmp.name) / "outline2", step_timeout_ms=3000)
        self.assertTrue(out["steps"][-1]["ok"], out["steps"][-1].get("error"))

    def test_no_speech_api_goes_straight_to_simulation(self):
        r = self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "assert_visible", "selector": "testid=voice-input"},
        ], "plain")
        self.assertIn("🎤", r["steps"][-1]["visible_text"])

    def test_assert_value_detects_wrong_value(self):
        r = run_steps(self.url, [{"action": "goto", "value": "#/"}, {"action": "assert_value", "selector": "input[name=title]", "value": "x"}],
                      Path(self.tmp.name) / "neg")
        self.assertFalse(r["steps"][-1]["ok"])


if __name__ == "__main__":
    unittest.main()
