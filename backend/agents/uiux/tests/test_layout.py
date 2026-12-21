"""design_spec.layout：依點子挑版面原型、導覽、元件變體（使用者回饋 12/20 第 2 點；值清單＝Dev B 12/20 承諾值）。

驗收（PM）：3 個不同點子產出的 spec，版面原型要不同，理由要寫得出來（引用點子原文）。
"""
import copy

import pytest

from backend.agents.uiux import agent, layout

from .test_mock_chat import ELDER_CHAT, TEXTBOOK, TYPED_CHAT, _brief

BUDGET = _brief("做一個幫大學生記帳、看每月花費的 App", ["大學生"], ["每日記帳", "月花費報表", "預算提醒"], [], [])
TOILET = _brief("幫輪椅族找附近無障礙廁所", ["輪椅使用者"], ["附近無障礙廁所地圖", "廁所評價"], [], [])
SIGNUP = _brief("社區大學課程線上報名", ["社區居民"], ["課程報名", "報名進度查詢"], [], [])
SHARE = _brief("讓新手爸媽分享育兒心得的社群", ["新手爸媽"], ["發文分享育兒心得", "留言討論"], [], [])
MEDS = _brief("提醒長輩每天準時吃藥", ["家中長輩"], ["服藥時間提醒", "用藥紀錄"], [], [])
SHOP = _brief("小吃店老闆管理每日營收與庫存", ["小吃店老闆"], ["每日營收紀錄", "庫存管理", "進貨提醒", "員工排班"], [], [])

CASES = [  # (點子, archetype, nav, 理由裡一定要引用的原文)
    (TEXTBOOK, "catalog", "top", "刊登書籍"),
    (ELDER_CHAT, "chat_first", "top", "AI 語音陪伴對話"),
    (TYPED_CHAT, "chat_first", "top", "AI 聊天抒壓"),
    (BUDGET, "dashboard", "bottom_tabs", "每日記帳"),
    (TOILET, "map_list", "bottom_tabs", "附近無障礙廁所地圖"),
    (SIGNUP, "wizard", "top", "課程報名"),
    (SHARE, "feed", "bottom_tabs", "發文分享育兒心得"),
    (MEDS, "calendar", "bottom_tabs", "服藥時間提醒"),
    (SHOP, "dashboard", "sidebar", "每日營收紀錄"),
]


@pytest.fixture
def mock(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)


def _design(state: dict) -> dict:
    st = copy.deepcopy(state)
    st["task"] = "design"
    agent.run(st)
    return st


def _supported(lay: dict) -> bool:
    return (lay["archetype"] in layout.ARCHETYPES and lay["nav"] in layout.NAVS
            and all(v in layout.VARIANTS.get(t, ()) for t, v in lay["variants"].items()))


@pytest.mark.parametrize("state,archetype,nav,quote", CASES)
def test_layout_follows_the_idea(mock, state, archetype, nav, quote):
    st = _design(state)
    lay = st["design_spec"]["layout"]                       # schema 有 DesignSpec.layout：conform 有留下
    assert (lay["archetype"], lay["nav"]) == (archetype, nav), lay["why"]
    assert _supported(lay)
    assert lay["why"].startswith(f"版面用「{layout.NAME[archetype]}」") and f"「{quote}」" in lay["why"]
    assert f"導覽用「{layout.NAV_NAME[nav]}」" in lay["why"]
    assert "\n" + lay["why"] + "\n" in st["messages"][-1]["content"]      # 設計訊息告訴使用者版面和理由


def test_three_ideas_three_layouts(mock):
    """PM 驗收：3 個不同點子 → 3 種不同版面，理由各自引用點子原文。"""
    lays = [_design(s)["design_spec"]["layout"] for s in (TEXTBOOK, BUDGET, ELDER_CHAT)]
    assert len({x["archetype"] for x in lays}) == 3
    assert len({x["why"] for x in lays}) == 3


def test_variants_only_for_components_on_pages_and_elder_not_compact():
    pages = [{"route": "/", "components": [{"type": "navbar"}, {"type": "card_grid"}, {"type": "list"}]}]
    nav = [{"label": "a", "to": "/"}, {"label": "b", "to": "/b"}, {"label": "c", "to": "/c"}]
    parts = {"main_feature": ["每日記帳"]}
    young = layout.pick(parts, pages, nav)
    assert young["variants"] == {"card_grid": "compact", "list": "compact"}              # 沒有 hero 就不寫 hero
    old = layout.pick(parts, pages, nav, elder="獨居長輩")
    assert old["variants"] == {"card_grid": "list", "list": "plain"} and old["nav"] == "bottom_tabs"
    assert "「獨居長輩」不用找選單" in old["why"]


def test_runner_up_is_explained_when_close():
    lay = layout.pick({"main_feature": ["每日運動紀錄與趨勢"], "feature": ["分享運動心得"]}, [], [])
    assert lay["archetype"] == "dashboard"
    assert "也考慮過「動態牆」（功能「分享運動心得」），但這個點子主要是看數字和進度，所以以儀表板為主。" in lay["why"]


def test_no_clue_falls_back_to_catalog():
    lay = layout.pick({"idea": ["一個好用的工具"]}, [], [])
    assert lay["archetype"] == "catalog" and lay["why"].startswith("點子沒有特別指向哪種版面")


def test_user_feedback_outweighs_the_brief():
    st = copy.deepcopy(BUDGET)
    st["feedback_for"] = {"user_note": "希望改成地圖，看附近哪裡有便宜的店家", "issues": []}
    lay = agent.pick_layout(st, [], [{"label": "a", "to": "/"}, {"label": "b", "to": "/b"}])
    assert lay["archetype"] == "map_list" and "你說「希望改成地圖" in lay["why"]
    assert "也考慮過「儀表板」（功能「每日記帳」），但你說要改成這樣，所以以地圖清單為主。" in lay["why"]


@pytest.mark.parametrize("note", ["不要用聊天的，太慢", "別做成地圖", "不用行事曆"])
def test_negated_asks_do_not_count(note):
    lay = layout.pick({"feedback": [note], "main_feature": ["每日記帳"]}, [], [])
    assert lay["archetype"] == "dashboard", lay["why"]


def test_chat_home_counts_as_chat_first():
    pages = [{"route": "/", "components": [{"type": "navbar"}, {"type": "ai_result", "mode": "chat"}]}]
    lay = agent.pick_layout(copy.deepcopy(BUDGET), pages, [{"label": "a", "to": "/"}])
    assert lay["archetype"] == "chat_first" and lay["nav"] == "none"
    assert lay["why"].startswith("版面用「對話優先」：設計裡首頁放了 AI 對話，") and "只有對話這一頁" in lay["why"]
    assert "也考慮過「儀表板」（功能「每日記帳」），但首頁就是跟 AI 對話，所以以對話優先為主。" in lay["why"]


def test_calendar_uses_month_grid_only_when_data_has_dates():
    pages = [{"route": "/", "components": [{"type": "navbar"}, {"type": "list"}]}]
    nav = [{"label": "a", "to": "/"}, {"label": "b", "to": "/b"}]
    st = copy.deepcopy(MEDS)
    daily = agent.pick_layout(st, pages, nav, {"meds": {"rows": [{"id": 1, "time": "08:00", "drug": "降血壓藥"}]}})
    dated = agent.pick_layout(st, pages, nav, {"visits": {"rows": [{"id": 1, "date": "2027-01-15", "title": "回診"}]}})
    assert (daily["archetype"], daily["variants"]["list"]) == ("calendar", "timeline")     # 每天 08:00：時間軸
    assert (dated["archetype"], dated["variants"]["list"]) == ("calendar", "calendar")     # 有日期：月曆格（Dev B 12/20）
    assert _supported(dated)
