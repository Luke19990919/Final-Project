"""12/21 使用者實測（語音記帳）：「11月薪水58000」金額被填成 11、還要按「手動新增紀錄」。
修整類問題：數字欄依型別（金額／數量／其他）取數字，日期月份時間年份電話先排除；語音講完必填齊就直接存＋可復原；
驗收用 window.__i2pSimulateSpeech(text) 或 ?speech=… 走同一段程式。測試資料用記帳、吃藥、書、開會等不同點子，模板程式不含點子字。"""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime")); sys.path.insert(0, str(Path(__file__).parent))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps
import test_ledger as L

EXTRACT = L.EXTRACT
NOW = "new Date(2026, 11, 21)"


def vals(text, fields):
    r = subprocess.run(["node", "--input-type=module", "-e", f"import * as X from {json.dumps(EXTRACT.as_uri())}; const r = X.extract({json.dumps(text, ensure_ascii=False)}, {json.dumps(fields, ensure_ascii=False)}, {{now: {NOW}}}); console.log(JSON.stringify(r.values))"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


TITLE = {"id": "title", "label": "項目", "type": "text", "takes_rest": True}
MONEY = {"id": "amount", "label": "金額", "type": "number", "unit": "元/塊", "required": True}
DATE = {"id": "date", "label": "日期", "type": "date"}
TIME = {"id": "time", "label": "時間", "type": "time"}
QTY = {"id": "qty", "label": "數量", "type": "number", "unit": "顆"}
BOOKQTY = {"id": "n", "label": "冊數", "type": "number", "unit": "本"}
FEE = {"id": "fee", "label": "費用", "type": "number", "unit": "元"}


class NumberRoles(unittest.TestCase):
    """每個說法：金額欄只拿金額；月份／日期／時間交日期欄與時間欄；數量欄只拿帶單位的數字。"""
    def test_user_case_month_is_not_the_amount(self):
        v = vals("幫我填入11月薪水58000", [TITLE, MONEY, DATE])
        self.assertEqual((v["amount"], v["date"]), ("58000", "2026-11-01"))

    def test_yesterday_and_bare_amount(self):
        v = vals("昨天午餐120", [TITLE, MONEY, DATE])
        self.assertEqual((v["amount"], v["date"], v["title"]), ("120", "2026-12-20", "午餐"))

    def test_slash_date_and_yuan(self):
        v = vals("3/5 看牙 1500 元", [TITLE, MONEY, DATE])
        self.assertEqual((v["amount"], v["date"]), ("1500", "2026-03-05"))

    def test_count_with_unit_goes_to_the_count_field_only(self):
        v = vals("每天 2 顆藥", [TITLE, QTY, FEE])
        self.assertEqual(v["qty"], "2")
        self.assertNotIn("fee", v)                                           # no money was said: the amount stays empty

    def test_next_weekday_with_time_has_no_number_for_a_number_field(self):
        v = vals("下週三 14:30 開會", [TITLE, DATE, TIME, MONEY])
        self.assertEqual((v["date"], v["time"], v["title"]), ("2026-12-30", "14:30", "開會"))
        self.assertNotIn("amount", v)

    def test_quantity_and_price_in_one_sentence(self):
        v = vals("買 3 本書 450", [TITLE, BOOKQTY, MONEY])
        self.assertEqual((v["n"], v["amount"]), ("3", "450"))

    def test_more_phrasings_of_the_same_class(self):
        for text, want in [("11月薪水58,000", "58000"), ("2027年1月房租 12000", "12000"), ("手機 0912-345-678 繳費 300 元", "300"),
                           ("3月5日 加油 800", "800"), ("今天捷運 25 塊", "25"), ("NT$1200 看診", "1200"), ("花了3萬5買電腦", "35000"), ("花了 2 次 100", "100")]:
            with self.subTest(text):
                self.assertEqual(vals(text, [TITLE, MONEY, DATE]).get("amount"), want)

    def test_item_noun_next_to_the_number_stays_in_the_title(self):                # UIUX 12/21: 「薪水30000元」title 變成「元」、「11月薪水58000」title 空
        for text, title, amount in [("薪水30000元", "薪水", "30000"), ("11月薪水58000", "薪水", "58000"), ("發薪水三萬", "發薪水", "30000"),
                                    ("房租 12000 元", "房租", "12000"), ("午餐花了120元", "午餐", "120")]:
            with self.subTest(text):
                v = vals(text, [TITLE, MONEY, DATE])
                self.assertEqual((v["title"], v["amount"]), (title, amount))

    def test_without_a_count_unit_a_count_field_stays_empty(self):
        self.assertNotIn("qty", vals("11月薪水58000", [TITLE, QTY, MONEY]))

    def test_date_field_gets_the_month_when_no_day_was_said(self):
        self.assertEqual(vals("12月 午餐 100", [TITLE, MONEY, DATE])["date"], "2026-12-01")
        self.assertEqual(vals("明年 5月 看牙 100", [TITLE, MONEY, DATE])["date"], "2026-05-01")      # most recent such month, never invented

    def test_default_fills_only_what_was_not_said(self):
        f = [TITLE, MONEY, {"id": "d", "label": "日期", "type": "date", "default": "today"}, {"id": "cat", "label": "分類", "type": "select", "options": ["其他", "餐飲"], "default": "其他"}]
        v = vals("午餐 100", f)
        self.assertEqual((v["d"], v["cat"]), ("2026-12-21", "其他"))
        self.assertEqual(vals("3/5 午餐 100", f)["d"], "2026-03-05")


def say(text, fields, confirm, missing=None):
    r = subprocess.run(["node", "--input-type=module", "-e", f"import * as X from {json.dumps(EXTRACT.as_uri())}; const r = X.extract({json.dumps(text, ensure_ascii=False)}, {json.dumps(fields, ensure_ascii=False)}, {{now: {NOW}}}); console.log(JSON.stringify(X.reply(r, {{confirm: {json.dumps(confirm, ensure_ascii=False)}, missing: {json.dumps(missing, ensure_ascii=False)}}}).say))"],
                       capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


class ReplyWithMissing(unittest.TestCase):
    """UIUX 12/21：範本是固定的，缺值的欄位不能留下「金額「」」。缺的那一段（連同前面的頓號和標籤）拿掉，缺的只出現在「還差」那句。"""
    F = [{"id": "title", "label": "項目名稱", "type": "text", "required": True, "takes_rest": True},
         {"id": "amount", "label": "金額", "type": "number", "unit": "元/塊", "required": True},
         {"id": "type", "label": "收支類型", "type": "select", "options": ["收入", "支出"], "required": True, "keywords": {"支出": ["花了", "買"], "收入": ["領了"]}},
         {"id": "date", "label": "日期", "type": "date", "default": "today"}]
    C = "已幫你填好：項目名稱「{title}」、金額「{amount}」、收支類型「{type}」、日期「{date}」。"
    M = "還差「{label}」，直接講就好。"

    def test_everything_present(self):
        s = say("午餐花了120元", self.F, self.C, self.M)
        self.assertEqual(s, "已幫你填好：項目名稱「午餐」、金額「120」、收支類型「支出」、日期「2026-12-21」。")

    def test_one_field_missing_is_dropped_and_asked_for_after(self):
        s = say("早餐買", self.F, self.C, self.M)
        self.assertNotIn("「」", s); self.assertNotIn("金額「", s)
        self.assertIn("項目名稱「早餐」", s); self.assertIn("收支類型「支出」", s); self.assertIn("還差「金額」", s)
        self.assertIn("已幫你填好：項目名稱「早餐」、收支類型", s)               # the 「：」 stays, no dangling 「、」

    def test_two_fields_missing(self):
        s = say("午餐", self.F, self.C, self.M)
        self.assertNotIn("「」", s); self.assertNotIn("、、", s); self.assertNotIn("：、", s)
        self.assertIn("還差「金額、收支類型」", s)
        self.assertTrue(s.startswith("已幫你填好：項目名稱「午餐」"))

    def test_first_field_missing_leaves_no_leading_separator(self):
        s = say("120元", [{**self.F[0], "takes_rest": False, "no_rest": True}] + self.F[1:], self.C, self.M)
        self.assertNotIn("：、", s); self.assertNotIn("「」", s); self.assertIn("還差「項目名稱", s)

    def test_taigi_template_and_clause_without_brackets(self):
        s = say("早餐買", self.F, "已經共你填好矣：項目名稱「{title}」、金額「{amount}」、收支類型「{type}」。", "猶欠「{label}」，直接講就好喔。")
        self.assertNotIn("「」", s); self.assertIn("猶欠「金額」", s)
        t = say("八點吃降血壓藥", [{"id": "time", "label": "時間", "type": "time", "required": True}, {"id": "drug", "label": "藥名", "type": "text", "required": True, "takes_rest": True}, {"id": "n", "label": "數量", "type": "number", "unit": "顆", "required": True}],
                "已幫你填好：{time}吃{drug}，{n}顆。", "還差「{label}」")
        self.assertNotIn("{", t); self.assertTrue(t.startswith("已幫你填好：08:00吃降血壓藥")); self.assertIn("還差「數量」", t)
        self.assertNotIn("顆", t.split("還差")[0])


def build(spec, pid="va"):
    tmp = tempfile.TemporaryDirectory()
    store = VersionStore(Path(tmp.name) / "v")
    srv = PreviewServer(Path(tmp.name) / "v", port=0).start()
    b = agent.build_poc(spec, project_id=pid, store=store, serve=False)
    return tmp, srv, b, f"http://127.0.0.1:{srv.port}/preview/{pid}/v1/"


SIM = """(function(){var t=setInterval(function(){if(window.__i2pSimulateSpeech){clearInterval(t);Promise.resolve(window.__i2pSimulateSpeech(%s)).then(function(r){var e=document.createElement('div');e.setAttribute('data-testid','sim-result');e.textContent=String(r);document.body.appendChild(e)})}},100)})()"""


class AutoSave(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = json.loads(json.dumps(L.SPEC))
        for c in spec["pages"][0]["components"]:
            if c["type"] == "chat_home":
                c["greeting"] = "你好！要手動新增紀錄的話，直接用說的就好。"; c["greeting_nan"] = "你好！欲手動新增紀錄的話，直接講予我聽。"
        spec["pages"][0]["components"] = [c for c in spec["pages"][0]["components"] if c["type"] != "voice_input"]
        for c in spec["pages"][0]["components"]:
            if c["type"] == "navbar":
                c["lang_switch"] = True
        cls.spec = spec
        cls.tmp, cls.srv, cls.b, cls.url = build(spec)

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def run_(self, steps, tag, url=None, **kw):
        r = run_steps(url or self.url, steps, Path(self.tmp.name) / tag, step_timeout_ms=6000, **kw)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        return r

    def test_speech_url_saves_with_the_user_sentence_and_the_list_shows_it_at_once(self):
        u = self.url + "?speech=" + quote("11月薪水58000")
        self.run_([{"action": "goto", "value": "#/"}, {"action": "wait", "value": "1200"}, {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"},   # assert_text does not retry: wait for the page to hear it
                   {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝58000"},
                   {"action": "assert_text", "selector": "[data-testid=chat-filled-title]", "value": "薪水"},
                   {"action": "assert_visible", "selector": "[data-testid=chat-undo]"}], "url", url=u)

    def test_simulate_entry_runs_the_same_path_and_reports_true(self):
        r = self.run_([{"action": "goto", "value": "#/"}, {"action": "wait", "value": "1200"}, {"action": "assert_text", "selector": "[data-testid=sim-result]", "value": "true"},
                       {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"},
                       {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝120"}], "sim",
                      init_script=SIM % json.dumps("昨天午餐120"))
        self.assertEqual(r["console_errors"], [])

    def test_speak_step_of_the_test_runner_saves_like_a_real_recognition(self):
        r = self.run_([{"action": "goto", "value": "#/"}, {"action": "speak", "value": "11月薪水58000"}, {"action": "wait", "value": "800"},
                       {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"},
                       {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝58000"}], "speak")
        self.assertTrue(r["steps"][1]["ok"] and r["steps"][1]["action"] == "speak" and "visible_text" in r["steps"][1])

    def test_speak_step_names_who_is_missing_when_it_fails(self):
        spec = json.loads(json.dumps(L.SPEC)); spec["pages"] = [p for p in spec["pages"] if p["route"] == "/"]
        spec["pages"][0]["components"] = [c for c in spec["pages"][0]["components"] if c["type"] not in ("chat_home", "voice_input")]
        tmp, srv, b, url = build(spec, "sp")
        try:
            r = run_steps(url, [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "午餐100"}], Path(tmp.name) / "a", step_timeout_ms=1500)
            st = r["steps"][-1]
            self.assertFalse(st["ok"]); self.assertIn("頁面沒有模擬語音入口（window.__i2pSimulateSpeech）", st["error"])
        finally:
            srv.stop(); tmp.cleanup()

    def test_saved_reply_is_read_aloud_in_mandarin_and_shown_in_taigi(self):
        r = self.run_([{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "午餐花了120元"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                       {"action": "wait", "value": "800"},
                       {"action": "click", "selector": "[data-testid=lang-switch-nan]"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "捷運花了35元"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                       {"action": "wait", "value": "800"}, {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已經記起來矣 ✓"}], "bothlang")
        said = r["steps"][-1]["spoken"]
        self.assertTrue(said[0].startswith("已記下。"), said)
        self.assertTrue(said[1].startswith("已記下。"), said)                       # no Taiwanese audio in this environment: Mandarin is read and the notice says so (never a Mandarin voice posing as Taiwanese)
        self.assertIn("台語", r["steps"][-1]["visible_text"])

    def test_undo_within_the_window_removes_the_record(self):
        self.run_([{"action": "goto", "value": "#/"}, {"action": "assert_count", "selector": "li [data-testid=row-icon]", "value": "2"},
                   {"action": "fill", "selector": "[data-testid=chat-input]", "value": "午餐花了120元"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                   {"action": "assert_count", "selector": "li [data-testid=row-icon]", "value": "3"},
                   {"action": "click", "selector": "[data-testid=chat-undo]"},
                   {"action": "assert_count", "selector": "li [data-testid=row-icon]", "value": "2"},
                   {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已復原"}], "undo")

    def test_missing_field_is_asked_for_alone_and_the_answer_completes_the_record(self):
        self.run_([{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "午餐"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                   {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "還差：金額"},
                   {"action": "fill", "selector": "[data-testid=chat-input]", "value": "120元"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                   {"action": "assert_text", "selector": "[data-testid=chat-filled-title]", "value": "午餐"},
                   {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "120"},
                   {"action": "assert_visible", "selector": "[data-testid=chat-undo]"}], "follow")

    def test_mic_buttons_have_the_accessible_name_microphone(self):
        self.run_([{"action": "goto", "value": "#/"}, {"action": "assert_visible", "selector": "[data-testid=chat-mic][aria-label*=麥克風]"}], "aria")
        tmp, srv, b, url = build(json.loads((ROOT / "poc-runtime/fixtures/voice_design_spec.json").read_text(encoding="utf-8")), "vi2")
        try:
            r = run_steps(url, [{"action": "goto", "value": "#/"}, {"action": "assert_visible", "selector": "[data-testid=voice-btn][aria-label*=麥克風]"}], Path(tmp.name) / "a", step_timeout_ms=5000)
            self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        finally:
            srv.stop(); tmp.cleanup()

    def test_greeting_never_tells_people_to_add_by_hand_and_says_just_talk(self):
        src = (Path(self.tmp.name) / "v" / "va" / "v1" / "src" / "generated" / "pages" / "Page0.jsx").read_text(encoding="utf-8")
        self.assertNotIn("手動", src.split("<ChatHome")[1].split("fields=")[0])
        self.run_([{"action": "goto", "value": "#/"}, {"action": "assert_text", "selector": "[data-testid=chat-greeting]", "value": "講完就會幫你記下來"},
                   {"action": "assert_count", "selector": "[data-testid=chat-autohint]", "value": "0"}], "hint")           # the greeting already says it: no second line
        tmp, srv, b, url = build(L.SPEC, "hn")                                                                   # a greeting that does not: the template adds 「直接講就會記下來」
        try:
            r = run_steps(url, [{"action": "goto", "value": "#/"}, {"action": "assert_text", "selector": "[data-testid=chat-autohint]", "value": "直接講就會記下來"}], Path(tmp.name) / "a", step_timeout_ms=5000)
            self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        finally:
            srv.stop(); tmp.cleanup()

    def test_a_page_without_a_voice_component_has_no_simulate_entry(self):
        r = self.run_([{"action": "goto", "value": "#/v"}, {"action": "assert_visible", "selector": "[data-testid=voice-btn]"}], "novoice")
        spec = json.loads(json.dumps(L.SPEC)); spec["pages"] = [p for p in spec["pages"] if p["route"] == "/"]
        spec["pages"][0]["components"] = [c for c in spec["pages"][0]["components"] if c["type"] not in ("chat_home", "voice_input")]
        tmp, srv, b, url = build(spec, "nv")
        try:
            r = run_steps(url, [{"action": "goto", "value": "#/"}, {"action": "wait", "value": "1500"}], Path(tmp.name) / "a", step_timeout_ms=5000, init_script=SIM % '"x"')
            self.assertNotIn("sim-result", json.dumps(r["steps"][-1].get("visible_text", "")))
        finally:
            srv.stop(); tmp.cleanup()

    def test_form_that_needs_another_record_is_never_auto_saved(self):
        spec = json.loads(json.dumps(L.SPEC))
        for c in spec["pages"][0]["components"]:
            if c["type"] == "form":
                c["ref_collection"] = "budgets"
        self.assertIsNone(codegen._chat_save({}, spec, spec["pages"][0]))

    def test_automated_runs_keep_the_whole_page_clickable_with_the_manual_form_open(self):
        """test8 prj_e99542537a：自動展開的手動表單抽屜加上暗色遮罩，蓋住麥克風／送出／語音對話／導覽，驗收全部 click 逾時。"""
        spec = json.loads(json.dumps(L.SPEC)); c0 = spec["pages"][0]["components"]
        c0[:] = [c for c in c0 if c["type"] != "voice_input"]
        for c in c0:
            if c["type"] == "form":
                c["placement"] = "drawer"
        spec["layout"] = {"archetype": "chat_first", "nav": "top"}
        tmp, srv, b, url = build(spec, "dr")
        try:
            for vp in [(390, 844), (1280, 800)]:
                r = run_steps(url, [{"action": "goto", "value": "#/"}, {"action": "click", "selector": "[data-testid=chat-plus]"}, {"action": "click", "selector": "[data-testid=chat-mic]"},
                                    {"action": "click", "selector": "[data-testid=chat-voice-call]"}, {"action": "assert_visible", "selector": "[data-testid=drawer][data-open=true]"}],
                              Path(tmp.name) / "a", viewport=vp, step_timeout_ms=3000)
                self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [], vp)
        finally:
            srv.stop(); tmp.cleanup()

    def test_auto_save_can_be_switched_off(self):
        spec = json.loads(json.dumps(L.SPEC))
        self.assertIsNone(codegen._chat_save({"auto_save": False}, spec, spec["pages"][0]))
        self.assertEqual(codegen._chat_save({}, spec, spec["pages"][0])["collection"], "records")


if __name__ == "__main__":
    unittest.main()
