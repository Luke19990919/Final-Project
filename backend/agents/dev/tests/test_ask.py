"""POC 的「問 AI」真的回答：preview server 的 /_ask 代理 ＋ AiResult 的畫面（假後端，不碰真模型；IDEA2POC_API 鎖在 :9）。"""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime")); sys.path.insert(0, str(Path(__file__).parent))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.askproxy import AskProxy
from pocrt.screenshot import run_steps
from fake_fill_api import FakeFillApi

ON = "window.__I2P_ASK__ = true;"
TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}
SRC = [{"n": 1, "url": "https://example.org/a", "title": "衛福部藥品資訊", "site": "example.org", "kind": "web", "retrieved_at": "2027-01-05", "published": "2017-02-09"}]
LOOKUP = {"source": "ai", "kind": "lookup", "text": "降血壓藥和葡萄柚汁可能互相影響［1］。", "say": "降血壓藥和葡萄柚汁可能互相影響，請向藥師確認。", "badge": "網頁原文摘錄（附出處）",
          "plain": "降血壓藥和葡萄柚汁可能互相影響［1］。\n［1］衛福部藥品資訊 https://example.org/a（文章日期 2017-02-09，查詢日期 2027-01-05）", "points": [{"text": "可能互相影響", "source": 1}], "sources": SRC, "found": True, "need_detail": False, "disclaimer": "僅供參考，請向藥師確認。", "search_notice": "你的問題會送到搜尋引擎查資料", "cached": False, "reason": ""}
ADVICE = {"source": "ai", "kind": "advice", "text": "多休息、多喝水。", "say": "多休息、多喝水。", "badge": "AI 回答，可能有誤，僅供參考", "sources": [], "disclaimer": "", "reason": ""}
OWN = {"source": "ai", "kind": "own_data", "text": "這題看你的紀錄就有答案。", "say": "這題看你的紀錄就有答案。", "badge": "依你的紀錄", "sources": [], "disclaimer": "", "reason": "", "collection": None}


def spec():
    ai = {"type": "ai_result", "label": "能不能一起吃？", "placeholder": "例：可以喝葡萄柚汁嗎", "button_label": "查衝突", "samples": [], "replies": [{"keywords": ["葡萄柚"], "text": "示範：建議避免。"}],
          "default_reply": "沒有這題的示範資料", "mode": "chat", "speak": {"auto": True}, "search_notice": True}
    plain = dict(ai, label="聊聊", button_label="問", search_notice=False)
    return {"app_name": "用藥", "chosen_style": {"tokens": TOK},
            "data_model": {"meds": {"rows": [{"id": 1, "name": "降血壓藥", "dose": "一顆"}]}},
            "pages": [{"name": "問藥", "route": "/", "purpose": "問", "maps_to_feature": "問", "components": [{"type": "navbar"}, ai]},
                      {"name": "閒聊", "route": "/chat", "purpose": "聊", "maps_to_feature": "聊", "components": [{"type": "navbar"}, plain]},
                      {"name": "藥單", "route": "/meds", "purpose": "看", "maps_to_feature": "藥單", "components": [{"type": "navbar"}, {"type": "list", "collection": "meds", "title_field": "name", "meta": [{"field": "dose", "label": "劑量"}]}]},
                      {"name": "對話", "route": "/talk", "purpose": "對話", "maps_to_feature": "對話", "components": [{"type": "navbar"}, {"type": "chat_home", "greeting": "想問什麼？", "fields": []}, plain]}]}


Q = json.dumps({"question": "好"}, ensure_ascii=False).encode()


class Proxy(unittest.TestCase):
    def test_forwards_every_field_and_returns_the_whole_answer(self):
        seen = {}
        with FakeFillApi(lambda b: (seen.update(b), LOOKUP)[1]) as api:
            body = {"question": "葡萄柚", "lang": "zh-TW", "page": "/", "topic": "t", "today": "2027-01-05", "speak": True, "records_page": "藥單", "search_ok": True, "search_page": "問藥"}
            s, h, d = AskProxy(api.url).handle(json.dumps(body, ensure_ascii=False).encode(), "http://x/preview/prj_abc/v1/")
        self.assertEqual(s, 200); self.assertEqual(json.loads(d), LOOKUP)
        self.assertEqual({k: seen[k] for k in body}, body); self.assertEqual(seen["project_id"], "prj_abc")
        self.assertEqual(api.requests[0]["path"], "/api/poc/ask")

    def test_every_failure_is_an_off_answer_with_a_plain_reason(self):
        p = AskProxy("http://127.0.0.1:9")
        for raw, why in ((b"nope", "格式"), (b"{}", "沒有問題"), (b'{"question": "  "}', "沒有問題"), (json.dumps({"question": "字" * 5000}).encode(), "太長")):
            s, _, d = p.handle(raw); j = json.loads(d)
            self.assertEqual((s, j["source"]), (200, "off")); self.assertIn(why, j["reason"])
        s, _, d = p.handle(Q); self.assertEqual(json.loads(d), {"source": "off", "reason": "連不上後端"})
        with FakeFillApi(lambda b: (500, {})) as api:
            self.assertEqual(json.loads(AskProxy(api.url).handle(Q)[2])["reason"], "後端回 500")
        with FakeFillApi(lambda b: (422, {"detail": "頁名太長"})) as api:
            self.assertEqual(json.loads(AskProxy(api.url).handle(Q)[2])["reason"], "頁名太長")


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name) / "v")
        cls.answer = {"fn": lambda b: LOOKUP}
        cls.fake = FakeFillApi(lambda b: cls.answer["fn"](b), delay=0.6); cls.fake.__enter__()
        cls.srv = PreviewServer(Path(cls.tmp.name) / "v", port=0, fill_backend=cls.fake.url).start()
        agent.build_poc(spec(), project_id="ask1", store=cls.store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/ask1/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.fake.__exit__(); cls.tmp.cleanup()

    def go(self, steps, answer=None, on=True, url=None, init=None):
        type(self).answer["fn"] = answer or (lambda b: LOOKUP)
        self.fake.requests.clear()
        r = run_steps(url or self.url, [{"action": "goto", "value": "#/"}] + steps, Path(self.tmp.name) / "o", step_timeout_ms=5000, init_script=init if init is not None else (ON if on else None))
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    ASK = [{"action": "fill", "selector": "textarea[name=ai_input]", "value": "降血壓藥可以喝葡萄柚汁嗎"}, {"action": "click", "selector": "[data-testid=ai-btn]"}]

    def test_real_answer_has_badge_text_clickable_sources_disclaimer_and_waits_visibly(self):
        r = self.go([{"action": "assert_text", "selector": "[data-testid=ai-search-notice]", "value": "你的問題會送到搜尋引擎查資料"}] + self.ASK +      # the notice is there BEFORE sending
                    [{"action": "assert_text", "selector": "[data-testid=ai-thinking]", "value": "AI 正在上網查"}, {"action": "wait", "value": "1500"},
                     {"action": "assert_text", "selector": "[data-testid=ai-real-badge]", "value": "網頁原文摘錄（附出處）"},
                     {"action": "assert_text", "selector": "[data-testid=ai-real-text]", "value": "可能互相影響"},
                     {"action": "assert_text", "selector": "[data-testid=ai-disclaimer]", "value": "僅供參考，請向藥師確認。"},
                     {"action": "assert_count", "selector": "[data-testid=ai-thinking]", "value": "0"},
                     {"action": "assert_count", "selector": "[data-testid=ai-sim-badge]", "value": "0"},                           # never the demo badge next to a real answer
                     {"action": "assert_count", "selector": "[data-testid=ai-search-notice]", "value": "1"}])
        link = self.fake and r["steps"][-1]
        b = self.fake.requests[0]["body"]
        self.assertEqual((b["question"], b["lang"], b["search_ok"], b["speak"], b["page"]), ("降血壓藥可以喝葡萄柚汁嗎", "zh-TW", True, True, "/"))
        self.assertEqual(b["records_page"], "藥單"); self.assertEqual(b["project_id"], "ask1"); self.assertNotIn("search_page", b)
        self.assertIn("能不能一起吃？", b["topic"])
        self.assertEqual(self.fake.requests[0]["path"], "/api/poc/ask")

    def test_a_disclaimer_that_is_also_the_end_of_the_text_is_shown_once(self):
        dz = "僅供參考，請向藥師確認。不是醫療建議。"
        both = dict(LOOKUP, text="降血壓藥和葡萄柚汁可能互相影響［1］。" + dz, disclaimer=dz)
        r = self.go(self.ASK + [{"action": "wait", "value": "1500"}, {"action": "assert_text", "selector": "[data-testid=ai-disclaimer]", "value": dz}], answer=lambda b: both)
        self.assertEqual(r["steps"][-1]["visible_text"].count(dz), 1)
        self.assertIn("可能互相影響", r["steps"][-1]["visible_text"])
        # control: a disclaimer that is NOT in the text is still shown (once), the text is untouched
        r = self.go(self.ASK + [{"action": "wait", "value": "1500"}], answer=lambda b: LOOKUP)
        self.assertEqual(r["steps"][-1]["visible_text"].count("僅供參考，請向藥師確認。"), 1)
        # the same text in the middle is kept (only a TAIL is removed)
        mid = dict(LOOKUP, text="開頭" + dz + "後面還有內容。", disclaimer=dz)
        r = self.go(self.ASK + [{"action": "wait", "value": "1500"}], answer=lambda b: mid)
        self.assertEqual(r["steps"][-1]["visible_text"].count(dz), 2)

    def test_sources_open_in_a_new_tab_safely(self):
        r = self.go(self.ASK + [{"action": "wait", "value": "1500"}, {"action": "assert_visible", "selector": "[data-testid=ai-sources] a[target=_blank][rel='noopener noreferrer'][href='https://example.org/a']"}])
        self.assertIn("衛福部藥品資訊", r["steps"][-1]["visible_text"])
        self.assertIn("文章日期 2017-02-09，查詢日期 2027-01-05", r["steps"][-1]["visible_text"])

    def test_the_reply_is_spoken_with_say_not_the_long_text(self):
        r = self.go(self.ASK + [{"action": "wait", "value": "1500"}, {"action": "assert_visible", "selector": "[data-testid=ai-reply-box][data-spoken='降血壓藥和葡萄柚汁可能互相影響，請向藥師確認。']"}])

    def test_box_without_search_notice_sends_search_ok_false_and_the_search_page(self):
        self.go([{"action": "goto", "value": "#/chat"}, {"action": "assert_count", "selector": "[data-testid=ai-search-notice]", "value": "0"}] + self.ASK + [{"action": "wait", "value": "1500"}],
                answer=lambda b: ADVICE)
        b = self.fake.requests[0]["body"]
        self.assertEqual((b["search_ok"], b.get("search_page")), (False, "問藥"))

    def test_advice_answer_has_its_badge_and_no_sources(self):
        self.go([{"action": "goto", "value": "#/chat"}] + self.ASK + [{"action": "wait", "value": "1500"}, {"action": "assert_text", "selector": "[data-testid=ai-real-badge]", "value": "AI 回答，可能有誤，僅供參考"},
                                                                       {"action": "assert_count", "selector": "[data-testid=ai-sources]", "value": "0"}], answer=lambda b: ADVICE)

    def test_a_lookup_answer_turns_the_search_notice_on_even_for_a_box_without_it(self):
        self.go([{"action": "goto", "value": "#/chat"}] + self.ASK + [{"action": "wait", "value": "1500"}, {"action": "assert_text", "selector": "[data-testid=ai-real-badge]", "value": "網頁原文"},
                                                                       {"action": "assert_text", "selector": "[data-testid=ai-search-notice]", "value": "搜尋引擎"}])

    def test_own_data_answer_links_to_the_page_that_shows_the_records(self):
        r = self.go([{"action": "goto", "value": "#/chat"}, {"action": "fill", "selector": "textarea[name=ai_input]", "value": "劑量是多少"}, {"action": "click", "selector": "[data-testid=ai-btn]"}, {"action": "wait", "value": "1500"},
                     {"action": "assert_text", "selector": "[data-testid=ai-real-badge]", "value": "依你的紀錄"},
                     {"action": "click", "selector": "[data-testid=ai-records-link]"}, {"action": "wait", "value": "400"},
                     {"action": "assert_text", "selector": "body", "value": "降血壓藥"}], answer=lambda b: OWN)
        self.assertTrue(r["steps"][-1]["url"].endswith("#/meds"))
        self.assertEqual(self.fake.requests[0]["body"]["records_page"], "藥單")

    def test_off_falls_back_to_the_demo_reply_and_says_why(self):
        r = self.go(self.ASK + [{"action": "wait", "value": "1500"}, {"action": "assert_text", "selector": "[data-testid=ai-off-note]", "value": "現在連不到，以下是示範回覆（今天的 AI 用量用完了）"},
                                {"action": "assert_text", "selector": "[data-testid=ai-sim-badge]", "value": "模擬 AI"},
                                {"action": "assert_text", "selector": "[data-testid=ai-reply]", "value": "示範：建議避免。"},
                                {"action": "assert_count", "selector": "[data-testid=ai-real-badge]", "value": "0"}],
                    answer=lambda b: {"source": "off", "reason": "今天的 AI 用量用完了"})

    def test_automation_and_the_offline_file_do_not_call_the_backend(self):
        self.go(self.ASK + [{"action": "wait", "value": "300"}, {"action": "assert_text", "selector": "[data-testid=ai-reply]", "value": "示範：建議避免。"}], on=False)
        self.assertEqual(self.fake.requests, [])                                        # control: nothing was sent
        self.assertFalse(Path(self.tmp.name, "x").exists())

    def test_the_offline_single_file_says_it_has_no_network(self):
        from pocrt.export import build_html
        self.fake.requests.clear()
        f = Path(self.tmp.name) / "poc.html"; f.write_bytes(build_html(self.store, "ask1", 1))
        r = run_steps(f.as_uri(), [{"action": "goto", "value": "#/"}] + self.ASK + [{"action": "assert_text", "selector": "[data-testid=ai-off-note]", "value": "離線版沒有連網，只能給示範回覆"}],
                      Path(self.tmp.name) / "off", step_timeout_ms=5000, init_script=ON)           # even when forced on, file: never calls out
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        self.assertEqual(self.fake.requests, [])

    def test_a_sentence_handed_over_by_chat_home_gets_the_real_answer_in_the_conversation(self):
        r = self.go([{"action": "goto", "value": "#/talk"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "降血壓藥可以喝葡萄柚汁嗎"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                     {"action": "assert_text", "selector": "[data-testid=chat-busy]", "value": "AI 思考中"},
                     {"action": "wait", "value": "1500"}, {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "網頁原文摘錄（附出處）"}], answer=lambda b: LOOKUP)
        self.assertIn("衛福部藥品資訊", r["steps"][-1]["visible_text"])                      # plain text carries the sources where links cannot be drawn
        self.assertEqual(len(self.fake.requests), 1)


if __name__ == "__main__":
    unittest.main()
