"""Template changes PM 12/23 (UIUX / Dev B): ai_result no longer answers an empty box with demo content, and the new reminder
component (pop-up + confirm). The acceptance prompt describes both; coverage knows the reminder's buttons; smoke knows the component."""
import os

os.environ.setdefault("LLM_MOCK", "1")

from backend.agents.research import acceptance, coverage, smoke  # noqa: E402

REMINDER = {"type": "reminder", "collection": "meds", "title_field": "name", "time_field": "time",
            "when": {"field": "status", "equals": "待服用"}, "test_label": "測試提醒", "question": "{name}該吃了，已經吃了嗎？",
            "confirm": {"label": "已吃", "field": "status", "value": "已吃", "message": "已記下：吃過了"},
            "snooze": {"label": "等一下再提醒", "seconds": 5, "message": "好，等一下再提醒你"}}
SPEC = {"nav": [{"label": "首頁", "to": "/"}], "pages": [{"name": "首頁", "route": "/", "components": [
    REMINDER, {"type": "list", "collection": "meds", "fields": ["name", "status"]}]}]}
AC = "在首頁點擊「測試提醒」，跳出視窗後點擊「已吃」，今天的藥列表狀態顯示「已吃」"
PLAN = [{"action": "goto", "value": ""},
        {"action": "click", "selector": "testid=reminder-test-btn"},
        {"action": "click", "selector": "testid=reminder-confirm", "expect_change": True},
        {"action": "assert_text", "selector": "testid=reminder-status", "value": "已記下：吃過了"}]


def test_the_prompt_no_longer_promises_demo_content_for_an_empty_box():
    p = acceptance.PLAN_SYSTEM
    assert "已使用示範內容" not in p and "請先打字或按麥克風說出你的問題" in p and "initial" in p
    assert "不會自己送出" in p
    assert "ai-empty-note" in p and "ai-initial-note" in p and "testid=ai-reply" in p and "不要斷言輸入框被清空" in p


def test_the_prompt_describes_the_reminder():
    p = acceptance.PLAN_SYSTEM
    for tid in ("reminder-test-btn", "reminder-dialog", "reminder-question", "reminder-confirm", "reminder-snooze", "reminder-status"):
        assert tid in p
    assert "目前沒有要提醒的" in p and "alertdialog" in p


def test_page_controls_list_the_three_buttons_with_nested_labels_and_defaults():
    ctl = coverage.page_controls(SPEC, "/")
    assert ("測試提醒", "testid=reminder-test-btn") in ctl and ("已吃", "testid=reminder-confirm") in ctl
    assert ("等一下再提醒", "testid=reminder-snooze") in ctl
    bare = {"pages": [{"name": "首頁", "route": "/", "components": [{"type": "reminder", "confirm": {"label": "已完成"}}]}]}
    assert coverage.page_controls(bare, "/") == [("測試提醒", "testid=reminder-test-btn"), ("已完成", "testid=reminder-confirm"),
                                                 ("等一下再提醒", "testid=reminder-snooze")]


def test_clicks_on_the_reminder_buttons_satisfy_the_criterion():
    assert coverage.missing_actions(AC, PLAN, SPEC) == []


def test_a_click_on_another_label_does_not_count():
    other = {**SPEC, "pages": [{**SPEC["pages"][0], "components": [{**REMINDER, "confirm": {**REMINDER["confirm"], "label": "完成了"}}]}]}
    assert coverage.missing_actions(AC, PLAN, other) == ["點擊「已吃」"]


def test_a_skipped_confirm_click_is_inserted_by_code():
    plan = [s for s in PLAN if "reminder-confirm" not in s.get("selector", "")]
    assert coverage.missing_actions(AC, plan, SPEC) == ["點擊「已吃」"]
    steps, added, _ = coverage.insert_missing_clicks(AC, plan, SPEC)
    assert added == ["點擊「已吃」"]
    sels = [s.get("selector") for s in steps]
    assert sels.index("testid=reminder-confirm") == sels.index("testid=reminder-test-btn") + 1
    assert coverage.missing_actions(AC, steps, SPEC) == []


def test_smoke_knows_the_component():
    audit = {"pages": [], "controls": [{"route": "/", "testid": "reminder-test-btn"}]}
    assert smoke.dom_components(audit, "/") == {"reminder"}
    assert smoke.spec_offers("提醒我吃藥", "/", "", SPEC) == "reminder"
