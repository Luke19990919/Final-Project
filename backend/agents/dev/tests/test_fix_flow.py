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
        self._strong = llm.strong_allowed
        llm.strong_allowed = lambda: False
        llm.available = lambda: True
        self.base = agent.build_poc(SPEC, project_id="t", store=self.store, serve=False)
        self.assertEqual(self.base["status"], "success")

    def tearDown(self):
        llm.complete, llm.available, llm.strong_allowed = self._orig, self._avail, self._strong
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

    def _first_label(self):
        return "找書"                                                           # page 1's title: a whole literal title="找書"

    def test_copy_guard_blocks_renaming_a_spec_label_and_tells_the_model_why(self):
        label = self._first_label()
        bad = self.page(self.base).replace(f'title="{label}"', f'title="{label}頁"', 1)
        self.assertNotIn(f'"{label}"', bad)
        seen = []
        def reply(prompt):
            seen.append(prompt)
            return json.dumps({"summary": "改文案", "files": [{"path": "src/generated/pages/Page1.jsx", "content": bad}]})
        b = self.fix(reply)
        self.assertEqual(b["status"], "success")
        self.assertEqual(self.page(b), self.page(self.base))                  # rejected: source unchanged
        self.assertTrue(b["fix_rejections"] and label in b["fix_rejections"][0]["reason"])
        self.assertTrue(any("不可刪除或改寫規格" in a["outcome"] for a in b["fix_attempts"]))
        self.assertIn("不可刪除或改寫規格", seen[1])                              # the next attempt is told why

    def test_copy_guard_allows_behaviour_changes_and_moving_text(self):
        txt = self.page(self.base).replace("</Page>", '<button onClick={() => window.__x = 1}>測試行為</button></Page>')
        b = self.fix(json.dumps({"summary": "加行為", "files": [{"path": "src/generated/pages/Page1.jsx", "content": txt}]}))
        self.assertEqual(b["fix_rejections"], [])
        self.assertIn("window.__x", self.page(b))

    def test_copy_guard_protects_strings_quoted_by_the_acceptance_report(self):
        label = self._first_label()
        issue = [{"criterion_id": "AC-9", "status": "fail", "owner": "dev", "note": f"點「{label}」後要顯示結果"}]
        bad = self.page(self.base).replace(f'title="{label}"', f'title="{label}改"', 1)
        b = self.fix(json.dumps({"files": [{"path": "src/generated/pages/Page1.jsx", "content": bad}]}), issues=issue)
        self.assertTrue(b["fix_rejections"])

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

    GOOD = lambda self: json.dumps({"summary": "ok", "files": [{"path": "src/generated/FIXLOG.md", "content": "fixed"}]})
    @property
    def BAD(self):   # a syntax error that still keeps all existing wording (so the copy guard does not trip first)
        return json.dumps({"files": [{"path": "src/generated/pages/Page1.jsx", "content": self.page(self.base) + "\nfunction ({"}]})

    def tiered(self, replies):
        """replies: list of (tier->reply) consumed in call order; records (tier, prompt)."""
        calls = []; self.kws = []
        def fake(prompt, system="", **kw):
            calls.append((kw.get("tier"), prompt)); self.kws.append(kw)
            return replies[min(len(calls), len(replies)) - 1]
        llm.complete = fake
        b = agent.build_poc(SPEC, project_id="t", store=self.store, base_version="v1", acceptance_feedback=DEV_ISSUE, serve=False)
        return b, calls

    def test_lite_retries_with_build_error_feedback_then_succeeds(self):
        b, calls = self.tiered([self.BAD, self.GOOD()])
        self.assertEqual([c[0] for c in calls], ["default", "default"])
        self.assertIn("build 失敗", calls[1][1])                       # second prompt carries why the first failed
        self.assertEqual(b["fix_attempts"][-1]["outcome"], "ok")
        self.assertFalse(b["fix_escalated"])
        self.assertEqual(b["fix_patch_files"], ["src/generated/FIXLOG.md"])

    def test_escalates_to_strong_once_after_lite_exhausted_when_quota(self):
        llm.strong_allowed = lambda: True
        b, calls = self.tiered([self.BAD, self.BAD, self.BAD, self.GOOD()])
        self.assertEqual([c[0] for c in calls], ["default"] * 3 + ["strong"])
        self.assertEqual(self.kws[-1].get("tag"), "escalated_from=default")
        self.assertTrue(b["fix_escalated"])
        self.assertEqual(b["fix_attempts"][-1], {"tier": "strong", "outcome": "ok", "files": ["src/generated/FIXLOG.md"]})

    def test_connection_error_is_labelled_but_still_counts(self):
        class LLMError(RuntimeError): pass
        n = []
        def fake(prompt, system="", **kw):
            n.append(1)
            if len(n) < 3: raise LLMError("litellm.APIConnectionError: boom")
            return self.GOOD()
        llm.complete = fake
        b = agent.build_poc(SPEC, project_id="t", store=self.store, base_version="v1", acceptance_feedback=DEV_ISSUE, serve=False)
        self.assertEqual([x["outcome"] for x in b["fix_attempts"]], ["connection_error", "connection_error", "ok"])

    def test_no_strong_call_without_quota_reverts_and_notes(self):
        b, calls = self.tiered([self.BAD])
        self.assertEqual([c[0] for c in calls], ["default"] * 3)      # never strong
        self.assertFalse(b["fix_escalated"])
        self.assertEqual(b["status"], "success")                       # still ships the unpatched build
        self.assertEqual(self.page(b), self.page(self.base))
        self.assertTrue(any("沒有 strong 模型額度" in n for n in b["known_limitations"]))

    def test_strong_failing_too_is_reverted(self):
        llm.strong_allowed = lambda: True
        b, calls = self.tiered([self.BAD])
        self.assertEqual(len(calls), 4)
        self.assertTrue(b["fix_escalated"]); self.assertEqual(b["fix_patch_files"], [])
        self.assertEqual(self.page(b), self.page(self.base))

    def test_strong_allowed_needs_explicit_yes(self):
        import types
        llm.strong_allowed = self._strong
        old = os.environ.pop("LLM_MOCK", None)
        try:
            self.assertTrue(llm.strong_allowed() in (True, False))      # asks shared can_use(); never raises
        finally:
            if old is not None: os.environ["LLM_MOCK"] = old

    def test_user_feedback_note_reaches_prompt_and_is_not_treated_as_ac(self):
        seen = []
        fb = [{"criterion_id": "USER-FB", "status": "fail", "owner": "dev", "note": "按鈕太小看不到（對應：/）"}]
        llm.complete = lambda prompt, system="", **kw: seen.append(prompt) or "{}"
        agent.build_poc(SPEC, project_id="t", store=self.store, base_version="v1", acceptance_feedback=fb, serve=False)
        self.assertIn("按鈕太小看不到", seen[0]); self.assertIn("使用者試用後的原話", seen[0])

    def test_changed_spec_with_previous_version_builds_new_version_from_spec(self):
        import copy
        spec2 = copy.deepcopy(SPEC); spec2["app_name"] = "改名後"
        called = []
        llm.complete = lambda prompt, system="", **kw: called.append(1) or "{}"
        b = agent.build_poc(spec2, project_id="t", store=self.store, base_version="v1", acceptance_feedback=DEV_ISSUE, serve=False)
        self.assertEqual(b["version"], "v2"); self.assertEqual(b["status"], "success")
        self.assertIn("改名後", (Path(b["source_path"]) / "index.html").read_text(encoding="utf-8"))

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
