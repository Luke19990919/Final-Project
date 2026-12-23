"""export_download / copy_button / ai_result / tag_editor / honest custom placeholder."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

SPEC = json.loads((ROOT / "poc-runtime/fixtures/tools_design_spec.json").read_text(encoding="utf-8"))


class Components(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        cls.b = agent.build_poc(SPEC, project_id="t", store=cls.store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/t/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def shoot(self, steps, tag, url=None, **kw):
        r = run_steps(url or self.url, steps, Path(self.tmp.name) / tag, step_timeout_ms=4000, **kw)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    def test_builds_and_records_the_one_gap(self):
        self.assertEqual(self.b["status"], "success")
        self.assertEqual([g["name"] for g in self.b["vocabulary_gaps"]], ["同步到雲端硬碟"])
        self.assertTrue(any("同步到雲端硬碟" in w for w in self.b["known_limitations"]))

    def test_custom_placeholder_is_honest(self):
        r = self.shoot([{"action": "goto", "value": "#/export"}, {"action": "assert_visible", "selector": "testid=not-implemented"}], "gap")
        self.assertIn("此功能尚未實作（POC 未包含）：同步到雲端硬碟", r["steps"][-1]["visible_text"])

    def test_export_markdown_and_csv_really_download(self):
        r = self.shoot([{"action": "goto", "value": "#/export"},
                        {"action": "click", "selector": "role=button[name=匯出 Markdown]"},
                        {"action": "click", "selector": "role=button[name=匯出 CSV]"}], "dl")
        md, csv = r["steps"][1]["downloads"][0], r["steps"][2]["downloads"][0]
        self.assertEqual(md["filename"], "notes.md"); self.assertIn("# 我的筆記", md["text"]); self.assertIn("**標籤**：健康,飲食", md["text"])
        self.assertEqual(csv["filename"], "notes.csv"); self.assertIn('"標題","內容"', csv["text"]); self.assertIn("React 效能", csv["text"])
        self.assertIn("已匯出 notes.csv（3 筆）", r["steps"][2]["visible_text"])
        self.assertTrue(r["steps"][2]["inputs"])                              # preview textarea shown as fallback too

    def test_download_and_copy_inside_the_final_preview_iframe(self):
        """Dev A's final iframe: sandbox with allow-downloads + allow-same-origin, allow=clipboard-write."""
        w = self.store.get("t", "v1").path / "dist" / "w.html"
        w.write_text('<!doctype html><iframe id="f" allow="microphone; camera; clipboard-write" sandbox="allow-scripts allow-forms allow-same-origin allow-downloads" src="index.html#/export" style="width:900px;height:800px"></iframe>', encoding="utf-8")
        r = self.shoot([{"action": "goto", "value": ""},
                        {"action": "click", "frame": "#f", "selector": "role=button[name=匯出 Markdown]"},
                        {"action": "click", "frame": "#f", "selector": "role=button[name=複製所有標題]"},
                        {"action": "assert_text", "frame": "#f", "value": "標題已複製"}], "ifr", url=self.url + "w.html")
        self.assertEqual(r["steps"][1]["downloads"][0]["filename"], "notes.md")

    def test_download_blocked_without_allow_downloads_still_shows_content_and_copy(self):
        w = self.store.get("t", "v1").path / "dist" / "w2.html"
        w.write_text('<!doctype html><iframe id="f" sandbox="allow-scripts allow-forms allow-same-origin" src="index.html#/export" style="width:900px;height:800px"></iframe>', encoding="utf-8")
        r = run_steps(self.url + "w2.html", [{"action": "goto", "value": ""}, {"action": "click", "frame": "#f", "selector": "role=button[name=匯出 Markdown]"},
                                             {"action": "assert_visible", "frame": "#f", "selector": "testid=export-preview"},
                                             {"action": "click", "frame": "#f", "selector": "role=button[name=複製內容]"},
                                             {"action": "assert_text", "frame": "#f", "value": "已複製到剪貼簿"}],
                      Path(self.tmp.name) / "ifr2", step_timeout_ms=4000)
        self.assertEqual([s["error"] for s in r["steps"] if not s["ok"]], [])
        self.assertNotIn("downloads", r["steps"][1])                       # Chrome blocked it; the page still gave the user the content

    def test_copy_button_reports_success(self):
        r = self.shoot([{"action": "goto", "value": "#/export"}, {"action": "click", "selector": "role=button[name=複製所有標題]"},
                        {"action": "assert_text", "value": "標題已複製"}], "copy")
        self.assertTrue(r["ok"])

    def test_ai_result_keyword_reply_label_error_and_save(self):
        r = self.shoot([{"action": "goto", "value": "#/ai"},
                        {"action": "click", "selector": "role=button[name=產生摘要]"},
                        {"action": "assert_text", "value": "請先打字或按麥克風說出你的問題"},                      # empty box: asked, not answered with a hidden sample
                        {"action": "assert_count", "selector": "testid=ai-reply", "value": "0"},
                        {"action": "click", "selector": "[data-testid=ai-samples] button"},
                        {"action": "click", "selector": "role=button[name=產生摘要]"},
                        {"action": "assert_text", "value": "重點：斷食要搭配均衡營養。"},
                        {"action": "fill", "selector": "textarea[name=ai_input]", "value": ""},
                        {"action": "fill", "selector": "textarea[name=ai_input]", "value": "今天學到 React 的 useMemo"},
                        {"action": "click", "selector": "role=button[name=產生摘要]"},
                        {"action": "assert_text", "value": "重點：先量測再優化。"},
                        {"action": "assert_text", "value": "模擬 AI：示範回覆，不是真的 AI 產生"},
                        {"action": "click", "selector": "role=button[name=存成摘要]"},
                        {"action": "assert_text", "value": "已儲存"},
                        {"action": "fill", "selector": "textarea[name=ai_input]", "value": "完全無關的句子"},
                        {"action": "click", "selector": "role=button[name=產生摘要]"},
                        {"action": "assert_text", "value": "重點：（示範摘要）"}], "ai")
        self.assertIn("重點：先量測再優化。", r["steps"][11]["visible_text"])    # saved into the list below

    def test_ai_sample_chip_fills_input(self):
        self.shoot([{"action": "goto", "value": "#/ai"}, {"action": "click", "selector": "role=button[name=使用範例：間歇性斷食可以幫助控制體重，但要注意營養均衡。]"},
                    {"action": "assert_value", "selector": "textarea[name=ai_input]", "value": "間歇性斷食可以幫助控制體重，但要注意營養均衡。"}], "chip")

    def test_ai_chat_voice_speak_flow(self):
        """prj_145f3f7bde AC-1..3: mic fills the input, send, AI answers (labelled simulated), reply is read aloud, replay/stop work,
        the conversation accumulates, and an empty send uses demo content instead of blocking."""
        r = self.shoot([{"action": "goto", "value": "#/companion"},
                        {"action": "click", "selector": "role=button[name=按住說話]"},
                        {"action": "assert_value", "selector": "textarea[name=ai_input]", "value": "今天身體感覺好一點了"},
                        {"action": "click", "selector": "role=button[name=發送給 AI]"},
                        {"action": "assert_text", "value": "聽到您身體好一點了，真好！記得按時吃藥。"},
                        {"action": "assert_visible", "selector": "html[data-spoke-count=\"1\"]"},          # lasting trace of "it was read aloud" (the 「正在朗讀」 status is transient and differs without audio output, e.g. CI)
                        {"action": "assert_value", "selector": "textarea[name=ai_input]", "value": "今天身體感覺好一點了"},      # what was asked stays visible in the box
                        {"action": "click", "selector": "role=button[name=重新播放]"},
                        {"action": "click", "selector": "role=button[name=停止]"},
                        {"action": "assert_text", "value": "已停止朗讀"},
                        {"action": "fill", "selector": "textarea[name=ai_input]", "value": "我有點孤單"},
                        {"action": "click", "selector": "role=button[name=發送給 AI]"},
                        {"action": "assert_count", "selector": "testid=ai-reply", "value": "2"},
                        {"action": "assert_count", "selector": "testid=ai-me", "value": "2"},
                        {"action": "screenshot", "note": "chat"}], "chat")
        s = r["steps"]
        self.assertIn("模擬模式", s[2]["visible_text"])                                       # voice is simulated under automation, and says so
        self.assertEqual(s[4]["spoken"], ["聽到您身體好一點了，真好！記得按時吃藥。"])
        self.assertEqual(len(s[7]["spoken"]), 2)                                              # replay spoke again
        self.assertIn("我在這裡陪您，想聊什麼都可以。", s[-1]["visible_text"])
        self.assertEqual(s[-1]["spoken"][-1], "我在這裡陪您，想聊什麼都可以。")

    def test_ai_voice_auto_send_replies_right_after_the_mic(self):
        r = self.shoot([{"action": "goto", "value": "#/companion2"}, {"action": "click", "selector": "role=button[name=按住說話]"},
                        {"action": "assert_text", "value": "聽到您身體好一點了，真好！記得按時吃藥。"},
                        {"action": "assert_visible", "selector": "html[data-spoke-count=\"1\"]"}, {"action": "assert_text", "value": "模擬模式"}], "autosend")
        self.assertEqual(len(r["steps"][-1]["spoken"]), 1)

    def test_ai_empty_send_asks_for_a_question_and_never_uses_hidden_demo_content(self):
        r = self.shoot([{"action": "goto", "value": "#/companion"}, {"action": "click", "selector": "role=button[name=發送給 AI]"},
                        {"action": "assert_text", "value": "請先打字或按麥克風說出你的問題"},
                        {"action": "assert_value", "selector": "textarea[name=ai_input]", "value": ""},
                        {"action": "assert_count", "selector": "testid=ai-reply", "value": "0"},
                        {"action": "assert_count", "selector": "testid=ai-demo-note", "value": "0"},
                        {"action": "fill", "selector": "textarea[name=ai_input]", "value": "今天身體感覺好一點了"},          # control: typing clears the hint and the send answers
                        {"action": "click", "selector": "role=button[name=發送給 AI]"},
                        {"action": "assert_text", "value": "聽到您身體好一點了"}, {"action": "assert_count", "selector": "testid=ai-empty-note", "value": "0"}], "demo")
        self.assertTrue(r["ok"])

    def test_ai_speak_in_unsupported_browser_explains(self):
        r = run_steps(self.url, [{"action": "goto", "value": "#/companion"},
                                 {"action": "fill", "selector": "textarea[name=ai_input]", "value": "今天身體感覺好一點了"}, {"action": "click", "selector": "role=button[name=發送給 AI]"},
                                 {"action": "assert_text", "value": "這個瀏覽器不支援語音朗讀"}, {"action": "assert_text", "value": "這次沒用聯發科語音"}, {"action": "assert_text", "value": "請直接閱讀文字回覆"},
                                 {"action": "assert_text", "value": "聽到您身體好一點了"}],
                      Path(self.tmp.name) / "nosp", step_timeout_ms=4000, init_script="Object.defineProperty(window, 'speechSynthesis', {value: undefined})")
        self.assertEqual([s["error"] for s in r["steps"] if not s["ok"]], [])

    def test_action_button_one_click_creates_record_and_confirms(self):
        """prj_145f3f7bde AC-4: click 「發送緊急求助」 -> success message and one new row, no form to fill."""
        r = self.shoot([{"action": "goto", "value": "#/"},
                        {"action": "wait", "value": "100"},
                        {"action": "click", "selector": "role=button[name=發送緊急求助]"},
                        {"action": "assert_text", "value": "緊急求助已發送"},
                        {"action": "assert_count", "selector": "[data-collection=alerts] li", "value": "1"},
                        {"action": "click", "selector": "role=button[name=發送緊急求助]"},
                        {"action": "assert_count", "selector": "[data-collection=alerts] li", "value": "2"}], "action")
        self.assertRegex(r["steps"][-3]["visible_text"], r"\d\d:\d\d")                    # {now} token became a time

    def test_tag_editor_follows_the_page_search_box(self):
        """AC shape: add tag 閱讀 to a note, then search 閱讀 -> only that note."""
        r = self.shoot([{"action": "goto", "value": "#/"},
                        {"action": "fill", "selector": 'input[aria-label="讀書心得 的新標籤"]', "value": "閱讀"},
                        {"action": "click", "selector": "role=button[name=新增標籤：讀書心得]"},
                        {"action": "fill", "selector": "input[aria-label=搜尋]", "value": "閱讀"},
                        {"action": "assert_count", "selector": "testid=tag-row", "value": "1"},
                        {"action": "fill", "selector": "input[aria-label=搜尋]", "value": "完全沒有"},
                        {"action": "assert_text", "value": "沒有符合搜尋或標籤的資料"}], "tagsearch")
        self.assertTrue(r["ok"])

    def test_tag_editor_add_remove_filter(self):
        r = self.shoot([{"action": "goto", "value": "#/"},
                        {"action": "fill", "selector": 'input[aria-label="讀書心得 的新標籤"]', "value": "閱讀"},
                        {"action": "click", "selector": "role=button[name=新增標籤：讀書心得]"},
                        {"action": "assert_count", "selector": "testid=tag-chip", "value": "4"},
                        {"action": "click", "selector": "role=button[name=移除標籤 健康]"},
                        {"action": "assert_count", "selector": "testid=tag-chip", "value": "3"},
                        {"action": "click", "selector": "role=button[name=工程]"},
                        {"action": "assert_count", "selector": "testid=tag-row", "value": "1"},
                        {"action": "click", "selector": "role=button[name=全部]"},
                        {"action": "assert_count", "selector": "testid=tag-row", "value": "3"}], "tags")
        self.assertTrue(r["ok"])


if __name__ == "__main__":
    unittest.main()


class SpeechVoices(unittest.TestCase):
    """Reading aloud must use a Chinese voice (or a bundled audio file), never an English voice for Chinese text."""
    TEXT = "聽到您身體好一點了，真好！記得按時吃藥。"
    FAKE = """
      for (const k of ['SpeechRecognition', 'webkitSpeechRecognition']) Object.defineProperty(window, k, { value: undefined, configurable: true })   // mic in simulation: one click
      class U { constructor(t){ this.text=t } }
      window.SpeechSynthesisUtterance = U
      const L = []; const vs = (window.__vs = [])
      const ss = { getVoices: () => vs, cancel(){}, addEventListener(n, f){ L.push(f) }, removeEventListener(){},
        speak(u){ const d = document.createElement('div'); d.textContent = `USED:${u.voice && u.voice.name}/${u.lang}/${u.rate}`; document.body.appendChild(d); setTimeout(() => u.onstart && u.onstart(), 20); setTimeout(() => u.onend && u.onend(), 80) } }
      Object.defineProperty(window, 'speechSynthesis', { value: ss })
      window.__loadVoices = (list) => { vs.push(...list); L.forEach((f) => f()) }
    """

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        store = VersionStore(Path(cls.tmp.name)); cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        spec = json.loads((ROOT / "poc-runtime/fixtures/tools_design_spec.json").read_text(encoding="utf-8"))
        agent.build_poc(spec, project_id="sp", store=store, serve=False)
        cls.url = f"http://127.0.0.1:{cls.srv.port}/preview/sp/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def go(self, init, extra, tag):
        steps = [{"action": "goto", "value": "#/companion2"}] + extra + [{"action": "wait", "value": "600"}]
        r = run_steps(self.url, steps, Path(self.tmp.name) / tag, step_timeout_ms=4000, fake_media=True, init_script=self.FAKE + init)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        return r

    def test_voices_that_load_late_still_pick_the_taiwan_voice(self):
        init = "setTimeout(() => window.__loadVoices([{name:'Samantha',lang:'en-US'},{name:'Tingting',lang:'zh-CN'},{name:'Meijia',lang:'zh-TW'}]), 400)"
        r = self.go(init, [{"action": "click", "selector": "role=button[name=按住說話]"}, {"action": "wait", "value": "800"}, {"action": "assert_text", "value": "朗讀完成"}], "late")
        self.assertIn("USED:Meijia/zh-TW/0.9", r["steps"][-1]["visible_text"])        # explicit zh-TW voice + lang, slower rate, after voiceschanged

    def test_only_english_voices_is_honest_and_does_not_speak(self):
        init = "window.__loadVoices([{name:'Samantha',lang:'en-US'}])"
        r = self.go(init, [{"action": "click", "selector": "role=button[name=按住說話]"}, {"action": "assert_text", "value": "這台裝置沒有中文語音，無法朗讀"}], "en")
        self.assertNotIn("🔊 正在朗讀", r["steps"][-2]["visible_text"])

    def test_bundled_audio_is_preferred_over_speech_synthesis(self):
        init = ("window.__loadVoices([{name:'Samantha',lang:'en-US'}]); window.__ttsManifest = { '" + self.TEXT + "': 'data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA=' };"
                "window.__played = []; const P = HTMLMediaElement.prototype.play; HTMLMediaElement.prototype.play = function(){ window.__played.push(this.src.slice(0,20)); setTimeout(() => this.onended && this.onended(), 50); return Promise.resolve() }")
        r = self.go(init, [{"action": "click", "selector": "role=button[name=按住說話]"}, {"action": "assert_text", "value": "朗讀完成"}], "wav")
        self.assertEqual(r["steps"][-1]["spoken"], [self.TEXT])                                                       # trace stays
        self.assertNotIn("沒有中文語音", r["steps"][-1]["visible_text"])                                              # English-only device still reads via the file
