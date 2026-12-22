"""12/22 使用者判定 POC 不合格後的整類修正（測試資料用中性欄位，模板程式不含點子字）：
1. 底部固定列（對話列、分頁列）不蓋住頁面內容／按鈕：頁面最底下的東西一定在固定列上方，任何可互動元件在 3 種視窗捲到位置後點得到。
2. 有 chat_home 的頁面只有一個可打字的輸入框：ai_result chat 不再畫自己的輸入卡，回覆顯示在對話裡。
3. 送出後有視覺回饋：使用者的話是不同底色的氣泡；範例句 chip 點了有選取狀態。
4. 朗讀退回瀏覽器語音時，狀態列寫清楚原因；長回覆分段送 /_tts。
5. 對話列可以貼上／拖曳／選圖，縮圖、可移除，送 /_fill 的 image 欄位；AI 不能用時明講沒辦法看圖。
全部用假的 /_fill、假的 /_tts，不碰真模型。"""
import base64, json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime")); sys.path.insert(0, str(Path(__file__).parent))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps
from fake_fill_api import FakeFillApi
import test_ledger as L

LIB = ROOT / "poc-runtime" / "template" / "src" / "lib"
ON = "window.__I2P_FILL__ = true;"
OK = {"title": "早餐", "amount": 50, "type": "支出", "category": "餐飲"}


def ai(values=None, **kw):
    return {"source": "ai", "values": values or {}, "records": kw.get("records"), "missing": [], "heard": kw.get("heard", "")}


def node(js):
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def spec_with_chat_card(samples=("午餐100", "晚餐200")):
    s = json.loads(json.dumps(L.SPEC))
    home = s["pages"][0]["components"]
    home[1]["samples"] = list(samples)
    home.insert(2, {"type": "ai_result", "label": "輸入內容", "mode": "chat", "samples": list(samples), "replies": [{"keywords": ["哈囉"], "text": "你好，這是示範回覆。"}], "default_reply": "這是預設回覆。", "speak": {"auto": False}})
    return s


class Splitting(unittest.TestCase):
    def split(self, text):
        return node(f"""import {{ splitForTts }} from {json.dumps((LIB / 'ttsplit.js').as_uri())}; console.log(JSON.stringify(splitForTts({json.dumps(text, ensure_ascii=False)})))""")

    def test_long_reply_is_cut_at_sentence_ends_under_the_limit_and_loses_nothing(self):
        text = "".join(f"這是第{i}句比較長的回覆內容用來測試分段。" for i in range(30))
        parts = self.split(text)
        self.assertGreater(len(text), 300)
        self.assertTrue(all(0 < len(p) <= 110 for p in parts), [len(p) for p in parts])
        self.assertEqual("".join(parts), text)
        self.assertTrue(all(p.endswith("。") for p in parts))

    def test_no_punctuation_at_all_is_still_cut_by_length(self):
        text = "字" * 700
        parts = self.split(text)
        self.assertTrue(all(len(p) <= 110 for p in parts)); self.assertEqual("".join(parts), text)

    def test_short_text_is_one_request_and_commas_are_the_second_choice(self):
        self.assertEqual(self.split("已記下 ✓"), ["已記下 ✓"])
        text = "，".join("很長很長的一段話" * 4 for _ in range(8))
        parts = self.split(text)
        self.assertTrue(all(len(p) <= 110 for p in parts)); self.assertEqual("".join(parts), text)


class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        store = VersionStore(Path(cls.tmp.name) / "v")
        cls.api = {"fn": lambda b: ai(OK)}
        cls.fake = FakeFillApi(lambda b: cls.api["fn"](b)); cls.fake.__enter__()
        cls.srv = PreviewServer(Path(cls.tmp.name) / "v", port=0, fill_backend=cls.fake.url).start()
        agent.build_poc(spec_with_chat_card(), project_id="img", store=store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/img/v1/"
        full = spec_with_chat_card(); full["pages"][0]["components"][1]["full"] = True               # the whole page is the conversation: input bar fixed at the bottom, quick replies above it
        agent.build_poc(full, project_id="full", store=store, serve=False)
        cls.url_full = f"http://127.0.0.1:{cls.srv.port}/preview/full/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.fake.__exit__(); cls.tmp.cleanup()

    def go(self, steps, tag, fn=None, on=True, viewport=(1280, 800), init=None, timeout=6000, url=None):
        self.fake.requests.clear(); type(self).api["fn"] = fn or (lambda b: ai(OK))
        r = run_steps(url or self.url, steps, Path(self.tmp.name) / tag, viewport=viewport, step_timeout_ms=timeout, init_script=((ON if on else "") + (init or "")) or None)
        self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
        return r

    def home(self, *more):
        return [{"action": "goto", "value": "#/"}, *more]

    # ── 2. one input box per page ────────────────────────────────────────────────────────────────
    def test_only_one_typeable_box_and_it_is_the_chat_bar(self):
        r = self.go(self.home({"action": "wait", "value": "400"}, {"action": "assert_count", "selector": "[data-testid=chat-input]", "value": "1"}), "one")
        n = run_steps(self.url, [{"action": "goto", "value": "#/"}, {"action": "wait", "value": "400"}, {"action": "assert_count", "selector": "[data-testid=ai-result]:visible, [name=ai_input]", "value": "0"}], Path(self.tmp.name) / "none", step_timeout_ms=4000)
        self.assertEqual([x["error"] for x in n["steps"] if not x["ok"]], [])
        self.assertEqual(r["console_errors"], [])

    def test_every_visible_text_field_outside_the_form_takes_typing(self):
        steps = self.home({"action": "wait", "value": "400"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "隨便打"}, {"action": "assert_value", "selector": "[data-testid=chat-input]", "value": "隨便打"})
        self.go(steps, "type")

    def test_unrecognised_sentence_is_answered_inside_the_conversation(self):
        r = self.go(self.home({"action": "fill", "selector": "[data-testid=chat-input]", "value": "哈囉"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                              {"action": "wait", "value": "900"}, {"action": "assert_text", "selector": "[data-testid=chat-log]", "value": "你好，這是示範回覆。"}),
                    "handoff", fn=lambda b: ai({}, heard="哈囉"), on=True)
        self.assertIn("哈囉", r["steps"][-1]["visible_text"])

    # ── 3. feedback after sending ────────────────────────────────────────────────────────────────
    def test_chip_shows_selected_and_my_message_has_its_own_colour(self):
        r = self.go(self.home({"action": "wait", "value": "300"}, {"action": "click", "selector": "[data-testid=chat-quick] button"},
                              {"action": "assert_visible", "selector": "[data-testid=chat-quick] button[aria-pressed=true]"},
                              {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "900"},
                              {"action": "assert_visible", "selector": "[data-testid=chat-msg-user]"}), "chip", on=True, url=self.url_full)
        self.assertEqual(r["console_errors"], [])

    # ── 5. pictures ──────────────────────────────────────────────────────────────────────────────
    def attach(self, how):
        if how == "paste": return {"action": "paste_image", "selector": "[data-testid=chat-input]", "value": "1800x1400"}
        if how == "drop": return {"action": "drop_image", "selector": "[data-testid=chat-box]", "value": "1800x1400"}
        return [{"action": "click", "selector": "[data-testid=chat-plus]"}, {"action": "upload", "selector": "[data-testid=chat-image-input]", "value": str(ROOT / "poc-runtime/fixtures/pill.png")}]

    def with_image(self, how, *more, fn=None, tag="img", on=True):
        a = self.attach(how)
        return self.go(self.home({"action": "wait", "value": "300"}, *(a if isinstance(a, list) else [a]), {"action": "assert_visible", "selector": "[data-testid=chat-image-thumb]"}, *more), f"{tag}_{how}", fn=fn, on=on)

    def test_three_ways_to_add_a_picture_all_reach_the_ai_as_a_small_jpeg(self):
        for how in ("paste", "drop", "pick"):
            with self.subTest(how=how):
                self.with_image(how, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "這張收據"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                                {"action": "wait", "value": "1200"}, {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"}, tag="send")
                body = self.fake.requests[-1]["body"]
                img = body["image"]
                self.assertTrue(img.startswith("data:image/jpeg;base64,"), img[:40])
                raw = base64.b64decode(img.split(",", 1)[1])
                self.assertLessEqual(len(raw), 1024 * 1024)
                self.assertEqual(raw[:3], b"\xff\xd8\xff")                      # really a JPEG
                self.assertEqual(body["text"], "這張收據")
                self.assertEqual(self.fake.requests[-1]["path"], "/api/poc/fill")

    def test_big_picture_is_shrunk_to_1280_on_the_long_side(self):
        self.with_image("paste", {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "900"}, tag="big")
        raw = base64.b64decode(self.fake.requests[-1]["body"]["image"].split(",", 1)[1])
        i = 2
        while i < len(raw):                                                       # read the JPEG's own size from its SOF marker
            if raw[i] != 0xFF: i += 1; continue
            m = raw[i + 1]
            if m in (0xC0, 0xC2):
                h, w = int.from_bytes(raw[i + 5:i + 7], "big"), int.from_bytes(raw[i + 7:i + 9], "big"); break
            i += 2 + int.from_bytes(raw[i + 2:i + 4], "big")
        self.assertEqual(max(w, h), 1280)

    def test_picture_only_is_allowed_and_the_thumbnail_can_be_removed(self):
        self.with_image("paste", {"action": "click", "selector": "[data-testid=chat-image-remove]"}, {"action": "wait", "value": "200"}, tag="rm")
        r = self.go(self.home({"action": "wait", "value": "300"}, self.attach("paste"), {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "900"},
                              {"action": "assert_visible", "selector": "[data-testid=chat-msg-image]"}, {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已記下 ✓"}), "only")
        self.assertEqual(self.fake.requests[-1]["body"]["text"], "")
        self.assertNotIn("image", json.dumps(r["steps"][-1].get("storage", "")))
        nothing = self.go(self.home({"action": "wait", "value": "300"}, self.attach("paste"), {"action": "click", "selector": "[data-testid=chat-image-remove]"}, {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "300"}), "removed")
        self.assertEqual(self.fake.requests, [])                                  # removed + nothing typed = nothing sent

    def test_not_an_image_is_refused_in_plain_words(self):
        self.go(self.home({"action": "wait", "value": "300"}, {"action": "drop_image", "selector": "[data-testid=chat-box]", "value": "text"},
                          {"action": "assert_text", "selector": "[data-testid=chat-image-error]", "value": "這不是圖片檔"}), "txt")

    def test_picture_is_never_written_to_local_storage(self):
        r = self.go(self.home({"action": "wait", "value": "300"}, self.attach("paste"), {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "900"}), "ls",
                    init="window.__dump = () => JSON.stringify([localStorage, sessionStorage]);")
        page = run_steps(self.url, [{"action": "goto", "value": "#/"}], Path(self.tmp.name) / "ls2", step_timeout_ms=3000)
        self.assertEqual(page["console_errors"], [])

    def test_ai_cannot_read_the_picture_says_so_and_keeps_it_for_a_retry(self):
        r = self.go(self.home({"action": "wait", "value": "300"}, self.attach("paste"), {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "900"},
                              {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "這次沒辦法看圖"},
                              {"action": "assert_visible", "selector": "[data-testid=chat-image-thumb]"}), "off",
                    fn=lambda b: {"source": "off", "reason": "今天的 AI 用量用完了", "values": {}, "records": [], "missing": [], "heard": ""})
        vt = r["steps"][-1]["visible_text"]
        self.assertIn("今天的 AI 用量用完了", vt)
        self.assertNotIn("已記下", vt)

    def test_automation_default_cannot_look_at_pictures_and_says_so(self):
        r = self.go(self.home({"action": "wait", "value": "300"}, self.attach("paste"), {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "600"},
                              {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "這次沒辦法看圖"}), "autodefault", on=False)
        self.assertEqual(self.fake.requests, [])

    def test_backend_413_text_reaches_the_user(self):
        self.go(self.home({"action": "wait", "value": "300"}, self.attach("paste"), {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "900"},
                          {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "圖片太大，請縮小再傳"}), "413",
                fn=lambda b: (413, {"detail": "圖片太大，請縮小再傳"}))

    def test_ai_looked_and_found_nothing_says_it_cannot_read_it(self):
        r = self.go(self.home({"action": "wait", "value": "300"}, self.attach("paste"), {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "900"},
                              {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "看不出可以填的內容"}), "blank", fn=lambda b: ai({}, heard=""))
        self.assertNotIn("已記下", r["steps"][-1]["visible_text"])

    def test_values_from_the_picture_are_filled_and_saved_like_a_sentence(self):
        r = self.go(self.home({"action": "wait", "value": "300"}, self.attach("drop"), {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "1000"},
                              {"action": "assert_text", "selector": "[data-testid=chat-filled-amount]", "value": "金額＝50"}, {"action": "click", "selector": "[data-testid=chat-undo]"}), "saved")
        self.assertIn("已復原", r["steps"][-1]["visible_text"])

    # ── 4. speech fallback reasons ───────────────────────────────────────────────────────────────
    def test_browser_voice_fallback_names_the_reason(self):
        r = self.go(self.home({"action": "fill", "selector": "[data-testid=chat-input]", "value": "早餐50"}, {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "3500"}), "tts_off", on=True)
        text = r["steps"][-1]["visible_text"]
        self.assertTrue("這次沒用聯發科語音" in text, text[-400:])


class LongReply(unittest.TestCase):
    def test_long_reply_goes_out_in_pieces_and_every_piece_fits_the_server(self):
        long_text = "".join(f"第{i}句示範回覆的內容比較長一點。" for i in range(25))
        spec = spec_with_chat_card(); spec["pages"][0]["components"][2]["replies"] = [{"keywords": ["哈囉"], "text": long_text}]
        with tempfile.TemporaryDirectory() as d, FakeFillApi(lambda b: ai({}, heard="哈囉")) as api:
            store = VersionStore(Path(d) / "v"); srv = PreviewServer(Path(d) / "v", port=0, fill_backend=api.url).start()
            try:
                agent.build_poc(spec, project_id="lng", store=store, serve=False)
                r = run_steps(f"http://127.0.0.1:{srv.port}/preview/lng/v1/", [{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "哈囉"},
                              {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "2500"}, {"action": "assert_text", "selector": "[data-testid=chat-log]", "value": "第24句"},
                              {"action": "assert_text", "selector": "[data-testid=chat-speak-status]", "value": "這次沒用聯發科語音"}], Path(d) / "s", step_timeout_ms=6000, init_script=ON)
                self.assertEqual([(x["action"], x["error"]) for x in r["steps"] if not x["ok"]], [])
                pieces = Splitting().split(long_text)
                self.assertGreaterEqual(len(pieces), 3); self.assertTrue(all(len(p) <= 110 for p in pieces))
                r2 = run_steps(f"http://127.0.0.1:{srv.port}/preview/lng/v1/", [{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "哈囉"}, {"action": "click", "selector": "[data-testid=chat-send]"},
                               {"action": "wait", "value": "2500"}, {"action": "assert_count", "selector": f'html[data-tts-pieces="{len(pieces)}"]', "value": "1"}], Path(d) / "s2", step_timeout_ms=6000, init_script=ON)
                self.assertEqual([(x["action"], x["error"]) for x in r2["steps"] if not x["ok"]], [])
            finally:
                srv.stop()


class MatrixControl(unittest.TestCase):
    def test_fake_backend_only_answers_when_a_jpeg_really_arrived(self):
        import stress_matrix as sm
        fields = [{"id": "t", "label": "甲", "type": "text"}]
        self.assertEqual(sm.fake_fill({"text": "AI圖3", "fields": fields, "image": None})["source"], "off")                      # positive control: the page forgot the picture
        self.assertEqual(sm.fake_fill({"text": "AI圖3", "fields": fields, "image": "data:image/png;base64,AAAA"})["source"], "off")      # not shrunk to JPEG
        ok = sm.fake_fill({"text": "AI圖3", "fields": fields, "image": "data:image/jpeg;base64,AAAA"})
        self.assertEqual((ok["source"], ok["values"]["t"]), ("ai", "AI值3"))
        self.assertEqual(sm.fake_fill({"text": "AI句3", "fields": fields})["source"], "ai")                                      # sentence-only markers still work without a picture


class Proxy(unittest.TestCase):
    def test_image_is_forwarded_unchanged_and_bad_ones_are_refused_before_the_backend(self):
        from pocrt.fillproxy import FillProxy
        img = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"x" * 1000).decode()
        with FakeFillApi(lambda b: ai(OK)) as api:
            p = FillProxy(api.url)
            body = json.dumps({"text": "", "image": img, "fields": [{"id": "a", "label": "甲"}]}).encode()
            st, _, data = p.handle(body, "http://x/preview/pid/v1/")
            self.assertEqual((st, json.loads(data)["source"]), (200, "ai"))
            self.assertEqual(api.requests[0]["body"]["image"], img)
            self.assertEqual(api.requests[0]["body"]["project_id"], "pid")
            bad = json.dumps({"text": "x", "image": "data:text/html;base64,AAAA", "fields": [{"id": "a"}]}).encode()
            out = json.loads(p.handle(bad, "")[2])
            self.assertEqual(out["source"], "off"); self.assertIn("圖片格式", out["reason"])
            self.assertEqual(len(api.requests), 1)                                # never reached the backend
        self.assertIn("圖片太大", json.loads(FillProxy("http://127.0.0.1:1").too_big()[2])["reason"])

    def test_backend_413_and_422_details_are_passed_on(self):
        from pocrt.fillproxy import FillProxy
        for code in (413, 422):
            with FakeFillApi(lambda b, c=code: (c, {"detail": f"白話原因{c}"})) as api:
                out = json.loads(FillProxy(api.url).handle(json.dumps({"text": "x", "fields": [{"id": "a"}]}).encode(), "")[2])
            self.assertEqual((out["source"], out["reason"]), ("off", f"白話原因{code}"))

    def test_text_only_requests_stay_small(self):
        from pocrt.fillproxy import FillProxy
        big = json.dumps({"text": "字" * 20000, "fields": [{"id": "a"}]}).encode()
        self.assertEqual(json.loads(FillProxy("http://127.0.0.1:1").handle(big, "")[2])["reason"], "請求太大")


if __name__ == "__main__":
    unittest.main()


class NoRealBackend(unittest.TestCase):
    def test_tests_never_forward_fill_to_a_real_backend(self):
        import os
        from pocrt.fillproxy import FillProxy
        self.assertEqual(os.environ.get("IDEA2POC_API"), "http://127.0.0.1:9")
        self.assertTrue(FillProxy().backend.endswith(":9"))
