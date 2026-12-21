"""voice_input (label as accessible name, retry, success text, never navigates), photo_capture (simulated recognition,
real photo), navbar back/title, fixer guardrail on src/lib/**, and recording of patches lost on a rebuild."""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent, codegen, fixer
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

SPEC = json.loads((ROOT / "poc-runtime/fixtures/medphoto_design_spec.json").read_text(encoding="utf-8"))
PNG = ROOT / "poc-runtime/fixtures/pill.png"


class MedPhoto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        cls.b = agent.build_poc(SPEC, project_id="m", store=cls.store, serve=False)
        cls.base = f"http://127.0.0.1:{cls.srv.port}/preview/m/v1/"

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def shoot(self, steps, tag, url=None, **kw):
        r = run_steps(url or self.base, steps, Path(self.tmp.name) / tag, step_timeout_ms=kw.pop("t", 6000), **kw)
        self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
        self.assertEqual(r["console_errors"], [])
        return r

    def test_builds_clean(self):
        self.assertEqual(self.b["status"], "success")
        self.assertEqual(self.b["known_limitations"][2:], [])
        self.assertEqual(codegen.generate_full(SPEC)[3], [])

    def test_voice_name_is_label_retry_success_and_no_navigation(self):
        r = self.shoot([
            {"action": "goto", "value": "#/"},
            {"action": "click", "selector": "role=button[name=按住說話]"},
            {"action": "assert_value", "selector": "input[name=name]", "value": "阿斯匹靈"},
            {"action": "assert_text", "value": "已聽到：請確認藥品名稱"},
            {"action": "click", "selector": "role=button[name=重新講一次]"},
            {"action": "assert_value", "selector": "input[name=name]", "value": ""},
            {"action": "assert_text", "value": "已清除，請再說一次"},
            {"action": "screenshot", "note": "retry"},
        ], "voice")
        s = r["steps"]
        self.assertTrue(all(x["url"].endswith("#/") for x in s))                    # never left the page
        names = [c["name"] for c in s[1]["controls"]]
        self.assertIn("麥克風 按住說話", names); self.assertNotIn("模擬說出", names)          # accessible name starts with 麥克風 (12/21), the spec label follows
        self.assertIn("模擬模式", s[2]["visible_text"])                              # sim note is separate from the button

    def test_photo_automated_fills_thumbnail_and_navigates_with_values(self):
        r = self.shoot([
            {"action": "goto", "value": "#/camera"},
            {"action": "click", "selector": "role=button[name=拍照辨識]"},
            {"action": "assert_visible", "selector": "testid=photo-thumb"},
            {"action": "assert_text", "value": "辨識結果為模擬"},
            {"action": "wait", "selector": "testid=nav-back"},
            {"action": "assert_value", "selector": "input[name=name]", "value": "阿斯匹靈"},
            {"action": "assert_value", "selector": "input[name=frequency]", "value": "每日一次"},
            {"action": "screenshot", "note": "result"},
            {"action": "click", "selector": "role=button[name=返回]"},
            {"action": "assert_visible", "selector": "testid=photo-capture"},
        ], "photo", t=8000)
        self.assertTrue(r["steps"][5]["url"].endswith("#/camera-result?name=%E9%98%BF%E6%96%AF%E5%8C%B9%E9%9D%88&frequency=%E6%AF%8F%E6%97%A5%E4%B8%80%E6%AC%A1"))
        self.assertIn("辨識結果", r["steps"][5]["visible_text"])                     # navbar title

    def test_photo_file_picker_inside_sandboxed_iframe(self):
        """The shape the app uses: <iframe sandbox="allow-scripts allow-forms"> (opaque origin, no mic/camera permission)."""
        wrap = self.store.get("m", "v1").path / "dist" / "wrap.html"
        wrap.write_text('<!doctype html><iframe id="f" sandbox="allow-scripts allow-forms" src="index.html#/camera" style="width:900px;height:700px"></iframe>', encoding="utf-8")
        r = self.shoot([
            {"action": "goto", "value": ""},
            {"action": "upload", "frame": "#f", "selector": "testid=photo-file", "value": str(PNG)},
            {"action": "assert_visible", "frame": "#f", "selector": "testid=photo-thumb"},
            {"action": "assert_text", "frame": "#f", "value": "選取的照片：pill.png"},
            {"action": "wait", "frame": "#f", "selector": "testid=nav-back"},
            {"action": "assert_value", "frame": "#f", "selector": "input[name=name]", "value": "阿斯匹靈"},
        ], "iframe", url=self.base + "wrap.html", t=8000)
        self.assertTrue(r["ok"])

    def test_photo_real_camera_path_with_fake_device(self):
        """Non-automated browser with a (fake) camera: live video + shutter button, then the same fill/navigate."""
        self.shoot([
            {"action": "goto", "value": "#/camera"},
            {"action": "click", "selector": "role=button[name=拍照辨識]"},
            {"action": "assert_visible", "selector": "testid=photo-video"},
            {"action": "wait", "value": "800"},
            {"action": "screenshot", "note": "camera"},
            {"action": "click", "selector": "role=button[name=拍下照片]"},
            {"action": "assert_visible", "selector": "testid=photo-thumb"},
            {"action": "assert_text", "value": "相機拍攝"},
            {"action": "wait", "selector": "testid=nav-back"},
            {"action": "assert_value", "selector": "input[name=frequency]", "value": "每日一次"},
        ], "camera", fake_media=True, t=8000)

    def test_real_camera_live_inside_iframe_when_parent_allows(self):
        """Parent grants allow="microphone; camera" (sandbox as in the app): live video + shutter work inside the iframe."""
        wrap = self.store.get("m", "v1").path / "dist" / "wrap3.html"
        wrap.write_text('<!doctype html><iframe id="f" allow="microphone; camera" sandbox="allow-scripts allow-forms allow-same-origin" src="index.html#/camera" style="width:900px;height:700px"></iframe>', encoding="utf-8")
        self.shoot([{"action": "goto", "value": ""},
                    {"action": "click", "frame": "#f", "selector": "role=button[name=拍照辨識]"},
                    {"action": "assert_visible", "frame": "#f", "selector": "testid=photo-video"},
                    {"action": "wait", "value": "800"}, {"action": "screenshot", "note": "iframe-camera"},
                    {"action": "click", "frame": "#f", "selector": "role=button[name=拍下照片]"},
                    {"action": "assert_text", "frame": "#f", "value": "相機拍攝"}],
                   "iframe3", url=self.base + "wrap3.html", fake_media=True, t=8000)

    def test_opaque_origin_iframe_cannot_use_camera_even_with_allow(self):
        """Finding: sandbox WITHOUT allow-same-origin -> opaque origin -> getUserMedia SecurityError, even with allow="camera".
        The component must say so and keep the file picker working."""
        wrap = self.store.get("m", "v1").path / "dist" / "wrap4.html"
        wrap.write_text('<!doctype html><iframe id="f" allow="microphone; camera" sandbox="allow-scripts allow-forms" src="index.html#/camera" style="width:900px;height:700px"></iframe>', encoding="utf-8")
        self.shoot([{"action": "goto", "value": ""},
                    {"action": "click", "frame": "#f", "selector": "role=button[name=拍照辨識]"},
                    {"action": "assert_text", "frame": "#f", "value": "預覽框的安全設定不允許使用相機"},
                    {"action": "upload", "frame": "#f", "selector": "testid=photo-file-camera", "value": str(PNG)},
                    {"action": "assert_text", "frame": "#f", "value": "選取的照片：pill.png"}],
                   "iframe4", url=self.base + "wrap4.html", fake_media=True, t=8000)

    def test_camera_denied_in_iframe_falls_back_to_file_note(self):
        wrap = self.store.get("m", "v1").path / "dist" / "wrap2.html"
        wrap.write_text('<!doctype html><iframe id="f" sandbox="allow-scripts allow-forms" src="index.html#/camera" style="width:900px;height:700px"></iframe>', encoding="utf-8")
        r = self.shoot([{"action": "goto", "value": ""},
                        {"action": "click", "frame": "#f", "selector": "testid=photo-pick"},
                        {"action": "wait", "value": "300"}], "iframe2", url=self.base + "wrap2.html", fake_media=True)
        self.assertTrue(r["ok"])

    def test_form_fields_keep_values_after_photo_without_success_to(self):
        spec = json.loads(json.dumps(SPEC))
        pc = spec["pages"][1]["components"][1]
        pc.pop("success_to"); spec["pages"][1]["components"].append(spec["pages"][0]["components"][2])
        agent.build_poc(spec, project_id="m2", store=self.store, serve=False)
        r = self.shoot([{"action": "goto", "value": "#/camera"},
                        {"action": "click", "selector": "role=button[name=拍照辨識]"},
                        {"action": "assert_value", "selector": "input[name=name]", "value": "阿斯匹靈"},
                        {"action": "assert_value", "selector": "input[name=frequency]", "value": "每日一次"}],
                       "samepage", url=f"http://127.0.0.1:{self.srv.port}/preview/m2/v1/")
        self.assertIn("辨識結果為模擬", r["steps"][-1]["visible_text"])


class Guardrails(unittest.TestCase):
    def test_patch_to_shared_components_rejected_with_reason(self):
        for path in ("src/lib/ui.jsx", "src/lib/store.jsx"):
            with self.assertRaises(ValueError) as cm:
                fixer.parse_patch(json.dumps({"files": [{"path": path, "content": "x"}]}))
            self.assertIn("src/lib/", str(cm.exception)); self.assertIn("src/generated/", str(cm.exception))
        fixer.parse_patch(json.dumps({"files": [{"path": "src/generated/components/X.jsx", "content": "x"}]}))   # allowed

    def test_navbar_bar_parsing(self):
        self.assertEqual(codegen.navbar_bar({"type": "navbar"}), None)
        self.assertEqual(codegen.navbar_bar({"back": True, "title": "T"}), {"title": "T", "back": {"label": "返回"}})
        self.assertEqual(codegen.navbar_bar({"back": {"label": "回上頁", "to": "/x"}}), {"back": {"label": "回上頁", "to": "/x"}})

    def test_rebuild_after_spec_change_records_lost_patches(self):
        with tempfile.TemporaryDirectory() as d:
            store = VersionStore(Path(d))
            b1 = agent.build_poc(SPEC, project_id="p", store=store, serve=False)
            meta = store.read_meta(store.get("p", b1["version"]))
            meta.update(fix_patch_files=["src/generated/pages/Page0.jsx"], fix_summary="補上確認文字")
            store.write_meta(store.get("p", b1["version"]), meta)
            spec2 = json.loads(json.dumps(SPEC)); spec2["pages"][0]["purpose"] = "改過的目的"; spec2["pages"][0]["components"].insert(1, {"type": "text", "text": "新增的一段說明"})
            b2 = agent.build_poc(spec2, project_id="p", store=store, serve=False, prev_version=b1["version"])
            self.assertTrue(any("沒有保留" in n and "Page0.jsx" in n and "補上確認文字" in n for n in b2["known_limitations"]))
            self.assertEqual(b2["fix_lost"][0]["version"], b1["version"])
            b3 = agent.build_poc(spec2, project_id="p", store=store, serve=False, prev_version=b2["version"])   # history carries on
            self.assertEqual(b3["fix_lost"], [])                                   # reported once ...
            self.assertTrue(b3["fix_history"][0]["lost"])                            # ... but never forgotten


if __name__ == "__main__":
    unittest.main()
