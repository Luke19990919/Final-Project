"""提醒類元件 reminder（使用者實測：按「測試提醒」只出一行綠字）：時間到跳出通知視窗，問「{name}該吃了，已經吃了嗎？」，
使用者按「已吃」才記成已服用，「等一下再提醒」不記、稍後再問。整類適用所有提醒類 POC（藥、活動、澆水…），欄位由規格給。"""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore
from pocrt.screenshot import run_steps
from pocrt import PreviewServer

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}


def reminder(**kw):
    c = {"type": "reminder", "collection": "meds", "title_field": "name", "time_field": "time", "when": {"field": "status", "equals": "待服用"},
         "test_label": "測試提醒", "question": "{name}該吃了，已經吃了嗎？",
         "confirm": {"label": "已吃", "field": "status", "value": "已吃", "message": "記好了"},
         "snooze": {"label": "等一下再提醒", "seconds": 1, "message": "等一下再提醒你"},
         "log": {"collection": "reminders", "values": {"title": "該吃藥了：{name}", "time": "{now}", "status": "已提醒"}}}
    c.update(kw); return c


def spec(rows, comp):
    return {"app_name": "用藥", "chosen_style": {"tokens": TOK},
            "data_model": {"meds": {"rows": rows}, "reminders": {"rows": []}},
            "pages": [{"name": "提醒", "route": "/", "purpose": "吃藥提醒", "maps_to_feature": "提醒", "components": [
                {"type": "navbar"}, comp,
                {"type": "list", "collection": "meds", "title_field": "name", "meta": [{"field": "status", "label": "狀態"}]},
                {"type": "list", "collection": "reminders", "title_field": "title", "meta": [{"field": "status", "label": "狀態"}]}]}]}


ROWS = [{"id": 1, "name": "降血壓藥", "time": "08:00", "status": "待服用"}, {"id": 2, "name": "胃藥", "time": "07:00", "status": "待服用"}, {"id": 3, "name": "鈣片", "time": "20:00", "status": "已吃"}]


class Reminder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name) / "v")
        cls.srv = PreviewServer(Path(cls.tmp.name) / "v", port=0).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def go(self, pid, rows, steps, comp=None):
        agent.build_poc(spec(rows, comp or reminder()), project_id=pid, store=self.store, serve=False)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{pid}/v1/", [{"action": "goto", "value": "#/"}] + steps, Path(self.tmp.name) / pid, step_timeout_ms=4000)
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [], (r.get("error"), r["steps"][0].get("visible_text"), r["steps"][0].get("url")))
        self.assertEqual(r["console_errors"], [])
        return r

    def test_test_button_opens_an_alert_dialog_and_nothing_is_recorded_until_answered(self):
        r = self.go("r1", ROWS, [{"action": "click", "selector": "[data-testid=reminder-test-btn]"},
                                 {"action": "assert_visible", "selector": "[role=alertdialog]"},
                                 {"action": "assert_text", "selector": "[data-testid=reminder-question]", "value": "胃藥該吃了，已經吃了嗎？"},     # first by time among 待服用
                                 {"action": "assert_text", "selector": "[data-testid=reminder-confirm]", "value": "已吃"},
                                 {"action": "assert_text", "selector": "[data-testid=reminder-snooze]", "value": "等一下再提醒"},
                                 {"action": "screenshot", "note": "dialog"}])
        t = r["steps"][-1]["visible_text"]
        self.assertNotIn("記好了", t)                                                                   # the question is open: still 待服用
        self.assertEqual(t.count("待服用"), 2)

    def test_confirm_records_the_row_and_asks_next_time_about_the_next_one(self):
        r = self.go("r2", ROWS, [{"action": "click", "selector": "[data-testid=reminder-test-btn]"}, {"action": "click", "selector": "[data-testid=reminder-confirm]"},
                                 {"action": "wait", "value": "300"}, {"action": "assert_count", "selector": "[role=alertdialog]", "value": "0"},
                                 {"action": "assert_text", "selector": "[data-testid=reminder-status]", "value": "記好了"},
                                 {"action": "click", "selector": "[data-testid=reminder-test-btn]"},
                                 {"action": "assert_text", "selector": "[data-testid=reminder-question]", "value": "降血壓藥該吃了"}])    # 胃藥 is done: the next one
        t = r["steps"][-1]["visible_text"]
        self.assertEqual(t.count("已吃"), 3)                       # 鈣片 (seed) + 胃藥 (answered) + the confirm button text

    def test_each_ask_adds_a_log_row_with_the_row_values(self):
        r = self.go("r3", ROWS, [{"action": "click", "selector": "[data-testid=reminder-test-btn]"}, {"action": "click", "selector": "[data-testid=reminder-snooze]"},
                                 {"action": "wait", "value": "300"}])
        self.assertIn("該吃藥了：胃藥", r["steps"][-1]["visible_text"])

    def test_snooze_records_nothing_and_asks_again_later(self):
        r = self.go("r4", ROWS, [{"action": "click", "selector": "[data-testid=reminder-test-btn]"}, {"action": "click", "selector": "[data-testid=reminder-snooze]"},
                                 {"action": "assert_count", "selector": "[role=alertdialog]", "value": "0"},
                                 {"action": "assert_text", "selector": "[data-testid=reminder-status]", "value": "等一下再提醒你"},
                                 {"action": "wait", "value": "1500"},
                                 {"action": "assert_visible", "selector": "[role=alertdialog]"},                          # snooze=1 s: the same question is back
                                 {"action": "assert_text", "selector": "[data-testid=reminder-question]", "value": "胃藥該吃了"}])
        self.assertEqual(r["steps"][-1]["visible_text"].count("待服用"), 2)

    def test_no_row_waiting_says_so_and_opens_no_window(self):
        done = [dict(x, status="已吃") for x in ROWS]
        self.go("r5", done, [{"action": "click", "selector": "[data-testid=reminder-test-btn]"},
                             {"action": "assert_text", "selector": "[data-testid=reminder-status]", "value": "目前沒有要提醒的"},
                             {"action": "assert_count", "selector": "[role=alertdialog]", "value": "0"}])

    def test_without_when_or_question_the_defaults_still_work(self):
        comp = reminder(); [comp.pop(k) for k in ("when", "question", "log")]
        comp["title_field"] = "name"
        self.go("r6", ROWS, [{"action": "click", "selector": "[data-testid=reminder-test-btn]"},
                             {"action": "assert_text", "selector": "[data-testid=reminder-question]", "value": "鈣片該處理了"}] if False else
                [{"action": "click", "selector": "[data-testid=reminder-test-btn]"}, {"action": "assert_visible", "selector": "[role=alertdialog]"},
                 {"action": "assert_text", "selector": "[data-testid=reminder-question]", "value": "該處理了，已經完成了嗎？"}], comp)

    def test_time_is_up_opens_the_dialog_by_itself(self):
        from datetime import datetime
        hm = datetime.now().strftime("%H:%M")
        rows = [dict(ROWS[0], time=hm)]
        self.go("r7", rows, [{"action": "wait", "value": "21000"}, {"action": "assert_visible", "selector": "[role=alertdialog]"},
                             {"action": "assert_text", "selector": "[data-testid=reminder-question]", "value": "降血壓藥該吃了"}])
        # control: a time that is not now never opens it
        self.go("r8", [dict(ROWS[0], time="03:33" if hm != "03:33" else "04:44")], [{"action": "wait", "value": "21000"}, {"action": "assert_count", "selector": "[role=alertdialog]", "value": "0"}])


    def test_times_that_are_words_keep_the_data_order_and_never_crash(self):
        rows = [dict(r, time=w) for r, w in zip(ROWS, ("早上八點", "早上七點", "晚上八點"))]
        self.go("r9", rows, [{"action": "click", "selector": "[data-testid=reminder-test-btn]"},
                             {"action": "assert_text", "selector": "[data-testid=reminder-question]", "value": "降血壓藥該吃了"}])         # data order: row 1 first


class AiBox(unittest.TestCase):
    """問 AI 框（使用者實測）：語音說完句子留在框裡；空框不偷用示範；預設問句標明是範例。"""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name) / "v")
        cls.srv = PreviewServer(Path(cls.tmp.name) / "v", port=0).start()
        ai = {"type": "ai_result", "label": "能不能一起吃？", "placeholder": "例：可以喝葡萄柚汁嗎", "button_label": "查衝突", "samples": ["查降血壓藥的衝突"], "initial": "我吃血壓藥可以喝葡萄柚汁嗎",
              "replies": [{"keywords": ["葡萄柚"], "text": "建議避免，請向藥師確認。"}], "default_reply": "沒有這題的示範資料", "mode": "chat",
              "voice": {"label": "按住說話", "sample_text": "葡萄柚汁可以嗎", "auto_send": True}}
        sp = spec(ROWS, ai); sp["pages"][0]["components"] = [{"type": "navbar"}, ai]
        agent.build_poc(sp, project_id="a1", store=cls.store, serve=False)
        sp2 = spec(ROWS, dict(ai, initial="")); sp2["pages"][0]["components"] = [{"type": "navbar"}, dict(ai, initial="", voice={"label": "按住說話", "sample_text": "葡萄柚汁可以嗎"})]
        agent.build_poc(sp2, project_id="a2", store=cls.store, serve=False)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def run_(self, pid, steps):
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/{pid}/v1/", [{"action": "goto", "value": "#/"}] + steps, Path(self.tmp.name) / pid, step_timeout_ms=4000)
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        return r

    def test_initial_question_is_marked_as_an_example_until_the_user_changes_it(self):
        r = self.run_("a1", [{"action": "assert_value", "selector": "textarea[name=ai_input]", "value": "我吃血壓藥可以喝葡萄柚汁嗎"},
                             {"action": "assert_text", "selector": "[data-testid=ai-initial-note]", "value": "這是範例問題，可以改成你要問的"},
                             {"action": "fill", "selector": "textarea[name=ai_input]", "value": "我吃血壓藥可以喝葡萄柚汁嗎？"},
                             {"action": "assert_count", "selector": "[data-testid=ai-initial-note]", "value": "0"}])          # control: edited -> the note is gone

    def test_voice_sentence_stays_in_the_box_after_it_is_sent(self):
        self.run_("a1", [{"action": "click", "selector": "[data-testid=ai-voice-btn]"},
                         {"action": "assert_value", "selector": "textarea[name=ai_input]", "value": "葡萄柚汁可以嗎"},
                         {"action": "assert_text", "selector": "[data-testid=ai-chat]", "value": "建議避免"}])                   # auto_send still answers, and the box keeps the sentence

    def test_voice_without_auto_send_only_fills_the_box(self):
        r = self.run_("a2", [{"action": "click", "selector": "[data-testid=ai-voice-btn]"},
                             {"action": "assert_value", "selector": "textarea[name=ai_input]", "value": "葡萄柚汁可以嗎"}])
        self.assertNotIn("建議避免", r["steps"][-1]["visible_text"])                                                              # filled, not sent
        self.run_("a2", [{"action": "click", "selector": "[data-testid=ai-voice-btn]"}, {"action": "click", "selector": "[data-testid=ai-btn]"},
                         {"action": "assert_text", "selector": "[data-testid=ai-chat]", "value": "建議避免"}])

    def test_empty_box_asks_for_a_question_and_no_initial_note_without_initial(self):
        self.run_("a2", [{"action": "assert_count", "selector": "[data-testid=ai-initial-note]", "value": "0"},
                         {"action": "click", "selector": "[data-testid=ai-btn]"},
                         {"action": "assert_text", "selector": "[data-testid=ai-empty-note]", "value": "請先打字或按麥克風說出你的問題"},
                         {"action": "assert_count", "selector": "[data-testid=ai-reply]", "value": "0"}])


if __name__ == "__main__":
    unittest.main()
