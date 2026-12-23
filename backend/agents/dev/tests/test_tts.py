"""Pre-synthesised speech: text front-end, volume normalisation, cache, time limit, build integration. Always a FAKE engine (never the real model)."""
import json, math, struct, sys, tempfile, time, unittest, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer, tts
from pocrt.tts_text import normalize, prepare, cn_int
from pocrt.screenshot import run_steps


def write_wav(path: Path, amp=3000, n=2000):
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
        w.writeframes(b"".join(struct.pack("<h", int(amp * math.sin(i / 7))) for i in range(n)))


class Fake:
    """Writes a quiet wav per item; remembers what it was asked to say; can be slow or failing."""
    def __init__(self, fail=(), delay=0.0):
        self.said, self.fail, self.delay = [], set(fail), delay

    def synthesize(self, items, out_dir, deadline):
        res = {}
        for i, text in items:
            if time.time() > deadline:
                res[i] = "deadline"; continue
            time.sleep(self.delay)
            self.said.append(text)
            if text in self.fail or "all" in self.fail:
                res[i] = "boom"; continue
            write_wav(out_dir / f"{i}.wav"); res[i] = None
        return res


class FakeNan(Fake):
    """A pluggable Taiwanese engine: plan() decides the cache key / skips non-idiomatic text; synthesize() gets (cache name, text_nan)."""
    name = "fake"

    def plan(self, items, deadline):
        self.planned = [t for _, t in items]
        return {i: ({"key": None, "skip": "台語用字不道地（轉換後仍有漢字／華語詞：吃、很），不預錄"} if "華語" in t else {"key": "k" + i, "skip": None}) for i, t in items}


class Text(unittest.TestCase):
    def test_numbers_dates_times_money_percent(self):
        cases = {"3點開會": "三點開會", "2027/1/10": "二零二七年一月十日", "下午3:05": "下午三點零五分", "2:30": "兩點三十分", "12.5%": "百分之十二點五",
                 "NT$1,250": "一千二百五十元", "100元": "一百元", "10005": "一萬零五", "110": "一百一十", "2 個": "兩 個", "200人": "兩百人",
                 "0912345678": "零九一二三四五六七八", "2027年1月5日": "二零二七年一月五日", "12": "十二", "3.5": "三點五"}
        for src, want in cases.items():
            self.assertEqual(normalize(src), want, src)
        self.assertEqual(cn_int(10000), "一萬"); self.assertEqual(cn_int(100000000), "一億")

    def test_latin_is_turned_into_chinese_so_the_model_can_read_it(self):
        self.assertEqual(prepare("明天3點開會")[1], True)
        self.assertEqual(prepare("記得帶 MacBook。"), ("記得帶艾姆欸西比歐歐開。", True))
        self.assertEqual(prepare("｜✓")[1], False)                                  # nothing readable left: only then the caller falls back


class Synth(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.t = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, texts, engine, **kw):
        return tts.synthesize(texts, self.t / "cache", self.t / "out", engine=engine, **kw)

    def test_files_manifest_and_volume_normalisation(self):
        e = Fake(); r = self.run_it(["今天 3 點開會。", "好的。"], e)
        self.assertEqual(e.said, ["今天三點開會。", "好的。"])                                  # numbers are spoken the Chinese way
        self.assertEqual(set(r.files), {"今天 3 點開會。", "好的。"})
        man = json.loads((self.t / "out/assets/tts/manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(man, {"zh": r.files})
        for rel in man["zh"].values():
            with wave.open(str(self.t / "out" / rel)) as w:
                import array; a = array.array("h"); a.frombytes(w.readframes(w.getnframes()))
            self.assertAlmostEqual(max(max(a), -min(a)) / 32767, 0.9, places=2)             # every file leaves at the same loudness

    def test_every_file_ends_with_at_least_a_quarter_second_of_silence(self):
        import array
        e = Fake(); r = self.run_it(["好的。"], e)
        with wave.open(str(self.t / "out" / r.files["好的。"])) as w:
            a = array.array("h"); a.frombytes(w.readframes(w.getnframes())); tail = a[-int(0.25 * w.getframerate()):]
            self.assertGreaterEqual(len(tail), int(0.25 * w.getframerate()) - 1)
        self.assertEqual(max(abs(x) for x in tail), 0)                                        # the pad comes after the volume scaling, so it stays silent
        self.assertGreater(max(abs(x) for x in a), 20000)                                     # ... and the speech itself is still at full level
        self.assertIn(f"pad{tts.TAIL_PAD_MS}", tts.GUAHANG_VERSION)                           # old (unpadded) cache entries are invalidated

    def test_cache_by_hash_does_not_resynthesise(self):
        e1, e2 = Fake(), Fake()
        self.run_it(["好的。"], e1); r = self.run_it(["好的。"], e2)
        self.assertEqual((len(e1.said), len(e2.said)), (1, 0)); self.assertIn("好的。", r.files)

    def test_latin_failure_and_timeout_are_skipped_not_fatal(self):
        e = Fake(fail=["壞掉。"]); r = self.run_it(["｜✓", "壞掉。", "好的。"], e)
        self.assertEqual(list(r.files), ["好的。"]); self.assertIn("沒有可以念", r.skipped["｜✓"]); self.assertEqual(r.skipped["壞掉。"], "boom")
        slow = Fake(delay=0.4); r2 = self.run_it([f"第{n}句。" for n in range(8)], slow, time_limit=1.0)
        self.assertTrue(0 < len(r2.files) < 8)                                                 # only what finished in time is used
        self.assertTrue(any("時間上限" in v for v in r2.skipped.values()))

    def test_engine_crash_never_raises(self):
        class Boom:
            def synthesize(self, *a): raise RuntimeError("x")
        r = self.run_it(["好的。"], Boom()); self.assertEqual(r.files, {}); self.assertIn("中斷", r.note)

    def test_disabled_or_missing_engine_is_a_note_not_an_error(self):
        import os
        old = os.environ.get("TTS_ENGINE"); os.environ["TTS_ENGINE"] = "browser"
        try:
            r = tts.synthesize(["好的。"], self.t / "c", self.t / "o"); self.assertEqual(r.files, {}); self.assertIn("TTS_ENGINE=browser", r.note)
        finally:
            os.environ["TTS_ENGINE"] = old or "browser"


class Nan(Synth):
    test_files_manifest_and_volume_normalisation = test_cache_by_hash_does_not_resynthesise = test_latin_failure_and_timeout_are_skipped_not_fatal = None
    test_engine_crash_never_raises = test_disabled_or_missing_engine_is_a_note_not_an_error = None   # inherited zh tests: run once in Synth

    def test_poj_is_the_cache_key_files_are_nan_prefixed_and_manifest_is_split_by_language(self):
        e = FakeNan(); z = self.run_it(["好的。"], Fake()); n = self.run_it(["好矣。"], e, lang="nan")
        self.assertEqual(e.said, ["好矣。"])                                                         # the engine gets the Taiwanese text; POJ is the MMS engine's own business
        self.assertTrue(n.files["好矣。"].startswith("assets/tts/nan-fake-"))
        man = json.loads((self.t / "out/assets/tts/manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(set(man), {"zh", "nan"}); self.assertEqual(man["zh"], z.files); self.assertEqual(man["nan"], n.files)
        e2 = FakeNan(); self.run_it(["好矣。"], e2, lang="nan"); self.assertEqual(e2.said, [])         # cached by POJ

    def test_not_idiomatic_taiwanese_is_not_recorded_and_says_why(self):
        e = FakeNan(); r = self.run_it(["這句是華語"], e, lang="nan")
        self.assertEqual(r.files, {}); self.assertIn("不道地", r.skipped["這句是華語"]); self.assertIn("吃", r.skipped["這句是華語"]); self.assertEqual(e.said, [])

    def test_missing_converter_model_or_engine_is_only_a_note(self):
        import os
        keep = {k: os.environ.get(k) for k in ("TTS_NAN_CONVERTER", "TTS_NAN_ENGINE", "TTS_NAN_CMD", "TTS_ENGINE")}
        try:
            os.environ["TTS_ENGINE"] = "vits"; os.environ["TTS_NAN_CONVERTER"] = "/nonexistent/taigi.py"
            r = tts.synthesize(["好矣。"], self.t / "c", self.t / "o", lang="nan"); self.assertEqual(r.files, {}); self.assertTrue(r.note)      # mms without converter
            os.environ["TTS_NAN_ENGINE"] = "none"
            r = tts.synthesize(["好矣。"], self.t / "c", self.t / "o", lang="nan"); self.assertIn("未啟用", r.note)
            os.environ["TTS_NAN_ENGINE"] = "cmd"; os.environ.pop("TTS_NAN_CMD", None)
            r = tts.synthesize(["好矣。"], self.t / "c", self.t / "o", lang="nan"); self.assertIn("TTS_NAN_CMD", r.note)
            os.environ["TTS_NAN_ENGINE"] = "whatever"
            r = tts.synthesize(["好矣。"], self.t / "c", self.t / "o", lang="nan"); self.assertIn("不認得", r.note)
        finally:
            for k, v in keep.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

    def test_cmd_engine_reads_han_directly_through_any_external_command(self):
        import os, shlex, sys
        script = self.t / "fake_engine.py"
        script.write_text("import sys, json, wave, struct, os\nout = sys.argv[1]\nfor it in json.load(sys.stdin):\n"
                          "    w = wave.open(os.path.join(out, it['id'] + '.wav'), 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)\n"
                          "    w.writeframes(b''.join(struct.pack('<h', 2000) for _ in range(800))); w.close(); print(json.dumps({'id': it['id'], 'ok': True}), flush=True)\n", encoding="utf-8")
        keep = {k: os.environ.get(k) for k in ("TTS_NAN_ENGINE", "TTS_NAN_CMD", "TTS_ENGINE", "TTS_CACHE_DIR")}
        try:
            os.environ.update(TTS_ENGINE="vits", TTS_NAN_ENGINE="cmd", TTS_NAN_CMD=f"{shlex.quote(sys.executable)} {shlex.quote(str(script))} {{out}}", TTS_CACHE_DIR=str(self.t / "cc"))
            r = tts.synthesize(["好矣。"], None, self.t / "o", lang="nan")
            self.assertTrue(r.files, (r.skipped, r.note)); self.assertTrue(r.files["好矣。"].startswith("assets/tts/nan-cmd-")); self.assertTrue((self.t / "o" / r.files["好矣。"]).exists())
        finally:
            for k, v in keep.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

    def test_guahang_engine_end_to_end_with_a_fake_engine_package(self):
        """Real plumbing (engine selection, idiomatic check, guahang_cli.py protocol, cache key, volume, manifest) with a stand-in for the
        third-party gua_hang_tts package — the real engine is never run here."""
        import os, sys
        code = self.t / "gh"; (code / "models").mkdir(parents=True); (code / "models/c2.safetensors").write_bytes(b"")
        (code / "gua_hang_tts.py").write_text("import wave, struct\nclass GuaHangTTS:\n    def __init__(self, threads=4, **kw): pass\n"
            "    def say(self, text, seed=1): return [0.05 * ((i % 40) / 20 - 1) for i in range(2400)], 24000\n"
            "def write_wav(path, wav, sr):\n    w = wave.open(path, 'wb'); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)\n"
            "    w.writeframes(b''.join(struct.pack('<h', int(x * 32767)) for x in wav)); w.close()\n", encoding="utf-8")
        conv = self.t / "taigi.py"
        conv.write_text("def to_poj(text):\n    return {'poj': 'x', 'leftover': ['吃'] if '華語' in text else []}\n", encoding="utf-8")
        keep = {k: os.environ.get(k) for k in ("TTS_ENGINE", "TTS_NAN_ENGINE", "TTS_GUAHANG_PYTHON", "TTS_GUAHANG_DIR", "TTS_NAN_CONVERTER", "TTS_PYTHON", "TTS_CACHE_DIR")}
        try:
            os.environ.update(TTS_ENGINE="vits", TTS_NAN_ENGINE="guahang", TTS_GUAHANG_PYTHON=sys.executable, TTS_GUAHANG_DIR=str(code),
                              TTS_NAN_CONVERTER=str(conv), TTS_PYTHON=sys.executable, TTS_CACHE_DIR=str(self.t / "gc"))
            r = tts.synthesize(["好矣。", "這句是華語"], None, self.t / "o", lang="nan")
            self.assertEqual(list(r.files), ["好矣。"]); self.assertIn("不道地", r.skipped["這句是華語"])
            self.assertTrue(r.files["好矣。"].startswith("assets/tts/nan-guahang-"))
            import array, wave
            with wave.open(str(self.t / "o" / r.files["好矣。"])) as w:
                self.assertEqual(w.getframerate(), 24000); a = array.array("h"); a.frombytes(w.readframes(w.getnframes()))
            self.assertAlmostEqual(max(max(a), -min(a)) / 32767, 0.9, places=2)                           # normalised like every other file
            again = tts.synthesize(["好矣。"], None, self.t / "o2", lang="nan"); self.assertEqual(again.files["好矣。"], r.files["好矣。"])   # same key -> cache hit
            os.environ["TTS_GUAHANG_DIR"] = str(self.t / "missing")                                         # not installed -> honest note, no crash
            os.environ["TTS_NAN_CONVERTER"] = "/nonexistent.py"
            r3 = tts.synthesize(["好矣。"], None, self.t / "o3", lang="nan"); self.assertEqual(r3.files, {}); self.assertTrue(r3.note)
        finally:
            for k, v in keep.items():
                if v is None: os.environ.pop(k, None)
                else: os.environ[k] = v

    def test_reply_texts_by_language(self):
        s = {"pages": [{"components": [{"type": "ai_result", "speak": {"auto": True}, "replies": [{"text": "好。", "text_nan": "好矣。"}, {"text": "無。"}], "default_reply": "嗯。", "default_reply_nan": "嗯矣。"}]}]}
        self.assertEqual(tts.reply_texts(s), ["好。", "無。", "嗯。"]); self.assertEqual(tts.reply_texts(s, "nan"), ["好矣。", "嗯矣。"])


class BuildIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.store = VersionStore(Path(cls.tmp.name))
        cls.spec = json.loads((ROOT / "poc-runtime/fixtures/tools_design_spec.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def build(self, engine, pid):
        orig = tts.VitsEngine, tts.detect, tts.nan_engine
        tts.detect = lambda lang="zh": {"ok": True, "python": "x", "model": "y", "cache": Path(self.tmp.name) / ("cache_" + pid)}
        tts.VitsEngine = lambda *a, **k: engine
        tts.nan_engine = lambda: (engine, Path(self.tmp.name) / ("cache_" + pid), None)
        try:
            return agent.build_poc(self.spec, project_id=pid, store=self.store, serve=False)
        finally:
            tts.VitsEngine, tts.detect, tts.nan_engine = orig

    def test_build_adds_assets_manifest_meta_and_the_preview_plays_the_file(self):
        e = Fake(); b = self.build(e, "ok")
        self.assertEqual(b["status"], "success"); self.assertGreaterEqual(b["speech"]["synthesized"], 1)
        info = self.store.get("ok", b["version"]); dist = info.path / "dist"
        self.assertTrue((dist / "assets/tts/manifest.json").exists()); self.assertIn('name="tts-manifest"', (dist / "index.html").read_text(encoding="utf-8"))
        self.assertTrue(any("預錄" in x for x in b["known_limitations"]))
        srv = PreviewServer(Path(self.tmp.name), port=0).start()
        try:
            r = run_steps(f"http://127.0.0.1:{srv.port}/preview/ok/{b['version']}/", [
                {"action": "goto", "value": "#/companion2"}, {"action": "click", "selector": "role=button[name=按住說話]"},
                {"action": "wait", "value": "800"}], Path(self.tmp.name) / "s", step_timeout_ms=4000, fake_media=True,
                init_script="window.__played=[];HTMLMediaElement.prototype.play=function(){document.body.append(Object.assign(document.createElement('i'),{textContent:'PLAYED:'+this.src.split('/').slice(-2).join('/')}));setTimeout(()=>this.onended&&this.onended(),30);return Promise.resolve()};"
                            "for (const k of ['SpeechRecognition','webkitSpeechRecognition']) Object.defineProperty(window,k,{value:undefined,configurable:true})")
            self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
            self.assertIn("PLAYED:tts/", r["steps"][-1]["visible_text"]); self.assertEqual(r["console_errors"], [])
        finally:
            srv.stop()

    def test_taiwanese_audio_is_played_in_nan_mode_without_the_mandarin_notice(self):
        from backend.agents.dev.tests.test_lang import spec as lang_spec
        orig_spec, self.spec = self.spec, lang_spec()
        try:
            b = self.build(FakeNan(), "nanb")
        finally:
            self.spec = orig_spec
        self.assertEqual(b["status"], "success"); self.assertGreaterEqual(b["speech"]["nan"]["synthesized"], 1)
        self.assertTrue(any("台語朗讀" in x for x in b["known_limitations"]))
        srv = PreviewServer(Path(self.tmp.name), port=0).start()
        play = ("HTMLMediaElement.prototype.play=function(){document.body.append(Object.assign(document.createElement('i'),{textContent:'PLAYED:'+this.src.split('/').pop()}));setTimeout(()=>this.onended&&this.onended(),30);return Promise.resolve()};"
                "for (const k of ['SpeechRecognition','webkitSpeechRecognition']) Object.defineProperty(window,k,{value:undefined,configurable:true})")
        try:
            r = run_steps(f"http://127.0.0.1:{srv.port}/preview/nanb/{b['version']}/", [
                {"action": "goto", "value": "#/companion2"}, {"action": "click", "selector": "testid=lang-switch-nan"},
                {"action": "click", "selector": "role=button[name=按住說話]"}, {"action": "wait", "value": "800"}], Path(self.tmp.name) / "sn", step_timeout_ms=4000, init_script=play)
            self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
            vt = r["steps"][-1]["visible_text"]
            self.assertIn("PLAYED:nan-", vt); self.assertIn("台語語音", vt); self.assertNotIn("先用國語念", vt)
            self.assertEqual(r["steps"][-1]["spoken"][-1], "聽著你身體較好矣，真好！記得按時食藥。")      # the trace holds the Taiwanese text that was spoken
        finally:
            srv.stop()

    def test_engine_failure_never_fails_the_build(self):
        b = self.build(Fake(fail=["all"]), "bad")
        self.assertEqual(b["status"], "success"); self.assertEqual(b["speech"]["synthesized"], 0)
        self.assertTrue(any("瀏覽器語音" in x for x in b["known_limitations"]) or any("瀏覽器" in x for x in b["known_limitations"]))

    def test_no_engine_means_browser_voice_note(self):
        b = agent.build_poc(self.spec, project_id="none", store=self.store, serve=False)            # conftest sets TTS_ENGINE=browser
        self.assertEqual(b["status"], "success"); self.assertEqual(b["speech"]["synthesized"], 0); self.assertIn("TTS_ENGINE=browser", b["speech"]["note"])
        self.assertFalse((self.store.get("none", b["version"]).path / "dist/assets/tts").exists())



class FallbackReason(unittest.TestCase):
    def test_mms_fallback_says_why_guahang_was_not_used(self):
        from unittest import mock
        import os
        with mock.patch.object(tts, "_guahang_paths", lambda: None), \
             mock.patch.object(tts, "_detect", lambda lang="zh": {"ok": True, "python": sys.executable, "model": "m", "cache": Path("/tmp/x"), "converter": "c.py"}), \
             mock.patch.dict(os.environ, {"TTS_NAN_ENGINE": "", "TTS_ENGINE": "vits"}):
            eng, _, why = tts.nan_engine()
        self.assertIsNone(why)
        self.assertEqual(eng.name, "mms")
        self.assertIn("Guā-hâng", eng.fallback_reason)                 # the build notes quote this instead of silently using the non-commercial voice


if __name__ == "__main__":
    unittest.main()
