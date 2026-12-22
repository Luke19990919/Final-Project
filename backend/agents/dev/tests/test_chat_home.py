"""chat_home: AI-chat style home page. Slot extraction is plain rules (lib/extract.js, no model): unit-tested with node, then
end to end in a real browser (type a sentence -> form fields are filled, confirmation names them)."""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

EXTRACT = ROOT / "poc-runtime/template/src/lib/extract.js"
FORM = [{"name": "name", "label": "藥名", "type": "text", "required": True},
        {"name": "time", "label": "時間", "type": "time", "required": True},
        {"name": "freq", "label": "頻率", "type": "select", "options": ["每日一次", "每日兩次", "每週一次"]},
        {"name": "dose", "label": "數量", "type": "number"},
        {"name": "start", "label": "開始日期", "type": "date"}]
SPEC = {"app_name": "吃藥提醒", "chosen_style": {"tokens": {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}},
        "data_model": {"meds": {"rows": [{"id": 1, "name": "維他命C", "time": "09:00"}]}},
        "pages": [
            {"name": "首頁", "route": "/", "purpose": "說一句就設好提醒", "maps_to_feature": "AI 對話設定提醒", "components": [
                {"type": "navbar"},
                {"type": "chat_home", "greeting": "今天想記什麼？", "samples": ["我每天早上八點吃降血壓藥"], "sample_text": "我每天早上八點吃降血壓藥"},
                {"type": "form", "collection": "meds", "submit_label": "儲存提醒", "success_message": "已儲存", "fields": FORM}]},
            {"name": "別頁表單", "route": "/other", "purpose": "表單在別頁", "maps_to_feature": "別頁", "components": [
                {"type": "navbar"}, {"type": "form", "collection": "meds", "submit_label": "儲存", "success_message": "已儲存", "fields": FORM}]}]}


def node(js):
    r = subprocess.run(["node", "--input-type=module", "-e", f"import * as X from {json.dumps(EXTRACT.as_uri())}; {js}"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


class Extract(unittest.TestCase):
    def ex(self, text, fields=FORM):
        f = [{"id": x["name"], **{k: v for k, v in x.items() if k != "name"}} for x in fields]
        return node(f"const r = X.extract({json.dumps(text, ensure_ascii=False)}, {json.dumps(f, ensure_ascii=False)}, {{now: new Date(2026, 11, 20)}}); console.log(JSON.stringify({{v: r.values, say: X.reply(r).say}}))")

    def test_headline_sentence(self):
        r = self.ex("我每天早上八點吃降血壓藥")
        self.assertEqual(r["v"], {"time": "08:00", "freq": "每日一次", "name": "降血壓藥"})
        self.assertIn("藥名＝降血壓藥", r["say"]); self.assertIn("時間＝08:00", r["say"])

    def test_time_forms(self):
        for text, want in [("下午三點半吃藥", "15:30"), ("晚上9點吃藥", "21:00"), ("中午十二點吃藥", "12:00"), ("凌晨12點吃藥", "00:00"), ("8:30 吃藥", "08:30"), ("早上八點十分吃藥", "08:10")]:
            self.assertEqual(self.ex(text)["v"].get("time"), want, text)

    def test_date_number_option(self):
        r = self.ex("明天開始每天兩次吃兩顆降血壓藥")["v"]
        self.assertEqual((r["start"], r["freq"], r["name"]), ("2026-12-21", "每日兩次", "降血壓藥"))
        self.assertEqual(self.ex("週三早上七點吃藥")["v"]["start"], "2026-12-23")
        self.assertEqual(self.ex("每週一吃藥")["v"].get("start"), None)            # 每週一 is a frequency, not a date

    def test_unit_picks_the_right_number(self):
        fields = [dict(x) for x in FORM]; fields[3]["unit"] = "顆"
        self.assertEqual(self.ex("下午3點吃兩顆維他命", fields)["v"]["dose"], "2")

    def test_explicit_label_and_missing_hint(self):
        r = self.ex("藥名是阿斯匹靈")
        self.assertEqual(r["v"], {"name": "阿斯匹靈"})
        self.assertIn("還差：時間", r["say"])

    def test_date_and_time_words_never_become_the_medicine_name(self):
        fields = [x for x in FORM if x["name"] in ("name", "time", "freq")]          # no date field on this form
        r = self.ex("提醒我明天下午三點回診", fields)
        self.assertEqual(r["v"], {"time": "15:00"})
        self.assertNotIn("藥名＝", r["say"]); self.assertIn("還差：藥名", r["say"])
        r = self.ex("週三早上七點吃藥", fields)
        self.assertEqual(r["v"], {"time": "07:00"})
        self.assertEqual(self.ex("晚上9點半要吃胃藥，一天兩次", fields)["v"], {"time": "21:30", "freq": "每日兩次", "name": "胃藥"})

    def test_generic_text_field_takes_the_leftover(self):
        r = self.ex("今天要記得買牛奶", [{"name": "note", "label": "備註", "type": "text"}])
        self.assertEqual(r["v"], {"note": "記得買牛奶"})

    def test_textbook_listing_sentence_fills_every_required_field(self):
        fields = [{"name": "title", "label": "書名", "type": "text", "required": True}, {"name": "course", "label": "使用課程", "type": "text", "required": True},
                  {"name": "price", "label": "參考價", "type": "number", "unit": "元", "required": True},
                  {"name": "cond", "label": "書況", "type": "select", "options": ["全新", "九成新", "八成新"], "required": True}]
        r = self.ex("我要刊登，書名是微積分（第八版），使用課程是微積分（一），參考價350元，書況是九成新", fields)
        self.assertEqual(r["v"], {"title": "微積分（第八版）", "course": "微積分（一）", "price": "350", "cond": "九成新"})
        self.assertNotIn("還差", r["say"])

    def test_nothing_recognised_says_so(self):
        r = self.ex("隨便聊聊")
        self.assertEqual(r["v"], {})
        self.assertIn("沒有從這句話抓到", r["say"])


class ChatHome(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        spec = json.loads(json.dumps(SPEC))
        cls.b = agent.build_poc(spec, project_id="ch", store=store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/ch/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def shoot(self, steps, tag):
        r = run_steps(self.url, steps, Path(self.tmp.name) / tag, step_timeout_ms=9000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    def test_codegen_derives_fields_from_the_form(self):
        files, _, _, _ = codegen.generate_full(SPEC)
        src = files["src/generated/pages/Page0.jsx"]
        self.assertIn("<ChatHome", src); self.assertIn('"id": "time"', src); self.assertIn("bare={true}", src)
        self.assertIn('formRoute={undefined}', src)                                  # form is on the same page
        self.assertIn("維他命C", src)                                                 # text values learnt from the demo rows

    def test_type_a_sentence_fills_the_form(self):
        self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "fill", "selector": "[data-testid=chat-input]", "value": "我每天早上八點吃降血壓藥"},
            {"action": "click", "selector": "[data-testid=chat-send]"},
            {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"},          # every required field was heard: saved without the form
            {"action": "assert_text", "selector": "[data-testid=chat-filled-time]", "value": "時間＝08:00"},
            {"action": "assert_text", "selector": "[data-testid=chat-filled-name]", "value": "降血壓藥"},
            {"action": "assert_visible", "selector": "[data-testid=chat-undo]"}], "type")

    def test_undo_removes_the_record_that_was_just_saved(self):
        self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "fill", "selector": "[data-testid=chat-input]", "value": "我每天早上八點吃降血壓藥"},
            {"action": "click", "selector": "[data-testid=chat-send]"},
            {"action": "click", "selector": "[data-testid=chat-undo]"},
            {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已復原"},
            {"action": "assert_count", "selector": "[data-testid=chat-undo]", "value": "0"}], "undo")

    def test_mic_without_speech_support_uses_the_labelled_sample(self):
        self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "click", "selector": "[data-testid=chat-mic]"},
            {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"},
            {"action": "assert_visible", "selector": "[data-testid=chat-voice-status]"}], "mic")

    def test_plus_menu_lists_samples(self):
        self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "click", "selector": "[data-testid=chat-plus]"},
            {"action": "click", "selector": "role=button[name=我每天早上八點吃降血壓藥]"},
            {"action": "assert_value", "selector": "[data-testid=chat-input]", "value": "我每天早上八點吃降血壓藥"}], "plus")

    def test_unrecognised_sentence_goes_to_the_chat_on_the_same_page(self):
        spec = json.loads(json.dumps(SPEC))
        spec["pages"][0]["components"].insert(2, {"type": "ai_result", "mode": "chat", "replies": [{"keywords": ["聊聊"], "text": "好啊，想聊什麼？"}], "default_reply": "我在聽。"})
        store = VersionStore(Path(self.tmp.name))
        agent.build_poc(spec, project_id="ch2", store=store, serve=False)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/ch2/v1/", [
            {"action": "goto", "value": "#/"},
            {"action": "fill", "selector": "[data-testid=chat-input]", "value": "隨便聊聊"},
            {"action": "click", "selector": "[data-testid=chat-send]"},
            {"action": "wait", "value": "600"},
            {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "好啊，想聊什麼？"},            # the answer is INSIDE the conversation: the page has one input box only
            {"action": "assert_count", "selector": "[data-testid=ai-reply]", "value": "0"},
            {"action": "assert_count", "selector": "[name=ai_input]", "value": "0"}], Path(self.tmp.name) / "ho", step_timeout_ms=9000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])

    def test_unrecognised_sentence_is_honest(self):
        self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "fill", "selector": "[data-testid=chat-input]", "value": "隨便聊聊"},
            {"action": "click", "selector": "[data-testid=chat-send]"},
            {"action": "wait", "value": "600"},
            {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "我聽到：「隨便聊聊」"},      # says what was heard and asks; never a blank form
            {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "請問"}], "none")


if __name__ == "__main__":
    unittest.main()
