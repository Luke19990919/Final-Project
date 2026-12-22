"""PM 12/22：C10「驗收條件做得到」。31 份驗收報告的 120 項不通過裡，19 項（15%）是驗收端「程式判定歸屬」才抓到的設計規格缺口：
- 按送出時卡在條件沒填的必填欄位（「請填寫金額／藥名／提醒內容」）；
- 條件要的文字或狀態不在規格裡（「預算已超支」「已設定」）、條件要點的元件不在規格裡（「麥克風按鈕」「手動修改」）。
類別：「條件要做的事，規格要做得到」，出規格時就擋（跟驗收端用同一套解析：coverage.ac_actions、ownership.text_in_spec）。
補得了的補（fixed），補不了的回報；只有條件用引號寫明的、或結構上缺的，才請模型重寫（REWRITE）。
fixtures/c10_real_gaps.json：test8.db 真的 design_spec＋當次的驗收條件（唯讀抽出）。
"""
import copy
import inspect
import json
import re
from pathlib import Path

import pytest

from backend.agents.research import ownership as own
from backend.agents.uiux import invariants as inv

IDEA_WORDS = ("藥", "帳", "書", "餐", "咖啡", "血壓", "早餐", "午餐", "心臟", "預算", "阿斯匹靈")
FX = json.loads((Path(__file__).resolve().parent / "fixtures" / "c10_real_gaps.json").read_text())


def _real(key, ac):
    x = FX[key]
    return copy.deepcopy(x["spec"]), [x["acs"][ac]]


def _check(spec, acs):
    return [x["msg"] for x in inv.run(copy.deepcopy(spec), acs, fix=False, only=("C10",))["left"]]


def _rewrite(spec, acs):
    return [x["msg"] for x in inv.run(copy.deepcopy(spec), acs, fix=False, only=inv.REWRITE)["left"] if x["code"] == "C10"]


def _fix(spec, acs):
    """全部規則照順序跑（C8、C9 之後才 C10），補完再跑一次要沒有新的修補（穩定）。"""
    res = inv.run(spec, acs, fix=True)
    again = inv.run(spec, acs, fix=True)
    assert again["fixed"] == [], again["fixed"]
    return [x[2] for x in res["fixed"] if x[0] == "C10"], [x["msg"] for x in res["left"] if x["code"] == "C10"]


def _form(spec, route, submit=None):
    return next(c for p in spec["pages"] if p["route"] == route for c in p["components"]
                if c.get("type") == "form" and (submit is None or c.get("submit_label") == submit))


def _field(form, label):
    return next(f for f in form["fields"] if f.get("label") == label)


# ---------------------------------------------------------------- 真的案例
def test_real_main_field_the_criterion_never_fills_goes_back_to_the_model():
    """prj_e5b6691fd9 AC-4：「輸入預算金額「5000」並按「儲存」」→ 「預算標題」必填卡住（驗收：點擊後出現必填錯誤提示）。
    PM 12/22：「預算標題」是這筆記的是什麼（主欄位）：不放寬（會存一筆空白紀錄），請模型改。"""
    sp, acs = _real("prj_e5b6691fd9_v4", "AC-4")
    msgs = _rewrite(sp, acs)
    assert len(msgs) == 1 and "「預算標題」 必填" in msgs[0]
    fixed, left = _fix(sp, acs)
    assert left == msgs and _field(_form(sp, "/budget"), "預算標題")["required"]


def test_real_bare_press_and_fixed_text_default_count_as_unfilled():
    """prj_2445a4c8ad AC-3：「把提醒時間改成「0800」並按儲存後，出現「已設定」提醒」（沒有引號的「按儲存」也算按）；
    「藥品名稱」有固定預設值「降血壓藥」，但模板不套文字的固定預設值（Dev B 12/22）→ 還是會卡在「請填寫藥品名稱」。
    它是主欄位 → 不放寬，請模型改。"""
    sp, acs = _real("prj_2445a4c8ad_v2", "AC-3")
    form = _form(sp, "/reminder")
    assert _field(form, "藥品名稱")["default"] == "降血壓藥"
    msgs = _rewrite(sp, acs)
    assert len(msgs) == 1 and "只按「儲存」" in msgs[0] and "「藥品名稱」 必填" in msgs[0]
    fixed, left = _fix(sp, acs)
    assert _field(form, "藥品名稱")["required"] and _field(form, "提醒時間")["required"]   # 主欄位、條件改的欄位都不放寬
    assert own.text_in_spec("已設定", sp)                                         # 完成訊息本來就有


def test_real_other_required_fields_are_relaxed():
    """prj_39a62a0314 v2 AC-3：「勾選「早上八點」並按「儲存提醒」」→ 「提醒時間」（不是主欄位）放寬；主欄位「提醒內容」請模型改。"""
    x = json.loads((Path(__file__).resolve().parent / "fixtures" / "c10_real_gaps.json").read_text())["prj_39a62a0314_v3"]
    sp = copy.deepcopy(x["spec"])
    form = _form(sp, "/reminders")
    for f in form["fields"]:
        f["required"] = True                                                       # v2 的樣子：兩個都必填
    fixed, left = _fix(sp, [x["acs"]["AC-3"]])
    names = {f["label"]: f["required"] for f in form["fields"]}
    main = next(f["label"] for f in form["fields"] if f.get("type") == "text")
    assert names[main] is True and any(f"「{main}」 必填" in m for m in left)
    assert [k for k, v in names.items() if v is False] and all(f"「{k}」改成選填" in " ".join(fixed) for k, v in names.items() if v is False)


def test_real_one_click_expecting_a_default_value_asks_for_action_button():
    """prj_2445a4c8ad AC-4：「在用藥日誌頁點擊新增按鈕後，清單出現項目「阿斯匹靈」、數量 1 的記錄」：
    條件要看到的就是表單的固定預設值（模板不會帶進表單）→ 放寬也做不到，請模型改成一鍵新增（action_button）。"""
    sp, acs = _real("prj_2445a4c8ad_v2", "AC-4")
    msgs = _rewrite(sp, acs)
    assert len(msgs) == 1 and "就要看到「阿斯匹靈」" in msgs[0] and "action_button" in msgs[0]
    fixed, left = _fix(sp, acs)
    assert left == msgs
    assert _field(_form(sp, "/journal"), "藥名")["required"]                      # 沒有亂放寬
    assert _field(_form(sp, "/journal"), "時間")["default"] == "now"             # 「08:00」模板不套 → 沒填就用現在


def test_real_missing_option_is_sent_back_to_the_model():
    """prj_39a62a0314 AC-3：「勾選「早上八點」並按「儲存提醒」」，規格沒有「早上八點」這個選項（驗收：設計規格沒有「早上八點」）。"""
    sp, acs = _real("prj_39a62a0314_v3", "AC-3")
    assert _rewrite(sp, acs) == ["驗收條件 第 1 條 要選「早上八點」，規格裡沒有這個選項（加進欄位的 options）"]


def test_real_unquoted_button_is_recorded_but_not_rewritten():
    """prj_1764fe81c2 AC-2：「點擊手動修改按鈕後」——沒有引號的說法常是泛稱（「點擊切換月份後」也是，而且那條驗收通過了），
    只記在 warnings，不花重寫次數。"""
    sp, acs = _real("prj_1764fe81c2_v6", "AC-2")
    assert any("要點「手動修改」" in m for m in _check(sp, acs))
    assert _rewrite(sp, acs) == []


def test_real_partial_field_name_counts_as_filled():
    """prj_e99542537a AC-3：「把預算上限改成「100」並按「儲存」」講的是「預算上限金額」：不能放寬它。"""
    sp, acs = _real("prj_e99542537a_v2", "AC-3")
    before = copy.deepcopy(sp)
    fixed, left = _fix(sp, acs)
    assert fixed == [] and left == []
    assert _field(_form(sp, "/budget"), "預算上限金額")["required"] == _field(_form(before, "/budget"), "預算上限金額")["required"]


# ---------------------------------------------------------------- 整類（不靠特定點子）
def _spec(*comps, route="/", name="首頁", rows=None):
    return {"app_name": "A", "nav": [], "data_model": {"items": {"rows": rows or [{"id": 1, "title": "甲", "amount": 1}]}},
            "pages": [{"name": name, "route": route, "components": list(comps)}]}


def _f(label, ftype="text", required=True, **kw):
    return {"name": kw.pop("name", label), "label": label, "type": ftype, "required": required, **kw}


def _form_c(*fields, submit="送出", **kw):
    return {"type": "form", "collection": "items", "submit_label": submit, "fields": list(fields), **kw}


@pytest.mark.parametrize("ac", ["在名稱填入「甲」並按「送出」後出現成功提示", "在名稱輸入「甲」後點擊送出按鈕，清單多一筆",
                                "在首頁名稱輸入「甲」並按送出後，畫面顯示成功提示"])
@pytest.mark.parametrize("ftype, after", [("text", {"required": False}), ("number", {"required": False}),
                                          ("select", {"required": False}), ("date", {"default": "today"}),
                                          ("time", {"default": "now"})])
def test_unfilled_required_field_by_type(ac, ftype, after):
    """主欄位「名稱」條件有填；另一個條件沒填的必填欄位依型別補。"""
    sp = _spec(_form_c(_f("名稱"), _f("備註", ftype, options=["丙", "丁"] if ftype == "select" else None)))
    fixed, left = _fix(sp, [ac])
    main, f = sp["pages"][0]["components"][0]["fields"]
    assert left == [] and len(fixed) == 1 and all(f.get(k) == v for k, v in after.items()) and main["required"] is True


@pytest.mark.parametrize("ac", ["按「送出」後出現成功提示", "點擊送出按鈕後，清單多一筆", "在首頁按送出後，畫面顯示成功提示"])
@pytest.mark.parametrize("label", ["名稱", "標題", "項目", "書名", "品名"])
def test_main_field_is_never_relaxed_on_any_form(ac, label):
    """PM 12/22：記的是什麼的主欄位（不只語音表單）不能放寬成選填，不然按送出會存一筆空白紀錄；做不到就請模型改。"""
    sp = _spec(_form_c(_f(label), _f("數量", "number")))
    msgs = _rewrite(sp, [ac])
    assert len(msgs) == 1 and f"「{label}」 必填" in msgs[0]
    fixed, left = _fix(sp, [ac])
    main, n = sp["pages"][0]["components"][0]["fields"]
    assert main["required"] is True and n["required"] is False and left == msgs


@pytest.mark.parametrize("ac", [
    "在名稱填入「甲」並按「送出」後出現成功提示",                 # 講到欄位
    "選擇「乙」並按「送出」後出現成功提示",                       # 選的是它的選項
    "漏填名稱就按「送出」時，出現錯誤提示",                       # 測的就是必填檢查
    "用語音說「甲」後按「送出」，清單多一筆",                     # 用說的：POC 的 AI 會填
    "按「儲存」後出現成功提示",                                   # 按的不是這張表單
])
def test_fields_the_criterion_does_fill_stay_required(ac):
    sp = _spec(_form_c(_f("名稱", "select", options=["甲", "乙"])), {"type": "button", "label": "儲存", "to": "/"})
    _fix(sp, [ac])
    assert sp["pages"][0]["components"][0]["fields"][0]["required"] is True


@pytest.mark.parametrize("dflt", ["today", "now"])
def test_applied_defaults_are_not_touched(dflt):
    sp = _spec(_form_c(_f("日子", "date" if dflt == "today" else "time", default=dflt)))
    fixed, left = _fix(sp, ["按「送出」後出現成功提示"])
    assert fixed == [] and left == []


def test_subject_of_an_auto_saving_voice_form_is_never_relaxed():
    """C8：這筆記的是什麼一定要使用者講 → C10 不放寬，請模型改（一鍵新增或條件那頁先填好）。"""
    form = _form_c(_f("名稱"), _f("數量", "number", required=False), submit="記下")
    home = {"type": "chat_home", "voice": True, "collection": "items", "auto_save": True,
            "fields": [{"id": "名稱", "label": "名稱", "type": "text", "required": True}]}
    sp = _spec(home, form)
    msgs = _rewrite(sp, ["按「記下」後出現成功提示"])
    assert len(msgs) == 1 and "「名稱」 必填" in msgs[0] and "action_button" in msgs[0]
    inv.run(sp, ["按「記下」後出現成功提示"], fix=True)
    assert form["fields"][0]["required"] is True


@pytest.mark.parametrize("kind, comp, key", [
    ("form", _form_c(_f("名稱", required=False), success_message="好了"), "success_message"),
    ("action_button", {"type": "action_button", "label": "送出", "create": {"collection": "items", "values": {}}, "success_text": "好了"},
     "success_text"),
])
@pytest.mark.parametrize("word", ["已預約", "已通知家人", "預約成功", "設定完成"])
def test_done_message_goes_into_the_pressed_component(kind, comp, key, word):
    sp = _spec(copy.deepcopy(comp))
    ac = f"按「送出」後，畫面出現「{word}」"
    assert any(f"「{word}」" in m for m in _check(sp, [ac])) and _rewrite(sp, [ac]) == []
    fixed, left = _fix(sp, [ac])
    assert sp["pages"][0]["components"][0][key] == word and left == []
    assert own.text_in_spec(word, sp)


def test_done_message_without_the_button_is_sent_back():
    sp = _spec({"type": "text", "text": "說明"})
    assert any("找不到條件按的那個鈕" in m for m in _rewrite(sp, ["按「預約」後，畫面出現「已預約」"]))


@pytest.mark.parametrize("word", ["預算已超支", "已超過上限", "庫存不足", "已達標"])
def test_computed_status_goes_into_threshold_alert(word):
    alert = {"type": "threshold_alert", "label": "合計", "collection": "items", "sum": "amount", "limit": 10}
    sp = _spec(_form_c(_f("金額", "number")), alert)
    ac = f"在金額輸入「50」並按「送出」後，出現「{word}」提醒"
    fixed, left = _fix(sp, [ac])
    assert alert["over_text"].startswith(word) and "{over}" in alert["over_text"] and left == []
    assert inv.run(copy.deepcopy(sp), [ac], fix=False, only=("C3",))["left"] == []          # 不是寫死的狀態（C3）
    assert not any(word in str(c.get("success_message")) for c in sp["pages"][0]["components"])


def test_computed_status_without_threshold_alert_is_sent_back():
    sp = _spec(_form_c(_f("金額", "number")))
    msgs = _rewrite(sp, ["在金額輸入「50」並按「送出」後，出現「預算已超支」提醒"])
    assert len(msgs) == 1 and "threshold_alert" in msgs[0] and "over_text" in msgs[0]


def test_status_already_in_the_spec_is_left_alone():
    sp = _spec(_form_c(_f("名稱", required=False), success_message="已預約成功"))
    fixed, left = _fix(sp, ["按「送出」後，畫面出現「已預約」"])
    assert fixed == [] and left == [] and sp["pages"][0]["components"][0]["success_message"] == "已預約成功"


def test_typed_values_are_not_statuses():
    sp = _spec(_form_c(_f("備註", required=False)))
    assert _check(sp, ["在備註輸入「已完成」並按「送出」後，清單出現「已完成」"]) == []


@pytest.mark.parametrize("ac, comp", [
    ("在首頁點擊麥克風按鈕後說「甲」，清單出現「甲」", {"type": "voice_input", "label": "按住說話"}),
    ("在首頁點擊搜尋框輸入「甲」後，只顯示「甲」", {"type": "search", "placeholder": "找"}),
    ("在首頁點擊拍照按鈕後，欄位自動填入", {"type": "photo_capture", "label": "拍"}),
])
def test_named_elements_must_exist(ac, comp):
    assert _rewrite(_spec({"type": "text", "text": "說明"}), [ac])
    assert _rewrite(_spec(comp, {"type": "text", "text": "說明"}), [ac]) == []


def test_mic_anywhere_counts():
    """驗收端的規則（ownership.mic_in_spec）：規格任何一頁有 chat_home／voice_input 就有麥克風。"""
    sp = _spec({"type": "text", "text": "說明"})
    sp["pages"].append({"name": "語音", "route": "/voice", "components": [{"type": "chat_home", "voice": True, "fields": []}]})
    assert _rewrite(sp, ["在首頁點擊麥克風後說「甲」"]) == []


@pytest.mark.parametrize("ac, hard", [("點擊「匯出報表」後下載檔案", True), ("點擊匯出報表按鈕後下載檔案", False)])
def test_missing_button_quoted_is_rewritten_unquoted_is_only_noted(ac, hard):
    sp = _spec({"type": "text", "text": "說明"})
    assert any("要點「匯出報表」" in m for m in _check(sp, [ac]))
    assert bool(_rewrite(sp, [ac])) is hard


@pytest.mark.parametrize("ac, comp", [
    ("點擊「重新講一次」後清空", {"type": "voice_input", "label": "按住說話"}),        # 共用元件自己畫的鈕
    ("點擊「匯出」後下載", {"type": "export_download", "collection": "items"}),
    ("點擊「相機圖示」後帶入結果", {"type": "photo_capture", "label": "拍照辨識"}),
    ("點擊「儲存」後出現成功提示", {"type": "form", "collection": "items", "submit_label": "儲存紀錄", "fields": []}),
])
def test_buttons_the_template_draws_or_similar_labels_count(ac, comp):
    assert _rewrite(_spec(comp), [ac]) == []


def test_option_from_a_tag_list_counts():
    sp = _spec({"type": "filter", "collection": "items", "field": "tags"}, rows=[{"id": 1, "title": "甲", "tags": ["職場", "效率"]}])
    assert _rewrite(sp, ["在篩選選擇「職場」後，只顯示「甲」"]) == []


def test_without_criteria_nothing_happens():
    sp = _spec(_form_c(_f("名稱")))
    assert _fix(sp, []) == ([], [])


def test_odd_shapes_never_crash():
    for sp in ({}, {"pages": None}, {"pages": [{"components": [None, "x", {"type": "form", "fields": [None, "x", {"required": True}]}]}]},
               _spec({"type": "form", "submit_label": None, "fields": "x"})):
        inv.run(copy.deepcopy(sp), ["按「送出」後出現「已完成」", None, ""], fix=True, strict=True)


def test_rule_order_and_registration():
    codes = [c for c, _ in inv.RULES]
    assert codes.index("C10") == codes.index("C9") + 1 and "C10" in inv.REWRITE and "C10" in inv.CODES


def test_no_idea_words_in_c10():
    src = "".join("\n".join(x.split("#")[0] for x in inspect.getsource(getattr(inv, n)).split('"""')[-1].splitlines()) for n in
                  ("c10", "_unfilled_required", "_status_gaps", "_pressed", "_mentioned", "_clicks", "_spec_lines", "_subject"))
    src += "".join(str(getattr(inv, n).pattern) for n in ("_OVER", "_DONE", "_BARE_PRESS", "_VALIDATES"))
    assert not [w for w in IDEA_WORDS if w in src]


# ---------------------------------------------------------------- 第 2 點：有 chat_home 的頁只有一個可打字的輸入框
# Dev B 12/22 選模板端擋：同頁有 chat_home 時，ai_result mode="chat" 不畫輸入卡和麥克風，那句話由 chat_home 對話列收、回覆顯示在對話裡。
# 規格端照舊（chat_home 沒有 fields 時交給同頁 ai_result）；這裡鎖住規格只會出現這種組合，不會在同一頁多一個 voice_input 或兩張 AI 對話卡。
def _home_pages(spec):
    return [p for p in spec.get("pages") or [] if any(isinstance(c, dict) and c.get("type") == "chat_home" for c in p.get("components") or [])]


def _typeable(c):
    return c.get("type") == "voice_input" or (c.get("type") == "ai_result" and (c.get("mode") == "chat" or c.get("chat") is True))


def _one_box(sp):
    for pg in _home_pages(sp):
        comps = [c if isinstance(c, dict) else json.loads(c) for c in pg["components"]]
        others = [c for c in comps if _typeable(c)]
        if len(others) > 1 or any(c["type"] == "voice_input" for c in others) or (others and not inv._handoff_pair(comps)):
            return False
    return True


def test_chat_home_page_has_one_typing_box():
    """#2 產出的規格（壓力矩陣 84 份）：有 chat_home 的頁，另外最多一張交棒的 ai_result chat（模板不畫它的輸入框）。"""
    root = Path(__file__).resolve().parents[4] / "design" / "poc_skeletons" / "stress"
    specs = [json.loads(p.read_text()) for p in sorted(root.glob("*.design_spec.json"))]
    assert len(specs) >= 80 and sum(bool(_home_pages(sp)) for sp in specs) >= 10
    assert [sp.get("app_name") for sp in specs if not _one_box(sp)] == []


def test_old_specs_with_two_boxes_are_caught_by_c1():
    """舊規格（模型直接寫的、還沒經過現在的規則）同頁有兩個以上可打字的輸入：C1 會抓到，請模型重寫。"""
    bad = [x["spec"] for x in FX.values() if not _one_box(x["spec"])]
    assert bad
    for sp in bad:
        assert "C1" in [x["code"] for x in inv.run(copy.deepcopy(sp), [], fix=False, only=inv.REWRITE)["left"]]


def test_real_home_with_chat_card_is_the_handoff_pair():
    """prj_1764fe81c2 首頁：chat_home（沒有 fields）＋ ai_result chat → 交棒組合，模板只畫 chat_home 的對話列。"""
    comps = FX["prj_1764fe81c2_v6"]["spec"]["pages"][0]["components"]
    assert inv._handoff_pair(comps) and "C1" not in [x["code"] for x in inv.run(copy.deepcopy(FX["prj_1764fe81c2_v6"]["spec"]), [],
                                                                                fix=False, only=("C1",))["left"]]


def test_prompt_tells_the_model_the_same_rules():
    """模型第一次就照著寫，C10 才不用花重寫次數。"""
    from backend.agents.uiux import prompts
    st = {"idea_brief": {"title": "t", "one_liner": "o", "acceptance_criteria": []}, "selected_mvp": [{"title": "f"}]}
    text = "".join(m["content"] for m in prompts.design_messages(st))
    for w in ("文字跟條件寫的一樣", "沒填的欄位不要設必填", "action_button（create 寫好那個值）", "success_message", "over_text"):
        assert w in text, w
