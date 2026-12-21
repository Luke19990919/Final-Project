"""記帳回饋（使用者實測 prj_e5b6691fd9）：整句拆多欄、item_keywords、takes_rest、derive、依值變色／Emoji、門檻提醒、VoiceInput 拆欄。"""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

EXTRACT = ROOT / "poc-runtime/template/src/lib/extract.js"
CAT = ["餐飲", "交通", "薪資", "其他"]
FIELDS = [
    {"id": "title", "label": "項目", "type": "text", "required": True, "takes_rest": True},
    {"id": "amount", "label": "金額", "type": "number", "required": True, "unit": "元/塊"},
    {"id": "category", "label": "類別", "type": "select", "options": CAT, "required": True,
     "item_keywords": {"餐飲": ["午餐", "早餐", "便當", "咖啡"], "交通": ["捷運", "計程車", "加油"]}, "keywords": {"薪資": ["薪水", "薪資"]}},
    {"id": "type", "label": "收支類型", "type": "select", "options": ["收入", "支出"], "required": True,
     "keywords": {"支出": ["花了", "花", "買", "付"], "收入": ["領了", "領", "賺", "收到", "入帳"]},
     "derive": {"from": "category", "map": {"薪資": "收入"}, "default": "支出", "editable": True}},
    {"id": "emoji", "label": "Emoji", "type": "text", "derive": {"from": "category", "map": {"餐飲": "🍔", "交通": "🚆", "薪資": "💰"}, "default": "🧾", "editable": False}},
]


def node(js):
    r = subprocess.run(["node", "--input-type=module", "-e", f"import * as X from {json.dumps(EXTRACT.as_uri())}; {js}"], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def ex(text, fields=FIELDS):
    return node(f"const r = X.extract({json.dumps(text, ensure_ascii=False)}, {json.dumps(fields, ensure_ascii=False)}); console.log(JSON.stringify({{v: r.values, filled: r.filled, req: r.required_missing.map(f => f.id), say: X.reply(r, {{confirm: '已記下：{{title}} {{amount}} 元，{{type}}，{{category}}'}}).say}}))")


class Extract(unittest.TestCase):
    def test_lunch_sentence_fills_item_amount_type_category(self):
        r = ex("午餐花了120元")
        self.assertEqual({k: r["v"][k] for k in ("title", "amount", "type", "category")}, {"title": "午餐", "amount": "120", "type": "支出", "category": "餐飲"})
        self.assertEqual(r["v"]["emoji"], "🍔")
        self.assertEqual(r["req"], [])                                    # derive runs before required_missing: no question about 收支類型
        self.assertEqual(r["say"], "已記下：午餐 120 元，支出，餐飲")        # the derived value is in the confirmation variables

    def test_item_word_chooses_category_but_stays_in_the_item(self):
        r = ex("早餐60元")["v"]
        self.assertEqual((r["title"], r["amount"], r["category"], r["type"]), ("早餐", "60", "餐飲", "支出"))

    def test_income_and_bare_number(self):
        self.assertEqual(ex("領了薪水3萬5")["v"]["amount"], "35000")              # 3萬5 is not 3
        r = ex("領了薪水35000元")["v"]
        self.assertEqual((r["type"], r["category"], r["amount"]), ("收入", "薪資", "35000"))
        self.assertEqual(ex("捷運花了350")["v"]["amount"], "350")        # single number field: a bare number is accepted

    def test_editable_derive_never_overrides_what_was_said(self):
        r = ex("領了午餐退款200元")["v"]
        self.assertEqual((r["type"], r["category"]), ("收入", "餐飲"))

    def test_silent_derived_field_is_not_announced(self):
        r = ex("午餐花了120元")
        em = [x for x in r["filled"] if x["id"] == "emoji"][0]
        self.assertTrue(em["silent"])
        self.assertNotIn("Emoji", ex("午餐花了120元", FIELDS)["say"].replace("已記下：午餐 120 元，支出，餐飲", ""))


TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}
ROWS = [{"id": 1, "title": "午餐", "amount": 120, "type": "支出", "category": "餐飲", "emoji": "🍔"},
        {"id": 2, "title": "薪水", "amount": 35000, "type": "收入", "category": "薪資", "emoji": "💰"}]
FORM = [{"name": f["id"], **{k: v for k, v in f.items() if k not in ("id", "takes_rest", "item_keywords", "keywords")}} for f in FIELDS]
SPEC = {"app_name": "語音記帳", "chosen_style": {"tokens": TOK},
        "data_model": {"records": {"rows": ROWS}, "budgets": {"rows": [{"id": 1, "amount": 100}]}},
        "pages": [
            {"name": "首頁", "route": "/", "purpose": "說一句就記帳", "maps_to_feature": "語音記帳", "components": [
                {"type": "navbar"},
                {"type": "chat_home", "greeting": "今天花了什麼？", "fields": FIELDS},
                {"type": "voice_input", "target": "title", "sample_text": "午餐花了120元"},
                {"type": "threshold_alert", "label": "支出合計", "collection": "records", "sum": "amount", "where": {"type": "支出"}, "limit": {"collection": "budgets", "field": "amount"},
                 "over_text": "已超支 {over} 元", "under_text": "還剩 {left} 元"},
                {"type": "list", "collection": "records", "title_field": "title", "meta": [{"field": "amount", "label": "金額"}],
                 "tone": {"field": "type", "map": {"收入": "success", "支出": "danger", "怪": "neon"}}, "icon": {"field": "emoji"}},
                {"type": "form", "collection": "records", "submit_label": "儲存", "success_message": "已儲存", "fields": FORM}]},
            {"name": "語音頁", "route": "/v", "purpose": "沒有 chat_home 的頁面", "maps_to_feature": "語音", "components": [
                {"type": "navbar"}, {"type": "voice_input", "target": "title", "sample_text": "早餐60元", "fields": FIELDS},
                {"type": "form", "collection": "records", "submit_label": "儲存", "success_message": "已儲存", "fields": FORM}]}]}


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name) / "v")
        cls.srv = PreviewServer(Path(cls.tmp.name) / "v", port=0).start()
        cls.b = agent.build_poc(SPEC, project_id="led", store=cls.store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/led/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def run_(self, steps, tag):
        r = run_steps(self.url, steps, Path(self.tmp.name) / tag, step_timeout_ms=5000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        return r

    def test_build_ok_and_warns_about_bad_tone_and_double_mic(self):
        self.assertEqual(self.b["status"], "success", self.b.get("known_limitations"))
        w = codegen.generate_full(SPEC)[2]
        self.assertTrue(any("neon" in x for x in w), w)
        self.assertTrue(any("兩個語音入口" in x for x in w), w)

    def test_home_has_only_one_mic(self):
        r = self.run_([{"action": "goto", "value": "#/"}, {"action": "assert_visible", "selector": "[data-testid=chat-mic]"},
                       {"action": "assert_count", "selector": "[data-testid=voice-btn]", "value": "0"}], "mic")

    def test_chat_saves_straight_away_when_every_required_field_was_heard(self):          # 12/21: speech/typing saves the record itself
        self.run_([{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "午餐花了120元"},
                   {"action": "click", "selector": "[data-testid=chat-send]"},
                   {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"},
                   {"action": "assert_text", "selector": "[data-testid=chat-filled-type]", "value": "收支類型＝支出"},
                   {"action": "assert_count", "selector": "[data-testid=chat-filled-emoji]", "value": "0"},         # the silent derived field is not announced
                   {"action": "assert_text", "selector": "[data-testid=row-icon]", "value": "🍔"},
                   {"action": "assert_visible", "selector": "[data-testid=chat-undo]"},
                   {"action": "assert_value", "selector": "form input[name=title]", "value": ""}], "chat")           # the form was not filled: nothing is left to press

    def test_chat_with_a_missing_required_field_fills_the_form_and_asks_only_for_it(self):
        r = self.run_([{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "午餐"},
                       {"action": "click", "selector": "[data-testid=chat-send]"},
                       {"action": "assert_value", "selector": "form input[name=title]", "value": "午餐"},
                       {"action": "assert_count", "selector": "[data-testid=chat-undo]", "value": "0"},
                       {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "還差：金額"}], "chatmiss")
        self.assertNotIn("已記下", r["steps"][-1]["visible_text"].split("今天花了什麼")[-1].split("還差")[0])

    def test_editable_derive_follows_category_until_the_person_picks(self):
        self.run_([{"action": "goto", "value": "#/"}, {"action": "select", "selector": "form select[name=category]", "value": "薪資"},
                   {"action": "assert_value", "selector": "form select[name=type]", "value": "收入"},
                   {"action": "assert_value", "selector": "form input[name=emoji]", "value": "💰"},
                   {"action": "select", "selector": "form select[name=type]", "value": "支出"},
                   {"action": "select", "selector": "form select[name=category]", "value": "交通"},
                   {"action": "assert_value", "selector": "form select[name=type]", "value": "支出"},
                   {"action": "assert_value", "selector": "form input[name=emoji]", "value": "🚆"}], "derive")

    def test_readonly_derived_field_cannot_be_typed(self):
        self.run_([{"action": "goto", "value": "#/"}, {"action": "assert_visible", "selector": "form input[name=emoji][readonly]"}], "ro")

    def test_list_rows_are_coloured_and_have_emoji(self):
        self.run_([{"action": "goto", "value": "#/"}, {"action": "assert_count", "selector": "[data-tone=success]", "value": "1"},
                   {"action": "assert_count", "selector": "li [data-tone=danger]", "value": "1"},
                   {"action": "assert_count", "selector": "[data-testid=row-icon]", "value": "2"},
                   {"action": "assert_text", "selector": "[data-testid=row-icon]", "value": "🍔"}], "tone")

    def test_threshold_flips_when_spending_goes_over(self):
        self.run_([{"action": "goto", "value": "#/"}, {"action": "assert_text", "selector": "[data-testid=threshold-text]", "value": "已超支 20 元"},
                   {"action": "assert_visible", "selector": "[data-testid=threshold-alert][data-state=over]"}], "over")

    def test_threshold_under_text_after_a_smaller_spend(self):
        spec = json.loads(json.dumps(SPEC)); spec["data_model"]["budgets"]["rows"][0]["amount"] = 500
        agent.build_poc(spec, project_id="led2", store=self.store, serve=False)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/led2/v1/", [{"action": "goto", "value": "#/"}, {"action": "assert_text", "selector": "[data-testid=threshold-text]", "value": "還剩 380 元"}],
                      Path(self.tmp.name) / "under", step_timeout_ms=5000)
        self.assertEqual([s["error"] for s in r["steps"] if not s["ok"]], [])

    def test_voice_input_on_a_form_page_splits_the_sentence(self):
        fake = """class FakeSR { start() { setTimeout(() => this.onaudiostart && this.onaudiostart(), 30); setTimeout(() => { this.onresult && this.onresult({results: [[{transcript: '午餐花了120元'}]]}) }, 120) }
          stop() { setTimeout(() => this.onend && this.onend(), 30) } abort() {} }
          window.SpeechRecognition = window.webkitSpeechRecognition = FakeSR; Object.defineProperty(navigator, 'webdriver', {get: () => false})"""
        r = run_steps(self.url + "#/v", [{"action": "goto", "value": "#/v"}, {"action": "click", "selector": "testid=voice-btn"}, {"action": "wait", "value": "300"}, {"action": "click", "selector": "testid=voice-btn"},
                      {"action": "wait", "value": "300"},
                      {"action": "assert_text", "selector": "[data-testid=voice-fill-note]", "value": "已記下 ✓"},
                      {"action": "assert_visible", "selector": "[data-testid=voice-undo]"}],
                      Path(self.tmp.name) / "vi", step_timeout_ms=5000, fake_media=True, init_script=fake)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertIn("聽到：午餐花了120元", r["steps"][-1]["visible_text"])


if __name__ == "__main__":
    unittest.main()
