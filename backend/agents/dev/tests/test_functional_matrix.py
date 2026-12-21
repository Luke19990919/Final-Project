"""stress_matrix --functional: the steps it generates fill and submit every form; the evaluation reports a missing success text, a form step that failed, and a new value that is not listed;
the whole mode is exit 1 on a defect and 0 when clean."""
import re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "backend/agents/dev/tests"))
import stress_matrix as sm


def spec():
    s = sm.build_spec("catalog", "top", "clean", "extreme")
    return s


class Steps(unittest.TestCase):
    def test_every_form_is_filled_submitted_and_its_lists_are_visited(self):
        steps, checks = sm.functional_steps(spec())
        self.assertEqual(len(checks), 1)
        c = checks[0]
        self.assertTrue(c["success"]); self.assertTrue(c["value"]); self.assertGreaterEqual(len(c["lists"]), 1)
        acts = [s["action"] for s in steps]
        self.assertIn("select", acts); self.assertIn("fill", acts)                    # text + select fields both get a value
        self.assertEqual(steps[c["submit_at"] - 1]["action"], "click")                # the submit button is pressed, then we wait
        self.assertFalse([s for s in steps if "drawer=closed" in str(s.get("value"))])  # folded forms start open for automation, like the acceptance bot

    def test_wizard_forms_press_next_between_steps(self):
        steps, _ = sm.functional_steps(sm.build_spec("wizard", "top", "clean", "extreme"))
        self.assertTrue(any(s.get("selector") == "[data-testid=form-next]" for s in steps))


class Evaluate(unittest.TestCase):
    CHECK = [{"form": "/new:items", "submit_at": 3, "success": "完成", "success_at": 4, "value": "測試title0", "lists": [(7, "/list")]}]

    def res(self, bad=()):
        return [{"ok": i not in bad, "action": "x", "error": "boom" if i in bad else None} for i in range(8)]

    def test_clean(self):
        self.assertEqual(sm.evaluate_functional(self.CHECK, self.res())[0][0], [])

    def test_missing_success_text_new_row_and_failed_step_are_each_reported(self):
        self.assertEqual([d["type"] for d in sm.evaluate_functional(self.CHECK, self.res({4}))[0][0]], ["no_success_text"])
        self.assertEqual([d["type"] for d in sm.evaluate_functional(self.CHECK, self.res({7}))[0][0]], ["new_row_not_listed"])
        self.assertEqual([d["type"] for d in sm.evaluate_functional(self.CHECK, self.res({2}))[0][0]], ["form_step_failed"])

    def test_generated_checks_point_at_assert_steps(self):
        steps, checks = sm.functional_steps(spec())
        c = checks[0]
        self.assertEqual(steps[c["success_at"]], {"action": "assert_text", "value": c["success"]})
        for idx, _ in c["lists"]:
            self.assertEqual(steps[idx], {"action": "assert_text", "value": c["value"]})


class ExitCode(unittest.TestCase):
    def test_clean_combo_exits_0_with_the_total_line_and_a_bad_spec_exits_1(self):
        env = {**__import__("os").environ, "PYTHONPATH": f"{ROOT}:{ROOT / 'poc-runtime'}"}
        p = subprocess.run([sys.executable, str(sm.__file__), "--functional", "--combo", "catalog/top/clean", "--out", tempfile.mkdtemp()], capture_output=True, text=True, cwd=ROOT, env=env, timeout=240)
        m = re.search(r"總計：(\d+) 個組合、(\d+) 個檢視、(\d+) 筆缺陷", p.stdout)
        self.assertIsNotNone(m, p.stdout[-300:] + p.stderr[-300:]); self.assertEqual((m.group(3), p.returncode), ("0", 0))
        d = Path(tempfile.mkdtemp()); (d / "catalog__top__clean.design_spec.json").write_text('{"app_name":"壞","pages":[],"chosen_style":{}}', encoding="utf-8")
        q = subprocess.run([sys.executable, str(sm.__file__), "--functional", "--combo", "catalog/top/clean", "--specs", str(d), "--out", tempfile.mkdtemp()], capture_output=True, text=True, cwd=ROOT, env=env, timeout=240)
        m = re.search(r"總計：(\d+) 個組合、(\d+) 個檢視、(\d+) 筆缺陷", q.stdout)
        self.assertIsNotNone(m); self.assertGreater(int(m.group(3)), 0); self.assertEqual(q.returncode, 1)


if __name__ == "__main__":
    unittest.main()
