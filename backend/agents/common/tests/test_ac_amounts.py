"""PM 2026-12-20, voice bookkeeping: the AC said 「午餐 120 元」, the POC card shows 「午餐」 and 「NT$ 120」 in two columns.
#1 judges by meaning (same card → met, reason in the note); #0 writes item and amount apart and gives thresholds a value the demo
data reaches. Pure functions; no model."""
import json
from types import SimpleNamespace as NS

import pytest

from shared.schemas import IdeaBrief
from backend.agents.common.amounts import amount_parts, has_number, parts_in
from backend.agents.pm import mock as pm_mock
from backend.agents.pm.quality import COPY_TAG, ac_shape_issues, copy_warnings, validate_brief
from backend.agents.research import acceptance as A
from backend.agents.research import ownership

AC1 = "在首頁點擊語音輸入按鈕並確認示範語音後，記錄清單出現「午餐 120 元」且自動分類為餐飲"
CARD = '[data-testid=card]:has-text("午餐"):has-text("120")'


@pytest.mark.parametrize("text,parts", [
    ("午餐 120 元", ["午餐", "120"]), ("午餐120元", ["午餐", "120"]), ("NT$1,200 房租", ["房租", "1200"]), ("早餐 $85", ["早餐", "85"]),
    ("午餐 便當 90 塊", ["午餐", "便當", "90"]),
    ("共 3 筆", None), ("第 2 頁", None), ("預算已超支", None), ("120 元", None),          # no currency mark / nothing but the amount
    ("請問 250 元可以面交嗎？", None),                                                   # a message, not an item label
])
def test_amount_parts(text, parts):
    assert amount_parts(text) == parts


def test_numbers_match_whole_and_ignore_money_format():
    assert has_number("午餐 NT$ 120", "120") and has_number("120元", "120") and has_number("NT$ 1,200", "1200")
    assert not has_number("NT$ 1200", "120") and not has_number("12.05", "12") and not has_number("3120", "120")
    assert parts_in("午餐\nNT$ 120\n餐飲", ["午餐", "120"]) and not parts_in("晚餐 NT$ 120", ["午餐", "120"])


# ------------------------------------------------------------------ #1 acceptance
def test_same_card_assertion_covers_the_item_and_amount():
    c = NS(type="functional", description=AC1)
    same_card = {"steps": [{"action": "click", "selector": "testid=voice-btn"}, {"action": "assert_visible", "selector": CARD}]}
    literal = {"steps": [{"action": "assert_text", "value": "午餐 120 元"}]}
    apart = {"steps": [{"action": "assert_text", "value": "午餐"}, {"action": "assert_text", "value": "NT$ 120"}]}
    assert A.uncovered_strings(c, same_card) == [] and A.uncovered_strings(c, literal) == []
    assert A.uncovered_strings(c, apart) == ["午餐 120 元"]            # page-wide, maybe two cards: left to the judge (by meaning)
    assert A.semantic_matches(c, same_card) == ["「午餐 120 元」＝同一張卡片／同一列有「午餐」與金額 120"]
    assert A.semantic_matches(c, literal) == []


def test_program_pass_names_the_semantic_match_as_its_reason():
    c = NS(type="functional", description=AC1)
    plan = {"deterministic": True, "steps": [{"action": "click", "selector": "testid=voice-btn"}, {"action": "assert_visible", "selector": CARD}]}
    ok = {"visible_text": "午餐\nNT$ 120\n餐飲", "url": "http://x/#/", "ok": True, "action": "assert_visible"}
    res = {"steps": [{"visible_text": "近期記錄", "url": "http://x/#/", "ok": True, "action": "goto"},
                     {"visible_text": "午餐 NT$ 120", "url": "http://x/#/", "ok": True, "action": "click"}, ok]}
    v = A.deterministic_verdict(c, plan, res, [], None)
    assert v["status"] == "pass" and "依語意比對" in v["note"] and "「午餐」與金額 120" in v["note"]
    res["steps"][2] = {**ok, "ok": False}
    assert A.deterministic_verdict(c, plan, res, [], None) is None      # the card is not there: the judge decides, never a program pass


def test_split_result_already_on_screen_is_not_proof():
    c = NS(type="functional", description=AC1)
    steps = [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=voice-btn"}, {"action": "assert_visible", "selector": CARD}]
    page = lambda t: {"visible_text": t, "url": "http://x/#/", "ok": True}
    res = {"steps": [page("午餐 NT$ 120 餐飲"), page("午餐 NT$ 120 餐飲"), page("午餐 NT$ 120 餐飲")]}
    assert A.preexisting_results(c, steps, res) == ["午餐 120 元"]      # the demo data already had it, nothing was added
    res["steps"][1] = res["steps"][2] = page("午餐 NT$ 120 餐飲 午餐 NT$ 120 餐飲")
    assert A.preexisting_results(c, steps, res) == []                   # the voice input added a second 午餐 card
    res = {"steps": [page("近期記錄"), page("午餐 NT$ 120"), page("午餐 NT$ 120")]}
    assert A.preexisting_results(c, steps, res) == []


def test_typing_a_piece_of_the_expected_record_is_self_fulfilling():
    voice = NS(type="functional", description=AC1)
    steps = [{"action": "click", "selector": "testid=voice-btn"}, {"action": "fill", "selector": "input[name=item]", "value": "午餐"},
             {"action": "fill", "selector": "input[name=amount]", "value": "120"}]
    assert A.self_fulfilling_fills(voice, steps) == [1, 2]                     # the item and the amount: both typed by the check
    typed = NS(type="functional", description="在記帳頁輸入項目「午餐」、金額「120」並按「新增」後，清單出現「午餐 120 元」")
    assert A.self_fulfilling_fills(typed, steps[1:]) == []               # the AC asks the user to type them (記帳 / 記錄 is not 錄音)


def test_spec_presence_reads_the_item_and_amount_apart():
    spec = {"app_name": "聲速記帳", "pages": [], "data_model": {"records": {"rows": [{"item": "午餐", "amount": 120, "category": "餐飲"}]}}}
    assert ownership.text_in_spec("午餐 120 元", spec)                    # no 「元」 in the spec: still there (no UIUX blame)
    assert not ownership.text_in_spec("晚餐 120 元", spec)


def test_judge_and_planner_prompts_carry_the_meaning_rule():
    assert "依語意比對" in A.JUDGE_SYSTEM and "同一張卡片" in A.JUDGE_SYSTEM and "判斷理由" in A.JUDGE_SYSTEM
    assert ':has-text("項目A"):has-text("120")' in A.PLAN_SYSTEM


# ------------------------------------------------------------------ #0 writing ACs
def _brief(*descs):
    b = json.loads(json.dumps(pm_mock.BRIEF))
    for i, d in enumerate(descs):
        b["acceptance_criteria"][i]["description"] = d
    return IdeaBrief.model_validate(b)


def test_mock_brief_has_no_shape_issues():
    assert ac_shape_issues(IdeaBrief.model_validate(pm_mock.BRIEF)) == []


def test_glued_item_and_amount_must_be_written_apart():
    issues = ac_shape_issues(_brief(AC1))
    assert len(issues) == 1 and issues[0].startswith(COPY_TAG) and "AC-1" in issues[0] and "項目「午餐」、金額 120" in issues[0]
    assert ac_shape_issues(_brief("在首頁點擊語音輸入按鈕並確認示範語音後，清單出現項目「午餐」、金額 120 的記錄，分類為餐飲")) == []
    chat = "在聊天室輸入框輸入「請問 250 元可以面交嗎？」後按送出，聊天紀錄出現「請問 250 元可以面交嗎？」"
    assert ac_shape_issues(_brief(chat)) == []


@pytest.mark.parametrize("desc,why", [
    ("在預算設定區域輸入預算金額「5000」並按「儲存」後，當累計花費超過上限時出現「預算已超支」提醒狀態", "等資料累積"),   # the real run
    ("在預算頁設定預算並按「儲存」後，花費超過預算時顯示超支提醒", "要寫出觸發條件和數值"),
    ("在預算頁把預算改成「5000」並按「儲存」後，出現「預算已超支」提醒", "太高"),
])
def test_threshold_acs_need_a_value_the_demo_data_reaches(desc, why):
    issues = ac_shape_issues(_brief(desc))
    assert len(issues) == 1 and why in issues[0] and issues[0].startswith(COPY_TAG), issues


@pytest.mark.parametrize("desc", [
    "在預算頁把預算改成「1000」並按「儲存」後，出現「預算已超支」提醒",                      # the PM's example
    "在預算頁把預算改成「3000」並按「儲存」，再新增一筆金額 3500 的支出後，出現「預算已超支」",  # the AC adds the crossing record
    "在庫存頁把「牛奶」的庫存改成「1」並按「儲存」後，出現「庫存不足」提醒",
])
def test_good_threshold_acs_pass(desc):
    b = _brief(desc)
    assert ac_shape_issues(b) == []
    assert not [w for w in copy_warnings(b, "我想做記帳") if "預算已超支" in w or "庫存不足" in w]   # the alert is the feature


def test_shape_issues_reach_the_repair_but_never_escalate():
    issues = validate_brief(_brief(AC1))
    assert any("黏成一串" in i for i in issues) and all(i.startswith(COPY_TAG) for i in issues if "黏成一串" in i)


# ------------------------------------------------------------------ any idea (PM 2026-12-20, 12-idea batch)
@pytest.mark.parametrize("desc", [
    "報名人數達到上限 30 人時顯示「已額滿」",                       # club sign-up: demo data is never exactly 30
    "今天攝取熱量超過 2000 大卡時顯示「超標」",                     # nutrition
    "答錯 3 次以上時單字顯示在「待加強」",                           # flash cards
    "排班人數低於 2 人時顯示「人手不足」",                           # volunteer shifts
])
def test_number_thresholds_of_any_idea_need_one_trigger_action(desc):
    issues = ac_shape_issues(_brief(desc))
    assert len(issues) == 1 and "沒有寫出由哪個操作觸發" in issues[0] and issues[0].startswith(COPY_TAG), issues
    assert "預算" not in issues[0] and "〈上限〉" in issues[0]                                  # no idea-specific example


@pytest.mark.parametrize("desc", [
    "在設定頁把每日熱量上限改成「300」並按「儲存」後，出現「已超標」",
    "在活動頁把名額改成「1」並按「儲存」，再點擊「報名」後，顯示「已額滿」",
    "在首頁顯示 3 張以上的卡片",                                      # a count, not a threshold
    "在點名頁點擊「小明」後，出席人數變成 1",
])
def test_triggered_thresholds_and_plain_counts_pass(desc):
    b = _brief(desc)
    assert ac_shape_issues(b) == []
    assert not [w for w in copy_warnings(b, "") if "已超標" in w or "已額滿" in w]                # the alert is the feature
