"""A spec change only throws away the LLM fixes of the files that really changed: a page whose generated source is identical keeps the old (fixed) file."""
import json, tempfile, unittest
from pathlib import Path

from backend.agents.dev import agent, codegen
from pocrt import VersionStore

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#CFE9EA", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "12px"}
FORM = {"type": "form", "collection": "items", "submit_label": "存", "success_message": "ok", "fields": [{"name": "a", "label": "甲", "type": "text"}]}


def spec(p2_text="第二頁的字"):
    return {"app_name": "測試", "chosen_style": {"tokens": TOK}, "layout": {"archetype": "catalog", "nav": "top", "variants": {}}, "data_model": {"items": {"rows": [{"id": 1, "a": "x"}]}},
            "pages": [{"name": "首頁", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar"}, FORM]},
                      {"name": "第二頁", "route": "/two", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar"}, {"type": "text", "text": p2_text}]}]}


def mark_fixed(store, pid, ver, rel, summary="補上確認"):
    info = store.get(pid, ver)
    f = info.path / rel
    f.write_text(f.read_text(encoding="utf-8") + "\n// FIXED-BY-LLM\n", encoding="utf-8")
    m = store.read_meta(info); m.update(fix_patch_files=[rel], fix_summary=summary); store.write_meta(info, m)


class KeptPerPage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.store = VersionStore(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, sp, **kw):
        return agent.build_poc(sp, project_id="p", store=self.store, serve=False, **kw)

    def test_untouched_page_keeps_its_fix_changed_page_is_regenerated(self):
        b1 = self.build(spec())
        pages = [r for r in codegen.generate_full(spec())[0] if "pages/Page" in r]
        self.assertEqual(len(pages), 2)
        p1, p2 = sorted(pages)
        mark_fixed(self.store, "p", b1["version"], p1)
        b2 = self.build(spec("UIUX 改了第二頁的字"), prev_version=b1["version"])
        self.assertEqual(b2["status"], "success")
        self.assertIn("FIXED-BY-LLM", (Path(b2["source_path"]) / p1).read_text(encoding="utf-8"))
        self.assertEqual(b2["fix_lost"], [])
        self.assertTrue(any("沿用上一版" in n and p1 in n for n in b2["known_limitations"]))
        self.assertFalse(any("沒有保留" in n for n in b2["known_limitations"]))
        # v3: same spec again, the fix is still there (history carried on)
        b3 = self.build(spec("UIUX 改了第二頁的字"), prev_version=b2["version"])
        self.assertIn("FIXED-BY-LLM", (Path(b3["source_path"]) / p1).read_text(encoding="utf-8"))

    def test_changed_page_loses_only_its_own_fix_and_says_so(self):
        b1 = self.build(spec())
        p1, p2 = sorted(r for r in codegen.generate_full(spec())[0] if "pages/Page" in r)
        mark_fixed(self.store, "p", b1["version"], p2)
        b2 = self.build(spec("改了"), prev_version=b1["version"])
        self.assertNotIn("FIXED-BY-LLM", (Path(b2["source_path"]) / p2).read_text(encoding="utf-8"))
        self.assertEqual([x["files"] for x in b2["fix_lost"]], [[p2]])
        self.assertTrue(any("沒有保留" in n and p2 in n for n in b2["known_limitations"]))

    def test_changed_pages_that_disagree_with_the_files_are_logged_internally_only(self):
        b1 = self.build(spec())
        sp = spec("第二頁改了"); sp["changed_pages"] = ["/"]                 # claims page 1 changed, but only page 2's source did
        b2 = self.build(sp, prev_version=b1["version"])
        self.assertEqual(len(b2["internal_warnings"]), 1)
        self.assertIn("以檔案內容為準", b2["internal_warnings"][0]); self.assertIn("'/two'", b2["internal_warnings"][0])
        self.assertIn("內部檢查", b2["build_log"])
        self.assertFalse(any("內部檢查" in n for n in b2["known_limitations"]))   # not shown to the user
        sp["changed_pages"] = ["/two"]                                        # agrees with the files -> no warning
        self.assertEqual(self.build(spec("又改了"), prev_version=b2["version"])["internal_warnings"], [])
        sp3 = spec("再改"); sp3["changed_pages"] = ["/two"]
        self.assertEqual(self.build(sp3, prev_version=b2["version"])["internal_warnings"], [])

    def test_old_version_without_gen_sha_regenerates_everything_as_before(self):
        b1 = self.build(spec())
        p1, _ = sorted(r for r in codegen.generate_full(spec())[0] if "pages/Page" in r)
        mark_fixed(self.store, "p", b1["version"], p1)
        info = self.store.get("p", b1["version"]); m = self.store.read_meta(info); m.pop("gen_sha"); self.store.write_meta(info, m)
        b2 = self.build(spec("改了"), prev_version=b1["version"])
        self.assertNotIn("FIXED-BY-LLM", (Path(b2["source_path"]) / p1).read_text(encoding="utf-8"))
        self.assertEqual(b2["fix_lost"][0]["files"], [p1])


if __name__ == "__main__":
    unittest.main()
