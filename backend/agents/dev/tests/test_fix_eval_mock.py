"""The fix-quality eval script must stay runnable offline. Under LLM_MOCK it can only verify the PIPELINE:
  - positive control: the checks detect the planted defects on the broken POC (and see no regressions there)
  - the llm arm patches the existing source (not a regeneration) and does not break anything
Needs the shared LLM layer (litellm). Marked slow (default pytest skips it):
  uv run --project backend python -m pytest -m slow backend/agents/dev/tests/test_fix_eval_mock.py"""
import json, os, tempfile, unittest
from pathlib import Path

try:
    import pytest
    slow = pytest.mark.slow          # ~2 min (builds + screenshots); run with: pytest -m slow
except ImportError:                  # plain unittest without pytest
    slow = lambda f: f


@slow
class FixEvalMock(unittest.TestCase):
    def test_pipeline_runs_and_checks_are_valid(self):
        from backend.agents.dev.eval import fix_eval
        old = os.environ.get("LLM_MOCK")
        os.environ["LLM_MOCK"] = "1"
        try:
            with tempfile.TemporaryDirectory() as out:
                self.assertEqual(fix_eval.main(["--out-dir", out]), 0)          # 0 == control_ok
                data = json.loads(next(Path(out).glob("*-mock.json")).read_text(encoding="utf-8"))
                self.assertTrue(next(Path(out).glob("*-mock.md")).exists())
        finally:
            if old is None: os.environ.pop("LLM_MOCK", None)
            else: os.environ["LLM_MOCK"] = old
        self.assertTrue(data["control_ok"])
        self.assertTrue(data["golden_ok"])                                              # every check can pass
        self.assertTrue(data["discriminating"])                                          # regenerate baseline must fail D3
        llm_arm = next(a for a in data["arms"] if a["arm"] == "llm")
        self.assertEqual(llm_arm["status"], "success")
        self.assertEqual(llm_arm["patch_files"], ["src/generated/FIXLOG.md"])           # patched in place, nothing else touched
        self.assertEqual(llm_arm["diff"]["changed"], [])
        self.assertTrue(all(v for k, v in llm_arm["checks"].items() if k.startswith("R")))   # no regressions


if __name__ == "__main__":
    unittest.main()
