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


class Text(unittest.TestCase):
    def test_numbers_dates_times_money_percent(self):
        cases = {"3點開會": "三點開會", "2027/1/10": "二零二七年一月十日", "下午3:05": "下午三點零五分", "2:30": "兩點三十分", "12.5%": "百分之十二點五",
                 "NT$1,250": "一千二百五十元", "100元": "一百元", "10005": "一萬零五", "110": "一百一十", "2 個": "兩 個", "200人": "兩百人",
                 "0912345678": "零九一二三四五六七八", "2027年1月5日": "二零二七年一月五日", "12": "十二", "3.5": "三點五"}
        for src, want in cases.items():
            self.assertEqual(normalize(src), want, src)
        self.assertEqual(cn_int(10000), "一萬"); self.assertEqual(cn_int(100000000), "一億")

    def test_latin_means_the_whole_reply_goes_to_the_browser_voice(self):
        self.assertEqual(prepare("明天3點開會")[1], True)
        self.assertEqual(prepare("記得帶 MacBook。")[1], False)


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
        self.assertEqual(man, r.files)
        for rel in man.values():
            with wave.open(str(self.t / "out" / rel)) as w:
                import array; a = array.array("h"); a.frombytes(w.readframes(w.getnframes()))
            self.assertAlmostEqual(max(max(a), -min(a)) / 32767, 0.9, places=2)             # every file leaves at the same loudness

    def test_cache_by_hash_does_not_resynthesise(self):
        e1, e2 = Fake(), Fake()
        self.run_it(["好的。"], e1); r = self.run_it(["好的。"], e2)
        self.assertEqual((len(e1.said), len(e2.said)), (1, 0)); self.assertIn("好的。", r.files)

    def test_latin_failure_and_timeout_are_skipped_not_fatal(self):
        e = Fake(fail=["壞掉。"]); r = self.run_it(["記得帶 MacBook。", "壞掉。", "好的。"], e)
        self.assertEqual(list(r.files), ["好的。"]); self.assertIn("英文", r.skipped["記得帶 MacBook。"]); self.assertEqual(r.skipped["壞掉。"], "boom")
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


class BuildIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(); cls.store = VersionStore(Path(cls.tmp.name))
        cls.spec = json.loads((ROOT / "poc-runtime/fixtures/tools_design_spec.json").read_text(encoding="utf-8"))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def build(self, engine, pid):
        orig = tts.VitsEngine, tts.detect
        tts.detect = lambda: {"ok": True, "python": "x", "model": "y", "cache": Path(self.tmp.name) / ("cache_" + pid)}
        tts.VitsEngine = lambda *a, **k: engine
        try:
            return agent.build_poc(self.spec, project_id=pid, store=self.store, serve=False)
        finally:
            tts.VitsEngine, tts.detect = orig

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

    def test_engine_failure_never_fails_the_build(self):
        b = self.build(Fake(fail=["all"]), "bad")
        self.assertEqual(b["status"], "success"); self.assertEqual(b["speech"]["synthesized"], 0)
        self.assertTrue(any("瀏覽器語音" in x for x in b["known_limitations"]) or any("瀏覽器" in x for x in b["known_limitations"]))

    def test_no_engine_means_browser_voice_note(self):
        b = agent.build_poc(self.spec, project_id="none", store=self.store, serve=False)            # conftest sets TTS_ENGINE=browser
        self.assertEqual(b["status"], "success"); self.assertEqual(b["speech"]["synthesized"], 0); self.assertIn("TTS_ENGINE=browser", b["speech"]["note"])
        self.assertFalse((self.store.get("none", b["version"]).path / "dist/assets/tts").exists())


if __name__ == "__main__":
    unittest.main()
