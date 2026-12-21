"""PM 2026-12-20: a brief repair fixes the named ACs only. The real lite repair (threshold check, voice bookkeeping) turned
「在首頁檢視記帳清單時，每筆收支項目旁邊均正確顯示對應的 Emoji 表情符號」 into 「在首頁點擊新增分類按鈕並輸入「咖啡」後…「☕」」:
a flow nobody asked for. keep_scope() puts the earlier AC back. No model."""
import json

from shared.schemas import IdeaBrief
from backend.agents.pm import agent as PMA
from backend.agents.pm import mock as pm_mock
from backend.agents.pm.quality import flow_targets, keep_scope
from backend.agents.pm.scope import FEATURE_TAG

IDEA = "我想要做一個記帳應用程式可以用語音輸入的方式記錄的消費與支出，用不同的emoji，還要有預算超支提醒"
MUST = ["語音輸入記帳", "綠色顯示收入與紅色顯示支出", "收支項目顯示 Emoji 表情符號", "預算超支提醒"]
FIRST = [  # the real first draft (raw_call_1), as functional / visual
    ("AC-1", "functional", MUST[0], "在首頁點擊語音輸入按鈕後，記帳清單出現項目「午餐」、金額 150 的記錄"),
    ("AC-2", "functional", MUST[1], "在首頁點擊新增收入按鈕後，記帳清單出現項目「薪水」、金額 30000 的記錄，且金額文字呈現綠色"),
    ("AC-3", "functional", MUST[1], "在首頁點擊新增支出按鈕後，記帳清單出現項目「晚餐」、金額 200 的記錄，且金額文字呈現紅色"),
    ("AC-4", "functional", MUST[2], "在首頁檢視記帳清單時，每筆收支項目旁邊均正確顯示對應的 Emoji 表情符號"),
    ("AC-5", "functional", MUST[3], "在設定頁把預算改成「100」並按儲存後，首頁立即出現超支提醒"),
    ("AC-6", "visual", None, "首頁上方固定顯示導覽列與目前總預算金額資訊"),
    ("AC-7", "visual", None, "記帳清單的每筆卡片統一包含項目名稱、金額數值、收支狀態與 Emoji 欄位"),
    ("AC-8", "visual", None, "當記帳清單為空時，畫面上顯示提示文字與引導新增的說明"),
]
INVENTED = "在首頁點擊新增分類按鈕並輸入「咖啡」後，清單項目旁邊出現「☕」的 Emoji"          # the real repair (raw_call_2)
FAIR = "在首頁點擊語音輸入按鈕後，記帳清單出現項目「咖啡」、金額 60 的記錄，項目旁邊出現「☕」"   # uses a flow that was already there
ISSUE = "must_have「收支項目顯示 Emoji 表情符號」's functional criteria have no concrete test string in 「」 (what to type / click and what text appears)"


def _brief(acs, must=MUST):
    b = json.loads(json.dumps(pm_mock.BRIEF))
    b["must_have"] = list(must)
    b["acceptance_criteria"] = [{"id": i, "type": t, "maps_to_feature": f, "description": d} for i, t, f, d in acs]
    return IdeaBrief.model_validate(b)


def _with(acs, **changes):
    return [(i, t, f, changes.get(i, d)) for i, t, f, d in acs]


def test_flow_targets_are_operations_not_test_data():
    assert flow_targets(INVENTED) == ["新增分類"]
    assert flow_targets("在設定頁把預算改成「100」並按「儲存」後，出現「預算已超支」") == ["儲存"]        # pages are not counted
    assert flow_targets("在首頁切換至統計頁籤後，畫面顯示圖表") == ["統計"]


def test_a_button_named_after_a_feature_is_not_invented():
    acs = _with(FIRST, **{"AC-5": "在首頁點擊預算超支提醒設定按鈕並輸入「100」後，出現「預算已超支」"})
    out, notes = keep_scope(_brief(FIRST), _brief(acs), [ISSUE], IDEA)
    assert notes == [] and "預算超支提醒設定按鈕" in out.acceptance_criteria[4].description


def test_the_invented_flow_is_dropped_and_the_earlier_ac_kept():
    before, after = _brief(FIRST), _brief(_with(FIRST, **{"AC-4": INVENTED}))
    out, notes = keep_scope(before, after, [ISSUE], IDEA)
    assert out.acceptance_criteria[3].description == FIRST[3][3]
    assert len(notes) == 1 and "AC-4" in notes[0] and "新增分類" in notes[0] and "用原本那條" in notes[0]


def test_a_fix_with_an_existing_flow_and_new_test_data_stays():
    before, after = _brief(FIRST), _brief(_with(FIRST, **{"AC-4": FAIR}))
    out, notes = keep_scope(before, after, [ISSUE], IDEA)
    assert out.acceptance_criteria[3].description == FAIR and notes == []


def test_something_the_user_said_is_not_invented():
    before = _brief(FIRST)
    after = _brief(_with(FIRST, **{"AC-4": "在首頁點擊新增分類按鈕並輸入「咖啡」後，清單出現「☕」"}))
    out, notes = keep_scope(before, after, [ISSUE], IDEA + "，可以自己新增分類")
    assert notes == [] and "新增分類" in out.acceptance_criteria[3].description


def test_added_features_and_acs_are_dropped_unless_an_issue_asked_for_them():
    before = _brief(FIRST)
    more = FIRST + [("AC-9", "functional", "匯出報表", "在首頁點擊匯出按鈕後，下載「收支.csv」")]
    after = _brief(more, must=MUST + ["匯出報表"])
    out, notes = keep_scope(before, after, [ISSUE], IDEA)
    assert out.must_have == MUST and [a.id for a in out.acceptance_criteria] == [a[0] for a in FIRST]
    assert any("匯出報表" in n for n in notes) and any("AC-9" in n for n in notes)
    # an issue about the features themselves may change them; an issue asking for more ACs may add one (with known flows)
    renamed = _brief(FIRST, must=MUST[:3] + ["預算超支時提醒"])
    out, _ = keep_scope(before, renamed, [f"{FEATURE_TAG} must_have「預算超支提醒」…"], IDEA)
    assert out.must_have[-1] == "預算超支時提醒"
    ok_more = FIRST + [("AC-9", "visual", None, "記帳清單的收入金額是綠色、支出金額是紅色")]
    out, notes = keep_scope(_brief(FIRST[:7]), _brief(ok_more[:7] + ok_more[8:]), ["acceptance_criteria should have 8-15 items (currently 7)"], IDEA)
    assert [a.id for a in out.acceptance_criteria][-1] == "AC-9" and notes == []


def test_more_acs_without_a_reason_drop_the_new_one_not_an_original():
    before = _brief(FIRST)
    after = _brief(FIRST[:4] + [("AC-5", "functional", MUST[3], "在設定頁把預算改成「100」並按儲存後，首頁出現「預算已超支」提醒")]
                   + [("AC-6", "functional", MUST[3], "在設定頁把預算改成「50」並按儲存後，首頁出現「預算已超支」提醒")] + FIRST[5:])
    out, notes = keep_scope(before, after, [ISSUE], IDEA)
    assert len(out.acceptance_criteria) == 8 and "「50」" not in " ".join(a.description for a in out.acceptance_criteria)
    assert [a.description for a in out.acceptance_criteria][5:] == [d for *_, d in FIRST[5:]]


def test_make_brief_applies_the_guard_after_the_repair(monkeypatch):
    replies = iter([_brief(FIRST), _brief(_with(FIRST, **{"AC-4": INVENTED}))])
    seen = []
    monkeypatch.setattr(PMA, "complete_json", lambda msgs, *a, **k: seen.append(msgs[-1]["content"]) or next(replies))
    monkeypatch.setattr(PMA, "_tier", lambda *a: "default")             # one repair at most (PM_TIER=default behaviour)
    st = {"project_id": "p", "idea": IDEA, "pm": {"history": [], "start_now": True}}
    brief = PMA._make_brief(st)
    assert brief.acceptance_criteria[3].description == FIRST[3][3]
    assert any("新增分類" in n for n in st["pm"]["repair_kept_back"])
    assert "不可新增使用者沒提過的功能" in seen[-1] and "只修上面點名的問題" in seen[-1]


# ------------------------------------------------------------------ PM 2026-12-20: an AC put back never escalates to Flash
from backend.agents.pm.quality import kept_back_issue, kept_back_warnings  # noqa: E402

WARN4 = "第 4 條 AC 仍缺少測試字串（自動修正時加了使用者沒提過的操作，已改回原本那條）"


def _run(monkeypatch, replies):
    calls, notes = [], []
    it = iter(replies)

    def fake_cj(msgs, model_cls=None, *, tier, tag="", **kw):
        calls.append(tier)
        return next(it)
    monkeypatch.setattr(PMA, "complete_json", fake_cj)
    monkeypatch.setattr(PMA, "_tier", lambda *a: "cheap")            # the default: a 2nd repair would go to Flash
    monkeypatch.setattr(PMA, "can_use", lambda tier: True)
    monkeypatch.setattr(PMA, "notify", lambda pid, agent, msg: notes.append(msg))
    st = {"project_id": "p", "idea": IDEA, "pm": {"history": [], "start_now": True}}
    return PMA._make_brief(st), st["pm"], calls, notes


def test_only_the_put_back_ac_still_failing_keeps_lite_and_says_so(monkeypatch):
    brief, pm, calls, notes = _run(monkeypatch, [_brief(FIRST), _brief(_with(FIRST, **{"AC-4": INVENTED}))])
    assert calls == ["cheap", "cheap"] and "正在補強需求摘要" not in notes and not pm.get("escalations")   # no Flash
    assert brief.acceptance_criteria[3].description == FIRST[3][3]
    assert pm["kept_back_warnings"] == [WARN4] and WARN4 in pm["quality_warning"]


def test_another_problem_still_escalates_as_before(monkeypatch):
    vague = _with(FIRST, **{"AC-8": "畫面要好看、操作流暢"})
    fixed = _with(FIRST, **{"AC-4": FAIR})
    brief, pm, calls, notes = _run(monkeypatch, [_brief(vague), _brief(_with(vague, **{"AC-4": INVENTED})), _brief(fixed)])
    assert calls == ["cheap", "cheap", "strong"] and "正在補強需求摘要" in notes         # AC-8 is not a put-back AC
    assert brief.acceptance_criteria[3].description == FAIR and pm["kept_back_warnings"] == []


def test_kept_back_warnings_are_plain():
    track = {"ids": {"AC-4", "AC-9"}, "features": {MUST[2], "匯出報表"}}
    b = _brief(FIRST)
    assert kept_back_issue(ISSUE, track) and kept_back_issue("AC-4 is too short to check: x", track)
    assert not kept_back_issue("AC-40 is too short to check: x", track) and not kept_back_issue(ISSUE, None)
    assert kept_back_warnings(b, [ISSUE, "AC-4 uses vague words ['好看']; rewrite", "AC-8 is too short to check: x",
                                  "must_have「匯出報表」has no matching functional criterion (maps_to_feature must match it word for word)"], track) == [
        WARN4, "第 4 條 AC 用了模糊詞（自動修正時加了使用者沒提過的操作，已改回原本那條）",
        "必要功能「匯出報表」仍沒有對應的驗收條件（自動修正多加的條目用了使用者沒提過的操作，已丟掉）"]


def test_the_warning_reaches_the_brief_once_the_schema_has_the_field(monkeypatch):
    assert "quality_warnings" in IdeaBrief.model_fields                  # architect added it (2026-12-20)
    brief, pm, _, _ = _run(monkeypatch, [_brief(FIRST), _brief(_with(FIRST, **{"AC-4": INVENTED}))])
    st = {"project_id": "p", "idea": IDEA, "pm": pm}
    PMA._finish(st, brief)
    assert st["idea_brief"]["quality_warnings"] == [WARN4]
    brief, pm, _, _ = _run(monkeypatch, [_brief(_with(FIRST, **{"AC-4": FAIR}))])     # nothing put back → no warning
    st = {"project_id": "p", "idea": IDEA, "pm": pm}
    PMA._finish(st, brief)
    assert st["idea_brief"]["quality_warnings"] == []
