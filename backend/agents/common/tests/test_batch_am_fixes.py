"""2026-12-21 morning real batch (PM): four failure classes, fixed generically.

1. ownership: a value the acceptance run typed itself is never a spec gap (pet project AC-3 / AC-8)
2. escalation to the strong model must fit inside the step's time limit (voice bookkeeping #0)
3. a click the criterion names but the plan skipped is inserted by code before running (club project AC-1)
4. SMOKE search: only real inputs are search boxes; none found → skipped with a note, not a failure

Test data may carry idea words (they come from the failed projects); production code must not.
"""
import json
import os
import time

os.environ.setdefault("LLM_MOCK", "1")

# ---------------------------------------------------------------- 1. typed values are the developer's
# the real logs page of prj_2d3fbf124a (pet care): a form whose title field only has a placeholder, and a list with other rows
_PET_SPEC = {
    "app_name": "毛孩管家",
    "nav": [{"label": "首頁", "to": "/"}, {"label": "健康日誌", "to": "/logs"}],
    "data_model": {"logs": {"rows": [{"id": 1, "title": "晨間散步狀況", "content": "早上吃完飼料很有精神。", "date": "2027-05-01"},
                                     {"id": 2, "title": "午後點心時間", "content": "把整碗飼料都吃光光了。", "date": "2027-05-02"}]}},
    "pages": [{"name": "健康日誌頁", "route": "/logs", "components": [
        {"type": "navbar", "title": "健康日誌", "back": {"label": "返回", "to": "/"}},
        {"type": "section_title", "text": "新增健康日誌"},
        {"type": "form", "collection": "logs", "submit_label": "儲存", "success_message": "健康日誌已儲存", "success_to": "/logs",
         "fields": [{"name": "title", "label": "標題", "type": "text", "required": True, "placeholder": "例：今天食慾很好"},
                    {"name": "content", "label": "內容說明", "type": "textarea", "required": True, "placeholder": "記錄今天寶貝的狀況..."}]},
        {"type": "list", "collection": "logs", "section": "日誌列表", "title_field": "title", "subtitle_field": "content"}],
        "copy": {"empty": "目前沒有健康日誌"}}],
}


def _pet_case(value: str):
    desc = f"在健康日誌頁輸入標題「{value}」並按儲存後，日誌列表出現標題「{value}」"
    plan = {"steps": [{"action": "goto", "value": "#/logs"},
                      {"action": "fill", "selector": "input[name=title]", "value": value},
                      {"action": "fill", "selector": "textarea[name=content]", "value": "記錄今天寶貝的狀況..."},
                      {"action": "click", "selector": "role=button[name=儲存]", "expect_change": True},
                      {"action": "assert_visible", "selector": f'[data-testid=logs-list-2] [data-component=list]:has-text("{value}")'}]}
    res = {"steps": [{"ok": True}, {"ok": True}, {"ok": True}, {"ok": True}, {"ok": False, "error": "not visible"}]}
    return desc, plan, res


def test_pet_ac3_typed_title_not_shown_is_dev_not_spec_gap():
    from backend.agents.research.ownership import decide
    desc, plan, res = _pet_case("今天食慾很好")
    verdict = {"owner": "uiux", "note": "/logs｜F｜日誌列表出現標題「今天食慾很好」｜日誌列表未顯示新增的標題"}
    d = decide(desc, plan, res, verdict, _PET_SPEC, "/logs")
    assert d and d[0] == "dev", d
    assert "設計規格沒有" not in d[1] and "自己輸入" in d[1]
    # the judge already said dev → still dev (never moved to uiux)
    d = decide(desc, plan, res, {**verdict, "owner": "dev"}, _PET_SPEC, "/logs")
    assert d is None or d[0] == "dev"


def test_pet_ac8_typed_title_not_shown_is_dev_not_spec_gap():
    from backend.agents.research.ownership import decide
    desc, plan, res = _pet_case("精神很好有活力")
    verdict = {"owner": "uiux", "note": "/logs｜F｜日誌列表出現標題「精神很好有活力」｜點擊儲存後日誌列表未顯示新日誌"}
    d = decide(desc, plan, res, verdict, _PET_SPEC, "/logs")
    assert d and d[0] == "dev" and "精神很好有活力" in d[1], d


def test_typed_value_from_criterion_counts_even_when_plan_skipped_the_fill():
    from backend.agents.research.ownership import decide, typed_values
    desc = "在健康日誌頁輸入標題「精神很好有活力」並按儲存後，日誌列表出現標題「精神很好有活力」"
    plan = {"steps": [{"action": "goto", "value": "#/logs"},
                      {"action": "assert_text", "value": "精神很好有活力"}]}
    assert "精神很好有活力" in typed_values(desc, plan)
    d = decide(desc, plan, {"steps": [{"ok": True}, {"ok": False}]}, {"owner": "uiux", "note": ""}, _PET_SPEC, "/logs")
    assert d and d[0] == "dev"


def test_real_spec_gaps_still_go_to_uiux():
    from backend.agents.research.ownership import decide
    # a text nobody typed and the spec never defines → still the spec's
    plan = {"steps": [{"action": "goto", "value": "#/logs"}, {"action": "assert_text", "value": "本週健康分數"}]}
    d = decide("健康日誌頁顯示「本週健康分數」", plan, {"steps": [{"ok": True}, {"ok": False}]}, {"owner": "dev", "note": ""},
               _PET_SPEC, "/logs")
    assert d and d[0] == "uiux"
    # a typed value next to a real gap (a button the spec lacks) → the gap wins: uiux has to add the button first
    desc, plan, res = _pet_case("今天食慾很好")
    d = decide(desc, plan, res, {"owner": "dev", "note": ""}, _PET_SPEC, "/logs", ["點擊「匯出日誌」"])
    assert d and d[0] == "uiux" and "匯出日誌" in d[1] and "今天食慾很好" not in d[1]
    # an auto-filled value (「自動填入」) is not typed by the run: only the spec can make it appear
    plan = {"steps": [{"action": "goto", "value": "#/logs"},
                      {"action": "assert_value", "selector": "input[name=title]", "value": "今天食慾很好"}]}
    d = decide("進入健康日誌頁後標題欄位自動填入「今天食慾很好」", plan, {"steps": [{"ok": True}, {"ok": False}]},
               {"owner": "dev", "note": ""}, _PET_SPEC, "/logs")
    assert d and d[0] == "uiux"


def test_judge_is_told_typed_values_need_no_spec():
    from backend.agents.research.acceptance import _presence_txt
    desc, plan, _ = _pet_case("今天食慾很好")
    txt = _presence_txt({"description": desc}, _PET_SPEC, plan)
    assert "規格沒有" not in txt and "自己輸入" in txt


# ---------------------------------------------------------------- 2. escalation inside the step's time limit
IDEA_VOICE = "我想要一個可以用講的就記帳的 App，說「午餐花了120元」就自動記下來，還能看每月花費統計，超過預算會提醒"
LITE, STRONG = "gemini/test-lite", "gemini/test-strong"


def _models(monkeypatch, **env):
    from backend.agents.common import llm
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("LLM_MODEL_CHEAP", LITE)
    monkeypatch.setenv("LLM_MODEL_DEFAULT", LITE)
    monkeypatch.setenv("LLM_MODEL_STRONG", STRONG)
    for k in ("CHEAP", "DEFAULT", "STRONG"):
        monkeypatch.setenv(f"LLM_FALLBACK_{k}", "none")
    for k, v in env.items():
        monkeypatch.setenv(k, str(v))
    monkeypatch.setattr(llm, "_deadline_provider", None)
    seen = []
    real = llm.litellm.completion

    def completion(**kw):
        seen.append((kw["model"], kw["timeout"]))
        if kw["model"] == STRONG and env.get("_SLOW_STRONG"):
            time.sleep(kw["timeout"])                      # a strong model that never answers inside its timeout
            raise llm.litellm.Timeout(message="Request timed out", model=STRONG, llm_provider="gemini")
        return real(**kw)
    monkeypatch.setattr(llm.litellm, "completion", completion)
    return llm, seen


def test_every_attempt_timeout_is_capped_by_the_step_time_left(monkeypatch):
    llm, seen = _models(monkeypatch)
    left = {"s": 60.0}
    llm.set_deadline_provider(lambda: left["s"])
    try:
        llm.complete([{"role": "user", "content": "hi"}], tier="cheap", agent="t", mock_response="ok", timeout=120)
        assert seen[-1] == (LITE, 55.0)                   # 60 left − 5 margin
        left["s"] = 30.0                                  # recomputed for the next call, not fixed at the first one
        llm.complete([{"role": "user", "content": "hi"}], tier="cheap", agent="t", mock_response="ok", timeout=120)
        assert seen[-1] == (LITE, 25.0)
        left["s"] = 10.0                                  # 10 − 5 < 8: nothing is sent, a clear error instead
        n = len(seen)
        try:
            llm.complete([{"role": "user", "content": "hi"}], tier="cheap", agent="t", mock_response="ok")
            raise AssertionError("expected StepDeadline")
        except llm.StepDeadline as e:
            assert "步驟時限快到" in str(e) and e.error_kind == "timeout" and len(seen) == n
        left["s"] = None                                  # outside a step: unchanged behaviour
        llm.complete([{"role": "user", "content": "hi"}], tier="cheap", agent="t", mock_response="ok", timeout=120)
        assert seen[-1] == (LITE, 120)
    finally:
        llm.set_deadline_provider(None)


def test_state_deadline_works_without_a_provider(monkeypatch):
    llm, seen = _models(monkeypatch)
    st = {"project_id": "dl", "_step_deadline": time.time() + 40}
    llm.complete([{"role": "user", "content": "hi"}], tier="cheap", agent="t", state=st, mock_response="ok", timeout=120)
    assert seen[-1][0] == LITE and 33 < seen[-1][1] <= 35


def test_complete_json_does_not_escalate_without_time_for_strong(monkeypatch):
    from pydantic import BaseModel

    class Need(BaseModel):
        n: int

    llm, seen = _models(monkeypatch)
    st = {"project_id": "dl", "_step_deadline": time.time() + 25}     # enough for lite (≥ 8 + 5), not for strong (≥ 30 + 5)
    try:
        llm.complete_json([{"role": "user", "content": "x"}], Need, tier="cheap", agent="t", state=st, mock_response={"n": "bad"})
        raise AssertionError("expected LLMError")
    except llm.LLMError as e:
        assert "未升級強模型" in str(e)
    assert seen and all(m == LITE for m, _ in seen)


def _pm_never_satisfied(monkeypatch):
    from backend.agents.pm import agent as pm
    monkeypatch.setattr(pm, "validate_brief", lambda *a, **k: ["驗收條件 AC-1 沒有寫出可以檢查的結果"])
    return pm


def test_slow_strong_escalation_keeps_lite_brief_inside_the_step_limit(monkeypatch):
    """Voice bookkeeping #0: lite briefs kept failing the check, the Flash repair hung for the whole step (120 s = the limit)."""
    from backend.app import runner
    from shared.schemas import IdeaBrief
    llm, seen = _models(monkeypatch, LLM_DEADLINE_MARGIN_S=1.0, LLM_DEADLINE_MIN_CALL_S=0.2, LLM_DEADLINE_MIN_STRONG_S=1.0,
                        _SLOW_STRONG=1)
    monkeypatch.setenv("IDEA2POC_TIMEOUT_PM_CLARIFY", "5")
    llm.set_deadline_provider(runner.remaining)
    pm = _pm_never_satisfied(monkeypatch)
    try:
        t0 = time.monotonic()
        out = runner.run_with_timeout(pm.run, {"project_id": "voice", "idea": IDEA_VOICE, "pm": {"start_now": True}}, "pm_clarify")
        took = time.monotonic() - t0
    finally:
        llm.set_deadline_provider(None)
    assert took < 5, took                                   # the step finished inside its limit (no AgentTimeout)
    assert any(m == STRONG for m, _ in seen), seen         # the escalation was really tried …
    assert all(t <= 5 for _, t in seen)                    # … with a timeout inside the step, not the default 120 s
    b = IdeaBrief.model_validate(out["idea_brief"])
    assert b.title and pm.ESCALATE_TIMED_OUT in b.quality_warnings


def test_no_time_for_strong_hands_over_the_lite_brief_with_a_warning(monkeypatch):
    from shared.schemas import IdeaBrief
    llm, seen = _models(monkeypatch)
    pm = _pm_never_satisfied(monkeypatch)
    st = {"project_id": "voice", "idea": IDEA_VOICE, "pm": {"start_now": True}, "_step_deadline": time.time() + 25}
    out = pm.run(st)
    assert seen and all(m == LITE for m, _ in seen)        # no strong call at all
    b = IdeaBrief.model_validate(out["idea_brief"])
    assert b.title and pm.NO_TIME_TO_ESCALATE in b.quality_warnings


# ---------------------------------------------------------------- 3. a click the plan skipped is inserted by code
_CLUB_HOME = {"name": "首頁", "route": "/", "components": [
    {"type": "navbar", "lang_switch": True},
    {"type": "section_title", "text": "新增活動"},
    {"type": "form", "submit_label": "建立", "fields": [{"name": "title", "label": "活動名稱", "type": "text", "required": True},
                                                       {"name": "capacity", "label": "人數上限", "type": "number", "required": True}]},
    {"type": "section_title", "text": "活動列表"},
    {"type": "button", "label": "前往報名頁", "to": "/register"}]}
_CLUB_AC1 = "在首頁點擊新增活動按鈕後，輸入活動名稱「迎新茶會」與人數上限「2」並按「建立」後，列表出現活動「迎新茶會」、名額 2"
_CLUB_PLAN = [{"action": "goto", "value": ""},
              {"action": "fill", "selector": "role=textbox[name=活動名稱]", "value": "迎新茶會"},
              {"action": "fill", "selector": "role=textbox[name=人數上限]", "value": "2"},
              {"action": "click", "selector": "role=button[name=建立]", "expect_change": True},
              {"action": "goto", "value": ""},
              {"action": "assert_text", "value": "迎新茶會"}]


def test_club_ac1_heading_needs_no_click_so_it_is_not_missing():
    from backend.agents.research import coverage
    spec = {"nav": [{"label": "首頁", "to": "/"}], "pages": [_CLUB_HOME]}
    assert coverage.missing_actions(_CLUB_AC1, _CLUB_PLAN, spec) == ["點擊「新增活動」"]
    steps, added, needless = coverage.insert_missing_clicks(_CLUB_AC1, _CLUB_PLAN, spec)
    assert added == [] and needless == ["點擊「新增活動」"] and steps == _CLUB_PLAN
    assert coverage.missing_actions(_CLUB_AC1, steps, spec, needless) == []


def test_club_ac1_spec_button_is_clicked_before_the_first_fill():
    from backend.agents.research import coverage
    home = json.loads(json.dumps(_CLUB_HOME))
    home["components"].insert(1, {"type": "button", "label": "＋ 新增活動", "to": "/new"})
    spec = {"nav": [{"label": "首頁", "to": "/"}], "pages": [home]}
    steps, added, needless = coverage.insert_missing_clicks(_CLUB_AC1, _CLUB_PLAN, spec)
    assert added == ["點擊「新增活動」"] and not needless
    assert steps[1]["action"] == "click" and "新增活動" in steps[1]["selector"] and steps[2] == _CLUB_PLAN[1]
    assert coverage.missing_actions(_CLUB_AC1, steps, spec) == []


def test_click_on_a_control_the_spec_lacks_stays_missing():
    from backend.agents.research import coverage
    spec = {"nav": [], "pages": [{"name": "首頁", "route": "/", "components": [
        {"type": "form", "submit_label": "建立", "fields": [{"name": "title", "label": "活動名稱"}]}]}]}
    steps, added, needless = coverage.insert_missing_clicks(_CLUB_AC1, _CLUB_PLAN, spec)
    assert not added and not needless and coverage.missing_actions(_CLUB_AC1, steps, spec) == ["點擊「新增活動」"]


# ---------------------------------------------------------------- 4. SMOKE: the tool missing a real input is not a POC failure
_CLUB_SMOKE_ERR = "locator.inputValue: Error: Node is not an <input>, <textarea> or <select> element"


def test_smoke_search_tool_miss_is_skipped_with_a_note_not_failed():
    from backend.agents.research import smoke
    audit = {"controls": [
        {"route": "/", "label": "搜尋", "kind": "field", "testid": None, "outcome": "error", "detail": _CLUB_SMOKE_ERR},
        {"route": "/", "label": "活動名稱", "kind": "field", "outcome": "error", "detail": "輸入後值為 \"\""},     # a real field failure
        {"route": "/", "label": "建立", "kind": "button", "outcome": "works", "detail": ""}],
        "pages": [{"route": "/", "issues": []}]}
    items, summary = smoke.to_results(audit, {"pages": [_CLUB_HOME]})
    notes = [r.note for r in items]
    assert not any("搜尋" in n for n in notes)                              # no SMOKE entry, no fail
    assert any(n.startswith("error｜活動名稱") for n in notes)              # a field the tool did type into still counts
    assert summary["usable"] == 1 and summary["total"] == 2
    assert len(summary["skipped_fields"]) == 1 and "搜尋" in summary["skipped_fields"][0] and "略過" in summary["skipped_fields"][0]


def test_input_candidates_are_only_real_inputs():
    from backend.agents.research.locators import candidates
    c = candidates({"action": "fill", "selector": "role=textbox[name=搜尋]", "value": "迎新"}, {"pages": [_CLUB_HOME]}, "/")
    assert c and all(x.startswith(("role=textbox", "role=searchbox", "role=combobox", "input", "textarea", "select", "[data-testid="))
                     for x in c), c
    assert not any(x.startswith("[aria-label") for x in c)
