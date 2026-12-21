"""stress_matrix must always print 「總計：N 個組合、M 個檢視、K 筆缺陷」 and exit 1 when K>0 (0 otherwise), so it can be an automatic check."""
import json, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
TOOL = ROOT / "backend/agents/dev/tests/stress_matrix.py"
TOTAL = re.compile(r"總計：(\d+) 個組合、(\d+) 個檢視、(\d+) 筆缺陷")


def run(*args):
    return subprocess.run([sys.executable, str(TOOL), *args], capture_output=True, text=True, cwd=ROOT, env={**__import__("os").environ, "PYTHONPATH": str(ROOT)}, timeout=300)


class ExitCode(unittest.TestCase):
    def test_defective_combo_prints_k_gt_0_and_exits_1(self):
        with tempfile.TemporaryDirectory() as d:
            specs = Path(d) / "specs"; specs.mkdir()
            (specs / "catalog__top__clean.design_spec.json").write_text(json.dumps({"app_name": "壞的", "pages": [], "chosen_style": {}}), encoding="utf-8")   # the generator refuses it -> build_failed defect
            p = run("--combo", "catalog/top/clean", "--specs", str(specs), "--out", str(Path(d) / "out"))
        m = TOTAL.search(p.stdout)
        self.assertIsNotNone(m, p.stdout[-400:] + p.stderr[-400:])
        self.assertGreater(int(m.group(3)), 0)
        self.assertEqual(p.returncode, 1)

    def test_summary_logic_is_the_one_in_main(self):
        src = TOOL.read_text(encoding="utf-8")
        self.assertIn("sys.exit(1 if n_def else 0)", src)


if __name__ == "__main__":
    unittest.main()
