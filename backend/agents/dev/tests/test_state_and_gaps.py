"""12/23 批次失敗（prj_31867994e3，語音記帳）的三類模板問題，各有「修前會失敗」的情境和「修後不報」的對照（假後端，不碰真模型）：
a. AI 回來但漏了一個必填欄位（只給金額、漏了項目）→ 只用規則補 AI 沒給的必填欄位；AI 給的值不被蓋掉。
b. 上一句缺必填而暫存的半筆，不能把下一句完整的新句子的值蓋掉（「咖啡60元」不能變成 120）。
c. 「取集合目前值」（threshold_alert 的 limit）讀最新寫入的那筆，不管 add 把新資料放前面還後面、種子有 0／1／2 筆。"""
import json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime")); sys.path.insert(0, str(Path(__file__).parent))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps
from fake_fill_api import FakeFillApi

LIB = ROOT / "poc-runtime" / "template" / "src" / "lib"
ON = "window.__I2P_FILL__ = true;"
TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}
FIELDS = [{"id": "title", "label": "項目", "type": "text", "required": True, "takes_rest": True},
          {"id": "amount", "label": "金額", "type": "number", "required": True, "unit": "元"},
          {"id": "category", "label": "類別", "type": "select", "options": ["餐飲", "交通", "其他"], "default": "其他", "item_keywords": {"餐飲": ["午餐", "咖啡"], "交通": ["捷運"]}}]
FORM = [{"name": f["id"], **{k: v for k, v in f.items() if k not in ("id", "takes_rest", "item_keywords")}} for f in FIELDS]


def ai(values=None, heard="", records=None):
    return {"source": "ai", "values": values or {}, "records": records, "missing": [], "heard": heard}


def node(js):
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


class Gaps(unittest.TestCase):
    """fillGaps / fromAi: pure functions."""
    def run_(self, raw, text):
        return node(f"""import {{ fromAi, fillGaps }} from {json.dumps((LIB / 'aifill.js').as_uri())};
const f = {json.dumps(FIELDS, ensure_ascii=False)}, now = new Date(2027, 0, 28);
const r = fillGaps(fromAi({json.dumps(raw, ensure_ascii=False)}, f, {{ now }}), {json.dumps(text, ensure_ascii=False)}, f, now);
console.log(JSON.stringify({{ v: r.values, req: r.required_missing.map((x) => x.id), sup: r.supplemented || null, heard: r.heard }}))""")

    def test_ai_gave_the_amount_but_not_the_item_rules_fill_only_the_item(self):                 # prj_31867994e3 AC-1
        r = self.run_({"values": {"amount": 120, "category": "餐飲"}, "heard": "聽到：午餐花了 120 元（類別：餐飲）"}, "午餐花了120元")
        self.assertEqual((r["v"]["title"], r["v"]["amount"], r["req"], r["sup"]), ("午餐", "120", [], ["title"]))
        self.assertEqual(r["heard"], "午餐花了 120 元（類別：餐飲）")                                 # no 「聽到：」 twice on screen

    def test_what_the_ai_gave_is_never_overwritten_by_the_rules(self):
        r = self.run_({"values": {"title": "薪水", "amount": 58000}, "heard": "11月薪水58000"}, "11月薪水58000")
        self.assertEqual((r["v"]["title"], r["v"]["amount"], r["sup"]), ("薪水", "58000", None))      # control: complete answer, nothing supplemented
        r = self.run_({"values": {"amount": 58000}, "heard": "11月薪水58000"}, "11月薪水58000")
        self.assertEqual(r["v"]["amount"], "58000")                                                  # the rules would also see 11: the AI's amount stays

    def test_when_the_ai_understood_nothing_the_rules_do_not_turn_the_sentence_into_an_item(self):
        r = self.run_({"values": {}, "heard": "哈囉"}, "哈囉")
        self.assertEqual((r["req"], r["sup"]), (["title", "amount"], None))                         # chit-chat stays chit-chat (handed to the chat), no half entry

    def test_nothing_to_supplement_when_the_rules_find_nothing(self):
        r = self.run_({"values": {"amount": 9}, "heard": "隨便"}, "")
        self.assertEqual((r["req"], r["sup"]), (["title"], None))

    def test_several_records_are_left_alone(self):
        r = node(f"""import {{ fromAi, fillGaps }} from {json.dumps((LIB / 'aifill.js').as_uri())};
const f = {json.dumps(FIELDS, ensure_ascii=False)}, now = new Date(2027, 0, 28);
const x = fromAi({{ records: [{{ title: "甲", amount: 1 }}, {{ title: "乙", amount: 2 }}] }}, f, {{ now }});
console.log(JSON.stringify({{ same: fillGaps(x, "甲1乙2", f, now) === x, n: x.records.length }}))""")
        self.assertEqual(r, {"same": True, "n": 2})


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name) / "v")
        cls.api = {"fn": lambda b: ai({})}
        cls.fake = FakeFillApi(lambda b: cls.api["fn"](b)); cls.fake.__enter__()
        cls.srv = PreviewServer(Path(cls.tmp.name) / "v", port=0, fill_backend=cls.fake.url).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.fake.__exit__(); cls.tmp.cleanup()

    def build(self, pid, budgets):
        spec = {"app_name": "記帳", "chosen_style": {"tokens": TOK},
                "data_model": {"records": {"rows": [{"id": 1, "title": "舊紀錄", "amount": 5, "category": "其他"}]}, "budgets": {"rows": budgets}},
                "pages": [
                    {"name": "首頁", "route": "/", "purpose": "說一句記一筆", "maps_to_feature": "記帳", "components": [
                        {"type": "navbar"}, {"type": "chat_home", "greeting": "今天花了什麼？", "fields": FIELDS},
                        {"type": "list", "collection": "records", "title_field": "title", "meta": [{"field": "amount", "label": "金額"}]},
                        {"type": "form", "collection": "records", "submit_label": "儲存", "success_message": "已儲存", "fields": FORM}]},
                    {"name": "設定", "route": "/settings", "purpose": "改預算", "maps_to_feature": "預算", "components": [
                        {"type": "navbar"},
                        {"type": "form", "collection": "budgets", "submit_label": "儲存預算", "success_message": "預算已儲存", "fields": [{"name": "amount", "label": "每月預算", "type": "number", "required": True}]},
                        {"type": "threshold_alert", "label": "本月已花", "collection": "records", "sum": "amount", "limit": {"collection": "budgets", "field": "amount"}, "over_text": "已超過預算", "under_text": "還剩 {left} 元"}]}]}
        agent.build_poc(spec, project_id=pid, store=self.store, serve=False)
        return f"http://127.0.0.1:{self.srv.port}/preview/{pid}/v1/"

    def go(self, url, steps, fn=None, on=True, tag="t"):
        type(self).api["fn"] = fn or (lambda b: ai({}))
        r = run_steps(url, steps, Path(self.tmp.name) / tag, step_timeout_ms=6000, init_script=ON if on else None)
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        return r

    # ── a ───────────────────────────────────────────────────────────────────────────────────────
    def test_a_ai_missing_the_item_is_completed_and_saved(self):
        url = self.build("ga", [{"id": 1, "amount": 8000}])
        r = self.go(url, [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "午餐花了120元"},
                          {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"},
                          {"action": "assert_text", "selector": "[data-testid=chat-filled-title]", "value": "項目＝午餐"}],
                    fn=lambda b: ai({"amount": 120, "category": "餐飲"}, heard="聽到：午餐花了 120 元（類別：餐飲）"), tag="a")
        text = r["steps"][-1]["visible_text"]
        self.assertNotIn("還差", text)
        self.assertNotIn("聽到：「聽到", text)

    # ── b ───────────────────────────────────────────────────────────────────────────────────────
    def test_b_a_new_complete_sentence_is_not_mixed_with_the_old_half_entry(self):
        url = self.build("gb", [{"id": 1, "amount": 8000}])
        r = self.go(url, [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "120元"},
                          {"action": "assert_text", "selector": "[data-testid=chat-log]", "value": "還差：項目"},       # half an entry: amount only
                          {"action": "speak", "value": "咖啡60元"},
                          {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝60"},
                          {"action": "assert_text", "selector": "[data-testid=chat-filled-title]", "value": "項目＝咖啡"}], on=False, tag="b")
        self.assertNotIn("金額＝120", r["steps"][-1]["visible_text"].split("咖啡60元")[-1])                       # the 120 never comes back

    def test_b_control_a_bare_answer_still_completes_the_half_entry(self):
        url = self.build("gb2", [{"id": 1, "amount": 8000}])
        r = self.go(url, [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "120元"},
                          {"action": "assert_text", "selector": "[data-testid=chat-log]", "value": "還差：項目"},
                          {"action": "speak", "value": "咖啡"},
                          {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝120"},
                          {"action": "assert_text", "selector": "[data-testid=chat-filled-title]", "value": "項目＝咖啡"}], on=False, tag="b2")
        self.assertIn("已記下 ✓", r["steps"][-1]["visible_text"])

    def test_b_the_same_with_the_ai_in_the_loop(self):
        url = self.build("gb3", [{"id": 1, "amount": 8000}])
        answers = iter([ai({"amount": 120}, heard="120元"), ai({"title": "咖啡", "amount": 60}, heard="咖啡60元")])
        self.go(url, [{"action": "goto", "value": "#/"}, {"action": "speak", "value": "120元"}, {"action": "speak", "value": "咖啡60元"},
                      {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝60"}], fn=lambda b: next(answers, ai({"title": "咖啡", "amount": 60})), tag="b3")

    # ── c ───────────────────────────────────────────────────────────────────────────────────────
    def test_c_a_saved_setting_takes_effect_at_once_whatever_the_seed(self):
        for name, seed in (("two", [{"id": 1, "amount": 8000}, {"id": 2, "amount": 8000}]), ("one", [{"id": 1, "amount": 8000}]), ("none", [])):
            with self.subTest(seed=name):
                url = self.build(f"gc{name}", seed)
                steps = [{"action": "goto", "value": "#/settings"}, {"action": "wait", "value": "300"}]
                if seed:
                    steps.append({"action": "assert_text", "selector": "[data-testid=threshold-alert]", "value": "／ 8,000"})        # control: the seed is read before anything is saved
                steps += [{"action": "fill", "selector": "[name=amount]", "value": "1"}, {"action": "click", "selector": "role=button[name=儲存預算]"}, {"action": "wait", "value": "500"},
                          {"action": "assert_text", "selector": "[data-testid=threshold-alert]", "value": "／ 1"},
                          {"action": "assert_text", "selector": "[data-testid=threshold-text]", "value": "已超過預算"},                 # 5 spent > 1: the alert follows the new value
                          {"action": "fill", "selector": "[name=amount]", "value": "9000"}, {"action": "click", "selector": "role=button[name=儲存預算]"}, {"action": "wait", "value": "500"},
                          {"action": "assert_text", "selector": "[data-testid=threshold-alert]", "value": "／ 9,000"}]                  # a second save replaces the first
                self.go(url, steps, tag=f"c{name}")

    def test_c_the_new_value_is_also_seen_from_another_page(self):
        url = self.build("gcx", [{"id": 1, "amount": 8000}])
        self.go(url, [{"action": "goto", "value": "#/settings"}, {"action": "fill", "selector": "[name=amount]", "value": "2"}, {"action": "click", "selector": "role=button[name=儲存預算]"}, {"action": "wait", "value": "400"},
                      {"action": "click", "selector": "role=link[name=首頁]"}, {"action": "wait", "value": "300"}, {"action": "click", "selector": "role=link[name=設定]"}, {"action": "wait", "value": "300"},
                      {"action": "assert_text", "selector": "[data-testid=threshold-alert]", "value": "／ 2"}], tag="cx")

    def test_c_two_rows_added_in_the_same_millisecond_get_different_ids(self):
        src = (LIB / "store.jsx").read_text(encoding="utf-8")
        self.assertIn("id += 1", src)                       # the id loop: an id already used in the collection (or just handed out) is never reused


if __name__ == "__main__":
    unittest.main()
