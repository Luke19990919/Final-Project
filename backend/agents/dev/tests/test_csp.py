"""CSP test: a POC that tries fetch('https://example.com') and an external image must be blocked.
Run: PYTHONPATH=. python3 -m unittest backend.agents.dev.tests.test_csp -v   (starts its own preview server on a free port)"""
import json, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, build_workspace, PreviewServer
from pocrt.screenshot import run_steps

SPEC = json.load(open(ROOT / "poc-runtime/fixtures/demo_design_spec.json", encoding="utf-8"))
PROBE = '''import React, { useEffect, useState } from 'react'
export default function Page0() {
  const [ext, setExt] = useState('PENDING'); const [own, setOwn] = useState('PENDING')
  useEffect(() => {
    fetch('https://example.com').then(() => setExt('EXT-ALLOWED')).catch(() => setExt('EXT-BLOCKED'))
    fetch('./index.html').then(() => setOwn('SELF-OK')).catch(() => setOwn('SELF-FAILED'))
  }, [])
  return <main><p>{ext}</p><p>{own}</p><img alt="x" src="https://example.com/x.png" /></main>
}
'''


class CSP(unittest.TestCase):
    def test_external_fetch_and_image_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = VersionStore(Path(tmp))
            b = agent.build_poc(SPEC, project_id="csp", store=store, serve=False)
            self.assertEqual(b["status"], "success")
            info = store.get("csp", "v1")
            store.write_file(info, "src/generated/pages/Page0.jsx", PROBE)
            self.assertTrue(build_workspace(info).ok)
            srv = PreviewServer(Path(tmp), port=0).start()
            try:
                r = run_steps(f"http://127.0.0.1:{srv.port}/preview/csp/v1/", [{"action": "wait", "value": "800"}], Path(tmp) / "shots")
            finally:
                srv.stop()
            text = r["steps"][-1]["visible_text"]
            self.assertIn("EXT-BLOCKED", text); self.assertNotIn("EXT-ALLOWED", text)
            self.assertIn("SELF-OK", text)                        # same-origin still works
            errs = " ".join(r["console_errors"])
            self.assertIn("Content Security Policy", errs)
            print("console:", r["console_errors"][:3])

    def test_normal_poc_has_no_csp_violation(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = VersionStore(Path(tmp))
            agent.build_poc(SPEC, project_id="ok", store=store, serve=False)
            srv = PreviewServer(Path(tmp), port=0).start()
            try:
                r = run_steps(f"http://127.0.0.1:{srv.port}/preview/ok/v1/", [{"action": "click", "selector": "text=開始找書"},
                              {"action": "assert_text", "value": "經濟學原理"}], Path(tmp) / "shots")
            finally:
                srv.stop()
            self.assertTrue(r["ok"], r); self.assertEqual(r["console_errors"], [])


if __name__ == "__main__":
    unittest.main()
