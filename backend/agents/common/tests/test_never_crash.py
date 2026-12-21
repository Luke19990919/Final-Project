"""Never crash (PM 2026-12-21, 12-idea batch: a project failed inside #0 on real output). When a model reply is not quite right,
#0 / #1 / triage hand over a degraded result with a plain warning; #0 fails only when not one usable brief exists, and says why.

Seeded random mutations of the mock fixtures (keys deleted, values of the wrong type, junk list items, odd strings), 1000+ in
total. No model calls: complete_json is replaced by a fake that validates like the real one (invalid → LLMError)."""
import copy
import random

import pytest
from pydantic import ValidationError

from shared.schemas import ChatQuestion, IdeaBrief, ResearchReport

from backend.agents.common import LLMError
from backend.agents.pm import agent as pm
from backend.agents.pm import coerce, placement, simulated, sources
from backend.agents.pm import mock as pm_mock
from backend.agents.pm import triage as T
from backend.agents.pm.quality import ac_shape_issues, copy_warnings, keep_scope, kept_back_warnings, validate_brief
from backend.agents.pm.scope import scope_warnings
from backend.agents.research import agent as R
from backend.agents.research import lookup as L
from backend.agents.research import mock as rmock

IDEA = "幫學生找現在校園裡哪些教室是空的可以自習，可以依大樓和時段查詢，看得到教室位置"   # the batch idea that failed (test data)

JUNK = [None, 0, -1, 3.5, True, False, "", "   ", "x" * 300, "「」「", "後，", "超過 99999 元時", "AC-1", "AC-1", [], {}, [None],
        [1, "a"], {"a": 1}, {"text": "在首頁點擊「查詢」後，出現「302 教室」"}, "\n\n", "😀", "(?:[", r"\d+", "%s {x} {}", "functional",
        "visual", "user", "unknown", "在「」頁", "「「「", "超過「", "兩台手機即時同步", "學校課表系統", "AI 預測空教室", "地圖", "pain-9"]
TAILS = ["「", "」", "超過 3 人時", "後，", "\\", "{", "AC-", "，即時同步到另一台手機", "（AI 預測）", "在「」頁"]


def _paths(node, path=()):
    yield path
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _paths(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _paths(v, path + (i,))


def _at(node, path):
    for p in path:
        node = node[p]
    return node


def mutate(base, rng, root=False):
    """1–4 random edits anywhere in a JSON-like tree; root=True may also replace the whole reply."""
    data = copy.deepcopy(base)
    for _ in range(rng.randint(1, 4)):
        paths = [p for p in _paths(data) if p or root]
        if not paths:
            break
        path = rng.choice(paths)
        if not path:
            return copy.deepcopy(rng.choice(JUNK + [[data], "not json"]))
        parent, key = _at(data, path[:-1]), path[-1]
        cur, op = parent[key], rng.randrange(7)
        if op == 0:
            parent.pop(key) if isinstance(parent, list) else parent.pop(key)
        elif op == 1:
            parent[key] = copy.deepcopy(rng.choice(JUNK))
        elif op == 2:
            parent[key] = [cur]
        elif op == 3 and isinstance(cur, list) and cur:
            parent[key] = cur[0]
        elif op == 4 and isinstance(cur, list):
            cur.insert(rng.randrange(len(cur) + 1), copy.deepcopy(rng.choice(JUNK)))
        elif op == 5 and isinstance(cur, str):
            parent[key] = cur + rng.choice(TAILS)
        elif op == 6 and isinstance(parent, dict):
            parent[rng.choice(["extra", "notes", "mvp", "類型"])] = copy.deepcopy(rng.choice(JUNK))
        else:
            parent[key] = copy.deepcopy(rng.choice(JUNK))
    return data


def _fake(replies):
    """complete_json without a model: call i takes replies[i] (the last one repeats); model_cls validates like the real one."""
    calls = []

    def fake(msgs, model_cls=None, **kw):
        data = copy.deepcopy(replies[min(len(calls), len(replies) - 1)])
        calls.append(kw.get("tier"))
        if isinstance(data, Exception):
            raise data
        if model_cls is None:
            return data
        try:
            return model_cls.model_validate(data)
        except (ValueError, ValidationError) as e:
            raise LLMError(f"JSON output still invalid: {e}") from e
    return fake


def _start(**pm_state):
    return {"project_id": "fz", "idea": IDEA, "pm": dict(pm_state)}


# ---------------------------------------------------------------- the idea that failed, offline
def test_the_failed_idea_runs_offline_and_no_step_is_skipped():
    st = pm.run(_start(start_now=True))
    b = IdeaBrief.model_validate(st["idea_brief"])
    assert b.title and not [w for w in b.quality_warnings if w.startswith("自動檢查")]
    found = dict(simulated.detect(IDEA, "串接學校的課表系統，即時顯示哪些教室是空的", "在地圖上看到教室位置", "AI 預測哪間教室晚上會空"))
    assert {"外部系統資料", "定位／地圖", "AI 產生的數值"} <= set(found)
    assert "學校課表" in found["外部系統資料"] and "串接" not in found["外部系統資料"]          # a verb is never named as a system
    assert simulated.detect("資料要能串接")[0][1] == "外部系統資料：不會真的連到外部系統，以示範資料代替外部系統"
    assert T.capability_of(IDEA) is None and T.capability_of("能不能查即時的空教室") == "unsupported"


# ---------------------------------------------------------------- #0 brief replies (4 × 60 = 240)
@pytest.mark.parametrize("seed", range(4))
def test_brief_replies_of_any_shape_still_give_a_brief(monkeypatch, seed):
    rng, base = random.Random(seed), pm_mock.brief_for(IDEA)
    for _ in range(60):
        monkeypatch.setattr(pm, "complete_json", _fake([mutate(base, rng) for _ in range(3)]))
        st = pm.run(_start(start_now=True))
        b = IdeaBrief.model_validate(st["idea_brief"])
        assert b.title and b.one_liner and all(isinstance(w, str) and w for w in b.quality_warnings)
        assert len({a.id for a in b.acceptance_criteria}) == len(b.acceptance_criteria)     # the contract's unique ids


def test_almost_right_output_is_cleaned_not_rejected_and_said():
    raw = pm_mock.brief_for(IDEA)
    raw.update({"notes": "多出來的欄位", "field_sources": {"target_users": None, "pain_points": "unknown", "must_have": "user"},
                "ai_items": {"target_users": "想自習的學生"}, "nice_to_have": "收藏教室", "title": ""})
    raw["acceptance_criteria"][5]["type"] = "UI"
    raw["acceptance_criteria"].append("在首頁點擊「查詢」後，出現「302 教室」")
    raw["acceptance_criteria"].append({"id": "AC-9", "description": None, "type": "functional"})
    notes = []
    b = coerce.brief_model(IDEA, notes).model_validate(raw)
    assert b.field_sources == {"must_have": "user"} and b.ai_items == {"target_users": ["想自習的學生"]}
    assert b.nice_to_have == ["收藏教室"] and b.title == "幫學生找現在校園裡哪些教室是空的"[:16]
    assert b.acceptance_criteria[5].type == "visual" and b.acceptance_criteria[-1].id == "AC-9"   # next free id, the empty one dropped
    assert len(notes) == 1 and "丟掉 1 條沒有內容的驗收條件" in notes[0] and "專案名稱是空的" in notes[0]
    valid = pm_mock.brief_for(IDEA)
    notes = []
    assert coerce.brief_model(IDEA, notes).model_validate(valid).model_dump(exclude={"created_at"}) == \
        IdeaBrief.model_validate(valid).model_dump(exclude={"created_at"}) and notes == []          # valid output: untouched


def test_not_an_object_fails_with_a_plain_reason(monkeypatch):
    monkeypatch.setattr(pm, "complete_json", _fake([LLMError("JSON output still invalid after 2 rewrites (tier cheap): x")]))
    with pytest.raises(LLMError, match="#0 無法產生需求摘要.*沒有可以交出的版本"):
        pm.run(_start(start_now=True))
    with pytest.raises(ValueError):
        coerce.brief_model(IDEA).model_validate(["not", "a", "brief"])


def test_quota_errors_keep_their_own_kind(monkeypatch):
    from backend.agents.common import QuotaExceeded
    monkeypatch.setattr(pm, "complete_json", _fake([QuotaExceeded("daily quota")]))
    with pytest.raises(QuotaExceeded):
        pm.run(_start(start_now=True))


def test_a_failed_repair_keeps_the_brief_before_it(monkeypatch):
    small = pm_mock.brief_for(IDEA)
    small["acceptance_criteria"] = small["acceptance_criteria"][:5]         # too few ACs → a repair is asked
    monkeypatch.setattr(pm, "complete_json", _fake([small, LLMError("JSON output still invalid")]))
    b = pm.run(_start(start_now=True))["idea_brief"]
    assert [a["id"] for a in b["acceptance_criteria"]] == [f"AC-{i}" for i in range(1, 6)]
    assert pm.REPAIR_FAILED in b["quality_warnings"]


def test_a_step_that_raises_is_skipped_and_said(monkeypatch):
    def boom(*a, **k):
        raise TypeError("boom")
    for mod, name in ((pm.simulated, "annotate"), (pm.sources, "short_title"), (pm.placement, "core_chat_on_home"),
                      (pm.sources, "apply_to_brief")):
        monkeypatch.setattr(mod, name, boom)
    monkeypatch.setattr(pm, "validate_brief", boom)
    monkeypatch.setattr(pm, "keep_scope", boom)
    b = pm.run(_start(start_now=True))["idea_brief"]
    said = " ".join(b["quality_warnings"])
    for label in ("模擬功能說明", "專案短名", "核心對話放首頁", "標示需求來源", "需求摘要品質檢查"):
        assert f"自動檢查「{label}」出錯" in said
    assert b["title"] and len(b["acceptance_criteria"]) == 8


def test_duplicate_ids_and_an_empty_feature_list_are_fixed_without_inventing():
    b = IdeaBrief.model_validate(pm_mock.brief_for(IDEA))
    b.acceptance_criteria[3].id = "AC-1"
    b.must_have = []
    notes = []
    out = coerce.handover(b, IDEA, notes)
    ids = [a.id for a in out.acceptance_criteria]
    assert len(set(ids)) == 8 and ids[3] == "AC-4"                       # the smallest free number
    assert out.must_have == list(dict.fromkeys(a.maps_to_feature for a in out.acceptance_criteria if a.maps_to_feature))
    assert any("重新編號" in n for n in notes) and any("必要功能是空的" in n for n in notes)


# ---------------------------------------------------------------- #0 rules on odd but valid briefs, no guard (4 × 50 = 200)
@pytest.mark.parametrize("seed", range(4))
def test_rules_never_raise_on_odd_briefs(seed):
    rng, base = random.Random(100 + seed), pm_mock.brief_for(IDEA)
    for _ in range(50):
        b1, b2 = coerce.ensure_brief(mutate(base, rng), IDEA), coerce.ensure_brief(mutate(base, rng), IDEA)
        user = rng.choice([IDEA, "", "超過 3 人時「」", "兩台手機即時同步"])
        issues = validate_brief(b1, user, IDEA)
        copy_warnings(b1, user), scope_warnings(b1), ac_shape_issues(b1)
        track = {}
        out, _notes = keep_scope(b1, b2, issues, user, track)
        kept_back_warnings(out, validate_brief(out, user, IDEA), track)
        simulated.annotate(b1.constraints, IDEA, user, b1.one_liner, " ".join(b1.must_have))
        placement.core_chat_on_home(b1.must_have, b1.acceptance_criteria)
        sources.apply_to_brief(b1, [], user, start_now=rng.random() < .5)
        sources.short_title(b1.title, b1.acceptance_criteria, user)
        coerce.handover(b1, IDEA, [])


# ---------------------------------------------------------------- #0 wrong-typed brief objects into _finish (100)
def test_wrong_typed_brief_objects_still_finish():
    rng, base = random.Random(7), pm_mock.brief_for(IDEA)
    for _ in range(100):
        raw = mutate(base, rng)
        obj = IdeaBrief.model_construct(**{k: v for k, v in raw.items() if k in IdeaBrief.model_fields})
        st = pm._finish(_start(round=0, history=[], pending_questions=[], answers=None), obj)
        b = IdeaBrief.model_validate(st["idea_brief"])
        assert b.title and all(isinstance(w, str) for w in b.quality_warnings)


# ---------------------------------------------------------------- #0 decide replies (120)
def test_decide_replies_of_any_shape_never_raise(monkeypatch):
    from backend.app import contracts
    rng, base = random.Random(11), pm_mock.DECIDE_BY_ROUND[1]
    asked = 0
    for _ in range(120):
        monkeypatch.setattr(pm, "complete_json", _fake([mutate(base, rng, root=True), pm_mock.brief_for(IDEA)]))
        st = pm.run(_start())
        if st.get("awaiting_user"):
            asked += 1
            qs = st["pm"]["pending_questions"]
            assert qs and all(ChatQuestion(**q) for q in qs)
            assert not any(o["label"] in ("", "None") or o["desc"] == "None" for q in qs for o in q["options"])
            assert [r["field"] for r in st["pm"]["draft"]["rows"]] == list(sources.FIELDS)
            contracts.validate("pm_clarify", "clarify", st, [], 0)
        else:
            IdeaBrief.model_validate(st["idea_brief"])
    assert 20 < asked < 120                                     # both paths were exercised


# ---------------------------------------------------------------- triage replies and page data (2 × 100 = 200)
FB = "空教室列表的查詢按鈕按了沒反應，還有 AI 應該自己上網查每間教室的開放時間"
SPEC = {"pages": [{"name": "空教室列表", "route": "/", "components": [{"type": "list", "label": "空教室"}, {"type": "search", "label": "查詢"}]},
                  {"name": "教室詳情", "route": "/room", "components": [{"type": "detail", "label": "教室位置"}]}],
        "nav": [{"label": "首頁", "to": "/"}]}


@pytest.mark.parametrize("seed", range(2))
def test_triage_never_raises_and_keeps_the_contract(monkeypatch, seed):
    from backend.app import contracts
    rng = random.Random(200 + seed)
    state = {"user_feedback": FB, "design_spec": SPEC, "selected_mvp": [{"title": "依大樓和時段查詢空教室"}], "idea_brief": {"must_have": ["查詢"]}}
    reply = {"items": [{"kind": "fix", "targets": ["dev"], "quote": "查詢按鈕按了沒反應", "maps_to": "/", "summary": "查詢鈕要修"},
                       {"kind": "new_capability", "capability": "web_lookup", "targets": [], "quote": "AI 應該自己上網查每間教室的開放時間",
                        "maps_to": "/room", "summary": "要上網查"}], "summary": "一項修正、一項新能力"}
    for _ in range(100):
        monkeypatch.setattr(T, "complete_json", _fake([mutate(reply, rng, root=True)]))
        st = T.run(mutate(state, rng))
        contracts.validate("pm_triage", "triage", st, [], 0)
        assert all(isinstance(i["at"], list) for i in st["feedback_triage"]["items"])


def test_triage_with_nothing_usable_still_routes_online_words_by_code(monkeypatch):
    monkeypatch.setattr(T, "complete_json", _fake(["not an object"]))
    out = T.run({"user_feedback": "AI 應該自己上網查每間教室的開放時間", "design_spec": SPEC})["feedback_triage"]
    assert out["kind"] == "new_capability" and out["capabilities"][0]["capability"] == "web_lookup"


# ---------------------------------------------------------------- #1 research replies (5 stages × 30 = 150)
BRIEF = IdeaBrief.model_validate(pm_mock.brief_for(IDEA)).model_dump(mode="json")
STAGES = ("expand", "extract", "cluster", "competitors", "synth")


@pytest.mark.parametrize("stage", STAGES)
def test_research_replies_never_crash(monkeypatch, stage):
    """No stage fails the research (PM 2026-12-21): too few competitors / no MVP are handed over as they are (the contract's
    degrade_research says so and builds MVP options from must_have)."""
    of = {id(rmock.EXPAND): "expand", id(rmock.CLUSTER): "cluster", id(rmock.COMPETITORS): "competitors", id(rmock.SYNTH): "synth"}
    rng = random.Random(STAGES.index(stage))
    rejected = 0
    for _ in range(30):
        def fake(msgs, model_cls=None, **kw):
            base = kw["mock_response"]
            data = mutate(base, rng, root=True) if of.get(id(base), "extract") == stage else copy.deepcopy(base)
            if model_cls is None:
                return data
            try:
                return model_cls.model_validate(data)
            except (ValueError, ValidationError) as e:
                raise LLMError(f"JSON output still invalid: {e}") from e
        monkeypatch.setattr(R, "complete_json", fake)
        st = R.run({"project_id": "fz", "idea_brief": copy.deepcopy(BRIEF)})
        ResearchReport.model_validate(st["research_report"])
        rejected += bool(st["research"]["stats"]["warnings"]) or not st["research_report"]["mvp_suggestions"]
    assert stage not in ("competitors", "synth") or rejected > 0                  # the degrade path really ran


# ---------------------------------------------------------------- #1 lookup copy (120)
def test_lookup_copy_of_any_shape_never_raises():
    rng = random.Random(31)
    topics = [{"key": "open_hours", "label": "開放時間"}, {"key": "place", "label": "位置"}]
    pages = L.offline_pages("綜合教學館", topics)
    base = L.offline_copy("綜合教學館", topics)
    for _ in range(120):
        item, dropped = L.build_item("p1", "綜合教學館", topics, pages, mutate(base, rng, root=True))
        assert set(item["topics"]) == {"open_hours", "place"} and isinstance(dropped, list)
        assert all(isinstance(a, str) for a in item["aliases"])


def test_research_hands_over_two_competitors_and_no_mvp_with_warnings(monkeypatch):
    two = {"competitors": rmock.COMPETITORS["competitors"][:2]}
    fake = _fake_by_mock({id(rmock.COMPETITORS): two, id(rmock.SYNTH): {"opportunities": ["機會"], "mvp_suggestions": []}})
    monkeypatch.setattr(R, "complete_json", fake)
    st = R.run({"project_id": "fz", "idea_brief": copy.deepcopy(BRIEF)})
    r = ResearchReport.model_validate(st["research_report"])
    assert len(r.competitors) == 2 and r.mvp_suggestions == [] and r.opportunities == ["機會"]
    assert r.warnings == ["這次只找到 2 家可比較的產品",                       # the card's line, in the PM's words
                          "這次沒有整理出和 AI 自動化有關的差異化重點"]             # the reply had no differentiators (12/21)
    from backend.app import contracts                                          # the architect's degrade: MVP options from must_have
    ok = contracts.validate("research", "research", st, ["research_report"], 0)["research_report"]
    assert [m["title"] for m in ok["mvp_suggestions"]] == BRIEF["must_have"][:8]
    assert {m["source"] for m in ok["mvp_suggestions"]} == {"brief_features"}
    assert ok["warnings"] == ["這次只找到 2 家可比較的產品", "這次沒有整理出和 AI 自動化有關的差異化重點",
                              "研究沒有產出 MVP 建議，這裡改用需求書的必要功能當選項"]   # the contract adds no second 差異化 line


def test_research_with_no_competitor_says_so_and_invents_none(monkeypatch):
    bad = {"competitors": [{"url": "https://x"}, "not a competitor"]}
    monkeypatch.setattr(R, "complete_json", _fake_by_mock({id(rmock.COMPETITORS): bad}))
    st = R.run({"project_id": "fz", "idea_brief": copy.deepcopy(BRIEF)})
    assert st["research_report"]["competitors"] == []
    assert st["research_report"]["warnings"] == ["競品比較的回覆裡有 2 家資料格式不對，已略過", "沒有找到可比較的產品"]


def test_research_quota_errors_still_raise(monkeypatch):
    from backend.agents.common import QuotaExceeded
    monkeypatch.setattr(R, "complete_json", _fake_by_mock({id(rmock.COMPETITORS): QuotaExceeded("daily quota")}))
    with pytest.raises(QuotaExceeded):
        R.run({"project_id": "fz", "idea_brief": copy.deepcopy(BRIEF)})


def _fake_by_mock(by_id):
    """complete_json for research: the reply for a stage is chosen by its mock_response object; validation like the real one."""
    def fake(msgs, model_cls=None, **kw):
        data = copy.deepcopy(by_id.get(id(kw["mock_response"]), kw["mock_response"]))
        if isinstance(data, Exception):
            raise data
        if model_cls is None:
            return data
        try:
            return model_cls.model_validate(data)
        except (ValueError, ValidationError) as e:
            raise LLMError(f"JSON output still invalid: {e}") from e
    return fake


# ---------------------------------------------------------------- #0 with no acceptance criterion (PM 2026-12-21)
def _no_acs(**over):
    b = pm_mock.brief_for(IDEA)
    b["acceptance_criteria"] = []
    b.update(over)
    return b


def _by_last_message(normal, after_criteria_ask):
    asks = []

    def fake(msgs, model_cls=None, **kw):
        asked = msgs[-1]["content"].startswith(pm.prompts.CRITERIA_USER[:20])
        asks.append(asked)
        return model_cls.model_validate(copy.deepcopy(after_criteria_ask if asked else normal))
    return fake, asks


def test_no_criteria_gets_one_targeted_retry_first(monkeypatch):
    fake, asks = _by_last_message(_no_acs(), pm_mock.brief_for(IDEA))
    monkeypatch.setattr(pm, "complete_json", fake)
    b = pm.run(_start(start_now=True))["idea_brief"]
    assert asks.count(True) == 1 and asks[-1] is True
    assert len(b["acceptance_criteria"]) == 8 and "acceptance_criteria" not in b["ai_items"]     # the model's own criteria


def test_still_no_criteria_are_filled_from_the_features_and_marked(monkeypatch):
    from backend.app import contracts
    fake, asks = _by_last_message(_no_acs(), _no_acs())
    monkeypatch.setattr(pm, "complete_json", fake)
    st = pm.run(_start(start_now=True))
    b = st["idea_brief"]
    want = [coerce.CRITERION_FROM_FEATURE.format(f=f) for f in b["must_have"]]
    assert [a["description"] for a in b["acceptance_criteria"]] == want and asks.count(True) == 1
    assert [a["maps_to_feature"] for a in b["acceptance_criteria"]] == b["must_have"]
    assert b["ai_items"]["acceptance_criteria"] == want and b["field_sources"]["acceptance_criteria"] == "ai_guess"
    assert any("先依必要功能補了" in w for w in b["quality_warnings"])
    contracts.validate("pm_clarify", "clarify", st, ["idea_brief"], 0)


def test_no_criteria_and_no_features_make_nothing_up(monkeypatch):
    from backend.app import contracts
    fake, asks = _by_last_message(_no_acs(must_have=[]), _no_acs(must_have=[]))
    monkeypatch.setattr(pm, "complete_json", fake)
    st = pm.run(_start(start_now=True))
    assert st["idea_brief"]["acceptance_criteria"] == [] and True not in asks          # nothing to ask for, nothing invented
    with pytest.raises(contracts.ContractError, match="acceptance_criteria 不可為空"):
        contracts.validate("pm_clarify", "clarify", st, ["idea_brief"], 0)


# ---------------------------------------------------------------- pain points with no evidence (PM 2026-12-21)
def test_guessed_pain_points_have_no_evidence_and_say_unsupported():
    st = R.run({"project_id": "fz", "idea_brief": copy.deepcopy(BRIEF)})
    pains = st["research_report"]["pain_points"]
    guessed = [p for p in pains if p["unsupported"]]
    assert [p["summary"] for p in guessed] == [x["summary"] for x in rmock.CLUSTER["ai_inferred"]]
    assert all(p["evidence"] == [] and p["frequency"] == 0 for p in guessed)
    assert not any(e["source_type"] == "AI推測" for p in pains for e in p["evidence"])       # AI reasoning is never evidence
    if "rationale" in ResearchReport.model_fields["pain_points"].annotation.__args__[0].model_fields:
        assert guessed[0]["rationale"] == f"AI 推測：{rmock.CLUSTER['ai_inferred'][0]['reason']}"
    assert all(e["url"] for p in pains if not p["unsupported"] for e in p["evidence"])


def test_no_pain_found_is_left_to_the_contract_fallback(monkeypatch):
    from backend.app import contracts
    monkeypatch.setattr(R, "complete_json", _fake_by_mock({id(rmock.CLUSTER): {"clusters": [], "ai_inferred": []}}))
    st = R.run({"project_id": "fz", "idea_brief": copy.deepcopy(BRIEF)})
    assert st["research_report"]["pain_points"] == []                                # research invents nothing
    st["idea_brief"] = copy.deepcopy(BRIEF)
    ok = contracts.validate("research", "research", st, ["research_report"], 0)["research_report"]
    assert [p["summary"] for p in ok["pain_points"]] == BRIEF["pain_points"]
    assert all(p["unsupported"] and p["evidence"] == [] for p in ok["pain_points"])
    assert any("沒有找到佐證" in w for w in ok["warnings"])
