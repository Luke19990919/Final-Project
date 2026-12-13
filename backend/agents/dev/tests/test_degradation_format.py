"""Contract with #1 acceptance (research/acceptance.py): when a page is degraded to a stub, known_limitations must
contain text matching this regex, so every AC mapped to that page's feature is judged fail/owner=dev.
Run: PYTHONPATH=. python3 -m unittest backend.agents.dev.tests.test_degradation_format -v"""
import json, re, tempfile, unittest
from pathlib import Path

from backend.agents.dev import agent, codegen, llm

ROOT = Path(__file__).resolve().parents[4]
# Same pattern #1 uses (keep in sync with backend/agents/research/acceptance.py)
DEGRADED = re.compile(r"占位頁[^「]*頁面「([^」]+)」[^）)]*功能降級")


class DegradationFormat(unittest.TestCase):
    def test_stub_fallback_note_matches_acceptance_regex(self):
        from pocrt import VersionStore
        spec = json.loads((ROOT / "poc-runtime/fixtures/demo_design_spec.json").read_text(encoding="utf-8"))
        orig = codegen.gen_page

        def broken(i, page, spec_, warnings, gaps=None):
            name, path, src = orig(i, page, spec_, warnings, gaps)
            return (name, path, src + "\nthis is not valid jsx {{{") if i == 2 else (name, path, src)

        codegen.gen_page = broken
        try:
            with tempfile.TemporaryDirectory() as tmp:
                b = agent.build_poc(spec, project_id="deg", store=VersionStore(Path(tmp)), serve=False)
        finally:
            codegen.gen_page = orig
        self.assertEqual(b["status"], "success")                      # degraded, but still built
        hits = [m.group(1) for n in b["known_limitations"] if (m := DEGRADED.search(n))]
        self.assertEqual(hits, [spec["pages"][2]["name"]])            # page name is captured exactly


if __name__ == "__main__":
    unittest.main()
