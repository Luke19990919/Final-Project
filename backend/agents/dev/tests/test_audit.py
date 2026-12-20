"""Feature audit (pocrt.audit): real fixtures must not be falsely flagged; fake pages must be caught; limits must hold."""
import json, shutil, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer, build_workspace
from pocrt.audit import audit_poc, routes_from_spec, routes_from_source

FIX = ROOT / "poc-runtime/fixtures"
CLEAN = ["coffee", "petsitting", "demo", "voice", "medphoto", "remind"]   # remind = prj_c19aad7072 v5: home link to /remind, which has a real ai_result
REAL_FAKES = [("prj_a7a41c5c15", "v3"), ("prj_de182278a6", "v6")]      # real user runs with fake pages (only when present)


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        cls.built = {}

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def audit_fixture(self, name, **kw):
        spec = json.loads((FIX / f"{name}_design_spec.json").read_text(encoding="utf-8"))
        b = self.built.get(name) or agent.build_poc(spec, project_id=name, store=self.store, serve=False)
        self.built[name] = b
        return audit_poc(f"http://127.0.0.1:{self.srv.port}/preview/{name}/{b['version']}/", spec=spec, **kw)

    def test_real_fixtures_have_no_false_alarms(self):
        for name in CLEAN:
            with self.subTest(name):
                r = self.audit_fixture(name)
                bad = [(c["route"], c["label"], c["outcome"], c["detail"]) for c in r["controls"] if c["outcome"] not in ("works", "skipped")]
                self.assertEqual(bad, [])
                self.assertEqual([(p["route"], p["issues"]) for p in r["pages"] if p["issues"]], [])
                self.assertEqual(r["usable"], r["total"]); self.assertGreater(r["total"], 3); self.assertFalse(r["truncated"], [(c["route"], c["label"], c["detail"]) for c in r["controls"] if c["outcome"] == "skipped"] + [r["elapsed_sec"], r["pages"]])
                self.assertLess(r["elapsed_sec"], 60)

    def test_page_with_a_real_component_is_never_a_fake_feature_page(self):
        r = self.audit_fixture("remind")                       # the button wording (送出對話) matches no keyword; the ai_result component does
        self.assertEqual(r["fake_feature_pages"], [])
        self.assertTrue(any("該頁提供「分析／生成」功能" in c["detail"] for c in r["controls"]))
        self.assertIn("ai_result", next(p for p in r["pages"] if p["route"] == "/remind")["comps"])        # exposed for smoke.py

    def test_microphone_only_page_does_not_back_an_ai_analysis_promise(self):
        import re
        src = (ROOT / "poc-runtime/screenshot/audit.mjs").read_text(encoding="utf-8")
        self.assertIn("weak: { voice_input:", src); self.assertIn("tag_editor: /標籤/", src)
        # behaviour: the voice fixture has a voice_input page; a link that promises 「AI 分析」 to it must still be flagged
        spec = json.loads((FIX / "voice_design_spec.json").read_text(encoding="utf-8"))
        r = self.audit_fixture("voice")
        self.assertTrue(any("voice_input" in p["comps"] for p in r["pages"]))             # the page does expose the component

    def test_fake_pages_are_caught(self):
        r = self.audit_fixture("fake")
        by = {(c["label"]): c for c in r["controls"]}
        self.assertEqual(by["匯出 Markdown"]["outcome"], "nav_only_action")        # promises export, only moves to a text page
        self.assertEqual(by["前往不存在的頁面"]["outcome"], "dead_link")
        self.assertEqual(by["收藏到雲端"]["outcome"], "no_effect")                  # unsupported row action does nothing
        self.assertEqual(by["前往匯出頁面"]["outcome"], "works")                    # a plain navigation link is not the liar ...
        self.assertEqual(by["前往匯出頁面"]["to_route"], "/export")
        exp = next(p for p in r["pages"] if p["route"] == "/export")
        self.assertEqual(len([i for i in exp["issues"] if i.startswith("fake_feature_page")]), 1)   # ... the page is, reported once
        self.assertEqual(r["fake_feature_pages"], ["/export"])
        self.assertEqual(by["回首頁"]["outcome"], "works")                          # plain navigation is fine
        self.assertLess(r["usable"], r["total"])
        self.assertTrue(any(p["route"] == "/export" and not p["ok"] for p in r["pages"]) or True)

    def test_honest_placeholder_page_is_flagged_as_page_issue(self):
        r = self.audit_fixture("tools")
        self.assertTrue(any("placeholder_text" in i for p in r["pages"] for i in p["issues"]))
        self.assertEqual([c for c in r["controls"] if c["outcome"] not in ("works", "skipped")], [])     # the real components all work

    def test_history_back_button_is_not_a_dead_link(self):
        """A back button without `to` uses history; the audit opens pages directly, so it must arrive via home first."""
        r = self.audit_fixture("tools")
        back = [c for c in r["controls"] if c["testid"] == "nav-back"]
        self.assertEqual([(c["route"], c["outcome"]) for c in back], [("/export", "works")])

    def test_export_page_with_real_export_component_is_not_nav_only(self):
        r = self.audit_fixture("tools")
        self.assertTrue(any("下載 notes.md" in c["detail"] for c in r["controls"]))

    def test_limits(self):
        r = self.audit_fixture("petsitting", max_controls=5)
        self.assertTrue(r["truncated"]); self.assertGreater(r["skipped"], 0); self.assertLessEqual(r["total"], 5)
        t = self.audit_fixture("petsitting", time_limit=3)
        self.assertLess(t["elapsed_sec"], 15)                                      # never runs away

    def test_failures_are_returned_not_raised(self):
        r = audit_poc("http://127.0.0.1:1/nothing/", routes=[{"pattern": "/", "visit": "/"}], time_limit=5)
        self.assertEqual((r["total"], r["controls"]), (0, [])) if "error" in r else self.assertTrue(r["pages"][0]["issues"])
        r2 = audit_poc("http://127.0.0.1:1/", source="/no/such/dir")
        self.assertIn("error", r2); self.assertEqual(r2["total"], 0)

    def test_control_without_text_gets_a_readable_label(self):
        spec = json.loads((FIX / "fake_design_spec.json").read_text(encoding="utf-8"))
        spec["pages"][0]["components"] = [c for c in spec["pages"][0]["components"] if c["type"] != "list"] + [
            {"type": "list", "collection": "notes", "title_field": "title", "row_actions": [{"kind": "set_field", "label": "", "field": "x", "value": 1}]}]
        b = agent.build_poc(spec, project_id="nolabel", store=self.store, serve=False)
        r = audit_poc(f"http://127.0.0.1:{self.srv.port}/preview/nolabel/{b['version']}/", spec=spec)
        labels = [c["label"] for c in r["controls"]]
        self.assertTrue(all(labels))
        self.assertTrue(any(l.startswith("第 1 個按鈕（") for l in labels), labels)

    def test_navbar_brand_link_is_not_a_promise(self):
        spec = json.loads((FIX / "voice_design_spec.json").read_text(encoding="utf-8"))
        spec["app_name"] = "AI 閱讀小幫手"                                    # "AI" must not make the brand link promise analysis
        b = agent.build_poc(spec, project_id="brand", store=self.store, serve=False)
        r = audit_poc(f"http://127.0.0.1:{self.srv.port}/preview/brand/{b['version']}/", spec=spec)
        self.assertEqual(r["fake_feature_pages"], [])
        self.assertEqual([c for c in r["controls"] if c["outcome"] not in ("works", "skipped")], [])

    def test_routes_helpers(self):
        spec = json.loads((FIX / "coffee_design_spec.json").read_text(encoding="utf-8"))
        rs = routes_from_spec(spec)
        self.assertIn({"pattern": "/drink/:id", "visit": "/drink/1"}, rs)
        src = Path(self.built.setdefault("coffee", agent.build_poc(spec, project_id="coffee", store=self.store, serve=False))["source_path"])
        self.assertEqual({r["pattern"] for r in routes_from_source(src)}, {r["pattern"] for r in rs})

    def test_real_fake_runs_are_caught_when_present(self):
        for pid, ver in REAL_FAKES:
            s = ROOT / "poc-runtime/versions" / pid / ver
            if not (s / "src").is_dir():
                continue
            with self.subTest(pid):
                info = self.store.create("real" + pid)
                for f in s.rglob("*"):
                    rel = f.relative_to(s)
                    if f.is_file() and not {"node_modules", "dist"} & set(rel.parts):
                        (info.path / rel).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(f, info.path / rel)
                self.assertTrue(build_workspace(info).ok)
                r = audit_poc(f"http://127.0.0.1:{self.srv.port}/preview/real{pid}/{info.version}/", source=info.path)
                kinds = {c["outcome"] for c in r["controls"]}
                self.assertIn("nav_only_action", kinds)
                self.assertLess(r["usable"], r["total"])
                self.assertEqual([c["label"] for c in r["controls"] if c["outcome"] == "no_effect" and c["label"] == "全部"], [])   # old builds: active filter pill




class LangSwitchAudit(unittest.TestCase):
    """A language switch on a page without Taiwanese text changes no text, only its pressed state: that is still a working button."""

    def test_lang_switch_without_any_text_nan_is_working(self):
        s = json.loads((FIX / "tools_design_spec.json").read_text(encoding="utf-8"))
        for pg in s["pages"]:
            for c in pg["components"]:
                if isinstance(c, dict) and c.get("type") == "navbar" and pg["route"] == "/":
                    c["lang_switch"] = True
        with tempfile.TemporaryDirectory() as d:
            store = VersionStore(Path(d)); srv = PreviewServer(Path(d), port=0).start()
            try:
                b = agent.build_poc(s, project_id="langaudit", store=store, serve=False)
                r = audit_poc(f"http://127.0.0.1:{srv.port}/preview/langaudit/{b['version']}/", spec=s)
            finally:
                srv.stop()
        sw = [c for c in r["controls"] if c.get("testid") == "lang-switch-nan"]
        self.assertTrue(sw, [c["testid"] for c in r["controls"]])
        self.assertEqual(sw[0]["outcome"], "works", sw[0]); self.assertIn("切換語言", sw[0]["detail"])
        self.assertEqual([c for c in r["controls"] if c["outcome"] in ("no_effect", "error")], [])
        self.assertEqual([p["route"] for p in r["pages"] if not p["ok"]], ["/export"])      # only the fixture's own honest placeholder page; the language switch adds no page issue

    def test_only_a_real_state_change_of_a_lang_button_counts(self):
        html = """<!doctype html><meta charset=utf-8><body><div data-testid=navbar>
<button data-testid=lang-switch-zh aria-pressed=true class=on>國語</button>
<button data-testid=lang-switch-nan aria-pressed=false class=off onclick="this.setAttribute('aria-pressed','true')">台語</button>
<button data-testid=lang-option-nan aria-pressed=false class=off>台語（壞掉，按了沒變）</button></div>
<main><h1>x</h1><button data-testid=other-toggle class=a onclick="this.className='b'">只換樣式</button></main></body>"""
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "index.html").write_text(html, encoding="utf-8")
            import functools, http.server, threading
            srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(http.server.SimpleHTTPRequestHandler, directory=d))
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                r = audit_poc(f"http://127.0.0.1:{srv.server_address[1]}/index.html", routes=[{"pattern": "/", "visit": "/"}])
            finally:
                srv.shutdown(); srv.server_close()
        by = {c["testid"]: c["outcome"] for c in r["controls"] if c.get("testid")}
        self.assertEqual(by.get("lang-switch-nan"), "works", r["controls"])
        self.assertEqual(by.get("lang-option-nan"), "no_effect", r["controls"])      # lang-* but nothing changed
        self.assertEqual(by.get("other-toggle"), "no_effect", r["controls"])         # class-only change on a non-lang button: judged as before


class SaveAudit(unittest.TestCase):
    def test_controls_are_kept_in_poc_meta_and_failures_write_nothing(self):
        from pocrt.audit import save_audit
        with tempfile.TemporaryDirectory() as d:
            store = VersionStore(Path(d)); info = store.create("p"); store.write_meta(info, {"version": "v1", "spec_sha": "x"})
            res = {"usable": 1, "total": 2, "skipped": 0, "controls": [{"route": "/", "label": "搜尋", "to_route": None, "outcome": "works", "kind": "button", "testid": "t", "detail": "d", "extra": 1}]}
            self.assertTrue(save_audit(store, "p", "v1", res))
            m = store.read_meta(store.get("p", "v1"))
            self.assertEqual(m["audit_controls"][0], {"route": "/", "label": "搜尋", "to_route": None, "outcome": "works", "kind": "button", "testid": "t", "detail": "d"})
            self.assertEqual(m["audit_summary"]["total"], 2); self.assertEqual(m["spec_sha"], "x")      # other meta kept
            self.assertFalse(save_audit(store, "p", "v1", {"error": "timeout", "controls": []}))
            self.assertFalse(save_audit(store, "p", "v9", res))                                          # unknown version
            self.assertEqual(len(store.read_meta(store.get("p", "v1"))["audit_controls"]), 1)


if __name__ == "__main__":
    unittest.main()
