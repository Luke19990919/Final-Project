"""Fix-flow tests. Run: PYTHONPATH=. python3 -m unittest backend.agents.dev.tests.test_fix_flow -v
(needs poc-runtime deps installed; uses a temp versions dir and a stubbed LLM — no API key needed)"""
import json, os, tempfile, unittest
from pathlib import Path

os.environ.pop("DEV_AGENT_NO_LLM", None)
from backend.agents.dev import agent, llm
from pocrt import VersionStore

ROOT = Path(__file__).resolve().parents[4]
SPEC = json.load(open(ROOT / "poc-runtime/fixtures/demo_design_spec.json", encoding="utf-8"))
DEV_ISSUE = [{"criterion_id": "AC-2", "status": "fail", "owner": "dev", "note": "找書頁缺少提示文字"}]


class FixFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = VersionStore(Path(self.tmp.name))
        self._orig = llm.complete
        self._avail = llm.available
        llm.available = lambda: True
        self.base = agent.build_poc(SPEC, project_id="t", store=self.store, serve=False)
        self.assertEqual(self.base["status"], "success")

    def tearDown(self):
        llm.complete, llm.available = self._orig, self._avail
        self.tmp.cleanup()

    def fix(self, reply, issues=DEV_ISSUE):
        llm.complete = lambda prompt, system="", **kw: reply if isinstance(reply, str) else reply(prompt)
        return agent.build_poc(SPEC, project_id="t", store=self.store, base_version="v1", acceptance_feedback=issues, serve=False)

    def page(self, b, name="Page1"):
        return (Path(b["source_path"]) / f"src/generated/pages/{name}.jsx").read_text(encoding="utf-8")

    def test_valid_patch_applied_on_top_of_base(self):
        txt = self.page(self.base).replace("</Page>", '<p data-testid="fixed">FIXED-MARKER</p></Page>')
        reply = json.dumps({"summary": "加提示", "files": [{"path": "src/generated/pages/Page1.jsx", "content": txt}]})
        b = self.fix(reply)
        self.assertEqual(b["status"], "success"); self.assertEqual(b["version"], "v2")
        self.assertIn("FIXED-MARKER", self.page(b))
        self.assertIn("FIXED-MARKER", "".join(p.read_text(errors="ignore") for p in (Path(b["source_path"]) / "dist/assets").glob("*.js")))
        self.assertTrue(any("修改 1 個檔案" in n for n in b["known_limitations"]))
        self.assertNotIn("FIXED-MARKER", self.page(self.base))        # v1 untouched

    def test_new_dependency_is_rejected_and_reverted(self):
        txt = "import _ from 'lodash'\n" + self.page(self.base)
        b = self.fix(json.dumps({"files": [{"path": "src/generated/pages/Page1.jsx", "content": txt}]}))
        self.assertEqual(b["status"], "success")
        self.assertNotIn("lodash", self.page(b))
        self.assertTrue(any("已還原" in n for n in b["known_limitations"]))

    def test_syntax_error_patch_is_reverted_not_stubbed(self):
        b = self.fix(json.dumps({"files": [{"path": "src/generated/pages/Page1.jsx", "content": "export default function ({"}]}))
        self.assertEqual(b["status"], "success")
        self.assertEqual(self.page(b), self.page(self.base))           # original page, not a stub
        self.assertTrue(any("已還原" in n for n in b["known_limitations"]))

    def test_paths_outside_src_rejected(self):
        for path in ("package.json", "../evil.js", "src/main.jsx", "index.html"):
            b = self.fix(json.dumps({"files": [{"path": path, "content": "x"}]}))
            self.assertEqual(b["status"], "success")
            self.assertTrue(any("LLM 修正未套用" in n for n in b["known_limitations"]), path)

    def test_garbage_reply_ignored(self):
        b = self.fix("抱歉我不知道")
        self.assertEqual(b["status"], "success")
        self.assertTrue(any("LLM 修正未套用" in n for n in b["known_limitations"]))

    def test_uiux_only_issues_do_not_call_llm(self):
        called = []
        b = self.fix(lambda p: called.append(1) or "{}", issues=[{"criterion_id": "AC-1", "status": "fail", "owner": "uiux"}])
        self.assertFalse(called)
        self.assertTrue(any("沒有 owner=dev" in n for n in b["known_limitations"]))

    def test_llm_time_budget_exhausted_skips_llm_but_still_builds(self):
        called = []
        old = agent.LLM_TIME_BUDGET_SEC
        agent.LLM_TIME_BUDGET_SEC = 0
        try:
            b = self.fix(lambda p: called.append(1) or "{}")
        finally:
            agent.LLM_TIME_BUDGET_SEC = old
        self.assertFalse(called)
        self.assertEqual(b["status"], "success")
        self.assertTrue(any("LLM 時間預算已用完" in n for n in b["known_limitations"]))

    def test_llm_call_gets_bounded_timeout(self):
        seen = {}
        llm.complete = lambda prompt, system="", **kw: seen.update(kw) or "{}"
        agent.build_poc(SPEC, project_id="t", store=self.store, base_version="v1", acceptance_feedback=DEV_ISSUE, serve=False)
        self.assertLessEqual(seen["timeout"], 120); self.assertGreaterEqual(seen["timeout"], 10)

    def test_prompt_contains_issue_and_source(self):
        seen = []
        self.fix(lambda p: seen.append(p) or "{}")
        self.assertIn("找書頁缺少提示文字", seen[0]); self.assertIn("=== src/generated/pages/Page1.jsx ===", seen[0])

    def test_llm_mock_flow(self):
        llm.complete = self._orig; os.environ["LLM_MOCK"] = "1"
        try:
            b = agent.build_poc(SPEC, project_id="t", store=self.store, base_version="v1", acceptance_feedback=DEV_ISSUE, serve=False)
        finally:
            os.environ.pop("LLM_MOCK")
        self.assertEqual(b["status"], "success")
        self.assertTrue((Path(b["source_path"]) / "src/generated/FIXLOG.md").exists())


if __name__ == "__main__":
    unittest.main()
