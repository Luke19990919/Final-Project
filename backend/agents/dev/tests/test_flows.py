"""End-to-end flow tests on the generalization fixtures: build, click through with the screenshot tool, and assert
the TEXT ON SCREEN (not just that steps passed). Run: PYTHONPATH=. python3 -m unittest backend.agents.dev.tests.test_flows -v
Uses its own preview server on a free port and a temp versions dir."""
import json, re, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent
from pocrt import VersionStore, PreviewServer
from pocrt.screenshot import run_steps

FIX = ROOT / "poc-runtime/fixtures"


def spec(n): return json.loads((FIX / f"{n}_design_spec.json").read_text(encoding="utf-8"))
def flat(t): return re.sub(r"\s+", " ", t or "")


class Flows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = VersionStore(Path(cls.tmp.name))
        cls.srv = PreviewServer(Path(cls.tmp.name), port=0).start()
        cls.builds = {}
        for n in ("petsitting", "coffee"):
            b = agent.build_poc(spec(n), project_id=n, store=cls.store, serve=False)
            assert b["status"] == "success", b["build_log"][-800:]
            # a build that "succeeded" only because a page was swapped for a stub is a codegen bug, not a pass
            assert not [x for x in b["known_limitations"] if "占位頁" in x or "還原" in x], b["known_limitations"]
            cls.builds[n] = b

    @classmethod
    def tearDownClass(cls):
        cls.srv.stop(); cls.tmp.cleanup()

    def go(self, n, steps):
        url = f"http://127.0.0.1:{self.srv.port}/preview/{n}/v1/"
        r = run_steps(url, steps, Path(self.tmp.name) / "shots" / n)
        by_note = {s["note"]: flat(s["visible_text"]) for s in r["steps"] if s["note"]}
        failed = [(s["index"], s["action"], s["error"]) for s in r["steps"] if not s["ok"]]
        self.assertEqual(failed, [], failed)
        self.assertEqual(r["console_errors"], [])
        return by_note

    # ------------------------------------------------------------------ petsitting
    def test_petsitting_context_images_row_actions(self):
        t = self.go("petsitting", [
            {"action": "click", "selector": "text=找保母"},
            {"action": "click", "selector": "[data-filter=pet] >> text=貓"},
            {"action": "click", "selector": "text=王奶奶"},
            {"action": "wait", "value": "100", "note": "sitter"},
            {"action": "click", "selector": "role=button[name=預約這位保母]"},
            {"action": "wait", "value": "100", "note": "form"},
            {"action": "fill", "selector": "input[name=pet_name]", "value": "咪咪"},
            {"action": "fill", "selector": "input[name=date]", "value": "2026-12-24"},
            {"action": "select", "selector": "select[name=pet]", "value": "貓"},
            {"action": "click", "selector": "role=button[name=送出預約]"},
            {"action": "wait", "value": "100", "note": "list"},
            {"action": "click", "selector": "role=button[name=取消預約]"},
            {"action": "wait", "value": "100", "note": "confirm"},
            {"action": "click", "selector": "role=button[name=確定]"},
            {"action": "wait", "value": "100", "note": "cancelled"},
        ])
        self.assertIn("🐈", t["sitter"]); self.assertIn("5.0", t["sitter"])           # picture + detail
        self.assertIn("保母：王奶奶", t["form"])                                       # context carried into the form
        self.assertIn("預約：王奶奶／咪咪", t["list"]); self.assertIn("待保母確認", t["list"])  # derived title + status
        self.assertNotIn("上架中", t["list"])
        self.assertIn("確定要取消這筆預約嗎？", t["confirm"])
        self.assertIn("已取消", t["cancelled"])

    def test_petsitting_form_without_ref_still_works_and_validates(self):
        t = self.go("petsitting", [
            {"action": "goto", "value": "#/book"},
            {"action": "click", "selector": "role=button[name=送出預約]"},
            {"action": "wait", "value": "100", "note": "errors"},
        ])
        self.assertIn("請填寫寵物名字", t["errors"]); self.assertNotIn("保母：", t["errors"])

    # ------------------------------------------------------------------ coffee
    def test_option_surcharge_adds_to_unit_price_subtotal_and_total(self):
        """Choice text "大杯 (+10元)" adds 10 to the unit price: cart line, subtotal and total all reflect it; merging keys on options."""
        t = self.go("coffee", [
            {"action": "wait", "value": "100"},
            {"action": "goto", "value": "#/drink/2"},                       # 拿鐵 $75
            {"action": "select", "selector": "select[name=size]", "value": "大杯 (+10元)"},
            {"action": "click", "selector": "role=button[name=增加數量]"},   # qty 2
            {"action": "click", "selector": "role=button[name=加入購物車]"},
            {"action": "wait", "value": "100", "note": "large"},
            {"action": "goto", "value": "#/drink/2"},                       # default 中杯: separate line, no surcharge
            {"action": "click", "selector": "role=button[name=加入購物車]"},
            {"action": "wait", "value": "100", "note": "both"},
        ])
        self.assertIn("大杯 (+10元)", t["large"]); self.assertIn("$170", t["large"])      # (75+10) x 2
        self.assertIn("總計 $170", t["large"])
        self.assertIn("$75", t["both"]); self.assertIn("總計 $245", t["both"])             # + one plain 中杯

    def test_surcharge_parser_forms(self):
        import re
        ui = (Path(__file__).resolve().parents[4] / "poc-runtime/template/src/lib/ui.jsx").read_text(encoding="utf-8")
        self.assertIn("export const surcharge", ui)
        out = subprocess.run(["node", "-e", "const src=process.argv[1];const m=src.match(/export const surcharge = (.*)\\n/);const f=eval(m[1]);"
                              "console.log(JSON.stringify([f('大杯 (+10元)'),f('加珍珠（+10）'),f('珍珠 (+ 5.5 元)'),f('正常冰'),f('買二送一(+0元)'),f(null),f('(+10元)(+5元)')]))", ui],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(out.stdout), [10, 10, 5.5, 0, 0, 0, 15], out.stderr)

    def test_coffee_options_cart_checkout_and_points(self):
        t = self.go("coffee", [
            {"action": "wait", "value": "100", "note": "menu"},
            {"action": "click", "selector": "text=拿鐵"},
            {"action": "assert_count", "selector": "select[name=ice]", "value": "1", "note": "latte-ice"},
            {"action": "assert_count", "selector": "select[name=sugar]", "value": "1"},
            {"action": "select", "selector": "select[name=ice]", "value": "少冰"},
            {"action": "select", "selector": "select[name=sugar]", "value": "半糖"},
            {"action": "click", "selector": "role=button[name=增加數量]"},
            {"action": "click", "selector": "role=button[name=增加數量]"},
            {"action": "click", "selector": "role=button[name=加入購物車]"},
            {"action": "wait", "value": "100", "note": "cart1"},
            {"action": "goto", "value": "#/drink/2"},                       # same item + same options -> merges
            {"action": "select", "selector": "select[name=ice]", "value": "少冰"},
            {"action": "select", "selector": "select[name=sugar]", "value": "半糖"},
            {"action": "click", "selector": "role=button[name=加入購物車]"},
            {"action": "wait", "value": "100", "note": "cart2"},
            {"action": "goto", "value": "#/drink/5"},
            {"action": "assert_count", "selector": "select[name=ice]", "value": "0", "note": "pastry"},   # 可頌: no ice/sugar
            {"action": "assert_count", "selector": "select[name=sugar]", "value": "0"},
            {"action": "click", "selector": "role=button[name=加入購物車]"},
            {"action": "wait", "value": "100", "note": "cart3"},
            {"action": "click", "selector": "role=button[name=移除]@0"},
            {"action": "wait", "value": "100", "note": "cart4"},
            {"action": "click", "selector": "role=button[name=送出訂單]"},
            {"action": "wait", "value": "100", "note": "nopickup"},
            {"action": "select", "selector": "select[name=pickup]", "value": "08:30"},
            {"action": "click", "selector": "role=button[name=送出訂單]"},
            {"action": "wait", "value": "100", "note": "orders"},
            {"action": "goto", "value": "#/cart"},
            {"action": "wait", "value": "100", "note": "emptycart"},
            {"action": "goto", "value": "#/card"},
            {"action": "click", "selector": "role=button[name=兌換]@1"},      # 免費美式 cost 10 > 7 points
            {"action": "click", "selector": "role=button[name=確定]"},
            {"action": "wait", "value": "100", "note": "short"},
            {"action": "click", "selector": "role=button[name=兌換]@0"},      # 免費可頌 cost 6
            {"action": "click", "selector": "role=button[name=確定]"},
            {"action": "wait", "value": "100", "note": "redeemed"},
        ])
        self.assertIn("🥐", t["menu"]); self.assertIn("☕", t["menu"])                      # card images
        self.assertIn("數量", t["latte-ice"]); self.assertIn("數量", t["pastry"])           # quantity stays for every item
        self.assertNotIn("冰量", t["pastry"]); self.assertNotIn("甜度", t["pastry"])    # (and no static ice field either)
        self.assertIn("少冰／半糖", t["cart1"]); self.assertIn("$225", t["cart1"])           # 75 x 3
        self.assertIn("總計 $225", t["cart1"])
        self.assertRegex(t["cart1"], r"購物車 ?3")                                          # nav badge = 3 items
        self.assertIn("總計 $300", t["cart2"]); self.assertEqual(t["cart2"].count("拿鐵"), 1)  # merged into one row, qty 4
        self.assertIn("總計 $360", t["cart3"])                                              # + croissant 60
        self.assertIn("總計 $60", t["cart4"]); self.assertNotIn("拿鐵", t["cart4"])          # removed the first row
        self.assertIn("請選擇取餐時間", t["nopickup"])
        self.assertIn("可頌×1 可頌×1 狀態 製作中", t["orders"])   # croissant has no options text
        self.assertIn("製作中", t["orders"]); self.assertIn("08:30", t["orders"])
        self.assertIn("$60", t["orders"]); self.assertIn("訂單已送出", t["orders"])
        self.assertIn("購物車是空的", t["emptycart"]); self.assertNotRegex(t["emptycart"], r"購物車 ?\d")  # cleared, badge gone
        self.assertIn("點數不足", t["short"]); self.assertRegex(t["short"], r"點數 7\b")
        self.assertIn("兌換成功", t["redeemed"]); self.assertRegex(t["redeemed"], r"點數 1\b")

    # ------------------------------------------------------------------ screenshot tool: V1 / V9 extensions
    def shoot(self, n, steps):
        url = f"http://127.0.0.1:{self.srv.port}/preview/{n}/v1/"
        return run_steps(url, steps, Path(self.tmp.name) / "shots" / n)

    def test_no_horizontal_overflow_on_mobile(self):
        routes = {"petsitting": ["#/", "#/search", "#/sitter/1", "#/book?ref=1", "#/my-bookings"],
                  "coffee": ["#/", "#/drink/2", "#/cart", "#/orders", "#/card"]}
        for n, rs in routes.items():
            r = self.shoot(n, [{"action": "goto", "value": "", "viewport": [375, 812]}] + [{"action": "goto", "value": x, "note": x} for x in rs])
            for s in r["steps"]:
                self.assertEqual(s["viewport"], [375, 812])                       # viewport persists after being set
                self.assertLessEqual(s["scroll_width"], s["client_width"], f"{n} {s['note']} overflows on mobile")

    def test_scroll_width_detects_overflow(self):                                 # positive control for the check above
        from pocrt import build_workspace
        b = agent.build_poc(spec("coffee"), project_id="wide", store=self.store, serve=False)
        info = self.store.get("wide", b["version"])
        page = (Path(b["source_path"]) / "src/generated/pages/Page0.jsx").read_text(encoding="utf-8")
        self.store.write_file(info, "src/generated/pages/Page0.jsx", page.replace("</Page>", '<div style={{ width: 900, height: 10 }} /></Page>'))
        self.assertTrue(build_workspace(info).ok)
        r = run_steps(f"http://127.0.0.1:{self.srv.port}/preview/wide/v1/", [{"action": "goto", "value": "", "viewport": [375, 812]}], Path(self.tmp.name) / "shots" / "wide")
        s = r["steps"][-1]
        self.assertGreater(s["scroll_width"], s["client_width"])

    def test_assert_visible_count_and_boxes(self):
        r = self.shoot("coffee", [
            {"action": "assert_visible", "selector": "testid=home-hero-1", "note": "hero"},
            {"action": "assert_visible", "selector": "testid=home-card_grid-3", "note": "grid"},
            {"action": "assert_count", "selector": "[data-testid=card]", "value": "5", "note": "exact"},
            {"action": "assert_count", "selector": "[data-testid=card]", "value": ">=3", "note": "atleast"},
            {"action": "assert_count", "selector": "[data-testid=card]", "value": "3", "note": "wrong"},
            {"action": "assert_visible", "selector": "testid=no-such-thing", "note": "missing"},
            {"action": "assert_count", "selector": "[data-testid=no-such-thing]", "value": "0", "note": "zero"},
        ])
        by = {s["note"]: s for s in r["steps"] if s["note"]}
        self.assertTrue(by["hero"]["ok"] and by["grid"]["ok"])
        self.assertLess(by["hero"]["boxes"][0]["y"], by["grid"]["boxes"][0]["y"])  # order check via document y
        self.assertTrue(by["exact"]["ok"] and by["exact"]["count"] == 5 and len(by["exact"]["boxes"]) == 5)
        self.assertTrue(by["atleast"]["ok"])
        self.assertFalse(by["wrong"]["ok"]); self.assertEqual(by["wrong"]["count"], 5)       # count reported even on failure
        self.assertIn("not visible", by["missing"]["error"]); self.assertFalse(by["missing"]["ok"])
        self.assertTrue(by["zero"]["ok"]); self.assertEqual(by["zero"]["count"], 0)
        self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
