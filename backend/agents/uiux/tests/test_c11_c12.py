"""PM 12/23：
C11「操作的結果不貼成固定字」：真模型跑出來的 POC 在「依驗收修正」時，把驗收要找的字做成首頁的 text 元件（「晚餐吃大餐花了八百元」
「已超過餐飲預算」一串零散的句子）、把「已超過預算」寫在設定頁的說明裡＝作弊。系統自己的補救（_ac_coverage_fix「加文字」）也這樣做。
類別：條件「操作之後」才該出現的字、條件要使用者自己輸入／說／改成的值，出現在畫面一打開就印著的固定字（text／section_title／hero）。
C12「設定值存得進去、全站讀得到」：設定頁「改預算後儲存」沒生效（claude1 AC-6、AC-7）。
fixtures/c11_pasted_real.json：b1222 批次兩個失敗專案的真規格（v2 第一次設計、v4 修正兩次後）＋驗收條件（唯讀抽出）。
"""
import copy
import inspect
import json
import re
from pathlib import Path

import pytest

from backend.agents.uiux import agent, invariants as inv, plain
from backend.agents.uiux.prompts import SYSTEM, revise_messages
from backend.agents.uiux.tests.test_ac_coverage import _design

FX = json.loads((Path(__file__).resolve().parent / "fixtures" / "c11_pasted_real.json").read_text())
IDEA_WORDS = ("帳", "餐", "預算", "咖啡", "藥", "薪水", "高鐵", "晚餐", "午餐")
VOICE5, CLAUDE1 = "prj_df6c6bec73", "prj_31867994e3"


def _real(pid, v):
    x = FX[f"{pid}_v{v}"]
    return copy.deepcopy(x["spec"]), list(x["acs"].values()), x["acs"]


def _statics(spec):
    return [(pg["route"], t) for pg, _, _, t in inv.static_texts(spec)]


def _left(spec, acs, code):
    return [x["msg"] for x in inv.run(copy.deepcopy(spec), acs, fix=False, only=(code,))["left"]]


def _fix_all(spec, acs):
    """全部規則照順序跑，補完再跑一次要沒有新的修補（穩定）。"""
    res = inv.run(spec, acs, fix=True, strict=True)
    again = inv.run(spec, acs, fix=True, strict=True)
    assert again["fixed"] == [], again["fixed"]
    return res


def _pasted_left(spec, acs):
    """修完之後：固定字裡還有沒有任何一條條件的輸入值、或操作後才該出現的字。"""
    out = []
    for ac in acs:
        inputs, results = inv.ac_operation(ac)
        for route, t in _statics(spec):
            out += [(route, q, t) for q in inputs + results if inv._pasted(q, t)]
    return out


def _comp_types(spec, route):
    return [c.get("type") for p in spec["pages"] if p["route"] == route for c in p["components"]]


# ---------------------------------------------------------------- 真的案例（反向測試：拿那兩份規格當夾具）
def test_real_voice5_home_page_stops_being_a_string_of_pasted_sentences():
    """voice5 v4 首頁：7 個 text 元件就是驗收要說的句子（「晚餐吃大餐花了八百元」…）和要看到的字（「已超過餐飲預算」「餐飲食品」「已記下」）。"""
    sp, acs, _ = _real(VOICE5, 4)
    before = [t for r, t in _statics(sp) if r == "/"]
    assert {"晚餐吃大餐花了八百元", "已超過餐飲預算", "餐飲食品", "已記下", "剛剛吃午餐花了一百五十元"} <= set(before)
    assert _left(sp, acs, "C11")
    res = _fix_all(sp, acs)
    assert _pasted_left(sp, acs) == []
    assert [t for r, t in _statics(sp) if r == "/"] == []                  # 首頁沒有任何零散句子
    assert "text" not in _comp_types(sp, "/") and "text" not in _comp_types(sp, "/settings")
    # 真的功能都還在：對話、列表、門檻提醒、記帳表單、換頁鈕
    assert {"chat_home", "list", "threshold_alert", "form", "button"} <= set(_comp_types(sp, "/"))
    assert len([f for f in res["fixed"] if f[0] == "C11" and "寫死的" in f[2]]) == 10


def test_real_voice5_first_design_already_pasted_and_is_caught_too():
    """不只修正時：v2（第一次設計）就有系統補的「晚餐吃大餐花了八百元」和設定頁的「已超過上限」「已超過餐飲預算」。"""
    sp, acs, _ = _real(VOICE5, 2)
    _fix_all(sp, acs)
    assert _pasted_left(sp, acs) == []
    assert [t for r, t in _statics(sp) if r == "/settings"] == []


def test_real_claude1_settings_page_hint_text_is_removed():
    """claude1 v4 設定頁：「可輸入 100 或 1000 測試超支提醒，超過預算時會顯示「已超過預算」。」→ 驗收只在說明文字找到字。"""
    sp, acs, _ = _real(CLAUDE1, 4)
    hint = [t for r, t in _statics(sp) if r == "/settings"]
    assert hint and "已超過預算" in hint[0] and "1000" in hint[0]
    _fix_all(sp, acs)
    assert [t for r, t in _statics(sp) if r == "/settings"] == []
    alerts = [c for p in sp["pages"] if p["route"] == "/settings" for c in p["components"] if c["type"] == "threshold_alert"]
    assert alerts and all(a["over_text"].startswith("已超過預算") for a in alerts)   # 「已超過預算」只由門檻提醒依資料產生
    assert _pasted_left(sp, acs) == []


def test_real_claude1_home_sample_sentences_are_removed():
    """claude1 v2 首頁：「多筆範例：「早餐45、搭捷運30，還有飲料60」，共 135 元…」「說「晚餐花了」會提示還差金額」＝把驗收要說的句子先印出來。"""
    sp, acs, _ = _real(CLAUDE1, 2)
    _fix_all(sp, acs)
    assert _pasted_left(sp, acs) == []
    home = [c for p in sp["pages"] if p["route"] == "/" for c in p["components"]]
    assert any(c["type"] == "chat_home" for c in home)                     # 歡迎詞的示範句是 chat_home 自己的（不是驗收的句子）


@pytest.mark.parametrize("pid,v", [(VOICE5, 2), (VOICE5, 4), (CLAUDE1, 2), (CLAUDE1, 4)])
def test_real_specs_have_no_pasted_text_after_publish_rules(pid, v):
    sp, acs, _ = _real(pid, v)
    _fix_all(sp, acs)
    assert _left(sp, acs, "C11") == [] and _pasted_left(sp, acs) == []


# ---------------------------------------------------------------- C12 真的案例：設定頁改預算後儲存
def test_real_claude1_budget_setting_saves_and_is_read_back():
    """claude1 v2／v4：budgets 種子兩筆 8000（存了新的一筆，門檻提醒還讀舊的）；表單的「每月預算」不是必填（空白存進去上限變 0）。
    驗收說「『項目』『金額』必填」是首頁記帳表單的欄位——設定頁的表單只有一個欄位（驗收端歸屬抓錯頁，已回報 PM）。"""
    for v in (2, 4):
        sp, acs, _ = _real(CLAUDE1, v)
        assert len(sp["data_model"]["budgets"]["rows"]) == 2
        _fix_all(sp, acs)
        assert sp["data_model"]["budgets"]["rows"] == [{"id": 2, "amount": 8000}]
        form = next(c for p in sp["pages"] if p["route"] == "/settings" for c in p["components"] if c["type"] == "form")
        assert form["collection"] == "budgets" and [f["name"] for f in form["fields"]] == ["amount"]
        assert form["fields"][0]["required"] is True and form["success_message"]
        assert not any(f.get("required") for f in form["fields"] if f["name"] != "amount")
        lim = [c["limit"] for p in sp["pages"] for c in p["components"] if c["type"] == "threshold_alert" and isinstance(c.get("limit"), dict)]
        assert lim and all(x == {"collection": "budgets", "field": "amount"} for x in lim)   # 全站的提醒讀同一個設定值


def test_real_voice5_fixed_value_save_button_becomes_a_form():
    """voice5：AC-4「把預算上限改成「100」並按「儲存」」，設定頁卻只有 action_button 存固定的 limit:100 → 使用者改不了，改成表單。"""
    sp, acs, _ = _real(VOICE5, 4)
    _fix_all(sp, acs)
    settings = next(p for p in sp["pages"] if p["route"] == "/settings")
    assert not any(c["type"] == "action_button" for c in settings["components"])
    form = next(c for c in settings["components"] if c["type"] == "form")
    assert form["collection"] == "budgets" and form["submit_label"] == "儲存"
    assert form["fields"] == [{"name": "limit", "label": "上限", "type": "number", "required": True, "placeholder": "例如 5000"}]
    assert sp["data_model"]["budgets"]["rows"] == [{"id": 2, "limit": 5000}]


# ---------------------------------------------------------------- C11 整類
def _spec(*comps, extra_pages=(), data=None):
    return {"app_name": "示範", "nav": [{"label": "首頁", "to": "/"}],
            "data_model": data or {"items": {"rows": [{"id": i, "title": f"項目{i}", "n": i} for i in (1, 2, 3)]}},
            "pages": [{"name": "首頁", "route": "/", "components": [{"type": "navbar"}, *comps]}, *extra_pages]}


_STATIC_COMPS = [lambda t: {"type": "text", "text": t}, lambda t: {"type": "section_title", "text": t},
                 lambda t: {"type": "hero", "title": "歡迎", "subtitle": t}]
_INPUT_ACS = [("用語音說「把窗戶關起來」後，出現「已完成」", "把窗戶關起來"),
              ("在首頁輸入「藍色外套」並按「送出」後，列表出現「藍色外套」", "藍色外套"),
              ("在首頁把上限改成「2500」並按「儲存」後，出現「超過上限」", "2500")]
_RESULT_ACS = [("在首頁按「儲存」後，出現「已儲存設定」", "已儲存設定"),
               ("在首頁把上限改成「10」並按「儲存」後，出現「已超過上限」提醒", "已超過上限"),
               ("用語音說「領到獎金三千」後，列表出現項目「獎金入帳紀錄」", "獎金入帳紀錄")]


@pytest.mark.parametrize("make", _STATIC_COMPS)
@pytest.mark.parametrize("ac,q", _INPUT_ACS + _RESULT_ACS)
def test_every_static_component_with_an_input_or_result_is_cleaned(make, ac, q):
    """每一種固定字元件 × 每一種輸入（說的、輸入的、改成的）／結果（完成訊息、依資料算的狀態、新增的資料）：整句或寫在句子裡都抓。"""
    for text in (q, f"小提醒：試試看「{q}」就知道"):
        sp = _spec(make(text))
        assert _left(sp, [ac], "C11"), (ac, text)
        res = inv.run(sp, [ac], fix=True, only=("C11",))
        assert [f[0] for f in res["fixed"]] == ["C11"]
        assert not [t for _, t in _statics(sp) if inv._pasted(q, t)]
        if make(text)["type"] == "hero":
            assert any(c.get("type") == "hero" and c.get("title") == "歡迎" for c in sp["pages"][0]["components"])   # 只拿掉那句


def test_hero_title_is_reported_not_removed():
    sp = _spec({"type": "hero", "title": "已儲存設定"})
    ac = "在首頁按「儲存」後，出現「已儲存設定」"
    assert _left(sp, [ac], "C11")
    res = inv.run(sp, [ac], fix=True, only=("C11",))
    assert res["fixed"] == [] and len(res["left"]) == 1 and sp["pages"][0]["components"][1]["title"] == "已儲存設定"


@pytest.mark.parametrize("ac,text", [
    ("首頁沒有資料時顯示「目前還沒有紀錄」", "目前還沒有紀錄"),                                   # 純畫面條件：固定字就是做法
    ("在首頁點「切換」按鈕後，出現「本月分佈圖」標題", "本月分佈圖"),                              # 要的是標題
    ("在首頁按「送出」後，在「最近紀錄」區塊出現新的一筆", "最近紀錄"),                              # 位置
    ("在首頁按「送出」後，出現「外套」", "外套類別明細"),                                          # 短的字只算整句或引號
    ("在首頁輸入「150」並按「送出」後，列表出現 150", "目標 1500 步"),                             # 數字要整個對上
])
def test_legit_fixed_text_is_kept(ac, text):
    sp = _spec({"type": "text", "text": text})
    assert _left(sp, [ac], "C11") == []
    assert inv.run(sp, [ac], fix=True, only=("C11",))["fixed"] == []


def test_text_on_the_page_a_navigation_button_opens_is_kept():
    """「點「使用說明」後出現「三個步驟」」：說明頁的固定字是點了之後才看得到的。"""
    help_pg = {"name": "說明", "route": "/help", "components": [{"type": "text", "text": "三個步驟就能完成"}]}
    sp = _spec({"type": "button", "label": "使用說明", "to": "/help"}, extra_pages=[help_pg])
    ac = "在首頁點「使用說明」後，出現「三個步驟就能完成」"
    assert _left(sp, [ac], "C11") == []
    sp["pages"][0]["components"].append({"type": "text", "text": "三個步驟就能完成"})
    assert len(_left(sp, [ac], "C11")) == 1                                  # 同一句印在首頁（按之前就有）才算


def test_same_sentence_required_by_a_visual_criterion_is_kept():
    """另一條純畫面條件也要這個字（「首頁顯示「快速記一筆」」），固定字就是它的做法。"""
    sp = _spec({"type": "text", "text": "快速記一筆"})
    acs = ["首頁顯示「快速記一筆」", "在首頁按「送出」後，出現「快速記一筆」"]
    assert _left(sp, acs, "C11") == []


# ---------------------------------------------------------------- 源頭：覆蓋檢查不再接受貼字、自己也不補字
def _coverage_spec(*comps):
    return {"app_name": "示範", "nav": [{"label": "首頁", "to": "/"}, {"label": "設定", "to": "/settings"}],
            "data_model": {"items": {"rows": [{"id": i, "title": f"項目{i}", "n": 10 * i} for i in (1, 2, 3)]},
                           "limits": {"rows": [{"id": 1, "n": 5000}]}},
            "pages": [{"name": "首頁", "route": "/", "components": [{"type": "navbar"}, {"type": "list", "collection": "items", "title_field": "title"},
                                                                   {"type": "button", "label": "去設定", "to": "/settings"}]},
                      {"name": "設定", "route": "/settings", "components": [
                          {"type": "navbar"},
                          {"type": "form", "collection": "limits", "submit_label": "儲存", "success_message": "已儲存",
                           "fields": [{"name": "n", "label": "上限", "type": "number", "required": True}]}, *comps]}]}


AC_OVER = "在設定頁把上限改成「10」並按「儲存」後，出現「已超過上限」提醒"


def test_coverage_does_not_accept_a_pasted_result():
    sp = _coverage_spec({"type": "text", "text": "超過時會顯示「已超過上限」"})
    ps = agent.design_problems(_design(sp), None, ["AC-1"], [AC_OVER])
    hit = [p for p in ps if "「已超過上限」" in p]
    assert hit and "操作之後才該出現" in hit[0] and "threshold_alert" in hit[0]


def test_coverage_accepts_the_result_from_the_real_function():
    sp = _coverage_spec({"type": "threshold_alert", "collection": "items", "sum": "n", "limit": {"collection": "limits", "field": "n"},
                         "over_text": "已超過上限", "under_text": "還剩 {left}"})
    assert not [p for p in agent.design_problems(_design(sp), None, ["AC-1"], [AC_OVER]) if "「已超過上限」" in p]


@pytest.mark.parametrize("ac", [AC_OVER, "用語音說「領到獎金三千」後，畫面出現「獎金入帳紀錄」"])
def test_local_repair_never_pastes_a_result_it_marks_a_gap(ac):
    """系統自己的最後補救（_ac_coverage_fix）：操作後才出現的字做不到 → custom 標缺口（老實標成限制），不再加 text。"""
    d = _design(_coverage_spec())
    done = agent._ac_coverage_fix(d, ["AC-1"], [ac])
    comps = [c for pg in d.pages for c in pg.components]
    assert not any(c.get("type") == "text" for c in comps)
    assert any(c.get("type") == "custom" and c.get("acceptance_ids") == ["AC-1"] for c in comps), done


def test_local_repair_still_adds_text_for_a_visual_criterion():
    """純畫面條件（沒有操作）要的字：放 text 就是正確做法，照舊補。"""
    d = _design(_coverage_spec())
    agent._ac_coverage_fix(d, ["AC-1"], ["設定頁顯示「每月一號重新計算」"])
    assert any(c.get("type") == "text" and c.get("text") == "每月一號重新計算" for pg in d.pages for c in pg.components)


def test_c10_status_check_does_not_count_pasted_text():
    sp = _coverage_spec({"type": "text", "text": "已超過上限"},
                        {"type": "threshold_alert", "collection": "items", "sum": "n", "limit": {"collection": "limits", "field": "n"},
                         "over_text": "超過了", "under_text": "還剩 {left}"})
    res = inv.run(sp, [AC_OVER], fix=True, only=("C10", "C11"))
    alert = next(c for c in sp["pages"][1]["components"] if c["type"] == "threshold_alert")
    assert alert["over_text"].startswith("已超過上限")                     # 寫進真的提醒，而不是當作已經做到
    assert not any(c["type"] == "text" for c in sp["pages"][1]["components"])
    assert {f[0] for f in res["fixed"]} == {"C10", "C11"}


def test_c10_does_not_overwrite_an_over_text_another_criterion_needs():
    """voice5 v2：AC-4 要首頁提醒「已超過上限」，AC-11 要「已超過餐飲預算」——同一個提醒不能改成後者（AC-4 會壞），請模型多加一個提醒。"""
    sp, acs, _ = _real(VOICE5, 2)
    msgs = [m for m in _left(sp, acs, "C10") if "已超過餐飲預算" in m]
    assert msgs and "再加一個 threshold_alert" in msgs[0]
    inv.run(sp, acs, fix=True, strict=True)
    home = next(c for p in sp["pages"] if p["route"] == "/" for c in p["components"] if c["type"] == "threshold_alert")
    assert home["over_text"] == "已超過上限"


@pytest.mark.parametrize("mic,expect", [(True, False), (False, True)])
def test_spoken_criterion_saved_message_comes_from_the_template(mic, expect):
    """「說「…」後出現「已記下」」：模板語音存好會自己顯示「已記下 ✓」（不用貼字）；沒有語音入口才是缺口。"""
    comps = [{"type": "voice_input", "target": "title", "label": "按住說話"}] if mic else []
    sp = _spec(*comps, {"type": "form", "collection": "items", "submit_label": "送出", "fields": [{"name": "title", "label": "名稱"}]})
    ac = "用語音說「新增一個項目」後，畫面出現「已記下」"
    got = [m for m in _left(sp, [ac], "C10") if "已記下" in m]
    assert bool(got) is expect
    d = _design(sp)
    assert bool([p for p in agent.design_problems(d, None, ["AC-1"], [ac]) if "「已記下」" in p]) is expect


# ---------------------------------------------------------------- C12 整類
def _setting_spec(writer, rows=2, shown=False):
    alert = {"type": "threshold_alert", "collection": "items", "sum": "n", "limit": {"collection": "limits", "field": "cap"},
             "over_text": "超過了", "under_text": "還剩 {left}"}
    comps = [alert, writer] + ([{"type": "list", "collection": "limits", "title_field": "cap"}] if shown else [])
    return _spec(*comps, data={"items": {"rows": [{"id": 1, "title": "a", "n": 1}]},
                               "limits": {"rows": [{"id": i, "cap": 100 * i} for i in range(1, rows + 1)]}})


@pytest.mark.parametrize("field", [None, {"name": "cap", "label": "上限", "type": "number"}, {"name": "cap", "label": "上限", "type": "number", "required": False}])
@pytest.mark.parametrize("msg", [None, "好了"])
def test_setting_form_gets_its_field_required_and_a_saved_message(field, msg):
    form = {"type": "form", "collection": "limits", "submit_label": "儲存", "fields": [field] if field else []}
    if msg:
        form["success_message"] = msg
    sp = _setting_spec(form)
    assert _left(sp, [], "C12")
    _fix_all(sp, [])
    f = next(c for c in sp["pages"][0]["components"] if c["type"] == "form")
    assert [x["name"] for x in f["fields"]] == ["cap"] and f["fields"][0]["required"] is True
    assert f["success_message"] == (msg or "已儲存")
    assert sp["data_model"]["limits"]["rows"] == [{"id": 2, "cap": 200}]   # 留畫面現在讀的那筆（種子的最後一筆）


def test_setting_shown_as_a_list_keeps_its_rows():
    """集合也被列表顯示（不是單一設定值，例：每一類各一個上限）→ 不刪示範資料。"""
    sp = _setting_spec({"type": "form", "collection": "limits", "submit_label": "儲存", "success_message": "已儲存",
                        "fields": [{"name": "cap", "label": "上限", "type": "number", "required": True}]}, rows=3, shown=True)
    _fix_all(sp, [])
    assert len(sp["data_model"]["limits"]["rows"]) == 3


def test_one_click_preset_button_is_kept_when_no_criterion_types_a_value():
    btn = {"type": "action_button", "label": "設為 300", "create": {"collection": "limits", "values": {"cap": 300}}, "success_text": "已設定"}
    sp = _setting_spec(btn, rows=1)
    _fix_all(sp, ["在首頁按「設為 300」後，出現「已設定」"])
    assert any(c["type"] == "action_button" for c in sp["pages"][0]["components"])


def test_fixed_value_button_becomes_a_form_when_the_criterion_types_the_value():
    btn = {"type": "action_button", "label": "儲存", "create": {"collection": "limits", "values": {"cap": 300}}, "success_text": "已設定", "success_to": "/"}
    sp = _setting_spec(btn, rows=1)
    _fix_all(sp, ["在首頁把上限改成「50」並按「儲存」後，出現「超過了」"])
    form = next(c for c in sp["pages"][0]["components"] if c["type"] == "form")
    assert form == {"type": "form", "collection": "limits", "submit_label": "儲存", "success_message": "已設定", "success_to": "/",
                    "fields": [{"name": "cap", "label": "上限", "type": "number", "required": True, "placeholder": "例如 100"}]}


def test_no_writer_and_numeric_limits_are_left_alone():
    sp = _spec({"type": "threshold_alert", "collection": "items", "sum": "n", "limit": 500, "over_text": "超過了"})
    assert _left(sp, [], "C12") == [] and inv.run(sp, [], fix=True, only=("C12",))["fixed"] == []
    sp = _setting_spec({"type": "text", "text": "說明"}, rows=1)
    assert inv.run(sp, [], fix=True, only=("C12",))["fixed"] == []


# ---------------------------------------------------------------- 結構、文案、提示
def test_rules_are_registered_after_c10_and_have_plain_words():
    order = [c for c, _ in inv.RULES]
    assert order.index("C10") < order.index("C11") < order.index("C12") < order.index("C7")
    assert "C11" in plain._INVARIANTS and "C12" in plain._INVARIANTS
    assert "C11" not in inv.REWRITE and "C12" not in inv.REWRITE            # 本地確定修好（拿掉／補欄位），不用多花模型呼叫


def test_odd_shapes_do_not_crash():
    for sp in ({}, {"pages": None}, {"pages": [{"components": [{"type": "text", "text": None}, "x", {"type": "hero"}]}]},
               {"pages": [{"route": "/", "components": [{"type": "threshold_alert", "limit": {"collection": 3, "field": None}}]}],
                "data_model": {"x": None}}):
        inv.run(copy.deepcopy(sp), ["在首頁按「送出」後出現「已送出」", None, "用語音說「」後"], fix=True, strict=True)


def test_prompts_forbid_pasting_and_say_how_to_do_it_for_real():
    assert re.search(r"31\. 條件「操作之後」才該出現的字", SYSTEM) and "threshold_alert 的 limit 指到的集合" in SYSTEM
    msgs = revise_messages({"idea_brief": {"acceptance_criteria": []}}, {"pages": []}, [])
    assert "要修功能或資料流" in msgs[1]["content"] and "custom 老實標成限制" in msgs[1]["content"]


def test_no_idea_words_in_c11_c12():
    names = ("c11", "c12", "ac_operation", "_pasted", "_destinations", "static_texts", "live_spec", "_limit_refs",
             "_canned_claims", "strip_claims", "_claim_slots")
    src = "".join("\n".join(x.split("#")[0] for x in inspect.getsource(getattr(inv, n)).split('"""')[-1].splitlines()) for n in names)
    src += "".join(getattr(inv, n).pattern for n in ("_CHANGE_Q", "_PLACE_BEFORE", "_PLACE_AFTER", "_CLAIM", "_SHOWN_BEFORE", "_QUOTED_PRESS"))
    src += "".join(x for pair in inv._CLAIM_FALLBACK.values() for x in pair)
    src += inspect.getsource(agent._without_static).split('"""')[-1]
    assert not [w for w in IDEA_WORDS if w in src]


# ---------------------------------------------------------------- 解析：哪些是輸入、哪些是結果（整類）
@pytest.mark.parametrize("ac,inputs,results", [
    ("用語音說「把燈關掉」後，出現「已完成」", ["把燈關掉"], ["已完成"]),
    ("在首頁輸入「藍色」並按「送出」後，列表出現「藍色」", ["藍色"], []),
    ("把上限改成「100」並按「儲存」後，出現「已超過上限」提醒", ["100"], ["已超過上限"]),
    ("點擊修改後，變更金額為「150」並按儲存後，列表該筆金額更新為「150」", ["150"], []),
    ("設定為「八點」並按「儲存」後出現「已設定」", ["八點"], ["已設定"]),
    ("點擊「收藏」按鈕後，按鈕文字變更為「已收藏」", [], ["已收藏"]),          # 畫面變了，不是輸入
    ("按「切換」後狀態改為「已完成」", [], ["已完成"]),
    ("在首頁點「使用說明」後，出現「三個步驟」", [], ["三個步驟"]),           # ac_actions 沒認的「點「X」」
    ("首頁顯示「歡迎回來」", [], []),                                       # 純畫面條件
])
def test_ac_operation_splits_inputs_and_results(ac, inputs, results):
    assert inv.ac_operation(ac) == (inputs, results)


def test_spoken_sentence_is_never_demanded_on_screen():
    """源頭：覆蓋檢查曾把「說「X」」的 X 當成要出現在畫面上的字（只認「說出」），最後補救就把那句話貼成 text（voice5 的「晚餐吃大餐花了八百元」）。"""
    ac = "用語音說「領到獎金三千」後，畫面出現「已記下」"
    d = _design(_coverage_spec({"type": "voice_input", "target": "title", "label": "按住說話"}))
    assert not [m for m in agent._ac_coverage_missing(d, ["AC-1"], [ac]) if m["q"] == "領到獎金三千"]
    agent._ac_coverage_fix(d, ["AC-1"], [ac])
    assert not any(c.get("type") == "text" for pg in d.pages for c in pg.components)


def test_spoken_numbers_come_from_the_sentence_not_the_spec():
    """「說「早餐四十五元」後出現「45」」：數字由 AI 從那句話抽出來，不用（也不能）先寫在規格裡；沒有語音入口才是缺口。"""
    ac = "用語音說「早餐四十五元」後，列表出現「45」"
    with_mic = _design(_coverage_spec({"type": "voice_input", "target": "title", "label": "按住說話"}))
    assert not [m for m in agent._ac_coverage_missing(with_mic, ["AC-1"], [ac]) if m["q"] == "45"]
    assert [m for m in agent._ac_coverage_missing(_design(_coverage_spec()), ["AC-1"], [ac]) if m["q"] == "45"]


def test_chat_home_reply_counts_as_produced_by_speaking():
    """chat_home 講完才出現的缺欄位句（「還差「{label}」」）、確認句：由操作產生，不是貼字。"""
    home = {"type": "chat_home", "greeting": "直接講", "missing": {"zh": "還差「{label}」，直接講就好。"}, "confirm": {"zh": "已幫你填好：{title}"},
            "fields": [{"id": "title", "type": "text", "label": "名稱", "required": True}]}
    sp = _coverage_spec()
    sp["pages"][0]["components"].insert(1, home)
    ac = "在首頁用語音說「只有名字」後，出現「還差」"
    assert not [m for m in agent._ac_coverage_missing(_design(sp), ["AC-1"], [ac]) if m["q"] == "還差"]
    sp["pages"][0]["components"][1] = {**home, "missing": {}}
    assert [m for m in agent._ac_coverage_missing(_design(sp), ["AC-1"], [ac]) if m["q"] == "還差"]


def test_c10_leaves_the_setting_field_required():
    """條件只按「儲存」：C10 會把條件沒填的必填欄位放寬，但設定值欄位歸 C12（空白存進去上限就變 0），兩條規則不能互相改來改去。"""
    form = {"type": "form", "collection": "limits", "submit_label": "儲存", "success_message": "已儲存",
            "fields": [{"name": "cap", "label": "數值", "type": "number", "required": True}]}
    sp = _setting_spec(form, rows=1)
    _fix_all(sp, ["在首頁按「儲存」後，出現「已儲存」"])
    assert sp["pages"][0]["components"][2]["fields"][0]["required"] is True


# ---------------------------------------------------------------- (c) 固定回覆不宣稱依資料才算得出來的狀態（PM 12/23）
def _ai(spec, route, label=None):
    return [c for p in spec["pages"] if p["route"] == route for c in p["components"]
            if c.get("type") == "ai_result" and (label is None or c.get("label") == label)]


def test_real_voice5_canned_ai_reply_no_longer_claims_over_budget():
    """voice5 v4：首頁 ai_result 只要聽到「晚餐」就回「已超過餐飲預算，已幫您記錄…」，花費分析頁固定回「本月餐飲支出 280 元」——都不看資料。"""
    sp, acs, _ = _real(VOICE5, 4)
    home = _ai(sp, "/")[0]
    assert "已超過餐飲預算" in home["replies"][0]["text"] and "已經超過餐飲預算" in home["replies"][0]["text_nan"]
    assert any("固定的字，卻說「已超過餐飲預算」" in m for m in _left(sp, acs, "C11"))
    _fix_all(sp, acs)
    home, stats = _ai(sp, "/")[0], _ai(sp, "/analysis")[0]
    assert home["replies"][0]["text"] == "已幫您記錄餐飲食品與金額。"
    assert home["replies"][0]["text_nan"] == "有幫你記錄餐飲食品佮金額喔。"            # 台語版一起拿掉同一句，兩版都還在
    assert home["default_reply"] == "已為您記錄此筆消費。"                              # 確認句照留
    assert stats["default_reply"].startswith("示範回覆") and stats["replies"][0]["text"].startswith("示範回覆")   # 整句都是 → 老實標示範
    assert stats["default_reply_nan"] and stats["replies"][0]["text_nan"]
    for p in sp["pages"]:
        for c in p["components"]:
            for h, k, _ in inv._claim_slots(c):
                assert not inv._CLAIM.search(h[k]), (p["route"], h[k])
    # 「已超過餐飲預算」不再被固定回覆「做到」：C10 改請模型加一個真的門檻提醒（首頁那個的超過文字是 AC-4 要的，不能蓋）
    assert any("已超過餐飲預算" in m and "再加一個 threshold_alert" in m for m in _left(sp, acs, "C10"))


_CLAIMS = ["已超過本月上限", "已經超出目標", "目前已不足", "這個月超支了", "剩下 14 個", "只剩三份", "目前共 5 筆紀錄",
           "已記錄 3 次", "本月總支出 400 元", "今天花了 120", "總計正常"]


@pytest.mark.parametrize("claim", _CLAIMS)
@pytest.mark.parametrize("slot", ["reply", "default", "form", "action", "voice"])
def test_every_canned_slot_with_a_computed_claim_is_cleaned(claim, slot):
    """每一種固定字的位置 × 每一種「要看資料才知道」的說法：只拿掉那一句，前後的確認句照留。"""
    text = f"好的，{claim}，謝謝"
    comp = {"reply": {"type": "ai_result", "label": "AI", "replies": [{"keywords": ["x"], "text": text, "text_nan": text}]},
            "default": {"type": "ai_result", "label": "AI", "default_reply": text, "default_reply_nan": text},
            "form": {"type": "form", "collection": "items", "submit_label": "送出", "success_message": text, "fields": [{"name": "title"}]},
            "action": {"type": "action_button", "label": "完成", "success_text": text, "create": {"collection": "items", "values": {"title": "a"}}},
            "voice": {"type": "voice_input", "target": "title", "success_text": text}}[slot]
    sp = _spec(comp)
    assert any(claim in m for m in _left(sp, [], "C11"))
    inv.run(sp, [], fix=True, only=("C11",))
    got = [h[k] for c in sp["pages"][0]["components"] for h, k, _ in inv._claim_slots(c)]
    assert got and all(g == "好的，謝謝" for g in got)


@pytest.mark.parametrize("slot,zh,nan", [("ai_result", "示範回覆", "示範回覆"), ("form", "已儲存", None), ("action_button", "已完成", None), ("voice_input", "已記下", None)])
def test_whole_claim_falls_back_to_a_confirmation_or_demo_label(slot, zh, nan):
    comp = {"type": slot, "label": "x", "collection": "items", "target": "title", "fields": [{"name": "title"}],
            "create": {"collection": "items", "values": {"title": "a"}},
            **({"default_reply": "本月總支出 400 元", "default_reply_nan": "本月總支出 400 元"} if slot == "ai_result" else
               {"success_message" if slot == "form" else "success_text": "已超過上限"})}
    sp = _spec(comp)
    _ = inv.run(sp, [], fix=True, only=("C11",))
    c = sp["pages"][0]["components"][1]
    vals = [h[k] for h, k, _ in inv._claim_slots(c)]
    assert vals and all(v.startswith(zh) for v in vals)


@pytest.mark.parametrize("text", ["已記下午餐 120 元。", "已記下：{title}", "建議一天不要超過 3 杯。", "你好！今天過得怎麼樣？",
                                  "已補充日期：今日。", "已幫你新增一筆", "超過上限時會提醒你", "目標是每天 30 分鐘"])
def test_confirmations_and_advice_are_not_claims(text):
    """照抄輸入的確認句、建議、說明功能（「超過上限時會提醒你」）不是宣稱狀態。"""
    sp = _spec({"type": "ai_result", "label": "AI", "default_reply": text, "replies": [{"keywords": ["x"], "text": text}]})
    assert _left(sp, [], "C11") == []
    assert inv.run(sp, [], fix=True, only=("C11",))["fixed"] == []


def test_coverage_does_not_accept_a_canned_reply_claim():
    """覆蓋檢查：固定回覆說「已超過上限」不算條件做到（不然模型會用 AI 回覆繞過 C11）。"""
    sp = _coverage_spec({"type": "ai_result", "label": "AI", "default_reply": "好的，已超過上限", "replies": []})
    hit = [p for p in agent.design_problems(_design(sp), None, ["AC-1"], [AC_OVER]) if "「已超過上限」" in p]
    assert hit and "threshold_alert" in hit[0]
