"""12/21 使用者實測（安心用藥幫手）：「幫我登記心臟病要一天要吃四次三餐飯後跟睡前要吃」→「我沒有從這句話抓到可以填的欄位」。
修整類問題：語音和對話先請後端 AI 理解整句話再填欄位，AI 用不了時才用 extract.js 的規則；source 是 ai 時只用 AI 的值。
這裡測 aifill.js 的 client（node + 真的 HTTP 假伺服器，不打真模型）：用藥句、11月薪水58000、多筆句、亂講／空白句，
以及 API 關掉／連不上／逾時／格式錯時改走規則。測試資料用不同點子，模板程式不含點子字。"""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime")); sys.path.insert(0, str(Path(__file__).parent))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps
from fake_fill_api import FakeFillApi
import test_ledger as L

LIB = ROOT / "poc-runtime" / "template" / "src" / "lib"
NOW = "new Date(2026, 11, 21)"

MED = [
    {"id": "name", "label": "藥名", "type": "text", "required": True},
    {"id": "times", "label": "每天幾次", "type": "number", "unit": "次", "required": True},
    {"id": "when", "label": "服用時間", "type": "select", "options": ["早餐後", "午餐後", "晚餐後", "睡前"], "required": False},
]
LEDGER = [
    {"id": "title", "label": "項目", "type": "text", "takes_rest": True},
    {"id": "amount", "label": "金額", "type": "number", "unit": "元", "required": True},
    {"id": "date", "label": "日期", "type": "date"},
]


def run(js):
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def understand(text, fields, api, timeout_ms=8000, lang="zh"):
    return run(f"""import * as A from {json.dumps((LIB / 'aifill.js').as_uri())};
const r = await A.understand({json.dumps(text, ensure_ascii=False)}, {json.dumps(fields, ensure_ascii=False)}, {{now: {NOW}, url: {json.dumps(api)}, timeoutMs: {timeout_ms}, lang: {json.dumps(lang)}}});
const ask = r.filled.length ? '' : A.askFirst(r, {json.dumps(text, ensure_ascii=False)});
console.log(JSON.stringify({{...r, ask}}));""")


def ai(values=None, **kw):
    return {"source": "ai", "values": values or {}, "records": kw.get("records"), "missing": kw.get("missing", []), "heard": kw.get("heard", "")}


class AiPath(unittest.TestCase):
    def test_medicine_sentence_is_filled_from_ai_only(self):
        said = "幫我登記心臟病要一天要吃四次三餐飯後跟睡前要吃"
        with FakeFillApi(lambda b: ai({"name": "心臟病藥", "times": "4", "when": "睡前"}, heard=said)) as api:
            r = understand(said, MED, api.url + '/_fill')
            req = api.requests[0]
        self.assertEqual((r["source"], r["values"]["name"], r["values"]["times"], r["values"]["when"]), ("ai", "心臟病藥", "4", "睡前"))
        self.assertEqual(r["required_missing"], [])
        self.assertEqual(req["path"], "/_fill")
        b = req["body"]
        self.assertEqual((b["text"], b["today"], b["lang"]), (said, "2026-12-21", "zh-TW"))
        self.assertEqual([f["id"] for f in b["fields"]], ["name", "times", "when"])
        self.assertEqual(b["fields"][2]["options"], ["早餐後", "午餐後", "晚餐後", "睡前"])
        self.assertEqual(b["fields"][1]["unit"], "次"); self.assertTrue(b["fields"][0]["required"])

    def test_month_salary_uses_only_what_ai_returned(self):
        """規則會把 11月 當日期／金額的線索；source 是 ai 時日期沒回就不填，不從規則補。"""
        with FakeFillApi(lambda b: ai({"title": "薪水", "amount": "58000"})) as api:
            r = understand("幫我填入11月薪水58000", LEDGER, api.url + '/_fill')
        self.assertEqual((r["source"], r["values"]["amount"], r["values"]["title"]), ("ai", "58000", "薪水"))
        self.assertNotIn("date", r["values"])                                # not mixed with the rules' 11月 → 2026-11-01

    def test_hint_and_extra_fields_ride_along(self):
        fields = [{**LEDGER[1], "hint": "只填數字"}]
        with FakeFillApi(lambda b: ai({"amount": "5"})) as api:
            understand("五元", fields, api.url + "/_fill")
            self.assertEqual(api.requests[0]["body"]["fields"][0]["hint"], "只填數字")

    def test_several_records_in_one_sentence(self):
        recs = [{"title": "早餐", "amount": "60"}, {"title": "午餐", "amount": "120"}, {"title": "晚餐", "amount": "200"}]
        with FakeFillApi(lambda b: ai(records=recs)) as api:
            r = understand("早餐60 午餐120 晚餐200", LEDGER, api.url + '/_fill')
        self.assertEqual([x["amount"] for x in r["records"]], ["60", "120", "200"])
        self.assertEqual(r["records"][1]["title"], "午餐")

    def test_records_are_capped_at_six_and_incomplete_ones_dropped(self):
        recs = [{"title": f"項{i}", "amount": str(i)} for i in range(1, 10)]
        with FakeFillApi(lambda b: ai(records=recs)) as api:
            r = understand("很多筆", LEDGER, api.url + '/_fill')
        self.assertEqual(len(r["records"]), 6)
        recs2 = [{"title": "有金額", "amount": "10"}, {"title": "沒金額"}, {"title": "也有", "amount": "20"}]
        with FakeFillApi(lambda b: ai(records=recs2)) as api:
            r = understand("三件事", LEDGER, api.url + '/_fill')
        self.assertEqual([x["title"] for x in r["records"]], ["有金額", "也有"])
        self.assertEqual(r["droppedRecords"], 1)

    def test_single_record_is_not_a_multi_save(self):
        with FakeFillApi(lambda b: ai(records=[{"title": "午餐", "amount": "100"}])) as api:
            r = understand("午餐100", LEDGER, api.url + '/_fill')
        self.assertNotIn("records", r); self.assertEqual(r["values"]["amount"], "100")

    def test_nonsense_and_blank_say_what_was_heard_and_ask_the_main_required_field(self):
        with FakeFillApi(lambda b: ai({}, heard="哈哈哈今天天氣不錯")) as api:
            r = understand("哈哈哈今天天氣不錯", MED, api.url + '/_fill')
        self.assertEqual((r["source"], r["filled"]), ("ai", []))             # ai said nothing fits: no rules fallback, no blank form
        self.assertIn("哈哈哈今天天氣不錯", r["ask"]); self.assertIn("藥名", r["ask"]); self.assertTrue(r["ask"].endswith("？"))
        with FakeFillApi(lambda b: ai({})) as api:
            r = understand("   ", MED, api.url + '/_fill')
            self.assertEqual(api.requests, [])                               # a blank sentence costs no call
        self.assertEqual(r["source"], "rules"); self.assertEqual(r["filled"], [])
        self.assertIn("藥名", r["ask"])

    def test_values_that_do_not_fit_the_form_are_dropped_not_forced(self):
        bad = {"name": "維他命", "times": "很多次", "when": "凌晨", "ghost": "x", "extra": 5}
        with FakeFillApi(lambda b: ai(bad)) as api:
            r = understand("維他命", MED, api.url + '/_fill')
        self.assertEqual(r["values"], {"name": "維他命"})                       # non-number, option not on the list, unknown ids: all dropped
        self.assertEqual([f["id"] for f in r["required_missing"]], ["times"])
        d = {"date": "11月", "amount": "58,000"}
        with FakeFillApi(lambda b: ai(d)) as api:
            r = understand("x", LEDGER, api.url + '/_fill')
        self.assertEqual(r["values"], {"amount": "58000"})                      # a date that is not YYYY-MM-DD is dropped; thousands comma removed

    def test_derive_and_default_follow_the_same_order_as_rules(self):
        fields = [{"id": "kind", "label": "類型", "type": "select", "options": ["收入", "支出"]},
                  {"id": "amount", "label": "金額", "type": "number", "unit": "元", "required": True},
                  {"id": "date", "label": "日期", "type": "date", "default": "today"},
                  {"id": "sign", "label": "符號", "type": "text", "derive": {"from": "kind", "map": {"收入": "＋", "支出": "－"}, "editable": False}}]
        with FakeFillApi(lambda b: ai({"kind": "收入", "amount": "58000"})) as api:
            r = understand("薪水58000", fields, api.url + "/_fill")
        self.assertEqual((r["values"]["sign"], r["values"]["date"]), ("＋", "2026-12-21"))
        self.assertTrue(next(x for x in r["filled"] if x["id"] == "date")["defaulted"])
        self.assertTrue(next(x for x in r["filled"] if x["id"] == "sign")["silent"])

    def test_missing_required_is_recomputed_not_trusted(self):
        with FakeFillApi(lambda b: ai({"name": "降血壓藥"}, missing=[])) as api:     # the server claims nothing is missing
            r = understand("降血壓藥", MED, api.url + '/_fill')
        self.assertEqual([f["id"] for f in r["required_missing"]], ["times"])


class NoInventedNames(unittest.TestCase):
    """欄位的字面預設值（藥名 default「阿斯匹靈」）不能補進沒講到的名稱欄位；today／now 和非文字欄位的預設照舊。"""
    F = [{"id": "name", "label": "藥名", "type": "text", "required": True, "default": "阿斯匹靈"},
         {"id": "times", "label": "每天幾次", "type": "number", "unit": "次", "required": True},
         {"id": "when", "label": "服用時間", "type": "select", "options": ["早餐後", "睡前"], "default": "早餐後"}]

    def test_ai_path(self):
        with FakeFillApi(lambda b: ai({"times": 4})) as api:
            r = understand("一天四次", self.F, api.url + "/_fill")
        self.assertNotIn("name", r["values"]); self.assertEqual([f["id"] for f in r["required_missing"]], ["name"])
        self.assertEqual(r["values"]["when"], "早餐後")                          # a choice field keeps its default

    def test_rules_path(self):
        r = understand("一天四次", self.F, None)
        self.assertNotIn("name", r["values"]); self.assertEqual([f["id"] for f in r["required_missing"]], ["name"])


class RulesFallback(unittest.TestCase):
    """AI 用不了（關掉、連不上、逾時、壞格式）一律改走 extract.js 的規則，使用者看到的流程不變。"""
    def check_rules(self, r, reason=None):
        self.assertEqual(r["source"], "rules")
        self.assertEqual((r["values"]["amount"], r["values"]["date"]), ("58000", "2026-11-01"))
        if reason: self.assertEqual(r["reason"], reason)

    def test_server_says_off(self):
        with FakeFillApi(lambda b: {"source": "off", "values": {}, "missing": [], "heard": ""}) as api:
            self.check_rules(understand("11月薪水58000", LEDGER, api.url + '/_fill'), "server-off")

    def test_server_error_and_daily_limit(self):
        for status in (500, 429, 503):
            with FakeFillApi(lambda b, s=status: (s, {"detail": "x"})) as api:
                self.check_rules(understand("11月薪水58000", LEDGER, api.url + '/_fill'), f"http-{status}")

    def test_bad_json_and_wrong_shape(self):
        with FakeFillApi(lambda b: b"<html>oops</html>") as api:
            self.check_rules(understand("11月薪水58000", LEDGER, api.url + '/_fill'), "network")
        with FakeFillApi(lambda b: ["not", "an", "object"]) as api:
            self.check_rules(understand("11月薪水58000", LEDGER, api.url + '/_fill'), "bad-response")

    def test_unreachable_server(self):
        with FakeFillApi(lambda b: ai({})) as api:
            url = api.url
        self.check_rules(understand("11月薪水58000", LEDGER, url + '/_fill'), "network")      # the server is gone: connection refused

    def test_timeout_falls_back_within_the_limit(self):
        with FakeFillApi(lambda b: ai({"amount": "1"}), delay=2.0) as api:
            r = understand("11月薪水58000", LEDGER, api.url + '/_fill', timeout_ms=300)
        self.check_rules(r, "timeout")

    def test_no_url_configured(self):
        self.check_rules(understand("11月薪水58000", LEDGER, None), "no-url")

    def test_medicine_sentence_on_rules_path_still_works_as_before(self):
        r = understand("每天 2 顆藥", [{"id": "qty", "label": "數量", "type": "number", "unit": "顆"}], None)
        self.assertEqual((r["source"], r["values"]["qty"]), ("rules", "2"))


class FillUrl(unittest.TestCase):
    """網址：同源 /_fill；file: 和自動化瀏覽器沒指定時一律 null（矩陣不花額度、不打後端）；頁面明確指定才會呼叫。"""
    def url(self, win):
        return run(f"""globalThis.window = {win};
const A = await import({json.dumps((LIB / 'aifill.js').as_uri())});
console.log(JSON.stringify(A.fillUrl()));""")

    def test_normal_page_uses_same_origin_fill(self):
        self.assertEqual(self.url("{location: {protocol: 'http:'}, navigator: {}}"), "/_fill")

    def test_file_protocol_has_no_server(self):
        self.assertIsNone(self.url("{location: {protocol: 'file:'}, __I2P_FILL__: true}"))

    def test_automation_defaults_to_rules_unless_the_page_says_so(self):
        self.assertIsNone(self.url("{location: {protocol: 'http:'}, navigator: {webdriver: true}}"))
        self.assertEqual(self.url("{location: {protocol: 'http:'}, navigator: {webdriver: true}, __I2P_FILL__: true}"), "/_fill")

    def test_project_id_and_page_ride_along(self):
        r = run(f"""globalThis.window = {{location: {{protocol: 'http:', pathname: '/preview/prj_abc123/v2/', hash: '#/add?x=1'}}, navigator: {{}}}};
const A = await import({json.dumps((LIB / 'aifill.js').as_uri())});
let body; await A.aiFill('hi', [{{id:'a',label:'A'}}], {{url: 'http://x/_fill', fetchImpl: async (u, o) => {{ body = JSON.parse(o.body); return {{ok: true, json: async () => ({{source: 'ai', values: {{}}}})}} }} }});
console.log(JSON.stringify(body));""")
        self.assertEqual((r["project_id"], r["page"], r["lang"]), ("prj_abc123", "/add", "zh-TW"))


ON = "window.__I2P_FILL__ = true;"                                        # the automation browser skips the AI unless the page says so (matrices stay on the rules)


class AiInThePage(unittest.TestCase):
    """真的 POC 頁面（chat_home）：預覽伺服器的 /_fill 轉給假後端。"""
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads(json.dumps(L.SPEC))
        cls.tmp = tempfile.TemporaryDirectory()
        store = VersionStore(Path(cls.tmp.name) / "v")
        cls.api = {"fn": lambda b: ai({}), "delay": 0.0}
        cls.fake = FakeFillApi(lambda b: cls.api["fn"](b)); cls.fake.__enter__()
        cls.srv = PreviewServer(Path(cls.tmp.name) / "v", port=0, fill_backend=cls.fake.url).start()
        agent.build_poc(cls.spec, project_id="aif", store=store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/aif/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.fake.__exit__(); cls.tmp.cleanup()

    def go(self, fn, steps, tag, on=True, delay=0.0):
        self.fake.requests.clear(); self.fake.delay = delay; type(self).api["fn"] = fn
        r = run_steps(self.url, steps, Path(self.tmp.name) / tag, step_timeout_ms=6000, init_script=ON if on else None)
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        return r

    def say(self, text, extra=(), wait="1000"):
        return [{"action": "goto", "value": "#/"}, {"action": "speak", "value": text}, {"action": "wait", "value": wait}, *extra]

    def test_ai_values_are_saved_and_the_request_names_the_project(self):
        r = self.go(lambda b: ai({"title": "薪水", "amount": 58000, "type": "收入", "category": "薪資"}, heard="11月薪水58000元"),
                    self.say("11月薪水58000", [{"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"},
                                              {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝58000"},
                                              {"action": "assert_text", "selector": "[data-testid=chat-filled-type]", "value": "收入"},
                                              {"action": "assert_text", "selector": "[data-testid=chat-note]", "value": "AI 幫你理解"}]), "ai")
        self.assertEqual(len(self.fake.requests), 1)
        b = self.fake.requests[0]["body"]
        self.assertEqual((b["project_id"], b["lang"], b["page"], b["text"]), ("aif", "zh-TW", "/", "11月薪水58000"))
        self.assertTrue(any(f["id"] == "amount" and f["required"] for f in b["fields"]))
        self.assertEqual(r["console_errors"], [])

    def test_shows_busy_while_waiting(self):
        self.go(lambda b: ai({"title": "早餐", "amount": 50, "type": "支出", "category": "餐飲"}),
                [{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "早餐50"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                 {"action": "assert_visible", "selector": "[data-testid=chat-busy]"}, {"action": "wait", "value": "2200"},
                 {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"}], "busy", delay=1.2)

    def test_several_records_saved_at_once_and_undone_together(self):
        recs = [{"title": "甲早餐", "amount": 60, "type": "支出", "category": "餐飲"}, {"title": "乙午餐", "amount": 120, "type": "支出", "category": "餐飲"}, {"title": "丙晚餐", "amount": 200, "type": "支出", "category": "餐飲"}]
        back = [{"action": "click", "selector": "[data-testid=chat-undo]"}] 
        lists = lambda extra: self.say("早餐60午餐120晚餐200", [{"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓（共 3 筆）"}, *extra, {"action": "goto", "value": "#/v"}, {"action": "wait", "value": "300"}, {"action": "goto", "value": "#/"}, {"action": "wait", "value": "600"}])
        kept = self.go(lambda b: ai(records=recs), lists([]), "many")["steps"][-1]["visible_text"]
        for t in ("甲早餐", "乙午餐", "丙晚餐"): self.assertIn(t, kept)
        gone = self.go(lambda b: ai(records=recs), lists(back), "undo")["steps"][-1]["visible_text"]
        for t in ("甲早餐", "乙午餐", "丙晚餐"): self.assertNotIn(t, gone)           # one undo took back all three

    def test_nonsense_says_what_was_heard_and_asks(self):
        r = self.go(lambda b: ai({}, heard="哈哈今天天氣不錯"), self.say("哈哈今天天氣不錯", [{"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "我聽到：「哈哈今天天氣不錯」"}, {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "請問"}]), "nonsense")
        self.assertNotIn("已記下", r["steps"][-1]["visible_text"])

    def test_missing_required_starts_with_what_was_heard_and_asks_only_for_it(self):
        self.go(lambda b: ai({"title": "午餐", "type": "支出", "category": "餐飲"}, heard="午餐花的錢"), self.say("午餐花的錢", [
            {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "我聽到：「午餐花的錢」"}, {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "還差：金額"}]), "missing")

    def test_rules_take_over_when_the_ai_is_off_or_the_backend_is_down(self):
        for tag, fn in (("off", lambda b: {"source": "off", "reason": "今天用量已達上限", "values": {}}), ("err", lambda b: (500, {"detail": "x"}))):
            self.go(fn, self.say("11月薪水58000", [{"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"}, {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝58000"},
                                                          {"action": "assert_text", "selector": "[data-testid=chat-note]", "value": "固定規則（目前沒有用到 AI）"}]), tag)
            self.assertEqual(len(self.fake.requests), 1)
        down = PreviewServer(Path(self.tmp.name) / "v", port=0, fill_backend="http://127.0.0.1:9").start()       # nothing listens there
        try:
            r = run_steps(f"http://127.0.0.1:{down.port}/preview/aif/v1/", self.say("11月薪水58000", [{"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝58000"}]), Path(self.tmp.name) / "down", step_timeout_ms=6000, init_script=ON)
            self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        finally:
            down.stop()

    def test_speak_waits_until_the_sentence_is_handled_and_reports_who_understood(self):
        slow = lambda b: ai({"title": "慢午餐", "amount": 90, "type": "支出", "category": "餐飲"})
        r = self.go(slow, [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "慢午餐90"},                       # no wait step: speak itself returns after the AI answered and the record was saved
                           {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"}], "wait", delay=1.0)
        self.assertEqual(r["steps"][1]["fill"], {"source": "ai", "reason": "", "image": False})
        r = self.go(lambda b: (500, {}), [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "午餐100"}], "who", delay=0.0)
        self.assertEqual(r["steps"][1]["fill"]["source"], "rules"); self.assertIn("500", r["steps"][1]["fill"]["reason"])
        r = self.go(lambda b: ai({}), [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "午餐100"}], "off", on=False)
        self.assertEqual(r["steps"][1]["fill"]["source"], "rules")

    def test_four_times_a_day_is_four_records_saved_and_undone_together(self):
        rec = lambda t: {"title": "降血壓藥", "amount": 1, "type": "支出", "category": "餐飲", "emoji": t}
        recs = [rec("08:00"), rec("12:30"), rec("18:30"), rec("21:30")]
        r = self.go(lambda b: ai(records=recs), self.say("降血壓藥一天四次三餐飯後跟睡前", [{"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓（共 4 筆）"}]), "four")
        self.assertEqual(len(self.fake.requests), 1)

    def test_entry_that_saves_one_record_takes_the_first_and_says_so(self):
        spec = json.loads(json.dumps(L.SPEC))
        for c in spec["pages"][0]["components"]:
            if c["type"] == "chat_home": c["auto_save"] = False
        store = VersionStore(Path(self.tmp.name) / "v"); agent.build_poc(spec, project_id="one", store=store, serve=False)
        recs = [{"title": "甲", "amount": 1, "type": "支出", "category": "餐飲"}, {"title": "乙", "amount": 2, "type": "支出", "category": "餐飲"}]
        self.fake.requests.clear(); type(self).api["fn"] = lambda b: ai(records=recs)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/one/v1/", [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "甲乙兩筆"},
                       {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "先取第一筆；其他可以再講一次"}], Path(self.tmp.name) / "one", step_timeout_ms=6000, init_script=ON)
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        self.assertNotIn("已記下", r["steps"][-1]["visible_text"])

    def test_automation_default_never_calls_the_ai(self):
        self.go(lambda b: ai({"title": "x", "amount": 1, "type": "支出"}), self.say("11月薪水58000", [{"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝58000"}]), "default", on=False)
        self.assertEqual(self.fake.requests, [])


if __name__ == "__main__":
    unittest.main()
