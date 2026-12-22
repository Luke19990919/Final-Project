"""Ownership looks at the criterion's own page first (PM 12/22, claude1 prj_31867994e3 AC-6 / AC-7).
The settings page's 「儲存」 form has one optional field, but the home page's 「儲存」 form (required 「項目」「金額」) was blamed and the
failures went to UIUX. Fixture: the real design spec and criteria of that run (fixtures/claude1_prj_31867994e3.json)."""
import copy
import json
import os
from pathlib import Path

import pytest

os.environ.setdefault("LLM_MOCK", "1")

from backend.agents.research.ownership import _ac_pages, decide, one_click_vs_form  # noqa: E402

FIX = json.loads((Path(__file__).parent / "fixtures" / "claude1_prj_31867994e3.json").read_text(encoding="utf-8"))
SPEC = FIX["design_spec"]
AC = {a["id"]: a["description"] for a in FIX["acceptance_criteria"]}


def _run(*texts):
    return {"steps": [{"visible_text": t, "ok": True} for t in texts]}


def test_fixture_is_the_reported_case():
    assert "設定頁" in AC["AC-6"] and "設定頁" in AC["AC-7"]
    for k in ("AC-6", "AC-7"):
        assert FIX["reported"][k]["owner"] == "uiux" and "「項目」、「金額」必填" in FIX["reported"][k]["note"]
    forms = {p["route"]: [c for c in p["components"] if c.get("type") == "form"] for p in SPEC["pages"]}
    assert [f["submit_label"] for f in forms["/settings"]] == ["儲存"] and [f["submit_label"] for f in forms["/"]] == ["儲存"]
    assert not any(fd.get("required") for fd in forms["/settings"][0]["fields"])


@pytest.mark.parametrize("ac", ["AC-6", "AC-7"])
@pytest.mark.parametrize("route", ["/settings", "/"])           # the page the run was on, right or wrong
def test_settings_criteria_are_not_blamed_on_the_home_form(ac, route):
    assert one_click_vs_form(AC[ac], SPEC, route) is None
    plan = {"steps": [{"action": "goto", "value": "#/settings"}, {"action": "fill", "value": "100"},
                      {"action": "click", "selector": "testid=save"}]}
    d = decide(AC[ac], plan, _run("預算設定 每月預算", "預算設定 每月預算 100", "預算已儲存 預算還剩 7,101 元"), {"owner": "dev"},
               SPEC, route)
    assert not d or ("項目" not in d[1] and "一鍵" not in d[1])


def test_the_criterions_page_comes_first_even_without_a_value():
    """Same-named 「儲存」 on two pages: a press-only criterion on the settings page is judged by the settings form only."""
    assert [p["route"] for p in _ac_pages(SPEC, "在設定頁按「儲存」後，出現「預算已儲存」", "/settings")] == ["/settings"]
    assert one_click_vs_form("在設定頁按「儲存」後，出現「預算已儲存」", SPEC, "/settings") is None
    assert one_click_vs_form("在設定頁按「儲存」後，出現「預算已儲存」", SPEC, "/") is None


def test_reverse_the_home_form_is_still_blamed_for_a_home_press_only_criterion():
    why = one_click_vs_form("在首頁按「儲存」後，出現「已記下」", SPEC, "/")
    assert why and "「項目」" in why and "「金額」" in why and "action_button" in why


def test_reverse_a_required_field_on_the_settings_form_is_still_blamed():
    spec = copy.deepcopy(SPEC)
    form = next(c for p in spec["pages"] if p["route"] == "/settings" for c in p["components"] if c.get("type") == "form")
    form["fields"].append({"name": "note", "label": "備註", "type": "text", "required": True})
    why = one_click_vs_form("在設定頁按「儲存」後，出現「預算已儲存」", spec, "/settings")
    assert why and "「備註」" in why and "「項目」" not in why     # the settings form's own field, not the home form's


def test_a_field_the_criterion_names_is_not_counted_as_skipped():
    spec = copy.deepcopy(SPEC)
    form = next(c for p in spec["pages"] if p["route"] == "/settings" for c in p["components"] if c.get("type") == "form")
    form["fields"][0]["required"] = True                                 # 「每月預算」 required
    assert one_click_vs_form("在設定頁確認每月預算後按「儲存」，出現「預算已儲存」", spec, "/settings") is None


def test_a_form_on_another_page_still_counts_when_the_criterions_page_has_none():
    """The old behaviour stays for a button that leads to another page's form (prj_145f3f7bde AC-4)."""
    why = one_click_vs_form("在統計頁按「儲存」後，出現「已記下」", SPEC, "/stats")
    assert why and "「項目」" in why


# ---------------------------------------------------------------- the shared parser (coverage.ac_actions; UIUX C10 uses it too)
def test_setting_a_value_is_a_fill_in_the_action_part_only():
    from backend.agents.research.coverage import ac_actions
    acts = ac_actions(AC["AC-6"])
    assert [(a["kind"], a["target"]) for a in acts] == [("fill", "100"), ("click", "儲存")] and acts[0]["set"]
    assert [(a["kind"], a["target"]) for a in ac_actions("每月預算改成「100」並按「儲存」後顯示提醒")] == [("fill", "100"), ("click", "儲存")]
    for result in ("按「完成」後，狀態改成「已完成」", "畫面上狀態改成「已完成」", "系統自動改成「已過期」", "狀態會改成「已完成」"):
        assert not any(a["kind"] == "fill" for a in ac_actions(result)), result
    assert [a["target"] for a in ac_actions("把提醒時間設為「08:00」，按「儲存」後列表顯示「08:00」")] == ["08:00", "儲存"]


def test_a_plan_that_never_enters_the_set_value_is_caught():
    from backend.agents.research.coverage import missing_actions
    save = {"action": "click", "selector": "text=儲存"}
    skipped = [{"action": "goto", "value": "#/settings"}, save]
    typed = [{"action": "goto", "value": "#/settings"}, {"action": "fill", "selector": "testid=amount", "value": "100"}, save]
    assert any("100" in m for m in missing_actions(AC["AC-6"], skipped, SPEC))
    assert missing_actions(AC["AC-6"], typed, SPEC) == []
    picked = [{"action": "goto", "value": "#/"}, {"action": "select", "selector": "testid=size", "value": "大"}]
    assert missing_actions("把字體大小調成「大」，標題變大", picked, SPEC) == []      # picked from a list is fine too
