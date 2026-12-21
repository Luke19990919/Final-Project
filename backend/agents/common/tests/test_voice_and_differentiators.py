"""PM 2026-12-21 (fourth hands-on test, prj_e99542537a): AI differentiators into the MVP options, acceptance by simulated speech,
the mic of chat_home / voice_input is never a spec gap, and IDEA2POC_ANALYSIS_TIER. Real plans / spec of test8 are the regression
data (only test data names an idea)."""
import copy
import time

import pytest

from backend.agents.common import QuotaExceeded
from backend.agents.research import acceptance, coverage, ownership
from backend.agents.research import differentiators as D
from shared.schemas import Competitor, MvpSuggestion, PainPoint

# ------------------------------------------------------------------ test8 prj_e99542537a evidence
AC1 = "在首頁點擊麥克風按鈕模擬語音輸入「早餐花了一百元」後，清單出現項目「早餐」、金額「100」、類別「支出」"
AC2 = "在首頁點擊麥克風按鈕模擬語音輸入「發薪水三萬」後，清單出現項目「薪水」、金額「30000」、類別「收入」"

# the plans each round really ran (from the run's state; round 1 AC-2 clicked a canned sample chip)
PLANS = {
    1: {"AC-1": [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=chat-mic", "expect_change": True},
                 {"action": "assert_text", "value": "早餐"}],
        "AC-2": [{"action": "goto", "value": ""},
                 {"action": "click", "selector": 'button[name="我要手動新增紀錄，圖示符號是💰，項目名稱是薪水，金額30000元，收支類型是收入"]',
                  "expect_change": True}, {"action": "assert_text", "value": "薪水"}]},
    2: {k: [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=chat-mic", "expect_change": True},
            {"action": "click", "selector": "testid=chat-send", "expect_change": True}, {"action": "assert_text", "value": v}]
        for k, v in (("AC-1", "早餐"), ("AC-2", "薪水"))},
    3: {k: [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=chat-mic", "expect_change": True},
            {"action": "click", "selector": "testid=chat-send", "expect_change": True},
            {"action": "assert_visible", "selector": f'[data-testid=card]:has-text("{a}"):has-text("{b}")'}]
        for k, a, b in (("AC-1", "早餐", "100"), ("AC-2", "薪水", "30000"))},
}
LINES = {"AC-1": "早餐花了一百元", "AC-2": "發薪水三萬"}

SPEC = {  # test8 design_spec v3, the pages AC-1 / AC-2 touch (chat_home on "/", no voice_input anywhere)
    "app_name": "聲控記帳",
    "nav": [{"label": "首頁", "to": "/"}, {"label": "歷史紀錄", "to": "/history"}],
    "data_model": {"records": {"rows": [{"id": 1, "title": "捷運", "amount": 35, "type": "支出", "category": "交通"}]}},
    "pages": [
        {"route": "/", "name": "首頁", "components": [
            {"type": "navbar", "lang_switch": True},
            {"type": "chat_home", "greeting": "你好！直接用說的或打字告訴我就好。", "placeholder": "輸入想說的話，或按麥克風說話", "voice": True,
             "fields": [{"id": "title", "type": "text", "label": "項目名稱", "required": True},
                        {"id": "amount", "type": "number", "label": "金額", "required": True},
                        {"id": "type", "type": "select", "label": "收支類型", "required": True, "options": ["收入", "支出"]}]},
            {"type": "list", "collection": "records", "title_field": "title", "section": "最近紀錄"},
            {"type": "form", "collection": "records", "submit_label": "手動新增紀錄", "fields": [
                {"name": "title", "label": "項目名稱", "type": "text", "required": True}]}]},
        {"route": "/history", "name": "歷史紀錄頁", "components": [
            {"type": "navbar"}, {"type": "search", "placeholder": "輸入關鍵字搜尋紀錄"},
            {"type": "list", "collection": "records", "title_field": "title"}]},
    ],
}


@pytest.mark.parametrize("rnd", [1, 2, 3])
@pytest.mark.parametrize("cid", ["AC-1", "AC-2"])
def test_test8_plans_speak_the_line_instead_of_pressing_the_mic(rnd, cid):
    desc = AC1 if cid == "AC-1" else AC2
    before = coverage.missing_actions(desc, PLANS[rnd][cid], SPEC)
    steps, spoken = coverage.use_speech(desc, PLANS[rnd][cid])
    assert spoken == [LINES[cid]]
    acts = [(s["action"], s.get("selector") or s.get("value")) for s in steps]
    assert ("speak", LINES[cid]) in acts and acts[0] == ("goto", "")
    assert not any(a == "click" for a, _ in acts)                          # no mic, no 送出, no canned sample chip
    assert [a for a, _ in acts][-1].startswith("assert")                   # the check still comes last
    assert coverage.missing_actions(desc, steps, SPEC) == []               # 點擊麥克風 + 輸入「X」 are both covered
    if rnd > 1:                                                            # chat-mic counts as the mic now; only the line was missing
        assert before == [f"輸入「{LINES[cid]}」"]


def test_chat_mic_selector_counts_as_the_mic_click():
    steps = [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=chat-mic"}]
    assert "點擊「麥克風」" not in coverage.missing_actions("在首頁點擊麥克風按鈕後出現「正在聽」", steps, SPEC)


def test_speech_lines_only_what_the_user_says():
    assert coverage.speech_lines(AC1) == ["早餐花了一百元"]
    assert coverage.speech_lines("對 AI 說「今天好累」後，AI 回覆說「辛苦了」") == ["今天好累"]     # talking TO the AI is input
    assert coverage.speech_lines("AI 會說「你好」") == []                                        # the app speaking is not
    assert coverage.speech_lines("按下朗讀後唸出「早安」") == []
    assert coverage.speech_lines("在首頁說明「X」") == []
    assert coverage.speech_lines("說「項目A 120」後，再說「項目B 30」，清單出現 2 筆") == ["項目A 120", "項目B 30"]
    # the plan already speaks it: unchanged; the plan typed it: replaced (with the 送出 after it)
    spoken = [{"action": "goto", "value": ""}, {"action": "speak", "value": "早餐花了一百元"}, {"action": "assert_text", "value": "早餐"}]
    assert coverage.use_speech(AC1, spoken) == (spoken, [])
    typed = [{"action": "goto", "value": ""}, {"action": "fill", "selector": "testid=chat-input", "value": "早餐花了一百元"},
             {"action": "click", "selector": "role=button[name=送出]"}, {"action": "assert_text", "value": "早餐"}]
    assert [s["action"] for s in coverage.use_speech(AC1, typed)[0]] == ["goto", "speak", "wait", "assert_text"]


def _brief():
    from backend.agents.pm import mock as pm_mock
    return {**copy.deepcopy(pm_mock.BRIEF), "acceptance_criteria": [
        {"id": "AC-1", "description": AC1, "type": "functional", "maps_to_feature": None},
        {"id": "AC-2", "description": AC2, "type": "functional", "maps_to_feature": None}]}


@pytest.mark.parametrize("live", [True, False])
def test_acceptance_run_sends_speak_steps_and_never_blames_the_spec_for_the_mic(monkeypatch, live):
    """live: the AI understands the line (init_script turns it on) and the verdict stands; mock / CI: the POC's rules understood
    it, so a fail is only 「judge it live」 (PM 12/21)."""
    monkeypatch.setattr(acceptance, "is_mock", lambda: not live)
    calls, sent, inits = [], {}, []
    monkeypatch.setattr(acceptance, "plan_steps", lambda brief, spec, build, state, **kw: calls.append(kw.get("only"))
                        or {c.id: {"criterion_id": c.id, "steps": copy.deepcopy(PLANS[3][c.id])} for c in brief.acceptance_criteria})
    monkeypatch.setattr(acceptance, "judge", lambda *a, **k: {"status": "fail", "owner": "uiux", "design_mismatch": "",
                                                              "note": "/｜F｜點擊麥克風後清單出現薪水｜點擊麥克風逾時且未出現預期項目"})

    def tool(url, steps, out_dir, viewport=(1280, 800), **kw):
        line = next((s["value"] for s in steps if s["action"] == "speak"), None)
        if line:                                                            # (page inventory runs have no speak step)
            sent[line] = steps
            inits.append(kw.get("init_script"))
        return {"ok": False, "console_errors": [], "steps": [
            {"index": i, "action": s["action"], "ok": not s["action"].startswith("assert"), "error": None, "screenshot": f"{out_dir}/s{i}.png",
             "url": "http://x/#/", "visible_text": "你好！直接用說的或打字告訴我就好。"} for i, s in enumerate(steps)]}
    st = {"project_id": "t-voice", "idea_brief": _brief(), "round": 2, "design_spec": SPEC,
          "poc_build": {"version": 3, "preview_url": "http://x/", "source_path": "/nonexistent"}}
    st = acceptance.run(st, None, tool)
    assert len(calls) == 1                                                  # no re-plan: nothing is missing any more
    assert set(sent) == {"早餐花了一百元", "發薪水三萬"}
    assert not any("mic" in str(s.get("selector")) for steps in sent.values() for s in steps)
    res = {r["criterion_id"]: r for r in st["acceptance_report"]["results"]}
    for cid in ("AC-1", "AC-2"):
        assert "設計規格沒有" not in res[cid]["note"] and "麥克風按鈕" not in res[cid]["note"].split("設計規格有")[0][-20:]
        if live:
            assert res[cid]["status"] == "fail" and res[cid]["owner"] == "dev", res[cid]
        else:
            assert res[cid]["status"] == "unknown" and "以 AI 開著（live）時的結果為準" in res[cid]["note"], res[cid]
    assert inits == ([coverage.AI_FILL_INIT] * 2 if live else [None, None])
    assert st["acceptance"]["plans"]["AC-2"]["speech"] == ["發薪水三萬"]


def test_ownership_test8_round3_ac2_is_dev_not_uiux():
    """The round-3 verdict as it was: mic click timed out, judge said uiux, coverage reported 點擊「麥克風」 missing."""
    plan = {"steps": PLANS[3]["AC-2"]}
    res = {"steps": [{"ok": True}, {"ok": False, "error": "Timeout"}, {"ok": False}, {"ok": False}]}
    verdict = {"status": "fail", "owner": "uiux", "note": "/｜F｜點擊麥克風後清單出現薪水、30000、收入｜點擊麥克風逾時且未出現預期項目"}
    owner, note = ownership.decide(AC2, plan, res, verdict, SPEC, "/", missing=["點擊「麥克風」"])
    assert owner == "dev" and "設計規格沒有" not in note                    # was: 設計規格沒有：麥克風按鈕、「麥克風」 → uiux
    no_mic = copy.deepcopy(SPEC)
    no_mic["pages"][0]["components"] = [c for c in no_mic["pages"][0]["components"] if c["type"] != "chat_home"]
    owner, note = ownership.decide(AC2, plan, res, verdict, no_mic, "/", missing=["點擊「麥克風」"])
    assert owner == "uiux" and "設計規格沒有：麥克風按鈕" in note                # a spec with no mic anywhere still goes to UIUX


def test_mic_in_spec_types():
    page = lambda comps: {"pages": [{"route": "/", "components": comps}]}               # noqa: E731
    assert ownership.mic_in_spec(page([{"type": "voice_input"}])) and ownership.mic_in_spec(page([{"type": "chat_home"}]))
    assert ownership.mic_in_spec(page([{"type": "ai_result", "voice": {"label": "按住說話"}}]))
    assert not ownership.mic_in_spec(page([{"type": "ai_result"}, {"type": "form"}])) and not ownership.mic_in_spec(None)


def test_failed_speak_step_points_at_the_voice_component():
    plan = {"steps": [{"action": "goto", "value": ""}, {"action": "speak", "value": "發薪水三萬"}, {"action": "assert_text", "value": "薪水"}]}
    res = {"steps": [{"ok": True}, {"ok": False, "error": "頁面沒有模擬語音入口（window.__i2pSimulateSpeech）"}, {"ok": False}]}
    verdict = {"status": "fail", "owner": "uiux", "note": "/｜F｜x｜沒有反應"}
    assert ownership.decide(AC2, plan, res, verdict, SPEC, "/")[0] == "dev"          # spec has chat_home: the POC must take speech
    bare = {**SPEC, "pages": [{"route": "/", "components": [{"type": "list", "collection": "records"}]}]}
    owner, note = ownership.decide(AC2, plan, res, verdict, bare, "/")
    assert owner == "uiux" and "麥克風按鈕" in note


# ------------------------------------------------------------------ differentiators
def _comps():
    return [Competitor(name="甲記錄 App", url="https://example.com/a", features=["分類圖表", "手動新增"], weaknesses=["缺乏語音智慧輸入"],
                       user_complaints=["每次都要選半天"]),
            Competitor(name="乙助手", url=None, ai_inferred=True, features=["一句話新增"], weaknesses=["介面繁雜"]),
            Competitor(name="丙平台", url="https://example.com/c", features=["帳戶自動同步"], weaknesses=["需授權網路帳密"])]


def _pains():
    return [PainPoint(summary="手動輸入太慢", frequency=3, evidence=[]), PainPoint(summary="分類難選", frequency=1, evidence=[])]


RAW = [
    {"id": "diff-1", "feature": "說一句話自動記下", "what_competitors_lack": "要手動一欄一欄填", "which_competitors": ["甲記錄 App", "不存在公司"],
     "ai_automation": "說一句話，AI 自動判斷類別並填好欄位存起來",
     "evidence": [{"competitor": "甲記錄", "text": "缺乏語音智慧輸入"}, {"competitor": "乙助手", "text": "介面繁雜"},
                  {"competitor": "甲記錄 App", "text": "這句不在資料裡"}], "pain_refs": ["pain-1", "pain-9"]},
    {"id": "diff-2", "feature": "只是更漂亮", "what_competitors_lack": "介面舊", "ai_automation": ""},
    {"id": "diff-3", "feature": "結合點擊模擬", "ai_automation": "用示範資料點擊模擬操作成功"},
    {"id": "diff-4", "feature": "自動同步銀行帳戶", "ai_automation": "AI 自動同步銀行與信用卡交易並分類"},
    {"id": "diff-5", "feature": "超支即時推播", "ai_automation": "AI 自動發送手機通知提醒超支"},
    {"id": "diff-6", "feature": "月底自動說明超支原因", "what_competitors_lack": "只有圖表沒有解釋", "which_competitors": ["乙助手"],
     "ai_automation": "期間結束時 AI 自動說明哪一類變高、為什麼", "evidence": [{"competitor": "乙助手", "text": "介面繁雜"}]},
]


def test_clean_keeps_only_buildable_ai_differentiators_with_real_evidence():
    diffs, id_map, notes, refs = D.clean(RAW, _comps(), _pains())
    assert [d.feature for d in diffs] == ["說一句話自動記下", "月底自動說明超支原因"]
    a, b = diffs
    assert a.id == "diff-1" and b.id == "diff-2" and id_map["diff-6"] == "diff-2" and id_map["diff-1"] == "diff-1"
    assert a.which_competitors == ["甲記錄 App"]                                         # unknown names dropped, canonical name
    assert [e.quote for e in a.evidence] == ["甲記錄 App：缺乏語音智慧輸入"] and a.evidence[0].url == "https://example.com/a"
    assert not a.unsupported
    assert b.evidence == [] and b.unsupported and b.which_competitors == ["乙助手"]     # AI-inferred competitor is never evidence
    assert refs["diff-1"] == ["pain-1"]
    said = " ".join(notes)
    for why in ("不算 AI 差異化", "示範版怎麼做", "外部系統", "推播"):
        assert why in said, (why, notes)


def test_attach_links_and_adds_uncovered_differentiators():
    diffs, id_map, _, refs = D.clean(RAW, _comps(), _pains())
    mvps = [MvpSuggestion(id=f"mvp-{i}", title=t, priority=p) for i, (t, p) in
            enumerate([("用說的記錄", "must"), ("歷史清單", "must"), ("匯出", "could")], 1)]
    out = D.attach(mvps, ["diff-1", None, "diff-9"], diffs, id_map, refs)
    assert out[0].source == "differentiator" and out[0].differentiator_ref == "diff-1"
    assert out[2].differentiator_ref is None                                             # a ref to nothing is dropped
    added = out[-1]
    assert added.title == "月底自動說明超支原因" and added.source == "differentiator" and added.differentiator_ref == "diff-2"
    assert added.priority == "should" and "AI 自動" in added.rationale and len({m.id for m in out}) == len(out)
    many = [MvpSuggestion(id=f"mvp-{i}", title=f"功能{i}", priority="must" if i < 3 else "could") for i in range(1, 10)]
    out = D.attach(many, [], diffs, id_map, refs)
    assert len(out) == D.MAX_MVP and {m.differentiator_ref for m in out} >= {"diff-1", "diff-2"}
    assert all(m.priority == "must" for m in out[:2])                                     # musts and differentiators are kept first


def test_research_mock_writes_differentiators_and_contract_accepts_them():
    from backend.agents.pm import mock as pm_mock
    from backend.agents.research import agent
    from backend.app import contracts
    st = agent.run({"project_id": "t-diff", "idea_brief": copy.deepcopy(pm_mock.BRIEF)})
    r = st["research_report"]
    assert [d["id"] for d in r["differentiators"]] == ["diff-1", "diff-2", "diff-3"]
    assert r["differentiators"][1]["unsupported"] and not r["differentiators"][0]["unsupported"]
    assert {m["differentiator_ref"] for m in r["mvp_suggestions"]} >= {"diff-1", "diff-2", "diff-3"}
    assert not any(D.poc_talk(o) for o in r["opportunities"])
    ok = contracts.validate("research", None, {**st, "idea_brief": copy.deepcopy(pm_mock.BRIEF)}, ["research_report"], 0)
    assert ok["research_report"]["differentiators"][0]["evidence"][0]["quote"].startswith("臉書二手書社團：")


def test_mvp_candidates_carry_origin_and_put_differentiators_after_musts():
    from backend.agents.pm import mvp
    report = {"differentiators": [{"id": "diff-1", "feature": "月底自動說明", "what_competitors_lack": "只有圖表", "ai_automation": "AI 自動說明原因"}],
              "mvp_suggestions": [
                  {"id": "mvp-1", "title": "匯出", "priority": "could"},
                  {"id": "mvp-2", "title": "記錄", "priority": "must", "rationale": "核心"},
                  {"id": "mvp-3", "title": "月底自動說明", "priority": "should", "rationale": "競品沒有：只有圖表；AI 自動：AI 自動說明原因",
                   "source": "differentiator", "differentiator_ref": "diff-1"},
                  {"id": "mvp-4", "title": "壞的指向", "priority": "should", "source": "differentiator", "differentiator_ref": "diff-7"}]}
    c = mvp.run({"project_id": "m", "research_report": report})["mvp_candidates"]
    assert [x["id"] for x in c] == ["mvp-2", "mvp-3", "mvp-4", "mvp-1"]
    d = c[1]
    assert d["source"] == "differentiator" and d["differentiator_ref"] == "diff-1" and d["description"].startswith(mvp.DIFF_TAG)
    assert d["description"].count("競品沒有") == 1 and d["recommended"] is True              # the one default pick (no evidence: first)
    assert "沒有找到佐證" in d["recommend_reason"] and c[3]["recommended"] is False
    assert c[3]["differentiator_ref"] is None and c[3]["source"] is None
    revised = mvp.run({"project_id": "m", "research_report": report, "mvp_candidates": c, "user_feedback": "排序再想想"})
    assert {x["id"]: x["differentiator_ref"] for x in revised["mvp_candidates"]}["mvp-3"] == "diff-1"   # kept through a revision


# ------------------------------------------------------------------ IDEA2POC_ANALYSIS_TIER
def _tiers(monkeypatch, env=None, **patch):
    from backend.agents.common import llm
    from backend.agents.pm import mock as pm_mock
    from backend.agents.research import agent
    if env:
        monkeypatch.setenv("IDEA2POC_ANALYSIS_TIER", env)
    for k, v in patch.items():
        if not k.startswith("_"):
            monkeypatch.setattr(agent, k, v)
    seen = []
    real = llm.complete

    def spy(messages, *a, **kw):
        sys = str(messages[0].get("content", ""))
        what = "comp" if "要做競品比較表" in sys else "synth" if '"differentiators"' in sys else None
        if what:
            seen.append((what, kw.get("tier")))
            if patch.get("_fail_strong") and kw.get("tier") == "strong":
                raise QuotaExceeded("daily quota exhausted")
        return real(messages, *a, **kw)
    monkeypatch.setattr(llm, "complete", spy)
    st = {"project_id": "t-tier", "idea_brief": copy.deepcopy(pm_mock.BRIEF)}
    if patch.get("_deadline"):
        st["_step_deadline"] = time.time() + 12
    st = agent.run(st)
    return seen, st["research_report"]["warnings"]


def test_analysis_tier_default_is_the_everyday_tier(monkeypatch):
    monkeypatch.delenv("IDEA2POC_ANALYSIS_TIER", raising=False)
    seen, warnings = _tiers(monkeypatch)
    assert sorted(seen) == [("comp", "default"), ("synth", "default")] and warnings == []


def test_analysis_tier_strong(monkeypatch):
    seen, warnings = _tiers(monkeypatch, "strong")
    assert sorted(seen) == [("comp", "strong"), ("synth", "strong")] and warnings == []


def test_analysis_tier_strong_without_quota_falls_back_with_a_warning(monkeypatch):
    seen, warnings = _tiers(monkeypatch, "strong", can_use=lambda tier: tier != "strong")
    assert sorted(seen) == [("comp", "default"), ("synth", "default")]
    assert any("額度" in w and "競品分析改用輕量模型" in w for w in warnings) and any("差異化分析改用輕量模型" in w for w in warnings)


def test_analysis_tier_strong_failing_mid_call_falls_back(monkeypatch):
    seen, warnings = _tiers(monkeypatch, "strong", _fail_strong=True)
    assert ("comp", "strong") in seen and ("comp", "default") in seen and ("synth", "default") in seen
    assert any("競品分析改用輕量模型" in w for w in warnings)


def test_analysis_tier_strong_without_step_time_falls_back(monkeypatch):
    monkeypatch.setenv("LLM_DEADLINE_MIN_STRONG_S", "30")
    monkeypatch.setenv("LLM_DEADLINE_MIN_CALL_S", "1")
    seen, warnings = _tiers(monkeypatch, "strong", _deadline=True)
    assert ("comp", "strong") not in seen and ("comp", "default") in seen
    assert any("時間不夠用強模型" in w for w in warnings)


# ------------------------------------------------------------------ picked differentiators: default tick + their AC (PM 2026-12-21 night)
def _report(evidence_on=None, must_ref=None):
    diffs = [{"id": f"diff-{i}", "feature": f"功能{i}", "what_competitors_lack": "缺", "ai_automation": "AI 自動做",
              "evidence": ([{"url": "https://x", "quote": "甲：缺", "source_type": "搜尋"}] if i == evidence_on else [])} for i in (1, 2, 3)]
    sugg = [{"id": "mvp-1", "title": "核心", "priority": "must", **({"source": "differentiator", "differentiator_ref": must_ref} if must_ref else {})}]
    sugg += [{"id": f"mvp-{i + 1}", "title": f"功能{i}", "priority": "should", "source": "differentiator", "differentiator_ref": f"diff-{i}"}
             for i in (1, 2, 3) if f"diff-{i}" != must_ref]
    return {"differentiators": diffs, "mvp_suggestions": sugg}


@pytest.mark.parametrize("evidence_on,expect", [(2, "diff-2"), (None, "diff-1")])
def test_one_differentiator_is_ticked_by_default(evidence_on, expect):
    from backend.agents.pm import mvp
    st = mvp.run({"project_id": "m", "research_report": _report(evidence_on)})
    c = st["mvp_candidates"]
    ticked = [x["differentiator_ref"] for x in c if x["recommended"] and x["differentiator_ref"]]
    assert ticked == [expect] and [x["id"] for x in c][:2] == ["mvp-1", f"mvp-{int(expect[-1]) + 1}"]
    assert "預設勾了一項 AI 差異化" in st["messages"][-1]["content"]


def test_no_extra_tick_when_a_must_item_is_already_a_differentiator_or_none_is_usable():
    from backend.agents.pm import mvp
    c = mvp.run({"project_id": "m", "research_report": _report(2, must_ref="diff-3")})["mvp_candidates"]
    assert [x["differentiator_ref"] for x in c if x["recommended"]] == ["diff-3"]
    r = _report(1)
    r["pain_points"] = [{"summary": "痛點甲"}, {"summary": "痛點乙"}]
    for m in r["mvp_suggestions"][1:]:
        m["pain_refs"] = ["pain-2"]                                     # every differentiator is for a pain the user did not adopt
    c = mvp.run({"project_id": "m", "research_report": r, "selected_pain_ids": ["pain-1"]})["mvp_candidates"]
    assert not any(x["recommended"] for x in c if x["differentiator_ref"])


def test_clean_demo_rules():
    ok = D.clean_demo({"how": "say", "input": "項目A 花了一百二", "expect": ["項目A", "類別乙 120 元"]})
    assert ok == {"how": "say", "input": "項目A 花了一百二", "where": "", "button": "", "expect": ["項目A", "類別乙", "120"]}
    assert D.clean_demo({"input": "內容甲", "where": "備註", "expect": ["摘要：甲"]})["how"] == "type"          # how inferred
    assert D.clean_demo({"how": "click", "where": "本期分析", "expect": ["原因"]})["input"] == ""
    assert D.clean_demo({"how": "say", "input": "項目A", "expect": ["項目A"]}) is None                       # nothing the AI added
    assert D.clean_demo({"how": "type", "input": "x", "expect": ["y"]}) is None                              # type needs a field
    assert D.clean_demo({"how": "say", "input": "同步我的銀行帳戶", "expect": ["已同步"]}) is None              # outside system
    assert D.clean_demo({"how": "say", "input": "一" * 41, "expect": ["y"]}) is None                         # never cut a sentence
    assert D.clean_demo("not a dict") is None and D.clean_demo(None) is None


def _brief_with(desc):
    from backend.agents.pm import mock as pm_mock
    from shared.schemas import IdeaBrief
    b = copy.deepcopy(pm_mock.BRIEF)
    b["acceptance_criteria"] = [{"id": "AC-1", "description": desc, "type": "functional", "maps_to_feature": None}]
    return IdeaBrief.model_validate(b)


@pytest.mark.parametrize("demo,pages,want", [
    ({"how": "say", "input": "發薪水三萬", "expect": ["收入", "30000"]}, None, "用語音說「發薪水三萬」後，畫面出現「收入」、「30000」"),
    ({"how": "say", "input": "發薪水三萬", "expect": ["收入", "30000"]}, SPEC["pages"], "在首頁用語音說「發薪水三萬」後，畫面出現「收入」、「30000」"),
    ({"how": "type", "input": "內容甲", "where": "輸入關鍵字搜尋紀錄", "button": "", "expect": ["摘要"]}, SPEC["pages"],
     "在「歷史紀錄頁」的「輸入關鍵字搜尋紀錄」輸入「內容甲」後，畫面出現「摘要」"),
    ({"how": "type", "input": "內容甲", "where": "備註", "button": "分析", "expect": ["摘要"]}, None, "在「備註」輸入「內容甲」並按「分析」後，畫面出現「摘要」"),
    ({"how": "click", "where": "本期分析", "expect": ["變高的原因"]}, None, "點擊「本期分析」後，畫面出現「變高的原因」"),
])
def test_criterion_for_differentiator_says_what_to_do_and_what_appears(demo, pages, want):
    from backend.agents.pm import quality
    from backend.agents.pm.feedback_acs import criterion_for_differentiator
    from backend.agents.pm.scope import scope_issues
    out = criterion_for_differentiator({"feature": "說一句話自動記下", "ai_automation": "AI 自動判斷", "demo": demo}, pages, SPEC["nav"])
    assert out == {"description": want, "type": "functional", "exact": True}
    b = _brief_with(out["description"])
    assert quality.ac_shape_issues(b) == [] and scope_issues(b) == []                  # passes #0's own AC rules
    if demo["how"] == "say":
        assert coverage.speech_lines(out["description"]) == [demo["input"]]           # acceptance will speak it
    elif demo["how"] == "type":
        assert {"kind": "fill", "target": demo["input"]} in coverage.ac_actions(out["description"])
    else:
        assert {"kind": "click", "target": demo["where"]} in coverage.ac_actions(out["description"])


def test_criterion_for_differentiator_without_a_usable_demo():
    from backend.agents.pm.feedback_acs import criterion_for_differentiator
    out = criterion_for_differentiator({"feature": "月底自動說明", "ai_automation": "AI 自動說明「哪一類」變高",
                                        "demo": {"how": "say", "input": "說明", "expect": ["說明"]}})
    assert out["exact"] is False and out["type"] == "functional" and "「" not in out["description"]
    assert "月底自動說明" in out["description"] and "AI 自動" in out["description"]
    assert criterion_for_differentiator({"feature": "  "})["description"] == ""             # graph: warning, no AC
    assert criterion_for_differentiator("bad")["description"] == ""


def test_research_mock_demo_flows_to_the_ac_when_the_schema_has_it():
    from shared.schemas import Differentiator
    from backend.agents.pm import mock as pm_mock
    from backend.agents.pm.feedback_acs import criterion_for_differentiator
    from backend.agents.research import agent
    r = agent.run({"project_id": "t-demo", "idea_brief": copy.deepcopy(pm_mock.BRIEF)})["research_report"]
    if "demo" not in Differentiator.model_fields:
        assert all("demo" not in d for d in r["differentiators"])                          # never breaks extra="forbid"
        pytest.skip("Differentiator.demo not in the schema yet (architect)")
    acs = [criterion_for_differentiator(d) for d in r["differentiators"]]
    assert all(a["exact"] for a in acs) and acs[1]["description"].startswith("用語音說「")


def test_clean_writes_demo_once_the_schema_has_the_field(monkeypatch):
    """Exercises the demo path before the architect's field lands (a stand-in subclass with demo: Optional[dict])."""
    from typing import Optional as _Opt
    from shared.schemas import Differentiator
    from backend.agents.pm.feedback_acs import criterion_for_differentiator

    class WithDemo(Differentiator):
        demo: _Opt[dict] = None
    monkeypatch.setattr(D, "Differentiator", WithDemo)
    raw = [{**RAW[0], "demo": {"how": "say", "input": "發薪水三萬", "expect": ["收入", "30000 元"]}},
           {**RAW[5], "demo": {"how": "say", "input": "說明", "expect": ["說明"]}}]
    diffs, _, notes, _ = D.clean(raw, _comps(), _pains())
    assert diffs[0].demo == {"how": "say", "input": "發薪水三萬", "where": "", "button": "", "expect": ["收入", "30000"]}
    assert diffs[1].demo is None and any("示範操作" in n for n in notes)
    acs = [criterion_for_differentiator(d.model_dump()) for d in diffs]
    assert acs[0] == {"description": "用語音說「發薪水三萬」後，畫面出現「收入」、「30000」", "type": "functional", "exact": True}
    assert acs[1]["exact"] is False


# ------------------------------------------------------------------ voice entries save by themselves (Dev B 12/21): 「已記下」, not the input box
NEW_AC1 = "在首頁用語音說「早餐花了一百元」後，出現「已記下」，且列表出現項目「早餐」、金額 100 的紀錄"
VALUE_PLAN = [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=chat-mic", "expect_change": True},
              {"action": "click", "selector": "testid=chat-send", "expect_change": True},
              {"action": "assert_value", "selector": "input[name=title]", "value": "早餐"},
              {"action": "assert_value", "selector": "input[name=amount]", "value": "100"},
              {"action": "assert_value", "selector": "select[name=type]", "value": "支出"}]


def test_test8_plan_expecting_the_input_box_checks_what_was_saved():
    steps, spoken = coverage.use_speech(AC1, VALUE_PLAN)
    steps, saved = coverage.saved_not_filled(steps, SPEC)
    assert spoken == ["早餐花了一百元"] and saved == ["早餐", "100", "支出"]
    assert [s["action"] for s in steps] == ["goto", "speak", "wait", "assert_text", "assert_text", "assert_text"]
    assert all("已記下" in s["note"] for s in steps[3:])
    assert coverage.missing_actions(AC1, steps, SPEC) == []


def test_saved_not_filled_only_where_the_entry_saves_by_itself():
    mic_only = [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=chat-mic"},
                {"action": "assert_value", "selector": "input[name=title]", "value": "早餐"}]
    assert coverage.saved_not_filled(mic_only, SPEC)[1] == ["早餐"]                          # the mic path too
    before = [{"action": "goto", "value": ""}, {"action": "assert_value", "selector": "input[name=q]", "value": "x"},
              {"action": "speak", "value": "早餐花了一百元"}]
    assert coverage.saved_not_filled(before, SPEC)[1] == []                                  # nothing said yet: left alone
    off = copy.deepcopy(SPEC)
    off["pages"][0]["components"][1]["auto_save"] = False
    assert coverage.saved_not_filled(mic_only, off)[1] == []                                 # auto_save:false → it does fill
    one = copy.deepcopy(SPEC)
    one["pages"][0]["components"][1] = {"type": "voice_input", "target": "title", "label": "按住說話"}
    assert not coverage.autosaves(one, "/") and coverage.saved_not_filled(mic_only, one)[1] == []    # target only: fills the box
    one["pages"][0]["components"][1]["fields"] = [{"id": "title", "required": True}]
    assert coverage.autosaves(one, "/") and not coverage.autosaves(one, "/?ref=3")           # a form for another record: no
    assert not coverage.autosaves(SPEC, "/history")


def _brief_of(*descs):
    b = _brief()
    b["acceptance_criteria"] = [{"id": f"AC-{i + 1}", "description": d, "type": "functional", "maps_to_feature": None}
                                for i, d in enumerate(descs)]
    return b


@pytest.mark.parametrize("desc,plan", [(AC1, VALUE_PLAN),
                                       ("在首頁用語音說「早餐花了一百元」後，項目名稱欄位被填入「早餐」、金額欄位被填入「100」、收支類型欄位被填入「支出」",
                                        VALUE_PLAN),                                        # the old 「輸入框填入」 wording
                                       (NEW_AC1, [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=chat-mic"},
                                                  {"action": "assert_text", "value": "已記下"}, {"action": "assert_text", "value": "早餐"},
                                                  {"action": "assert_text", "value": "100"}])])
def test_acceptance_passes_by_code_when_the_line_was_saved(monkeypatch, desc, plan):
    """test8 AC-1 as written then (清單出現…) and as #0 writes it now (出現「已記下」…): said once, saved, passed without the VLM."""
    monkeypatch.setattr(acceptance, "plan_steps", lambda brief, spec, build, state, **kw:
                        {c.id: {"criterion_id": c.id, "steps": copy.deepcopy(plan), "deterministic": True} for c in brief.acceptance_criteria})
    monkeypatch.setattr(acceptance, "judge", lambda *a, **k: pytest.fail("the VLM judge should not be needed"))
    sent = []

    def tool(url, steps, out_dir, viewport=(1280, 800), **kw):
        spoke = any(s["action"] == "speak" for s in steps)
        sent.extend(steps if spoke else [])
        text = "已記下 ✓ 項目名稱＝早餐 金額＝100 收支類型＝支出 最近紀錄 早餐 NT$ 100" if spoke else "你好！直接用說的或打字告訴我就好。"
        return {"ok": True, "console_errors": [], "steps": [
            {"index": i, "action": s["action"], "ok": True, "error": None, "screenshot": f"{out_dir}/s{i}.png",
             "url": "http://x/#/", "visible_text": text} for i, s in enumerate(steps)]}
    st = {"project_id": "t-saved", "idea_brief": _brief_of(desc), "round": 1, "design_spec": SPEC,
          "poc_build": {"version": 1, "preview_url": "http://x/", "source_path": "/nonexistent"}}
    st = acceptance.run(st, None, tool)
    r = st["acceptance_report"]["results"][0]
    assert r["status"] == "pass" and "程式判定" in r["note"], r
    assert not any(s["action"] == "assert_value" for s in sent) and not any(s["action"] == "click" for s in sent)


def test_spoken_line_counts_as_used_input():
    plan = {"steps": [{"action": "speak", "value": "早餐花了一百元"}, {"action": "assert_text", "value": "已記下"},
                      {"action": "assert_text", "value": "早餐"}, {"action": "assert_text", "value": "100"}]}
    assert acceptance.uncovered_strings(type("C", (), {"description": NEW_AC1})(), plan) == []


def test_pm_writes_voice_criteria_as_saved_not_filled():
    from backend.agents.pm import prompts as pm_prompts, simulated
    from backend.agents.pm import quality
    from backend.agents.pm.feedback_acs import _ACTION, criterion_for
    from backend.agents.pm.scope import scope_issues
    text = "".join(str(getattr(pm_prompts, k)) for k in dir(pm_prompts) if k.isupper())
    assert "出現「已記下」" in text and "還差" in text
    assert "〈欄位〉輸入框被填入示範內容，並顯示「模擬」標示」，不要寫「說出某句話後" not in text   # the old good example is gone
    assert "已記下" in _ACTION["voice_input"] and "輸入框" not in _ACTION["voice_input"]
    out = criterion_for({"quote": "希望可以直接用語音輸入，不用打字"})
    assert "輸入框被填入" not in out["description"]
    voice = next(t for n, _, t in simulated.CAPABILITIES if n == "語音輸入")
    assert "直接記下" in voice and "還差" in voice and "填入標示" not in voice
    b = _brief_with(NEW_AC1)
    assert quality.ac_shape_issues(b) == [] and scope_issues(b) == []
    assert coverage.speech_lines(NEW_AC1) == ["早餐花了一百元"]
    assert not any("已記下" in a["target"] for a in coverage.ac_actions(NEW_AC1))              # 「已記下」 is a result, not an action


def test_plan_and_judge_rules_never_expect_the_input_box_after_speech():
    assert "不要用 assert_value 檢查輸入框" in acceptance.PLAN_SYSTEM and "testid=chat-mic" in acceptance.PLAN_SYSTEM
    assert "不可以因為輸入框是空的判 fail" in acceptance.JUDGE_SYSTEM and "還差" in acceptance.JUDGE_SYSTEM



# ------------------------------------------------------------------ AI fill in live acceptance (PM 12/21: /api/poc/fill, Dev B /_fill)
def test_rules_heard_only_when_the_line_went_through_the_rules():
    steps = [{"action": "goto", "value": ""}, {"action": "speak", "value": "一天四次三餐飯後跟睡前"}, {"action": "wait", "value": "800"},
             {"action": "assert_text", "value": "已記下"}]
    ok = lambda **f: {"steps": [{"index": i, "action": s["action"], "ok": not s["action"].startswith("assert"), **(f if i == 1 else {})}
                                for i, s in enumerate(steps)]}
    assert "mock／CI" in coverage.rules_heard(steps, ok(), ai_on=False)
    assert coverage.rules_heard(steps, ok(), ai_on=True) is None                                   # no report: the AI did it
    assert coverage.rules_heard(steps, ok(fill={"source": "ai"}), ai_on=True) is None
    why = coverage.rules_heard(steps, ok(fill={"source": "rules", "reason": "今天的 AI 額度快用完了"}), ai_on=True)
    assert "額度快用完" in why
    broke = {"steps": [{"index": 0, "action": "goto", "ok": False}]}
    assert coverage.rules_heard(steps, broke, ai_on=False) is None                                 # failed before saying anything
    assert coverage.rules_heard(steps[:1], ok(), ai_on=False) is None


def test_pm_may_write_natural_sentences_for_voice_criteria():
    from backend.agents.pm import prompts as pm_prompts
    text = "".join(str(getattr(pm_prompts, k)) for k in dir(pm_prompts) if k.isupper())
    assert "自然句" in text and "不必遷就固定句型" in text
