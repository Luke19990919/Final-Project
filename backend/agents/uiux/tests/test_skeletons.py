"""PM 12/20：使用者第二次說「POC 的介面測試時還是跟之前一樣，沒有客製化的效果」。
1. 每種 archetype 的首頁骨架不同（不是只換順序）：合約見 design/poc_skeletons/SPEC.md，實作在 skeleton.py
2. 風格個性 token：三個提案字體、圓角、陰影一眼看得出差別（styles.PERSONALITY_KEYS），理由要講樣子
驗收用 3 個不同點子的真 spec（data/*.db 存的模型輸出），只重跑 #2 規則、不呼叫模型（eval/rerun_specs.py）。
"""
import copy
import json
from itertools import combinations
from pathlib import Path

import pytest

from backend.agents.uiux import skeleton as sk
from backend.agents.uiux import styles
from backend.agents.uiux.eval.rerun_specs import rerun_spec

FX = Path(__file__).resolve().parent / "fixtures"
_load = lambda n: json.loads((FX / n).read_text())


def _real(spec: str, brief: str, idea: str) -> dict:
    return rerun_spec(_load(spec), {"idea": idea, "idea_brief": _load(brief), "project_id": "prj_test"})


@pytest.fixture(scope="module")
def voice():        # test8.db prj_e5b6691fd9 聲速記帳
    return _real("t8_v4_design_spec.json", "t8_brief.json", "我想要做一個語音記帳的 App，說一句話就能自動記下花費")


@pytest.fixture(scope="module")
def family():       # test8.db prj_63f96dddcc 全家記帳本
    return _real("t8_family_design_spec.json", "t8_family_brief.json", "我想要做一個可以管理全家人的會計軟體")


@pytest.fixture(scope="module")
def meds():         # test.db prj_fda46e421d 安心長者用藥寶
    return _real("fda_v9_design_spec.json", "fda_brief.json",
                 "我想要用語音輸入方式，可以把自己去醫院就診的藥單，或是健保卡的交易記錄，直接記錄在這個用程式裏面。這樣子就可以讓這個應用程式提醒我什麼時候要吃藥了")


def _home(sp: dict) -> list[dict]:
    return next(p for p in sp["pages"] if p["route"] == "/")["components"]


def _types(sp: dict) -> list[str]:
    return [c["type"] for c in _home(sp)]


# ---------------------------------------------------------------- 1. 個性 token
def test_three_general_presets_differ_at_a_glance():
    gen = [s["tokens"] for s in styles.STYLE_PRESETS]
    assert len(gen) == 3
    for a, b in combinations(gen, 2):
        diff = [k for k in styles.PERSONALITY_KEYS if a.get(k) != b.get(k)]
        assert len(diff) >= 4, diff
        for k in ("font_heading", "radius", "shadow"):                  # PM：字體、圓角、陰影要一眼看出來
            assert a[k] != b[k], k


def test_elder_presets_differ_too():
    eld = [s["tokens"] for s in styles.ELDER_PRESETS]
    for a, b in combinations(eld, 2):
        assert len([k for k in styles.PERSONALITY_KEYS if a.get(k) != b.get(k)]) >= 3


_COLOR_KEYS = ("primary", "primary_fg", "accent", "bg", "surface", "ink", "muted", "line", "danger", "success")


def test_general_presets_use_pendev_colours():
    """PM 12/20 第二輪：一般點子的三個提案也是 pen.dev 第 8 步 A／B／C 的顏色（跟長輩 3 套同色碼），字級 15～16px。"""
    from backend.agents.uiux.tests.test_elder_styles import _codegen_ok
    pair = {"warm": "elder_warm", "clean": "elder_clinic", "young": "elder_night"}        # A 暖橘、B 青綠、C 深色高對比
    for gid, eid in pair.items():
        g, e = styles.get_preset(gid)["tokens"], styles.get_preset(eid)["tokens"]
        assert {k: g[k] for k in _COLOR_KEYS} == {k: e[k] for k in _COLOR_KEYS}, gid
        assert 15 <= styles.body_px(g) <= 16 and 18 <= styles.body_px(e) <= 24
        assert all(_codegen_ok(k, v) for k, v in g.items()), gid
    assert [s["name"] for s in styles.STYLE_PRESETS] == ["清爽專業", "夜色活力", "暖陽生活"]
    assert styles.STYLE_IDS == ["clean", "young", "warm"]                                    # id 不變，前端、Dev B 不用改


def test_look_text_names_the_shape():
    assert styles.look(styles.get_preset("young")["tokens"]) == "圓體標題、膠囊按鈕、浮起的卡片、間距適中、主色實心頁首"
    assert "明體標題" in styles.look(styles.get_preset("warm")["tokens"])


def test_rationale_says_what_it_looks_like(family):
    for o in family["style_options"]:
        assert "樣子：" in o["rationale"], o["rationale"]


# ---------------------------------------------------------------- 2. 三個真點子 → 三種骨架
def test_real_specs_get_three_different_skeletons(voice, family, meds):
    arch = [sp["layout"]["archetype"] for sp in (voice, family, meds)]
    assert arch == ["chat_first", "dashboard", "calendar"]
    leads = [next(c["type"] for c in _home(sp) if c.get("lead")) for sp in (voice, family, meds)]
    assert leads == ["chat_home", "kpi", "list"]


def test_chat_first_is_a_full_chat_with_the_form_tucked_away(voice):
    home = _home(voice)
    assert _types(voice)[:2] == ["navbar", "chat_home"]
    chat = home[1]
    assert chat["full"] is True and chat["lead"] is True
    forms = [c for c in home if c["type"] == "form"]
    assert forms and all(f.get("placement") == "drawer" and f.get("drawer_label") for f in forms)
    recent = next(c for c in home if c["type"] in ("card_grid", "list"))
    assert recent["limit"] == 3 and recent["variant"] == "compact"
    assert _types(voice).index("card_grid") == 2                          # 最近紀錄緊接在對話下面


def test_dashboard_has_numbers_and_charts_from_the_data(family):
    home = _home(family)
    assert _types(family)[:3] == ["navbar", "kpi", "chart"]
    kpi = home[1]
    sums = [i for i in kpi["items"] if i["agg"] == "sum"]
    assert sums and sums[0]["field"] == "amount" and sums[0]["prefix"] == "NT$ "  # "500" 字串數字也當金額
    assert all(i["label"] for i in kpi["items"])                          # Dev B：label 一定要給
    charts = [c for c in home if c["type"] == "chart"]
    assert {c["kind"] for c in charts} == {"donut", "bar"} and all(c["title"] for c in charts)
    donut = next(c for c in charts if c["kind"] == "donut")
    assert donut["group_by"] == "category"
    bar = next(c for c in charts if c["kind"] == "bar")
    assert bar["group_by"] == "date"
    assert "hero" not in _types(family)                                   # 主角是數字，hero 拿掉
    nav_to = {n["to"] for n in family["nav"]}
    assert not [c for c in home if c["type"] == "button" and c.get("to") in nav_to]
    assert "section_title" not in _types(family)[-1:]                     # 不留空標題
    recent = next(c for c in home if c["type"] == "list")
    assert recent["limit"] == 5


def test_calendar_puts_the_month_grid_first(meds):
    home = _home(meds)
    assert meds["layout"]["nav"] == "bottom_tabs"
    grid = next(c for c in home if c.get("lead"))
    assert grid["type"] == "list" and grid["variant"] == "calendar" and grid["date_field"] == "date"
    t = _types(meds)
    assert t.index("filter") < t.index("list")                           # 篩選列在月曆上方
    assert "section_title" not in t[-1:]


def test_three_specs_pick_their_own_style(voice, family, meds):
    picks = [sp["chosen_style"]["id"] for sp in (voice, family, meds)]
    assert picks[0] == "clean" and picks[1] == "warm"
    assert "樣子：" in family["chosen_style"]["rationale"]


# ---------------------------------------------------------------- 3. 每種骨架（小例子）
def _mini(arch: str, home: list[dict], rows: list[dict], acs=(), nav=None):
    pages = [{"route": "/", "name": "首頁", "components": [{"type": "navbar"}] + home},
             {"route": "/add", "name": "新增頁", "components": [{"type": "navbar"}]}]
    data = {"items": {"rows": rows}}
    nav = nav if nav is not None else [{"label": "首頁", "to": "/"}, {"label": "新增", "to": "/add"}]
    notes = sk.apply(pages, data, nav, {"archetype": arch}, list(acs))
    return pages[0]["components"], notes


_FORM = {"type": "form", "collection": "items", "submit_label": "新增貼文",
         "fields": [{"name": "content", "label": "內容", "type": "textarea"}]}
_POSTS = [{"id": 1, "title": "今天的散步", "author": "小美", "content": "天氣很好", "created": "2027-01-02"},
          {"id": 2, "title": "新的咖啡店", "author": "阿明", "content": "拿鐵好喝", "created": "2027-01-03"}]


def test_feed_puts_avatar_posts_on_top_and_tucks_the_form():
    comps, _ = _mini("feed", [copy.deepcopy(_FORM), {"type": "card_grid", "collection": "items", "title_field": "title"}], _POSTS)
    assert [c["type"] for c in comps] == ["navbar", "card_grid", "form"]
    feed = comps[1]
    assert feed["variant"] == "feed" and feed["lead"] is True
    assert (feed["avatar_field"], feed["body_field"], feed["time_field"]) == ("author", "content", "created")
    assert comps[2]["placement"] == "drawer" and comps[2]["drawer_label"] == "＋ 新增貼文"


def test_form_the_ac_types_into_stays_inline():
    ac = ["在首頁的「內容」欄位輸入「好天氣」並按「新增貼文」後，列表出現「好天氣」"]
    comps, _ = _mini("feed", [copy.deepcopy(_FORM), {"type": "card_grid", "collection": "items"}], _POSTS, ac)
    assert "placement" not in next(c for c in comps if c["type"] == "form")


def test_spoken_ac_does_not_keep_the_form_inline():
    ac = ["用語音輸入「今天去散步」後，「內容」欄位自動填入「今天去散步」"]
    comps, _ = _mini("feed", [copy.deepcopy(_FORM), {"type": "card_grid", "collection": "items"}], _POSTS, ac)
    assert next(c for c in comps if c["type"] == "form")["placement"] == "drawer"


def test_map_list_puts_the_map_on_top():
    rows = [{"id": 1, "title": "大安公園", "district": "大安區"}, {"id": 2, "title": "青年公園", "district": "萬華區"}]
    comps, _ = _mini("map_list", [{"type": "card_grid", "collection": "items"}, {"type": "search"}], rows)
    assert [c["type"] for c in comps] == ["navbar", "search", "card_grid"]
    assert comps[2]["variant"] == "map" and comps[2]["place_field"] == "district"


def test_wizard_is_all_steps():
    comps, _ = _mini("wizard", [{"type": "hero", "title": "x"}, {"type": "list", "collection": "items"}, copy.deepcopy(_FORM)], _POSTS)
    assert comps[1]["type"] == "form" and comps[1]["variant"] == "stepped" and comps[1]["lead"] is True
    assert "placement" not in comps[1]


def test_catalog_with_a_list_is_untouched():
    home = [{"type": "hero", "title": "x"}, {"type": "card_grid", "collection": "items"}]
    comps, notes = _mini("catalog", copy.deepcopy(home), _POSTS)
    assert comps[1:] == home and notes == []


def test_catalog_without_a_list_gets_search_and_card_wall():
    pages = [{"route": "/", "name": "首頁", "components": [{"type": "navbar"}, {"type": "hero", "title": "x"}]},
             {"route": "/cards", "name": "卡片庫", "components": [{"type": "card_grid", "collection": "items", "variant": "list"}]}]
    sk.apply(pages, {"items": {"rows": _POSTS}}, [], {"archetype": "catalog"})
    assert [c["type"] for c in pages[0]["components"]] == ["navbar", "hero", "search", "card_grid"]
    assert "variant" not in pages[0]["components"][3]
    assert pages[1]["components"][0]["variant"] == "list"                 # 別頁的原件不動


def test_hero_quoted_by_an_ac_stays():
    ac = ["首頁顯示標語「每天一點點」"]
    comps, _ = _mini("dashboard", [{"type": "hero", "title": "每天一點點"}, {"type": "list", "collection": "items"}],
                     [{"id": 1, "title": "a", "amount": 10, "category": "甲"}, {"id": 2, "title": "b", "amount": 20, "category": "甲"},
                      {"id": 3, "title": "c", "amount": 5, "category": "乙"}], ac)
    assert "hero" in [c["type"] for c in comps]


def test_dashboard_income_expense_kpi():
    rows = [{"id": 1, "title": "午餐", "amount": 120, "flow": "支出", "category": "餐飲", "date": "2027-01-02"},
            {"id": 2, "title": "薪水", "amount": 35000, "flow": "收入", "category": "薪資", "date": "2027-01-03"},
            {"id": 3, "title": "捷運", "amount": 30, "flow": "支出", "category": "交通", "date": "2027-01-03"},
            {"id": 4, "title": "晚餐", "amount": 150, "flow": "支出", "category": "餐飲", "date": "2027-01-04"}]
    comps, _ = _mini("dashboard", [{"type": "list", "collection": "items"}], rows)
    kpi = comps[1]
    assert [i["label"] for i in kpi["items"]] == ["支出合計", "收入合計", "結餘", "筆數"]
    net = kpi["items"][2]
    assert (net["by"], net["plus"], net["minus"]) == ("flow", ["收入"], ["支出"])
    donut = next(c for c in comps if c["type"] == "chart" and c["kind"] == "donut")
    assert donut["where"] == {"flow": "支出"} and donut["group_by"] == "category"


@pytest.mark.parametrize("arch", ["chat_first", "dashboard", "feed", "calendar", "map_list", "wizard", "catalog"])
def test_apply_twice_changes_nothing(arch):
    home = [{"type": "chat_home", "fields": []}, {"type": "hero", "title": "x"}, copy.deepcopy(_FORM),
            {"type": "card_grid", "collection": "items"}, {"type": "button", "label": "前往新增", "to": "/add"}]
    pages = [{"route": "/", "name": "首頁", "components": [{"type": "navbar"}] + home},
             {"route": "/add", "name": "新增頁", "components": []}]
    nav = [{"label": "首頁", "to": "/"}, {"label": "新增", "to": "/add"}]
    sk.apply(pages, {"items": {"rows": _POSTS}}, nav, {"archetype": arch})
    once = copy.deepcopy(pages)
    sk.apply(pages, {"items": {"rows": _POSTS}}, nav, {"archetype": arch})
    assert pages == once


# ---------------------------------------------------------------- 4. 副標給使用者看，purpose 不上畫面（PM 12/20）
from backend.agents.uiux import agent  # noqa: E402


def test_subtitle_must_read_like_copy_not_a_dev_note():
    acs = ["在首頁點擊新增收支按鈕並輸入金額「1200」後，畫面上出現包含「1200」的會計記錄"]
    assert sk.subtitle_ok("這個月花了多少，一眼看清楚", acs)
    assert not sk.subtitle_ok("快速綜覽家庭收支概況並提供各功能快速入口，支援點擊新增收支1200", acs)
    assert not sk.subtitle_ok("展示目前長者的用藥與提醒紀錄總覽", acs)
    assert not sk.subtitle_ok("記一筆1200", acs)
    assert not sk.subtitle_ok("一" * (sk.SUBTITLE_MAX + 1), acs)


def test_bad_or_redundant_subtitles_are_dropped():
    pages = [{"route": "/a", "copy": {"subtitle": "提供各功能快速入口"}, "components": []},
             {"route": "/b", "copy": {"subtitle": "每天記一點"}, "components": [{"type": "hero", "title": "x"}]},
             {"route": "/c", "copy": {"subtitle": "每天記一點"}, "components": []}]
    sk.subtitles(pages, [])
    assert [p["copy"].get("subtitle") for p in pages] == [None, None, "每天記一點"]


def test_real_specs_show_no_purpose(voice, family, meds):
    for sp in (voice, family, meds):
        for pg in sp["pages"]:
            sub = (pg.get("copy") or {}).get("subtitle")
            assert sub is None or (sk.subtitle_ok(sub) and sub != pg.get("purpose")), (pg["route"], sub)
            assert pg.get("purpose")                                      # purpose 留在 spec 給 Dev 和驗收
    home = next(p for p in family["pages"] if p["route"] == "/")
    assert home["copy"]["subtitle"] == "輕鬆釐清每月家庭開銷，帳目清清楚楚"  # 拿掉的 hero 副標移上來


def test_test_values_do_not_leak_into_labels(family, meds):
    for sp, q in ((family, "1200"), (meds, "降血壓藥和維他命C")):
        fixed = [json.dumps(c, ensure_ascii=False) for p in sp["pages"] for c in p["components"]
                 if c["type"] in ("button", "hero", "text", "section_title")]
        assert not [t for t in fixed if q in t]
    manage = next(p for p in family["pages"] if p["route"] == "/manage")
    assert "新增收支" in [c.get("label") for c in manage["components"] if c["type"] == "button"]


def test_unbake_keeps_the_sentence():
    d = agent.LLMDesign.model_construct(nav=[], pages=[agent._Page.model_validate({"name": "語音", "route": "/v", "components": [
        {"type": "button", "label": "🎙️ 開始語音輸入 (說出：降血壓藥)", "to": "/x"},
        {"type": "text", "text": "說出藥品名稱（例：降血壓藥），系統會自動帶入。"},
        {"type": "button", "label": "降血壓藥", "to": "/y"}]})])
    agent._unbake(d, ["在語音頁輸入「降血壓藥」後，清單出現「降血壓藥」"])
    c = d.pages[0].components
    assert [c[0]["label"], c[1]["text"], c[2]["label"]] == ["🎙️ 開始語音輸入", "說出藥品名稱，系統會自動帶入。", "降血壓藥"]


def test_purpose_does_not_count_as_on_screen():
    d = agent.LLMDesign.model_construct(nav=[], app_name="x", data_model={}, pages=[agent._Page.model_validate(
        {"name": "首頁", "route": "/", "purpose": "支援新增收支1200", "components": [], "copy": {"subtitle": "每天記一點"}})])
    vis = agent._visible_texts(d)
    assert "每天記一點" in vis and not [t for t in vis if "1200" in t]
    assert any("purpose" in where for _, where in agent._hidden_texts(d))


# ---------------------------------------------------------------- 5. 風格名稱只能來自當下的 style_options（PM 12/20，整類）
@pytest.mark.parametrize("old", ["活潑年輕", "海洋藍調", "某某風"])
def test_model_style_talk_never_reaches_the_message(old):
    text = f"我設計了 5 個頁面。目標客群是學生，我建議用「{old}」風格。主流程是找書。"
    assert agent._drop_style_talk(text) == "我設計了 5 個頁面。主流程是找書。"


def test_rationale_sentences_with_unknown_style_names_are_dropped():
    opts = agent._style_options({"clean": "效率高。比「舊名字」風格更冷靜。", "young": "適合學生，比「暖陽生活」這套更有活力。",
                                 "warm": "有人情味。"}, "young")
    names = {o["name"] for o in opts}
    for o in opts:
        assert set(agent.style_names_in(o["rationale"])) <= names, o["rationale"]
    assert "比「舊名字」風格更冷靜" not in opts[0]["rationale"] and "效率高" in opts[0]["rationale"]
    assert "暖陽生活" in opts[1]["rationale"]                                  # 現在的名字照留


def test_design_message_names_only_current_styles(family):
    from backend.agents.uiux.tests.test_mock_chat import TEXTBOOK
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    names = {o["name"] for o in st["design_spec"]["style_options"]}
    msg = st["messages"][-1]["content"]
    assert agent.style_names_in(msg) and set(agent.style_names_in(msg)) <= names


def test_dashboard_kpi_says_what_the_number_is():
    """PM 12/21 健身：KPI 只寫「合計 850、平均 850」看不出是什麼 → 用表單欄位的名稱和單位。"""
    from backend.agents.uiux import skeleton as sk
    rows = [{"id": i, "food": f, "calories": c, "date": d} for i, (f, c, d) in
            enumerate([("雞胸肉", 165, "2027-01-02"), ("白飯", 280, "2027-01-02"), ("茶葉蛋", 75, "2027-01-03")], 1)]
    out = sk._kpi_chart("meals", rows, {"calories": "熱量（大卡）", "food": "食物名稱"})
    labels = [i["label"] for i in out[0]["items"]]
    assert labels[:2] == ["熱量合計（大卡）", "平均每筆熱量（大卡）"]
    assert any(c.get("title") == "每日熱量" for c in out if c["type"] == "chart")
