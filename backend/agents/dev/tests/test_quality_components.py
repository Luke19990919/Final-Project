"""export_download / copy_button / ai_result / tag_editor / honest custom placeholder."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen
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
                        {"action": "assert_text", "value": "請先輸入或選取一段文字"},
                        {"action": "fill", "selector": "textarea[name=ai_input]", "value": "今天學到 React 的 useMemo"},
                        {"action": "click", "selector": "role=button[name=產生摘要]"},
                        {"action": "assert_text", "value": "重點：先量測再優化。"},
                        {"action": "assert_text", "value": "模擬 AI：示範回覆，不是真的 AI 產生"},
                        {"action": "click", "selector": "role=button[name=存成摘要]"},
                        {"action": "assert_text", "value": "已儲存"},
                        {"action": "fill", "selector": "textarea[name=ai_input]", "value": "完全無關的句子"},
                        {"action": "click", "selector": "role=button[name=產生摘要]"},
                        {"action": "assert_text", "value": "重點：（示範摘要）"}], "ai")
        self.assertIn("重點：先量測再優化。", r["steps"][8]["visible_text"])    # saved into the list below

    def test_ai_sample_chip_fills_input(self):
        self.shoot([{"action": "goto", "value": "#/ai"}, {"action": "click", "selector": "role=button[name=使用範例：間歇性斷食可以幫助控制體重，但要注意營養均衡。]"},
                    {"action": "assert_value", "selector": "textarea[name=ai_input]", "value": "間歇性斷食可以幫助控制體重，但要注意營養均衡。"}], "chip")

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
