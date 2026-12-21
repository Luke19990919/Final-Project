"""PM 12/21「永遠不崩潰」：#2 的檢查／後處理在型別錯誤、缺鍵的 spec 上都不能丟例外。
做法是在入口整形（shape.py，類別碼 A0），不是每一行各自防；變異產生器在 eval/fuzz.py（命令列可跑更多次找位置）。
"""
import copy

import pytest

from backend.agents.uiux import invariants, lookup_rules, shape
from backend.agents.uiux.eval import fuzz

N = 600                                                       # PM：至少 500 個變異


@pytest.fixture(scope="module")
def bases():
    return fuzz.bases()


def test_fuzz_never_crashes():
    res = fuzz.run(N)
    assert res["mutations"] >= 500 and res["calls"] >= 7 * N
    assert res["crashes"] == [], res["crashes"][:5]


def test_shape_changes_nothing_on_valid_specs():
    """用沒整形過的合法 spec 證明（12/21 抓到：kpi 項目的 tone 是字串，曾被當成「不是物件」拿掉）。"""
    specs = fuzz.raw_bases()
    assert len(specs) >= 85 + 15                              # 合成基底＋84 份＋存下來的真實 spec 原檔（18 份）
    for sp in specs:
        before = copy.deepcopy(sp)
        assert shape.spec(sp) == [] and sp == before, (sp.get("app_name"), shape.spec(copy.deepcopy(before))[:3])


@pytest.mark.parametrize("name,mut", [
    ("pages 是 None", lambda s: s.__setitem__("pages", None)),
    ("元件缺 type", lambda s: s["pages"][0]["components"].append({"label": "沒有 type"})),
    ("fields 是字串", lambda s: next(c for p in s["pages"] for c in p["components"] if c["type"] == "form").__setitem__("fields", "姓名,電話")),
    ("collections 是 list", lambda s: s.__setitem__("data_model", list(s["data_model"].values()))),
    ("數字欄是字串", lambda s: [r.__setitem__("amount", "一百") for r in s["data_model"]["records"]["rows"]]),
    ("rows 是 dict", lambda s: s["data_model"]["records"].__setitem__("rows", {"a": 1})),
    ("nav 是字串", lambda s: s.__setitem__("nav", "首頁")),
])
def test_pm_examples_are_reported_not_raised(bases, name, mut):
    sp = copy.deepcopy(bases[0][0])
    mut(sp)
    check = invariants.run(copy.deepcopy(sp), ["在首頁按「查詢」"], fix=False, strict=True)       # strict：規則本身出錯就會丟
    fixed = invariants.run(sp, ["在首頁按「查詢」"], fix=True, strict=True)
    assert isinstance(check["left"], list) and isinstance(fixed["left"], list)
    if name not in ("數字欄是字串",):                       # 數字欄是字串是合法的值（交給 A5 混型別檢查），不是結構錯
        assert any(x["code"] == "A0" for x in check["left"]) and any(f[0] == "A0" for f in fixed["fixed"])
    assert lookup_rules.apply(*fuzz._ns(sp), "AI 自動查出食物的熱量和蛋白質", ["x"]) is not None


@pytest.mark.parametrize("junk", fuzz.JUNK)
def test_state_helpers_take_any_input(junk):
    from backend.agents.uiux import agent
    for st in (junk, {"idea": junk, "idea_brief": junk}, {"idea_brief": {"target_users": junk, "must_have": junk, "pain_points": junk}}):
        assert isinstance(agent.known_limitations(st), list)
        assert isinstance(agent.elder_reason(st), str)
        assert isinstance(agent.style_trigger(st), str)
    assert isinstance(agent.style_names_in(junk), list)
