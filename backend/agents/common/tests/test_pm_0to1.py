"""#0 / #1 for the 0→1 flow (architect's schema 2026-12-20): skip, start_now, draft table, field_sources / assumptions,
options {label, desc} + field, short title, MVP limited to the adopted pain points (pain_refs + selected_pain_ids). Mock only."""
import copy
import os

os.environ.setdefault("LLM_MOCK", "1")

from shared.schemas import ChatQuestion, IdeaBrief  # noqa: E402

from backend.agents.pm import agent as pm  # noqa: E402
from backend.agents.pm import mock as pm_mock  # noqa: E402
from backend.agents.pm import mvp, sources  # noqa: E402
from backend.agents.research.agent import pain_refs  # noqa: E402

IDEA = "大學生二手教科書交換平台"


def _start(idea=IDEA):
    return pm.run({"project_id": "t0", "idea": idea})


def _calls(monkeypatch):
    """Record which system prompt each complete_json call used (DECIDE / BRIEF)."""
    seen = []
    real = pm.complete_json

    def spy(msgs, *a, **k):
        sys = msgs[0]["content"]
        seen.append("decide" if sys.startswith(pm.prompts.DECIDE_SYSTEM[:20]) and "IdeaBrief）？" in sys else
                    "brief" if sys == pm.prompts.BRIEF_SYSTEM else "other")
        return real(msgs, *a, **k)
    monkeypatch.setattr(pm, "complete_json", spy)
    return seen


# ---------------------------------------------------------------- questions: {label, desc} + field + draft
def test_questions_have_label_desc_options_field_and_a_draft():
    st = _start()
    qs = st["pm"]["pending_questions"]
    assert st["awaiting_user"] and len(qs) == 3
    for q in qs:
        ChatQuestion.model_validate(q)
        assert all(isinstance(o, dict) and o["label"] and "desc" in o for o in q["options"])
    assert [q["field"] for q in qs] == ["target_users", "must_have", "pain_points"]
    d = st["pm"]["draft"]
    assert [r["field"] for r in d["rows"]] == list(sources.FIELDS)
    assert [r["label"] for r in d["rows"]][:2] == ["想解決的問題", "目標客群"]
    assert d["missing"] == sum(1 for r in d["rows"] if r["value"] is None) == 4
    assert all(r["source"] is None for r in d["rows"] if r["value"] is None) and all(r["editable"] for r in d["rows"])


def test_sanitize_accepts_strings_and_dicts_and_drops_bad_fields():
    out = pm._sanitize_questions([
        {"text": "A？", "options": ["甲", {"label": "乙", "desc": "第二行"}, {"label": "甲"}], "field": "target_users"},
        {"text": "B？", "options": ["只有一個"]},
        {"text": "C？", "options": [{"label": "x" * 30}, "y"], "field": "not_a_field"},
    ], 1)
    assert [q["id"] for q in out] == ["r1q1", "r1q2"]                         # ids stay sequential after dropping B
    assert out[0]["options"] == [{"label": "甲", "desc": ""}, {"label": "乙", "desc": "第二行"}]   # duplicates dropped
    assert out[1]["field"] is None and len(out[1]["options"][0]["label"]) == 20


# ---------------------------------------------------------------- skip
def test_skip_is_not_an_answer_and_is_never_asked_again():
    st = _start()
    qs = st["pm"]["pending_questions"]
    st["pm"]["answers"] = {qs[0]["id"]: "__skip__", qs[1]["id"]: "面交"}
    st["pm"]["skipped"] = [{"id": qs[2]["id"], "text": qs[2]["text"]}]
    pm._absorb_answers(st["pm"])
    h = st["pm"]["history"][-1]
    assert h["answers"] == {qs[1]["id"]: "面交"} and h["skipped"] == [qs[0]["id"], qs[2]["id"]]
    assert st["pm"]["skipped"] == []
    assert "__skip__" not in pm._user_text(st)
    t = pm._transcript(st)
    assert t.count("使用者略過") == 2 and "A：面交" in t
    again = pm._sanitize_questions([{"text": qs[0]["text"], "options": ["a", "b"]},
                                    {"text": "換個說法問客群？", "field": "target_users", "options": ["a", "b"]},
                                    {"text": "新問題？", "field": "business", "options": ["a", "b"]}], 2, st["pm"]["history"])
    assert [q["text"] for q in again] == ["新問題？"]


def test_skipped_field_is_never_user_in_draft_or_brief():
    hist = [{"round": 1, "questions": [{"id": "r1q1", "text": "客群？", "field": "target_users", "options": []}],
             "answers": {}, "skipped": ["r1q1"]}]
    d = sources.draft({"target_users": {"value": "大學生", "source": "user"}}, hist, IDEA)
    row = next(r for r in d["rows"] if r["field"] == "target_users")
    assert row["value"] == "大學生" and row["source"] == "ai_guess"


def test_draft_rules_for_user_tag_and_unknown_source():
    d = sources.draft({"pain_points": {"value": "二手教科書不好找", "source": "user"},          # shares words with the idea → user
                       "alternative": {"value": "用 Excel 記帳", "source": "user"},             # never said, not answered → ai_guess
                       "demand": {"value": "想省錢", "source": "maybe"},                         # invalid source → unknown (no tag)
                       "business": "廣告收入",                                                     # bare string → value, unknown source
                       "research_method": {"value": "  ", "source": "user"}}, [], IDEA)          # empty → still missing
    by = {r["field"]: r for r in d["rows"]}
    assert by["pain_points"]["source"] == "user" and by["alternative"]["source"] == "ai_guess"
    assert by["demand"]["source"] is None and by["business"] == {**by["business"], "value": "廣告收入", "source": None}
    assert by["research_method"]["value"] is None and by["research_method"]["source"] is None
    assert d["missing"] == 5


# ---------------------------------------------------------------- start_now
def test_start_now_skips_the_decide_call_and_tags_guesses(monkeypatch):
    st = _start()
    seen = _calls(monkeypatch)
    qs = st["pm"]["pending_questions"]
    st["pm"]["answers"] = {}
    st["pm"]["skipped"] = [{"id": q["id"], "text": q["text"]} for q in qs]
    st["pm"]["start_now"] = True
    st = pm.run(st)
    assert "decide" not in seen and "brief" in seen
    b = IdeaBrief.model_validate(st["idea_brief"])
    assert b.field_sources["target_users"] == "ai_guess" and b.field_sources["must_have"] == "ai_guess"   # skipped → never user
    assert b.field_sources["pain_points"] == "ai_guess"
    assert not st["awaiting_user"] and st["pm"]["start_now"] is False and "draft" not in st["pm"]


def test_start_now_message_reaches_the_brief_prompt(monkeypatch):
    st = _start()
    got = {}
    real = pm.complete_json

    def spy(msgs, *a, **k):
        got.setdefault("msgs", msgs)
        return real(msgs, *a, **k)
    st["pm"]["answers"] = {q["id"]: "__skip__" for q in st["pm"]["pending_questions"]}
    st["pm"]["start_now"] = True
    monkeypatch.setattr(pm, "complete_json", spy)
    pm.run(st)
    assert any(m["content"] == pm.prompts.START_NOW_USER for m in got["msgs"])


# ---------------------------------------------------------------- full mock flow
def test_full_mock_flow_brief_has_sources_and_assumptions():
    st = _start()
    while st.get("awaiting_user"):
        st["pm"]["answers"] = {q["id"]: q["options"][0]["label"] for q in st["pm"]["pending_questions"]}
        st = pm.run(st)
    b = IdeaBrief.model_validate(st["idea_brief"])
    assert b.title == "課本循環站"
    assert set(b.field_sources) == {"target_users", "pain_points", "must_have", "constraints"}
    assert b.field_sources["target_users"] == "user"                     # answered a target_users question
    assert [a.id for a in b.assumptions] == ["AS-1", "AS-2", "AS-3", "AS-4"]
    assert any(a.kind == "decision_rule" for a in b.assumptions)
    assert all(a.source == "ai_guess" for a in b.assumptions)
    assert not any("判定" in ac.description for ac in b.acceptance_criteria)      # decision rule is not an AC


def test_assumptions_are_renumbered_and_empty_ones_dropped():
    data = copy.deepcopy(pm_mock.BRIEF)
    data["assumptions"] = [{"id": "x", "kind": "demand", "text": "  ", "source": "user"},
                           {"id": "y", "kind": "business", "text": "學生會付月費", "source": "user"},
                           {"id": "z", "kind": "decision_rule", "text": "3 位以上願意用", "source": "ai_guess"}]
    b = IdeaBrief.model_validate(data)
    sources.apply_to_brief(b, [], IDEA)
    assert [(a.id, a.kind, a.source) for a in b.assumptions] == [("AS-1", "business", "ai_guess"), ("AS-2", "decision_rule", "ai_guess")]


def test_short_title_rules():
    acs = [IdeaBrief.model_validate(pm_mock.BRIEF).acceptance_criteria[0]]
    assert sources.short_title("課本循環站", acs, IDEA) == "課本循環站"
    assert sources.short_title("課本循環站：讓同校大學生快速找到二手書", acs, IDEA) == "課本循環站"
    long = "讓同校大學生快速找到二手書的平台"
    assert sources.short_title(long, acs, IDEA) == long                  # no separator: keep (never cut mid-word)
    quoted = IdeaBrief.model_validate({**pm_mock.BRIEF, "acceptance_criteria": [
        {**pm_mock.BRIEF["acceptance_criteria"][0], "description": "導覽列顯示「課本循環站：同校二手書」"}]}).acceptance_criteria
    assert sources.short_title("課本循環站：同校二手書", quoted, IDEA) == "課本循環站：同校二手書"   # an AC quotes it: keep


# ---------------------------------------------------------------- MVP: adopted pain points only
REPORT = {
    "pain_points": [{"summary": "找不到特定課程的二手書"}, {"summary": "新課本太貴"}, {"summary": "面交容易被放鳥"}],
    "mvp_suggestions": [
        {"id": "mvp-1", "title": "依課程／書名搜尋", "rationale": "找不到書", "priority": "must", "pain_refs": ["pain-1"]},
        {"id": "mvp-2", "title": "預約面交", "rationale": "被放鳥", "priority": "must", "pain_refs": ["pain-3"]},
        {"id": "mvp-3", "title": "以書換書配對", "rationale": "差異化", "priority": "should", "pain_refs": []},
        {"id": "mvp-4", "title": "刊登書籍", "rationale": "省錢", "priority": "should", "pain_refs": ["pain-2", "pain-3"]},
    ],
}


def test_mvp_keeps_only_adopted_pains_recommended():
    st = mvp.run({"project_id": "m1", "research_report": REPORT, "selected_pain_ids": ["pain-1", "pain-2"]})
    c = {x["id"]: x for x in st["mvp_candidates"]}
    assert [x["id"] for x in st["mvp_candidates"]][-1] == "mvp-2"                       # pain-3 only → last
    assert c["mvp-2"]["recommended"] is False and c["mvp-2"]["description"].startswith("［對應的痛點這次不做：面交容易被放鳥］")
    assert c["mvp-1"]["recommended"] is True                                            # adopted pain
    assert not c["mvp-4"]["description"].startswith("［對應")                             # pain-2 adopted (pain-3 not) → kept
    assert not c["mvp-3"]["description"].startswith("［對應")                             # no refs → unchanged
    assert "採納的 2 個痛點" in st["messages"][-1]["content"]


def test_mvp_without_gate_or_with_empty_selection_is_unchanged():
    a = mvp.run({"project_id": "m2", "research_report": REPORT})["mvp_candidates"]
    b = mvp.run({"project_id": "m3", "research_report": REPORT, "selected_pain_ids": []})["mvp_candidates"]
    assert a == b and not any(x["description"].startswith("［對應") for x in a)


def test_pain_note_goes_through_revise_once(monkeypatch):
    calls = []
    real = mvp.complete_json

    def spy(*a, **k):
        calls.append(a[0][1]["content"])
        return real(*a, **k)
    monkeypatch.setattr(mvp, "complete_json", spy)
    st = {"project_id": "m4", "research_report": REPORT, "selected_pain_ids": ["pain-1"], "pain_note": "想加上書況照片"}
    st = mvp.run(st)
    assert len(calls) == 1 and "想加上書況照片" in calls[0] and st["pm"]["pain_note_applied"] == "想加上書況照片"
    mvp.run(st)
    assert len(calls) == 1                                                               # the same note is not applied twice


def test_research_pain_refs_are_checked_against_real_pain_points():
    assert pain_refs(["pain-1", "pain-9", 2, "3", "pain-1", "x", None], 3) == ["pain-1", "pain-2", "pain-3"]
    assert pain_refs("pain-1", 3) == [] and pain_refs([], 0) == []
