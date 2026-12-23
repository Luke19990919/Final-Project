"""C13 問 AI 框、C14 提醒＝跳窗＋確認（PM 12/23，用藥小幫手使用者實測）。

真實證據：fixtures/med_remind_real.json（test9.db prj_49c4103531 v2）
  - 問藥頁「能不能一起吃？」：voice.auto_send＋chat 講完就送出、框被清空，使用者以為沒填進去；框空白按「查衝突」偷送示範問題。
  - 提醒頁「測試提醒」：action_button 只出一行綠字，沒有跳窗問「已經吃了嗎？」。
問題類別：(C13) 問 AI 框的輸入一送就不見／空白偷用示範；(C14) 提醒只出字、沒有確認。測試涵蓋整類（不同點子、不同寫法），
正式邏輯不含點子的字。
"""
from __future__ import annotations

import copy
import inspect
import json
from pathlib import Path

import pytest

from backend.agents.uiux import agent, invariants as inv, plain
from backend.agents.uiux.prompts import SYSTEM
from backend.agents.uiux.tests.test_ac_coverage import _design

FX = json.loads((Path(__file__).resolve().parent / "fixtures" / "med_remind_real.json").read_text())
IDEA_WORDS = ("藥", "吃", "喝", "水", "血壓", "葡萄柚", "澆", "服用", "照顧者")


def _real():
    return copy.deepcopy(FX["spec"]), list(FX["acs"].values())


def _comp(spec, route, t, **kw):
    pg = next(p for p in spec["pages"] if p["route"] == route)
    return next(c for c in pg["components"] if c.get("type") == t and all(c.get(k) == v for k, v in kw.items()))


def _fixed(r, code):
    return [f for f in r["fixed"] if f[0] == code]


def _left(r, code):
    return [x["msg"] for x in r["left"] if x["code"] == code]


def _spec(pages, data=None, nav=None):
    return {"app_name": "測試", "nav": nav or [{"label": p["name"], "to": p["route"]} for p in pages if ":" not in p["route"]],
            "data_model": data or {}, "pages": pages}


def _page(name, route, *comps):
    return {"name": name, "route": route, "components": [{"type": "navbar"}, *comps]}


# ================================================================ C13 真實：用藥小幫手
def test_real_med_voice_stays_in_box():
    spec, acs = _real()
    r = inv.run(spec, acs, fix=True, strict=True)
    ais = [c for p in spec["pages"] for c in p["components"] if c.get("type") == "ai_result"]
    assert len(ais) == 2 and all("auto_send" not in c["voice"] for c in ais)
    assert len([f for f in _fixed(r, "C13") if "講完先留在框裡" in f[2]]) == 2


def test_real_med_ask_box_gets_visible_initial_not_hidden_demo():
    spec, acs = _real()
    ask = _comp(spec, "/meds/:id", "ai_result")
    assert inv.ai_empty_reply(ask) == ""                      # 新模板：空白按「查衝突」不回覆
    inv.run(spec, acs, fix=True, strict=True)
    assert ask["initial"] == "查降血壓藥的衝突"                  # AC-4 只按「查衝突」就要看到「葡萄柚汁」
    assert "葡萄柚汁" in inv.ai_empty_reply(ask)
    sched = _comp(spec, "/add", "ai_result")
    assert "initial" not in sched                             # AC-11 是用說的，不靠 initial


def test_real_med_second_pass_is_stable():
    spec, acs = _real()
    inv.run(spec, acs, fix=True, strict=True)
    again = inv.run(spec, acs, fix=True, strict=True)
    assert not _fixed(again, "C13") and not _fixed(again, "C14") and not _left(again, "C13") and not _left(again, "C14")


# ================================================================ C13 整類
@pytest.mark.parametrize("voice,changed", [
    ({"label": "按住說話", "auto_send": True}, True),
    ({"label": "按住說話", "auto_send": False}, True),          # 寫 false 也拿掉（只留一種寫法）
    ({"label": "按住說話"}, False),
    (True, False),
    (None, False),
])
def test_auto_send_removed_any_shape(voice, changed):
    c = {"type": "ai_result", "button_label": "送出", "replies": [{"keywords": ["好"], "text": "很好"}], **({"voice": voice} if voice is not None else {})}
    spec = _spec([_page("首頁", "/", c)])
    r = inv.run(spec, [], fix=True, strict=True)
    assert bool([f for f in _fixed(r, "C13") if "留在框裡" in f[2]]) == changed
    assert not (isinstance(c.get("voice"), dict) and "auto_send" in c["voice"])


AI = {"type": "ai_result", "button_label": "分析", "samples": ["隨便聊聊", "今天心情很好"],
      "replies": [{"keywords": ["心情"], "text": "聽起來你今天很開心"}, {"keywords": ["睡"], "text": "要早點休息"}],
      "default_reply": "示範回覆：再多說一點"}


@pytest.mark.parametrize("ac,initial", [
    ("在首頁點擊「分析」後，顯示「聽起來你今天很開心」", "今天心情很好"),           # 第二段範例才命中
    ("點「分析」按鈕後，畫面出現「要早點休息」", "睡"),                          # 沒有範例命中 → 用關鍵字
    ("按下「分析」後出現「再多說一點」", "隨便聊聊"),                             # 要的是預設回覆 → 不命中任何關鍵字的範例
])
def test_one_click_gets_initial(ac, initial):
    c = copy.deepcopy(AI)
    spec = _spec([_page("首頁", "/", c)])
    r = inv.run(spec, [ac], fix=True, strict=True)
    assert c["initial"] == initial and _fixed(r, "C13")
    assert not _left(r, "C13")


@pytest.mark.parametrize("ac", [
    "在首頁輸入「今天心情很好」後點擊「分析」，顯示「聽起來你今天很開心」",
    "用語音說「今天心情很好」再按「分析」，顯示「聽起來你今天很開心」",
    "按麥克風說出心情後點「分析」，出現「聽起來你今天很開心」",
    "首頁顯示「分析」按鈕",                                                     # 沒有要回覆
    "點擊「儲存」後出現「已儲存」",                                               # 按的不是這個框
])
def test_no_initial_when_user_types_or_irrelevant(ac):
    c = copy.deepcopy(AI)
    inv.run(_spec([_page("首頁", "/", c)]), [ac], fix=True, strict=True)
    assert "initial" not in c


def test_existing_initial_that_hits_is_kept():
    c = dict(copy.deepcopy(AI), initial="我心情不錯")
    r = inv.run(_spec([_page("首頁", "/", c)]), ["點擊「分析」後，顯示「聽起來你今天很開心」"], fix=True, strict=True)
    assert c["initial"] == "我心情不錯" and not [f for f in _fixed(r, "C13") if "initial" in f[2] or "放在框裡" in f[2]]


def test_wrong_initial_is_replaced():
    c = dict(copy.deepcopy(AI), initial="我睡不好")
    inv.run(_spec([_page("首頁", "/", c)]), ["點擊「分析」後，顯示「聽起來你今天很開心」"], fix=True, strict=True)
    assert c["initial"] == "今天心情很好"


def test_no_sentence_can_reach_the_reply_is_reported():
    c = {"type": "ai_result", "button_label": "分析", "samples": ["今天心情很好"], "replies": [{"keywords": ["心情"], "text": "聽起來你今天很開心"}],
         "default_reply": "聽起來你今天很開心喔"}
    c["replies"].append({"keywords": [], "text": "只有這裡有的話"})
    r = inv.run(_spec([_page("首頁", "/", c)]), ["點擊「分析」後，顯示「只有這裡有的話」"], fix=True, strict=True)
    assert "initial" not in c and _left(r, "C13") and "samples 加一句" in _left(r, "C13")[0]


def test_c13_check_only_does_not_change_spec():
    c = dict(copy.deepcopy(AI), voice={"auto_send": True})
    spec = _spec([_page("首頁", "/", c)])
    before = copy.deepcopy(spec)
    r = inv.run(spec, ["點擊「分析」後，顯示「聽起來你今天很開心」"], fix=False)
    assert spec == before and any("auto_send" in m for m in _left(r, "C13"))


def test_ai_pick_matches_template():
    assert inv.ai_pick(AI, "我心情好") == "聽起來你今天很開心"
    assert inv.ai_pick(AI, "沒睡飽") == "要早點休息"
    assert inv.ai_pick(AI, "其他") == "示範回覆：再多說一點"
    assert inv.ai_empty_reply(AI) == "" and inv.ai_empty_reply(dict(AI, initial="  ")) == ""


def test_design_problems_never_asks_for_auto_send_or_first_sample():
    ac = "在首頁點擊麥克風後，顯示 AI 回覆結果「聽起來你今天很開心」"
    c = dict(copy.deepcopy(AI), voice={"sample_text": "今天心情很好"})
    probs = agent.design_problems(_design(_spec([_page("首頁", "/", c)])), None, ["AC-1"], [ac])
    assert not [p for p in probs if "auto_send" in p or "第一段 samples" in p]


def test_prompt_matches_new_ai_box_behaviour():
    assert '"auto_send":true' not in SYSTEM and "不要加 auto_send" in SYSTEM
    assert "請先打字或按麥克風說出你的問題" in SYSTEM and '"initial"' in SYSTEM
    assert "第一段 samples（或 initial）要命中" not in SYSTEM


# ================================================================ C14 真實：用藥小幫手提醒頁
def test_real_med_test_button_becomes_reminder():
    spec, acs = _real()
    r = inv.run(spec, acs, fix=True, strict=True)
    rem = _comp(spec, "/remind", "reminder")
    assert rem == {"type": "reminder", "collection": "meds", "title_field": "name", "time_field": "time",
                   "when": {"field": "status", "equals": "待服用"}, "test_label": "測試提醒",
                   "question": "{name}該吃了，已經吃了嗎？", "question_nan": "時間到矣，{name}食矣未？",
                   "confirm": {"label": "已吃", "field": "status", "value": "已吃", "message": "記好了"},
                   "snooze": {"label": "等一下再提醒", "seconds": 10, "message": "好，等一下再提醒你"},
                   "log": {"collection": "reminders", "values": {"title": "該吃藥了：{name}", "time": "{now}", "status": "已提醒"}}}
    labels = [c.get("label") for c in next(p for p in spec["pages"] if p["route"] == "/remind")["components"] if c.get("type") == "action_button"]
    assert labels == ["還沒吃", "通知照顧者"]                       # 其他一鍵鈕不動
    assert len(_fixed(r, "C14")) == 1 and "按「已吃」才記下" in _fixed(r, "C14")[0][2]
    assert not _left(r, "A2") and not [m for m in _left(r, "C10") if "AC-5" in m]


def test_real_med_reminder_texts_only_due_rows():
    spec, acs = _real()
    inv.run(spec, acs, fix=True, strict=True)
    rem = _comp(spec, "/remind", "reminder")
    texts = inv.reminder_texts(rem, spec["data_model"]["meds"]["rows"])
    assert "降血壓藥該吃了，已經吃了嗎？" in texts and "胃藥該吃了，已經吃了嗎？" in texts
    assert not [t for t in texts if t.startswith("維他命D")]             # 已吃的那筆不會跳
    assert {"已吃", "記好了", "等一下再提醒", "測試提醒", "目前沒有要提醒的"} <= set(texts)


def test_real_med_agent_sees_reminder_on_screen():
    spec, acs = _real()
    inv.run(spec, acs, fix=True, strict=True)
    d = _design(spec)
    assert "降血壓藥該吃了，已經吃了嗎？" in agent._visible_texts(d)
    assert {"測試提醒", "已吃", "等一下再提醒"} <= set(agent._clickable_labels(d))
    assert not [p for p in agent.design_problems(d, None, list(FX["acs"]), acs) if "reminder" in p and "不在可用清單" in p]


# ================================================================ C14 整類（不同點子）
def _remind_spec(col, title, label, value, btn="測試提醒", text="提醒：時間到了", rows=None, where_list=None, meta=None):
    rows = rows or [{"id": 1, title: "第一件", "status": "待辦", "time": "08:00"}, {"id": 2, title: "第二件", "status": value, "time": "12:00"}]
    lst = {"type": "list", "collection": col, "title_field": title, "subtitle_field": "status",
           "meta": meta if meta is not None else [{"field": "time", "label": "時間"}],
           "row_actions": [{"label": label, "kind": "set_field", "field": "status", "value": value, "when": {"field": "status", "equals": "待辦"}}]}
    ab = {"type": "action_button", "label": btn, "create": {"collection": "logs", "values": {"title": "第一件 時間到了", "time": "{now}"}}, "success_text": text}
    pages = [_page("首頁", "/", ab, *([] if where_list else [lst]))]
    if where_list:
        pages.append(_page("清單", "/list", lst))
    return _spec(pages, {col: {"rows": rows}, "logs": {"rows": []}})


@pytest.mark.parametrize("label,question", [
    ("已喝", "{title}該喝了，已經喝了嗎？"),
    ("已澆水", "{title}該澆水了，已經澆水了嗎？"),
    ("已完成", "{title}該完成了，已經完成了嗎？"),
    ("完成", "{title}的時間到了，要標成「完成」嗎？"),
    ("打勾", "{title}的時間到了，要標成「打勾」嗎？"),
])
def test_any_idea_becomes_reminder(label, question):
    spec = _remind_spec("items", "title", label, label)
    r = inv.run(spec, [], fix=True, strict=True)
    rem = _comp(spec, "/", "reminder")
    assert rem["question"] == question and rem["confirm"]["label"] == label and rem["confirm"]["value"] == label
    assert rem["when"] == {"field": "status", "equals": "待辦"} and rem["time_field"] == "time"
    assert rem["log"]["values"]["title"] == "{title} 時間到了"            # 寫死的那一筆換成跳窗那一筆
    assert rem["question_nan"] and _fixed(r, "C14")


def test_done_action_on_another_page_is_used():
    spec = _remind_spec("tasks", "name", "已完成", "已完成", where_list=True)
    inv.run(spec, [], fix=True, strict=True)
    assert _comp(spec, "/", "reminder")["collection"] == "tasks"


def test_no_time_meta_means_no_time_field():
    spec = _remind_spec("tasks", "name", "已完成", "已完成", meta=[])
    inv.run(spec, [], fix=True, strict=True)
    assert "time_field" not in _comp(spec, "/", "reminder")


@pytest.mark.parametrize("btn", ["新增提醒", "設定提醒", "關閉提醒", "取消提醒", "編輯提醒"])
def test_reminder_settings_buttons_are_not_converted(btn):
    spec = _remind_spec("tasks", "name", "已完成", "已完成", btn=btn, text="已儲存")
    r = inv.run(spec, [], fix=True, strict=True)
    assert not _fixed(r, "C14") and not [c for _, c in inv._comps(spec) if c.get("type") == "reminder"]


def test_non_reminder_button_untouched():
    spec = _remind_spec("tasks", "name", "已完成", "已完成", btn="通知家人", text="已送出")
    inv.run(spec, [], fix=True, strict=True)
    assert not [c for _, c in inv._comps(spec) if c.get("type") == "reminder"]


def test_reminder_without_done_action_is_reported_not_guessed():
    spec = _remind_spec("tasks", "name", "已完成", "已完成")
    spec["pages"][0]["components"][2].pop("row_actions")
    r = inv.run(spec, [], fix=True, strict=True)
    assert not [c for _, c in inv._comps(spec) if c.get("type") == "reminder"] and "reminder" in _left(r, "C14")[0]


def test_existing_reminder_means_nothing_to_do():
    spec = _remind_spec("tasks", "name", "已完成", "已完成")
    spec["pages"][0]["components"].append({"type": "reminder", "collection": "tasks", "title_field": "name", "question": "{name}做了嗎？",
                                           "confirm": {"label": "已完成", "field": "status", "value": "已完成"}})
    r = inv.run(spec, [], fix=True, strict=True)
    assert not _fixed(r, "C14") and not _left(r, "C14")


def test_ac_text_only_in_old_line_blocks_conversion():
    spec = _remind_spec("tasks", "name", "已完成", "已完成", text="記得做第一件事喔")
    r = inv.run(spec, ["點擊「測試提醒」後，出現「記得做第一件事喔」"], fix=True, strict=True)
    assert not [c for _, c in inv._comps(spec) if c.get("type") == "reminder"]
    assert "記得做第一件事喔" in _left(r, "C14")[0]


def test_ac_text_shown_by_reminder_allows_conversion():
    spec = _remind_spec("tasks", "name", "已完成", "已完成", text="第一件該完成了")
    inv.run(spec, ["點擊「測試提醒」後，出現「第一件」的提醒"], fix=True, strict=True)
    assert [c for _, c in inv._comps(spec) if c.get("type") == "reminder"]


def test_c14_check_only_does_not_change_spec():
    spec = _remind_spec("tasks", "name", "已完成", "已完成")
    before = copy.deepcopy(spec)
    r = inv.run(spec, [], fix=False)
    assert spec == before and _left(r, "C14")


# ================================================================ reminder 元件的檢查（A2、C7、C10 認得它）
def test_a2_requires_complete_confirm():
    rem = {"type": "reminder", "collection": "tasks", "title_field": "name", "question": "{name}做了嗎？", "confirm": {"label": "已完成"}}
    spec = _spec([_page("首頁", "/", rem)], {"tasks": {"rows": [{"id": 1, "name": "a"}]}})
    assert [m for m in _left(inv.run(spec, [], fix=False), "A2") if "confirm" in m]
    rem["confirm"].update(field="status", value="已完成")
    assert not _left(inv.run(spec, [], fix=False), "A2")
    rem["collection"] = "nope"
    assert [m for m in _left(inv.run(spec, [], fix=False), "A2") if "nope" in m]


def test_c7_adds_taigi_question_only_with_lang_switch():
    rem = {"type": "reminder", "collection": "tasks", "title_field": "name", "question": "{name}該做了，已經做了嗎？",
           "confirm": {"label": "已做", "field": "status", "value": "已做"}}
    spec = _spec([_page("首頁", "/", rem)], {"tasks": {"rows": [{"id": 1, "name": "a"}]}})
    inv.run(spec, [], fix=True, strict=True)
    assert "question_nan" not in rem
    spec["pages"][0]["components"][0]["lang_switch"] = True
    inv.run(spec, [], fix=True, strict=True)
    assert rem["question_nan"]


def test_c10_counts_reminder_button_as_pressable():
    rem = {"type": "reminder", "collection": "tasks", "title_field": "name", "test_label": "時間到了嗎",
           "question": "{name}該做了，已經做了嗎？", "confirm": {"label": "已做", "field": "status", "value": "已做"}}
    spec = _spec([_page("首頁", "/", rem)], {"tasks": {"rows": [{"id": 1, "name": "晨間伸展", "status": "待辦"}]}})
    r = inv.run(spec, ["點擊「時間到了嗎」後，出現「晨間伸展」的提醒"], fix=False)
    assert not _left(r, "C10")


@pytest.mark.parametrize("when,row,due", [
    (None, {"s": "x"}, True),
    ({"field": "s", "equals": "x"}, {"s": "x"}, True),
    ({"field": "s", "equals": "x"}, {"s": "y"}, False),
    ({"field": "s", "equals": ["x", "z"]}, {"s": "z"}, True),
    ({"equals": "x"}, {"s": "y"}, True),
])
def test_reminder_texts_when(when, row, due):
    c = {"question": "{n}?", "when": when} if when else {"question": "{n}?"}
    assert (("%s?" % row.get("n", "")) in inv.reminder_texts(c, [row])) == due


def test_reminder_texts_odd_shapes():
    assert "目前沒有要提醒的" in inv.reminder_texts({}, [])
    assert inv.reminder_texts({"question": "{a}", "confirm": "bad", "snooze": None}, ["bad", {"a": 1}])[0] == "1"


# ================================================================ 共通
def test_rule_order_and_plain():
    codes = [c for c, _ in inv.RULES]
    assert codes.index("C12") < codes.index("C13") < codes.index("C14") < codes.index("C7")
    assert "C13" not in inv.REWRITE and "C14" not in inv.REWRITE
    assert plain._INVARIANTS["C13"] and plain._INVARIANTS["C14"]
    assert "reminder" in inv.SUPPORTED and "reminder" in agent.COMPONENT_TYPES


def test_prompt_has_reminder():
    assert '{"type":"reminder"' in SYSTEM and "一律用 reminder" in SYSTEM


def test_system_chat_has_no_auto_send():
    c = agent._system_chat({"voice": True}, {}, {}, mark=False)
    assert c["voice"] and "auto_send" not in c["voice"]


def test_no_idea_words_in_c13_c14():
    names = ("c13", "c14", "ai_pick", "ai_empty_reply", "_ai_texts", "_done_action", "_when_ok", "reminder_question",
             "reminder_question_nan", "reminder_texts", "_templated")
    src = "".join("\n".join(x.split("#")[0] for x in inspect.getsource(getattr(inv, n)).split('"""')[-1].splitlines()) for n in names)
    src += "".join(getattr(inv, n).pattern for n in ("_ASKS_INPUT", "_REMIND", "_SET_REMIND", "_TIME_FIELD"))
    src += json.dumps(inv._SNOOZE, ensure_ascii=False)
    assert not [w for w in IDEA_WORDS if w in src]


# ================================================================ initial 範例提示（PM 12/23：預先填的問句要看得出是範例）
def test_prompt_mentions_initial_note():
    assert "這是範例問題，可以改成你要問的" in SYSTEM and '"initial_note"' in SYSTEM


@pytest.mark.parametrize("lang,note,has_nan", [(False, "範例，可以改", False), (True, "範例，可以改", True), (True, None, False)])
def test_c7_initial_note_taigi(lang, note, has_nan):
    c = dict(copy.deepcopy(AI), initial="今天心情很好", **({"initial_note": note} if note else {}))
    spec = _spec([_page("首頁", "/", c)])
    if lang:
        spec["pages"][0]["components"][0]["lang_switch"] = True
    inv.run(spec, [], fix=True, strict=True)
    assert bool(c.get("initial_note_nan")) == has_nan


def test_initial_note_counts_as_visible_text():
    c = dict(copy.deepcopy(AI), initial="今天心情很好", initial_note="這句可以自己改")
    assert "這句可以自己改" in agent._visible_texts(_design(_spec([_page("首頁", "/", c)])))


# ================================================================ search_notice（PM 12/23 問 AI 改真的回答：會上網查的框要先講、提醒不要輸入個資）
def test_real_med_lookup_boxes_get_search_notice():
    spec, acs = _real()
    inv.run(spec, acs, fix=True, strict=True)
    assert _comp(spec, "/meds/:id", "ai_result")["search_notice"] is True          # 範例「查降血壓藥的衝突」是查資料


@pytest.mark.parametrize("texts,want", [
    ({"label": "跟 AI 聊天", "placeholder": "輸入想跟 AI 說的話", "samples": ["你好"]}, False),
    ({"label": "問問看", "samples": ["捷運幾點收班"]}, True),                          # 只要一句是查資料
    ({"label": "問問看", "placeholder": "捷運幾點收班"}, True),
    ({"label": "我的花費", "samples": ["我這個月花了多少"]}, False),                   # 問自己的紀錄不上網
    ({"label": "幫我想點子", "samples": ["幫我想生日禮物"]}, False),
    ({}, False),
])
def test_search_notice_follows_runtime_classifier(texts, want):
    c = {"type": "ai_result", "button_label": "送出", "replies": [{"keywords": ["x"], "text": "y"}], **texts}
    assert inv.search_notice(c) is want
    r = inv.run(_spec([_page("首頁", "/", c)]), [], fix=True, strict=True)
    assert bool(c.get("search_notice")) is want and bool([f for f in _fixed(r, "C13") if "搜尋" in f[2]]) is want


def test_wrong_search_notice_is_removed_and_check_only_reports():
    c = {"type": "ai_result", "label": "跟 AI 聊天", "samples": ["你好"], "search_notice": True}
    spec = _spec([_page("首頁", "/", c)])
    assert [m for m in _left(inv.run(spec, [], fix=False), "C13") if "search_notice" in m] and c["search_notice"] is True
    inv.run(spec, [], fix=True, strict=True)
    assert "search_notice" not in c


def test_prompt_says_real_answers_and_no_search_notice_needed():
    assert "部署後問 AI 會真的回答" in SYSTEM and '"search_notice" 由系統' in SYSTEM


def test_no_idea_words_in_search_notice():
    src = inspect.getsource(inv.search_notice).split('"""')[-1]
    assert not [w for w in IDEA_WORDS if w in src]


@pytest.mark.parametrize("save_to", ["schedules", None])
def test_record_boxes_never_search(save_to):
    """PM 12/23：會存成紀錄的框一律不上網（執行期只有 search_notice 為 true 的框才上網）。"""
    c = {"type": "ai_result", "label": "問問看", "samples": ["捷運幾點收班"], **({"save_to": save_to} if save_to else {})}
    assert inv.search_notice(c) is (save_to is None)
    inv.run(_spec([_page("首頁", "/", c)], {"schedules": {"rows": []}}), [], fix=True, strict=True)
    assert bool(c.get("search_notice")) is (save_to is None)


def test_real_med_schedule_box_has_no_notice():
    spec, acs = _real()
    inv.run(spec, acs, fix=True, strict=True)
    assert "search_notice" not in _comp(spec, "/add", "ai_result")                 # 有 save_to、範例是直述句
