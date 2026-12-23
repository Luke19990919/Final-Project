"""POST /_tts on the preview server: warm engine process, cache, honest fallbacks. FAKE engines only (fake_tts_serve.py), never the real models."""
import json, os, struct, sys, tempfile, unittest, urllib.error, urllib.request, wave
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer, tts, ttsd
from pocrt.screenshot import run_steps

FAKE = Path(__file__).resolve().parent / "fake_tts_serve.py"
TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = Path(self.tmp.name) / "engine.log"
        self.env = mock.patch.dict(os.environ, {"FAKE_TTS_LOG": str(self.log), "TTS_ENGINE": "vits", "TTS_NAN_ENGINE": ""})
        self.env.start()
        self.patches = [mock.patch.object(tts, "CLI", FAKE), mock.patch.object(tts, "GUAHANG_CLI", FAKE),
                        mock.patch.object(tts, "detect", lambda lang="zh": {"ok": True, "python": sys.executable, "model": "x"}),
                        mock.patch.object(tts, "_guahang_paths", lambda: (sys.executable, "x"))]
        for p in self.patches:
            p.start()
        self.srv = PreviewServer(Path(self.tmp.name) / "versions", port=0).start()

    def tearDown(self):
        self.srv.stop()
        for p in self.patches:
            p.stop()
        self.env.stop(); self.tmp.cleanup()

    def post(self, obj, raw=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.port}/_tts", data=raw if raw is not None else json.dumps(obj, ensure_ascii=False).encode(), method="POST", headers={"Content-Type": "application/json"})
        try:
            r = urllib.request.urlopen(req, timeout=30)
            return r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read()

    def said(self):
        return [l[4:] for l in self.log.read_text().splitlines() if l.startswith("SAY ")] if self.log.exists() else []

    def starts(self):
        return self.log.read_text().splitlines().count("START") if self.log.exists() else 0


class Endpoint(Base):
    def test_speaks_mandarin_with_a_warm_process_and_caches(self):
        s, h, b = self.post({"text": "您好，現在是八點", "lang": "zh"})
        self.assertEqual((s, h["Content-Type"], h["X-Tts-Cache"], b[:4]), (200, "audio/wav", "miss", b"RIFF"))
        s2, h2, b2 = self.post({"text": "您好，現在是八點", "lang": "zh"})
        self.assertEqual((s2, h2["X-Tts-Cache"], b2), (200, "hit", b))
        self.post({"text": "再說一句", "lang": "zh"})
        self.assertEqual((self.starts(), self.said()), (1, ["您好，現在是八點", "再說一句"]))                 # one engine start, the repeat never reached the engine
        with wave.open(__import__("io").BytesIO(b)) as w:                                                    # volume normalised + 300 ms of silence at the end
            frames = w.readframes(w.getnframes()); n = int(w.getframerate() * 0.25)
            tail = struct.unpack(f"<{n}h", frames[-2 * n:])
            self.assertEqual(max(abs(x) for x in tail), 0)
            self.assertGreater(max(abs(x) for x in struct.unpack(f"<{len(frames) // 2}h", frames)), 20000)
        self.assertTrue(any(p.suffix == ".wav" and len(p.stem) == 64 for p in (Path(self.tmp.name) / "versions" / ".tts-cache").iterdir()))   # sha256 names, outside version dirs

    def test_taiwanese_goes_through_taigi_prepare_and_its_own_cache_key(self):
        s, h, b = self.post({"text": "阿嬤，8:30 愛食藥仔", "lang": "nan"})
        self.assertEqual((s, h["X-Tts-Engine"], b[:4]), (200, "guahang", b"RIFF"))
        self.assertTrue(any("八點半" in x for x in self.said()), self.said())                                # prepare() wrote the time out in Han characters
        self.post({"text": "阿嬤，8:30 愛食藥仔", "lang": "zh"})
        self.assertEqual(len(list((Path(self.tmp.name) / "versions" / ".tts-cache").glob("*.wav"))), 2)       # same text, other language/engine -> other file

    def test_mandarin_gets_the_same_text_front_end_as_pre_recording(self):
        self.post({"text": "已幫你填好：藥名是降血壓藥、時間是08:00", "lang": "zh"})
        self.post({"text": "8:05 要吃藥，共 3 顆", "lang": "zh"})
        self.assertEqual(self.said(), ["已幫你填好：藥名是降血壓藥、時間是八點整", "八點零五分要吃藥，共三顆"])
        s, h, b = self.post({"text": "AI 模擬｜請打開 WiFi 設定 ✓", "lang": "zh"})                           # English / symbols / 標籤｜ are converted first: the model still speaks
        self.assertEqual((s, h.get("Content-Type")), (200, "audio/wav"))
        self.assertEqual(self.said()[-1], "請打開無線網路設定")
        s, h, b = self.post({"text": "｜✓", "lang": "zh"})                                                    # nothing readable at all: the honest last-resort fallback
        self.assertEqual((s, json.loads(b)["fallback"], "沒有可以念" in json.loads(b)["why"]), (200, "browser", True))
        self.assertEqual(len(self.said()), 3)

    def test_bad_requests(self):
        for raw in (b"not json", json.dumps({"text": "", "lang": "zh"}).encode(), json.dumps({"text": "x", "lang": "en"}).encode(), json.dumps({"text": "字" * 301, "lang": "zh"}).encode()):
            self.assertEqual(self.post(None, raw=raw)[0], 400)
        self.assertEqual(self.starts(), 0)

    def test_engine_failure_is_a_json_fallback(self):
        s, h, b = self.post({"text": "爆炸了", "lang": "zh"})
        self.assertEqual((s, json.loads(b)["fallback"]), (200, "browser"))
        s, h, b = self.post({"text": "爆炸了", "lang": "nan"})
        self.assertEqual((s, json.loads(b)["fallback"]), (200, "none"))                                       # no browser voice speaks Taiwanese
        self.assertEqual(self.post({"text": "好了", "lang": "zh"})[0], 200)                                    # the process survives a failed sentence

    def test_missing_or_disabled_engine(self):
        with mock.patch.object(tts, "detect", lambda lang="zh": {"ok": False, "why": "沒有安裝"}):
            s, h, b = self.post({"text": "你好", "lang": "zh"})
            self.assertEqual((s, json.loads(b)["fallback"], json.loads(b)["why"]), (200, "browser", "沒有安裝"))
        with mock.patch.object(tts, "_guahang_paths", lambda: None):
            self.assertEqual(json.loads(self.post({"text": "你好", "lang": "nan"})[2])["fallback"], "none")
        with mock.patch.dict(os.environ, {"TTS_ENGINE": "browser"}):
            self.assertEqual(json.loads(self.post({"text": "你好", "lang": "zh"})[2])["fallback"], "browser")
        self.assertEqual(self.starts(), 0)

    def test_a_hung_engine_times_out_and_is_replaced(self):
        with mock.patch.object(ttsd, "REQUEST_TIMEOUT", 1.0):
            s, h, b = self.post({"text": "卡住了", "lang": "zh"})
        self.assertEqual((s, json.loads(b)["fallback"]), (200, "browser"))
        self.assertEqual(self.post({"text": "恢復了", "lang": "zh"})[0], 200)
        self.assertEqual(self.starts(), 2)

    def test_warm_up_loads_the_engine_without_speaking_or_caching(self):
        import time
        s, h, b = self.post({"warm": "nan"})
        self.assertEqual((s, json.loads(b)), (200, {"ok": True, "warming": "nan"}))
        for _ in range(50):
            if self.starts():
                break
            time.sleep(0.1)
        self.assertEqual((self.starts(), self.said()), (1, []))                                              # engine started, nothing synthesised
        self.assertFalse((Path(self.tmp.name) / "versions" / ".tts-cache").exists() and any((Path(self.tmp.name) / "versions" / ".tts-cache").iterdir()))
        self.assertEqual(self.post({"text": "第一句", "lang": "nan"})[0], 200)
        self.assertEqual(self.starts(), 1)                                                                   # the real request reused the warm process
        with mock.patch.object(tts, "_guahang_paths", lambda: None):
            self.assertEqual(json.loads(self.post({"warm": "nan"})[2])["ok"], False)

    def test_other_posts_are_rejected(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.srv.port}/preview/x/v1/", data=b"{}", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as c:
            urllib.request.urlopen(req)
        self.assertEqual(c.exception.code, 404)


class InThePage(Base):
    """A reply that was not pre-recorded is fetched from /_tts and played; the page reports which voice it used."""
    def build(self, spec, pid):
        with mock.patch.dict(os.environ, {"TTS_ENGINE": "browser"}):                      # no pre-recording at build time
            agent.build_poc(spec, project_id=pid, store=VersionStore(Path(self.tmp.name) / "versions"), serve=False)

    def test_ai_reply_is_spoken_through_the_endpoint(self):
        spec = {"app_name": "測試", "chosen_style": {"tokens": TOK}, "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [
            {"type": "navbar"}, {"type": "ai_result", "samples": ["頭暈"], "replies": [{"keywords": ["頭暈"], "text": "請先坐下休息。"}], "speak": True, "button_label": "回覆"}]}]}
        self.build(spec, "p1")
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/p1/v1/", [
            {"action": "goto", "value": "#/"}, {"action": "click", "selector": "role=button[name=使用範例：頭暈]"}, {"action": "click", "selector": "role=button[name=回覆]"},
            {"action": "wait", "value": "1500"}, {"action": "assert_text", "selector": "[data-testid=ai-speak-status]", "value": "朗讀完成"}], Path(self.tmp.name) / "s", step_timeout_ms=8000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        self.assertEqual(self.said(), ["請先坐下休息。"])

    def test_lang_switch_pocs_warm_the_engine_and_others_do_not(self):
        base = {"app_name": "測試", "chosen_style": {"tokens": TOK}, "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar", "lang_switch": True}, {"type": "text", "text": "你好"}]}]}
        self.build(base, "w1")
        run_steps(f"http://127.0.0.1:{self.srv.port}/preview/w1/v1/", [{"action": "goto", "value": "#/"}, {"action": "wait", "value": "1200"}], Path(self.tmp.name) / "w1", step_timeout_ms=6000)
        self.assertEqual(self.starts(), 1)                                                                   # zh engine woken by the language choice
        self.log.unlink()
        plain = json.loads(json.dumps(base)); plain["pages"][0]["components"][0] = {"type": "navbar"}
        self.build(plain, "w2")
        run_steps(f"http://127.0.0.1:{self.srv.port}/preview/w2/v1/", [{"action": "goto", "value": "#/"}, {"action": "wait", "value": "1200"}], Path(self.tmp.name) / "w2", step_timeout_ms=6000)
        self.assertEqual(self.starts(), 0)

    def test_the_equals_sign_is_never_read_aloud(self):
        form = [{"name": "name", "label": "藥名", "type": "text", "required": True}, {"name": "time", "label": "時間", "type": "time"}]
        spec = {"app_name": "測試", "chosen_style": {"tokens": TOK}, "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [
            {"type": "navbar"}, {"type": "chat_home", "auto_save": False, "fields": [{"id": "name", "label": "藥名", "type": "text", "values": ["降血壓藥"]}, {"id": "time", "label": "時間", "type": "time"}]},
            {"type": "form", "collection": "meds", "fields": form}]}]}
        self.build(spec, "eq")
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/eq/v1/", [{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "我早上八點吃降血壓藥"},
                      {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "1500"},
                      {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "藥名＝降血壓藥"}], Path(self.tmp.name) / "eq", step_timeout_ms=8000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(self.said(), ["已幫你填好：藥名是降血壓藥、時間是八點整"])                                  # screen keeps ＝, the voice says 是 (and the clock in words)

    def test_chat_home_confirmation_is_read_in_taiwanese_when_the_spec_has_it(self):
        form = [{"name": "name", "label": "藥名", "type": "text", "required": True}, {"name": "time", "label": "時間", "type": "time", "required": True}]
        spec = {"app_name": "測試", "chosen_style": {"tokens": TOK}, "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [
            {"type": "navbar", "lang_switch": True},
            {"type": "chat_home", "auto_save": False, "samples": ["我早上八點吃降血壓藥"], "confirm": {"zh": "已幫你設定{time}吃{name}", "nan": "已經共你設好{time}食{name}"},
             "fields": [{"id": "name", "label": "藥名", "type": "text", "values": ["降血壓藥"]}, {"id": "time", "label": "時間", "type": "time"}]},
            {"type": "form", "collection": "meds", "fields": form}]}]}
        self.build(spec, "p2")
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/p2/v1/", [
            {"action": "goto", "value": "#/"}, {"action": "click", "selector": "[data-testid=lang-switch-nan]"}, {"action": "fill", "selector": "[data-testid=chat-input]", "value": "我早上八點吃降血壓藥"},
            {"action": "click", "selector": "[data-testid=chat-send]"}, {"action": "wait", "value": "1500"},
            {"action": "assert_text", "selector": "[data-testid=chat-msg-ai]", "value": "已經共你設好08:00食降血壓藥"},
            {"action": "assert_text", "selector": "[data-testid=chat-speak-status]", "value": "朗讀完成"}], Path(self.tmp.name) / "s", step_timeout_ms=8000)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertTrue(any("已經共你設好" in x for x in self.said()), self.said())


if __name__ == "__main__":
    unittest.main()
