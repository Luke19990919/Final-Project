"""ai_lookup into a number field: one distinct number is filled (「約 1,165 大卡」→1165); several are listed as candidates to click (nothing auto-picked); none -> left empty and says so; text fields get the full text. Original text + source always shown."""
import sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

TOK = {"primary": "#0E7D7F", "primary_fg": "#ffffff", "accent": "#F59E0B", "bg": "#F3F8F9", "surface": "#ffffff", "ink": "#12303a", "muted": "#5b7280", "line": "#cfe0e4", "danger": "#b91c1c", "success": "#15803d", "radius": "14px"}
S = [{"url": "https://example.org/a", "title": "來源", "retrieved_at": "2026-12-20"}]
DATA = {"status": "ok", "searched_at": "2026-12-20", "disclaimer": "僅供參考", "note": "", "not_found": [], "items": [
    {"plan_id": "p1", "subject": "雞胸肉", "aliases": [], "topics": {"calories": {"found": True, "text": "約 1,165 大卡（每 100 克）", "sources": S}, "protein": {"found": True, "text": "每 100 克約 150–165 大卡", "sources": S}, "fat": {"found": True, "text": "脂肪含量不一定", "sources": S},
                                                                 "note": {"found": True, "text": "高蛋白 31.5 克", "sources": S}}}]}
SPEC = {"app_name": "測試", "chosen_style": {"tokens": TOK}, "lookup_plan": [{"id": "p1", "domain": "x", "subjects": ["雞胸肉"], "topics": [{"key": "calories", "label": "熱量"}, {"key": "protein", "label": "蛋白質"}, {"key": "fat", "label": "脂肪"}, {"key": "note", "label": "備註"}]}],
        "pages": [{"name": "新增", "route": "/", "purpose": "p", "maps_to_feature": "f", "components": [{"type": "navbar"}, {"type": "ai_lookup", "plan_id": "p1", "name_field": "food"},
                  {"type": "form", "collection": "meals", "submit_label": "存", "success_message": "ok", "fields": [
                      {"name": "food", "label": "食物", "type": "text", "required": True}, {"name": "calories", "label": "熱量", "type": "number"},
                      {"name": "protein", "label": "蛋白質", "type": "number"}, {"name": "fat", "label": "脂肪", "type": "number"}, {"name": "note", "label": "備註", "type": "text"}]}]}]}


class NumbersIn(unittest.TestCase):
    CASES = [("約 1,165 大卡（每 100 克）", ["1165"], "每 100 克"), ("每 100 克約 150–165 大卡", ["150", "165"], "每 100 克"), ("150~165 大卡", ["150", "165"], ""), ("每 1 份 80 大卡", ["80"], "每 1 份"),
             ("80 大卡/100g", ["80"], "每 100 g"), ("80 kcal per 100g", ["80"], "每 100 g"), ("2024年更新，約 90 大卡", ["90"], ""), ("2024/12/20 查詢：約 90 大卡", ["90"], ""),
             ("12/20 起 30 元", ["30"], ""), ("電話 02-2345-6789，約 90 大卡", ["90"], ""), ("165 或 165 大卡", ["165"], ""), ("0912-345-678 約 90 大卡", ["90"], ""), ("約 150 160 170 大卡", ["150", "160", "170"], ""), ("150-165 大卡", ["150", "165"], ""), ("沒有數字", [], "")]

    def test_rules(self):
        import json, subprocess
        js = "import {numbersIn} from './poc-runtime/template/src/lib/lookupnum.js';const c=JSON.parse(process.argv[1]);console.log(JSON.stringify(c.map(x=>{const r=numbersIn(x[0]);return [r.values.map(v=>v.n),r.basis]})))"
        p = subprocess.run(["node", "--input-type=module", "-e", js, json.dumps(self.CASES)], capture_output=True, text=True, cwd=ROOT, timeout=30)
        self.assertEqual(p.returncode, 0, p.stderr[-300:])
        for (text, vals, basis), (got_v, got_b) in zip(self.CASES, json.loads(p.stdout)):
            self.assertEqual((got_v, got_b), (vals, basis), text)


class NumberFields(unittest.TestCase):
    def test_number_fields_get_the_first_number(self):
        with tempfile.TemporaryDirectory() as d:
            store = VersionStore(Path(d)); srv = PreviewServer(Path(d), port=0).start()
            try:
                self.assertEqual(agent.build_poc(SPEC, project_id="n", store=store, serve=False, lookup_data=DATA)["status"], "success")
                r = run_steps(f"http://127.0.0.1:{srv.port}/preview/n/v1/", [{"action": "goto", "value": "#/"}, {"action": "fill", "selector": "form input[name=food]", "value": "雞胸肉"},
                              {"action": "click", "selector": "[data-testid=ai-lookup-btn]"},
                              {"action": "assert_value", "selector": "form input[name=calories]", "value": "1165"},
                              {"action": "assert_value", "selector": "form input[name=protein]", "value": ""},       # two numbers: nothing auto-picked
                              {"action": "assert_count", "selector": "[data-testid=ai-lookup-cand]", "value": "2"},
                              {"action": "click", "selector": "[data-testid=ai-lookup-cand] >> nth=1"},
                              {"action": "assert_value", "selector": "form input[name=protein]", "value": "165"},
                              {"action": "assert_value", "selector": "form input[name=fat]", "value": ""},
                              {"action": "assert_count", "selector": "[data-testid=ai-lookup-nonum]", "value": "1"},
                              {"action": "assert_value", "selector": "form input[name=note]", "value": "高蛋白 31.5 克"}], Path(d) / "o", step_timeout_ms=5000)
                self.assertEqual([(s["action"], s["error"]) for s in r["steps"] if not s["ok"]], [])
                t = r["steps"][-1]["visible_text"]
                self.assertIn("每 100 克約 150–165 大卡", t); self.assertIn("已填入 1165（每 100 克）", t); self.assertIn("查到的資料沒有數字", t); self.assertIn("出處", t)        # original text and source stay visible in every case
            finally:
                srv.stop()


if __name__ == "__main__":
    unittest.main()
