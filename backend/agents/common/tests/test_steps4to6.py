"""0→1 steps 4–6 (research/zero_to_one.py): quotes are checked against the source, every number is counted by code,
AI simulation is always labelled, no real data → empty. Mock / fake model only."""
import copy
import json
import os

os.environ.setdefault("LLM_MOCK", "1")

import pytest  # noqa: E402

from backend.agents.pm import mock as pm_mock  # noqa: E402
from backend.agents.research import mock as M  # noqa: E402
from backend.agents.research import zero_to_one as Z  # noqa: E402

REPORT = {
    "pain_points": [
        {"summary": "找不到特定課程的二手書", "evidence": [
            {"quote": "用課名搜根本搜不到", "source_type": "爬蟲", "url": "https://example.com/mock/ptt-1"},
            {"quote": "搜課本會跑出一堆不相關的東西", "source_type": "爬蟲", "url": "https://example.com/mock/app-1"}]},
        {"summary": "新課本太貴、只用一學期很浪費", "evidence": [
            {"quote": "光課本就花了快五千", "source_type": "搜尋", "url": "https://example.com/mock/dcard-1"}]},
        {"summary": "不確定二手價合理範圍", "evidence": [
            {"quote": "AI 推測：二手書沒有公開行情", "source_type": "AI推測", "url": None}]},
    ],
    "competitors": [
        {"name": "示範拍賣 App", "features": ["綜合商品拍賣", "聊天議價"], "strengths": ["使用者多"],
         "weaknesses": ["非專為課本設計"], "user_complaints": ["搜尋結果太雜"]},
        {"name": "臉書二手書社團", "features": ["免費刊登"], "strengths": ["同校同學多"],
         "weaknesses": ["無法依課名搜尋"], "user_complaints": []},
    ],
    "opportunities": ["社團與拍賣都不能依課名找書 → 以課名為核心的搜尋", "新課本太貴 → 同校二手循環"],
}


def _fake(monkeypatch, raw):
    calls = []

    def fake(msgs, *a, **k):
        calls.append(k)
        return copy.deepcopy(raw(msgs) if callable(raw) else raw)
    monkeypatch.setattr(Z, "complete_json", fake)
    return calls


def _state(**kw):
    return {"project_id": "z", "idea_brief": copy.deepcopy(pm_mock.BRIEF), "research_report": copy.deepcopy(REPORT), **kw}


@pytest.fixture(scope="module")
def mock_report():
    """The research agent's own offline report, so the step 4–6 mocks quote what #1's mock really found."""
    from backend.agents.research import agent as R
    st = R.run({"project_id": "mockrr", "idea": "大學生二手教科書交換平台", "idea_brief": {**pm_mock.BRIEF, "project_id": "mockrr"}})
    return st["research_report"]


def _turn(r, p, s, t="我覺得可以試試看"):
    return {"round": r, "persona_id": p, "stance": s, "text": t}


# ================================================================ step 4
def test_debate_quotes_must_exist_in_real_evidence_of_that_pain(monkeypatch):
    raw = {"personas": [
        {"id": "P1", "name": "小芸", "role": "新生", "grounded_in": [
            {"pain_index": 2, "quote": "光課本就花了快五千"},                        # real, right pain
            {"pain_index": 1, "quote": "光課本就花了快五千"},                        # real, but another pain's quote
            {"pain_index": 1, "quote": "社團的書都很舊"},                            # invented
            {"pain_index": 3, "quote": "二手書沒有公開行情"}]},                      # AI-inferred evidence cannot ground a persona
        {"id": "P2", "name": "阿哲", "role": "賣家", "grounded_in": [{"pain_index": "1", "quote": " 用課名搜根本搜不到。"}]}],
        "questions": [], "hypotheses": []}
    calls = _fake(monkeypatch, raw)
    d = Z.persona_debate(_state())
    assert len(calls) == 1 and calls[0]["tier"] == "default"
    p1, p2 = d["personas"]
    assert p1["grounded_in"] == [{"pain_index": 2, "quote": "光課本就花了快五千", "url": "https://example.com/mock/dcard-1"}]
    assert p2["grounded_in"][0]["quote"] == "用課名搜根本搜不到"              # the research text, not the model's copy
    assert sum(1 for x in d["dropped"] if x["kind"] == "grounded_in") == 3


def test_debate_selected_pains_limit_grounding(monkeypatch):
    raw = {"personas": [{"id": "P1", "name": "小芸", "role": "新生", "grounded_in": [{"pain_index": 2, "quote": "光課本就花了快五千"}]}]}
    _fake(monkeypatch, raw)
    assert Z.persona_debate(_state(selected_pain_ids=["pain-1"]))["personas"][0]["grounded_in"] == []


def test_debate_labels_counts_and_cleanup_are_code(monkeypatch):
    raw = {"source": "real_people", "disclaimer": "這些是真人", "personas": [
        {"id": "a", "name": f"人{i}", "role": "r", "age": 300 if i == 1 else 20, "is_synthetic": False} for i in range(1, 9)],
        "questions": [{"id": "q", "text": "只做同校面交？", "pro_turns": 99, "con_turns": 99, "turns": [
            _turn(1, "a", "pro"), _turn(1, "zz", "pro"), _turn(4, "a", "con"), _turn(1, "a", "maybe"), _turn(2, "a", "con", ""),
            _turn(2, "a", "con", "我猜八成的人都不會用"), _turn(3, "a", "neutral", "要看完成度"), _turn(2, "a", "con", "運費太貴")],
            "stance_before": {"a": 150, "zz": 10}, "stance_after": {"a": "-30.4"}}],
        "hypotheses": [{"text": "60% 的人願意面交", "needs": "interview"},
                       {"text": "同校面交可行", "from_persona_id": "zz", "question_id": "q", "needs": "phone"}]}
    _fake(monkeypatch, raw)
    d = Z.persona_debate(_state())
    assert d["source"] == "ai_simulated" and d["disclaimer"] == Z.DISCLAIMER
    assert len(d["personas"]) == Z.MAX_PERSONAS and all(p["is_synthetic"] for p in d["personas"])
    assert d["personas"][0]["age"] is None and [p["id"] for p in d["personas"]] == ["P1", "P2", "P3", "P4", "P5", "P6"]
    q = d["questions"][0]
    assert q["id"] == "D1" and [(t["round"], t["stance"]) for t in q["turns"]] == [(1, "pro"), (2, "con"), (3, "neutral")]
    assert (q["pro_turns"], q["con_turns"]) == (1, 1)                         # counted from turns, not the model's 99
    assert q["stance_before"] == {"P1": 100} and q["stance_after"] == {"P1": -30}      # repeated id "a" = the first persona
    assert {t["persona_id"] for t in q["turns"]} == {"P1"}
    assert any(x["kind"] == "turn" and "八成" in x["text"] for x in d["dropped"])
    assert [h["text"] for h in d["hypotheses"]] == ["同校面交可行"] and d["hypotheses"][0]["id"] == "H1"
    h = d["hypotheses"][0]
    assert h["from_persona_id"] is None and h["question_id"] == "D1" and h["needs"] == "interview" and h["status"] == "unverified"


def test_stat_pattern_keeps_ordinary_words():
    for ok in ("成本太高", "要看完成度", "成功率不重要", "變成習慣"):
        assert not Z._STAT.search(ok), ok
    for bad in ("八成的人", "60%學生", "百分之三十", "3 成"):
        assert Z._STAT.search(bad), bad


def test_debate_mock_end_to_end(mock_report):
    st = _state(research_report=copy.deepcopy(mock_report))
    d = Z.persona_debate(st)
    assert st["persona_debate"] is d and len(d["personas"]) == 6
    q = d["questions"][0]
    assert len(q["turns"]) == 18 and q["pro_turns"] + q["con_turns"] <= 18
    assert [x["text"] for x in d["dropped"]] == ["這句是模型捏造的不在原文裡"]
    assert [h["id"] for h in d["hypotheses"]] == ["H1", "H2", "H3", "H4"]


# ================================================================ step 5
def test_matrix_unknown_is_not_none_and_basis_must_exist():
    proposed = [
        {"feature_index": 1, "competitor_index": 2, "value": "none", "basis": "無法依課名搜尋"},      # weakness → none ok
        {"feature_index": 2, "competitor_index": 1, "value": "none", "basis": "沒有刊登功能"},        # not in research → unknown
        {"feature_index": 3, "competitor_index": 1, "value": "has", "basis": "搜尋結果太雜"},         # a complaint cannot back "has"
        {"feature_index": 3, "competitor_index": 2, "value": "partial", "basis": "同校同學多 "},       # strength, extra space ok
        {"feature_index": 9, "competitor_index": 1, "value": "has", "basis": "聊天議價"}]             # no such feature
    m = Z.matrix(["依課名搜尋", "刊登書籍", "預約面交", "免費刊登"], REPORT, proposed)
    assert m["competitors"] == ["示範拍賣 App", "臉書二手書社團"] and m["basis"] == "research_report"
    assert m["cells"] == [["unknown", "none"], ["unknown", "unknown"], ["unknown", "partial"], ["unknown", "has"]]
    assert m["cell_basis"][0][1] == "無法依課名搜尋" and m["cell_basis"][3][1] == "免費刊登"      # literal feature → has, no model
    assert Z.matrix(["x"], REPORT)["cells"] == [["unknown", "unknown"]]


def test_gaps_questions_and_fixed_fields(monkeypatch):
    raw = {"gaps": [{"question": "學生在意什麼？", "kind": "info_gap", "reason": "r", "hypothesis_id": "H1"},
                    {"question": "找不到書是痛點嗎？", "kind": "evidence_sufficient", "reason": "r", "hypothesis_id": "H9"},
                    {"question": "放鳥？", "kind": "rumour", "reason": "r"}],
           "questions": [{"gap_id": "G1", "text": "你上次怎麼買課本？", "helps_with": "h"},
                         {"gap_id": "G2", "text": "不該出現", "helps_with": "h"},
                         {"gap_id": "G1", "text": "八成同學都買二手，你呢？", "helps_with": "h"}],
           "to_verify": [{"opportunity_index": 1, "pain_index": 1, "text": "會用課名找書嗎"},
                         {"opportunity_index": 2, "pain_index": 7, "text": "會買二手嗎"}],
           "invites": [{"email": "x@example.com"}]}
    calls = _fake(monkeypatch, raw)
    st = _state(persona_debate={"hypotheses": [{"id": "H1", "text": "同校面交可行"}]})
    g = Z.gap_questionnaire(st)
    assert len(calls) == 1 and st["gap_questionnaire"] is g
    assert [(x["id"], x["kind"], x["hypothesis_id"]) for x in g["gaps"]] == [("G1", "info_gap", "H1"), ("G2", "evidence_sufficient", None)]
    assert [(q["id"], q["gap_id"], q["drafted_by"]) for q in g["questions"]] == [("Q1", "G1", "ai")]
    assert g["invites"] == [] and g["delivery"] == {"mode": "copy", "note": Z.DELIVERY_NOTE}
    o1, o2 = g["opportunities"]
    assert (o1["pain_index"], o1["evidence_count"], o1["to_verify"]) == (1, 2, "會用課名找書嗎")
    assert o2["pain_index"] == 2 and o2["evidence_count"] == 1                # invalid model index → text match fallback
    assert g["matrix"]["features"] == pm_mock.BRIEF["must_have"]


def test_gap_features_prefer_selected_mvp(monkeypatch):
    _fake(monkeypatch, {})
    g = Z.gap_questionnaire(_state(selected_mvp=[{"title": "依課名搜尋"}, {"title": "依課名搜尋"}, {"x": 1}]))
    assert g["matrix"]["features"] == ["依課名搜尋"] and g["gaps"] == [] and g["questions"] == []


def test_questionnaire_md_minutes_equal_question_count():
    md = Z.questionnaire_md({"questions": [{"text": "a？"}, {"text": "b？"}]}, "課本循環站")
    assert "共 2 題，約 2 分鐘" in md and "1. a？" in md and "2. b？" in md


def test_gap_mock_end_to_end(mock_report):
    st = _state(research_report=copy.deepcopy(mock_report))
    Z.persona_debate(st)
    g = Z.gap_questionnaire(st)
    assert all(q["gap_id"] != "G3" for q in g["questions"])                     # G3 is evidence_sufficient
    assert len(g["questions"]) == 3
    assert g["matrix"]["cells"][3] == ["unknown"] * 4                          # the mock's invented basis is not accepted


# ================================================================ step 6
TEXT = "訪談者：上學期怎麼買課本？\n受訪者A：我先去社團找，\n可是用課名搜不到。\n受訪者B：約好面交，對方沒出現。\n"


def test_testimony_quote_must_be_in_the_file_and_lines_come_from_code():
    raw = {"testimonies": [
        {"quote": "約好面交，對方沒出現", "respondent_label": "受訪者B", "hypothesis_ids": ["H2", "H9"]},
        {"quote": "我先去社團找，可是用課名搜不到", "respondent_label": "受訪者A"},           # spans a line break in the file
        {"quote": "大家都說很好用", "respondent_label": "受訪者A"},                          # invented
        {"quote": "上學期", "respondent_label": "受訪者A"}],                                # too short to check
        "findings": [{"statement": "面交常被放鳥", "stance": "support", "testimony_indexes": [1, 3]},
                     {"statement": "只靠捏造的話", "stance": "support", "testimony_indexes": [3]},
                     {"statement": "七成的人被放鳥", "stance": "support", "testimony_indexes": [1]}]}
    t, f, d = Z.build_testimonies(raw, TEXT, {"id": "file-1"}, {"H2"})
    assert [(x["id"], x["locator"]) for x in t] == [("T1", {"line_start": 2, "line_end": 3}), ("T2", {"line_start": 4, "line_end": 4})]
    assert t[0]["quote"] == "我先去社團找，\n可是用課名搜不到"                             # the file's own text; numbered in file order
    assert t[1]["hypothesis_ids"] == ["H2"] and all(x["review_status"] == "pending" and x["extracted_by"] == "ai" for x in t)
    assert [x["text"] for x in d] == ["大家都說很好用", "上學期"]
    assert f == [{"statement": "面交常被放鳥", "stance": "support", "testimony_ids": ["T2"]}]


def test_respondent_label_file_wins_and_model_label_must_be_in_text():
    raw = {"testimonies": [{"quote": "約好面交，對方沒出現", "respondent_label": "王小明"}]}
    assert Z.build_testimonies(raw, TEXT, {"id": "f"}, set())[0][0]["respondent_label"] == "受訪者"
    assert Z.build_testimonies(raw, TEXT, {"id": "f", "respondent_label": "學生 3"}, set())[0][0]["respondent_label"] == "學生 3"


def test_long_transcript_is_chunked_at_line_ends(monkeypatch):
    lines = [f"受訪者{i % 3}：第 {i} 句話，說說我買課本的經驗。" for i in range(1200)]
    text = "\n".join(lines) + "\n"
    pieces = Z.chunks(text)
    assert len(pieces) == Z.calls_for(text) >= 2 and all(len(p) <= Z.CHUNK_CHARS for _, p in pieces)
    assert "".join(p for _, p in pieces) == text and all(p.endswith("\n") for _, p in pieces)
    target = lines[-1].split("：", 1)[1]
    calls = _fake(monkeypatch, lambda msgs: {"testimonies": [{"quote": target, "respondent_label": "受訪者2"}]
                                             if target in msgs[1]["content"] else []})
    out = Z.extract_evidence(_state(), {"id": "f"}, text)
    assert len(calls) == out["calls"] == len(pieces)
    assert [t["locator"]["line_start"] for t in out["testimonies"]] == [1200]
    assert Z.calls_for("") == 0


def test_evidence_report_counts_and_statuses_are_code():
    assert Z.evidence_report([], [], [])["empty"] is True
    ts = [{"id": "T1", "respondent_label": "A", "review_status": "verified"},
          {"id": "T2", "respondent_label": "A", "review_status": "verified"},
          {"id": "T3", "respondent_label": "B", "review_status": "pending"},
          {"id": "T4", "respondent_label": "C", "review_status": "rejected"}]
    fs = [{"statement": "s1", "stance": "support", "testimony_ids": ["T1", "T2"]},
          {"statement": "s2", "stance": "mixed", "testimony_ids": ["T1", "T3"]},
          {"statement": "s3", "stance": "refute", "testimony_ids": ["T4", "T9"]}]
    r = Z.evidence_report([{"id": "f"}], ts, fs)
    assert [(f["id"], f["status"], f["respondent_count"], f["testimony_ids"]) for f in r["findings"]] == [
        ("F1", "verified", 1, ["T1", "T2"]), ("F2", "pending_review", 1, ["T1", "T3"]), ("F3", "unverified", 0, [])]
    assert r["counts"] == {"files": 1, "respondents": 1, "verified": 2, "pending": 1} and r["empty"] is False


def test_evidence_mock_end_to_end(mock_report):
    st = _state(research_report=copy.deepcopy(mock_report))
    Z.persona_debate(st)
    out = Z.extract_evidence(st, {"id": "file-1"}, M.SAMPLE_TRANSCRIPT)
    assert out["calls"] == 1 and out["dropped"] == [] and len(out["testimonies"]) == 6
    assert [t["stance"] for t in out["testimonies"]] == ["support", "support", "support", "support", "refute", "reserved"]
    assert [t["locator"]["line_start"] for t in out["testimonies"]] == [3, 4, 6, 7, 9, 10]
    for t in out["testimonies"]:
        line = M.SAMPLE_TRANSCRIPT.splitlines()[t["locator"]["line_start"] - 1]
        assert t["quote"] in line and line.startswith(t["respondent_label"])
    r = Z.evidence_report([{"id": "file-1"}], out["testimonies"], out["findings"])
    assert r["counts"]["respondents"] == 0 and r["counts"]["pending"] == 6      # nothing reviewed yet → nobody counted
    assert {f["status"] for f in r["findings"]} == {"pending_review"}
    assert [f["stance"] for f in r["findings"]] == ["mixed", "support", "refute"] and r["one_sided"] is False


@pytest.mark.parametrize("step", ["persona_debate", "gap_questionnaire"])
def test_model_garbage_gives_empty_but_valid_output(monkeypatch, step):
    _fake(monkeypatch, ["not", "a", "dict"])
    out = getattr(Z, step)(_state())
    assert isinstance(out, dict) and (out.get("personas") == [] or out.get("gaps") == [])


# ---------------------------------------------------------------- fixes from the real-model check (2026-12-20)
def test_persona_ids_in_speech_become_names(monkeypatch):
    raw = {"personas": [{"id": "P1", "name": "小安", "role": "新生"}, {"id": "P2", "name": "阿豪", "role": "賣家"}],
           "questions": [{"id": "D1", "text": "只做同校？", "turns": [_turn(2, "P1", "pro", "可是P2學長，社團很亂"),
                                                                      _turn(2, "P2", "pro", "被P1這樣一說也是，P9 不認識，API2 不動")],
                          "common_ground": ["P1 和 P2 都覺得要防放鳥"]}],
           "hypotheses": [{"text": "P2 這類賣家願意上架", "from_persona_id": "P2", "question_id": "D1"}]}
    _fake(monkeypatch, raw)
    d = Z.persona_debate(_state())
    q = d["questions"][0]
    assert [t["text"] for t in q["turns"]] == ["可是阿豪學長，社團很亂", "被小安這樣一說也是，P9 不認識，API2 不動"]
    assert q["common_ground"] == ["小安 和 阿豪 都覺得要防放鳥"] and d["hypotheses"][0]["text"] == "阿豪 這類賣家願意上架"


SIM = "訪談者：怎麼買課本？\n受訪者A：大部分是去書局買新的，因為臉書社團很難找。\n受訪者A：我有試過在社團搜課名，但大家標題都亂寫。\n"


def test_merged_lines_are_split_into_checked_sentences():
    raw = {"testimonies": [
        {"quote": "大部分是去書局買新的，因為臉書社團很難找。我有試過在社團搜課名，但大家標題都亂寫。", "respondent_label": "受訪者A", "hypothesis_ids": ["H1"]},
        {"quote": "我有試過在社團搜課名。這句是編的不在原文。", "respondent_label": "受訪者A"}],
        "findings": [{"statement": "受訪者找不到書", "stance": "refute", "testimony_indexes": [1, 2]}]}
    t, f, d = Z.build_testimonies(raw, SIM, {"id": "f"}, {"H1"})
    assert [(x["id"], x["locator"]["line_start"], x["quote"]) for x in t] == [
        ("T1", 2, "大部分是去書局買新的，因為臉書社團很難找。"), ("T2", 3, "我有試過在社團搜課名"), ("T3", 3, "我有試過在社團搜課名，但大家標題都亂寫。")]
    assert t[0]["hypothesis_ids"] == t[2]["hypothesis_ids"] == ["H1"]
    assert [x["text"] for x in d] == ["這句是編的不在原文。"]
    assert f[0]["testimony_ids"] == ["T1", "T3", "T2"]


def test_one_sided_debate_gets_the_fixed_note_from_code(monkeypatch):
    people = [{"id": f"P{i}", "name": f"人{i}", "role": "r"} for i in range(1, 4)]
    def q(last, note=None):
        return {"id": "D1", "text": "只做同校？", "one_sided": False, "one_sided_note": note,
                "turns": [_turn(1, "P1", "con"), _turn(1, "P2", "con")] + [_turn(3, f"P{i}", s) for i, s in enumerate(last, 1)]}
    _fake(monkeypatch, {"personas": people, "questions": [q(["pro", "pro", "pro"], "模型自己寫的")]})
    d = Z.persona_debate(_state())["questions"][0]
    assert d["one_sided"] is True and d["one_sided_note"] == Z.NO_DISSENT_NOTE == "這次模擬沒有出現反對意見，不代表真人也同意"
    for last in (["pro", "pro", "neutral"], ["pro", "con", "pro"]):
        _fake(monkeypatch, {"personas": people, "questions": [q(last, "模型自己寫的")]})
        d = Z.persona_debate(_state())["questions"][0]
        assert d["one_sided"] is False and d["one_sided_note"] is None              # the model cannot add or keep its own note
    _fake(monkeypatch, {"personas": people, "questions": [{"id": "D1", "text": "空的？", "turns": []}]})
    assert Z.persona_debate(_state())["questions"][0]["one_sided"] is False         # no speech at all: nothing to warn about


def test_none_needs_the_research_to_say_it_cannot():
    proposed = [{"feature_index": 1, "competitor_index": 1, "value": "none", "basis": "搜尋結果太雜"},      # a complaint: it exists, badly
                {"feature_index": 2, "competitor_index": 1, "value": "none", "basis": "非專為課本設計"},
                {"feature_index": 1, "competitor_index": 2, "value": "none", "basis": "無法依課名搜尋"}]      # says it can't → none
    m = Z.matrix(["依課名搜尋", "刊登書籍"], REPORT, proposed)
    assert m["cells"] == [["partial", "none"], ["partial", "unknown"]]


def test_population_words_count_as_statistics(monkeypatch):
    for bad in ("系上已有半數以上舊書刊登", "過半同學會用", "大多數會買", "大部分的學生都在社團"):
        assert Z._STAT.search(bad), bad
    for ok in ("大部分課本我只用一學期", "我們一半時間在打工", "少數幾本書很貴"):
        assert not Z._STAT.search(ok), ok
    raw = {"personas": [{"id": "P1", "name": "小安", "role": "新生"}],
           "hypotheses": [{"text": "大學生願意在開學前兩週下載專屬App，前提是系上已有半數以上舊書刊登。"}, {"text": "新生願意用課號找書"}]}
    _fake(monkeypatch, raw)
    d = Z.persona_debate(_state())
    assert [h["text"] for h in d["hypotheses"]] == ["新生願意用課號找書"] and d["dropped"][0]["kind"] == "hypothesis"


def test_support_only_evidence_gets_the_fixed_note():
    ts = [{"id": "T1", "respondent_label": "A", "review_status": "pending"}]
    r = Z.evidence_report([{"id": "f"}], ts, [{"statement": "s", "stance": "support", "testimony_ids": ["T1"]}])
    assert r["one_sided"] is True and r["one_sided_note"] == Z.SUPPORT_ONLY_NOTE
    r = Z.evidence_report([{"id": "f"}], ts, [{"statement": "s", "stance": "support", "testimony_ids": ["T1"]},
                                              {"statement": "t", "stance": "mixed", "testimony_ids": ["T1"]}])
    assert r["one_sided"] is False and r["one_sided_note"] is None
    assert Z.evidence_report([], [], [])["one_sided"] is False                      # nothing extracted: empty state, not a warning


# ---------------------------------------------------------------- two lists (refute_or_reserved first, then support)
TWO = "訪談者：會用嗎？\n受訪者A：會吧，用課號找很方便。\n受訪者C：我幾乎都用電子檔或影印。\n受訪者C：除非很便宜，不然不會買。\n"


def test_two_lists_refs_stance_and_file_order():
    raw = {"refute_or_reserved": [{"quote": "除非很便宜，不然不會買。", "respondent_label": "受訪者C", "hypothesis_ids": ["H1"], "kind": "reserved"},
                                  {"quote": "我幾乎都用電子檔或影印。", "respondent_label": "受訪者C", "hypothesis_ids": ["H1"], "kind": "oops"}],
           "support": [{"quote": "會吧，用課號找很方便。", "respondent_label": "受訪者A", "hypothesis_ids": ["H1"]},
                       {"quote": "除非很便宜，不然不會買。", "respondent_label": "受訪者C", "hypothesis_ids": ["H2"]}],   # also in the doubt list
           "findings": [{"statement": "有人寧願用電子檔", "stance": "refute", "refs": ["r2", "R1"]},
                        {"statement": "用課號找方便", "stance": "support", "refs": ["S1", "S9"]},
                        {"statement": "條件是便宜", "stance": "mixed", "refs": ["S2"]}]}
    t, f, d = Z.build_testimonies(raw, TWO, {"id": "f"}, {"H1", "H2"})
    assert [(x["id"], x["locator"]["line_start"], x["stance"]) for x in t] == [("T1", 2, "support"), ("T2", 3, "refute"), ("T3", 4, "reserved")]
    assert t[2]["hypothesis_ids"] == ["H1", "H2"] and d == []                    # one testimony for the repeated sentence; doubt kept
    assert [(x["stance"], x["testimony_ids"]) for x in f] == [("refute", ["T2", "T3"]), ("support", ["T1"]), ("mixed", ["T3"])]


def test_support_listed_after_doubt_does_not_overwrite_it():
    raw = {"support": [{"quote": "我幾乎都用電子檔或影印。", "respondent_label": "受訪者C"}],
           "refute_or_reserved": [{"quote": "我幾乎都用電子檔或影印。", "respondent_label": "受訪者C", "kind": "refute"}]}
    t, _, _ = Z.build_testimonies(raw, TWO, {"id": "f"}, set())
    assert [x["stance"] for x in t] == ["refute"]


def test_old_one_list_shape_still_reads():
    raw = {"testimonies": [{"quote": "我幾乎都用電子檔或影印。", "stance": "refute"}, {"quote": "會吧，用課號找很方便。", "stance": "x"}],
           "findings": [{"statement": "s", "stance": "refute", "testimony_indexes": [1]}]}
    t, f, _ = Z.build_testimonies(raw, TWO, {"id": "f"}, set())
    assert [(x["id"], x["stance"]) for x in t] == [("T1", None), ("T2", "refute")] and f[0]["testimony_ids"] == ["T2"]


# ---------------------------------------------------------------- debate_choice (architect's contract 2026-12-20)
HYPS = [{"id": "H1", "text": "同校面交可行"}, {"id": "H2", "text": "固定時段能減少放鳥"}]


def test_chosen_hypotheses_follow_the_gate():
    base = {"persona_debate": {"hypotheses": HYPS}}
    assert [h["id"] for h in Z.chosen_hypotheses(base)] == ["H1", "H2"]                   # no choice recorded → all
    assert [h["id"] for h in Z.chosen_hypotheses({**base, "debate_choice": {"hypotheses": ["H2", "hyp-9"]}})] == ["H2"]
    assert Z.chosen_hypotheses({**base, "debate_choice": {"hypotheses": []}}) == []


def test_steps_5_and_6_use_only_the_chosen_hypotheses_and_the_focus(monkeypatch):
    seen = []
    raw = {"gaps": [{"question": "q", "kind": "info_gap", "reason": "r", "hypothesis_id": "H1"}],
           "support": [{"quote": "約好面交，對方沒出現", "hypothesis_ids": ["H1", "H2"]}]}
    _fake(monkeypatch, lambda msgs: seen.append(msgs[1]["content"]) or raw)
    st = _state(persona_debate={"hypotheses": HYPS, "personas": [{"id": "P1", "name": "小安", "role": "新生"}]},
                debate_choice={"focus": "P1", "focus_ids": ["P1"], "hypotheses": ["H2"], "note": "想多問賣家"})
    g = Z.gap_questionnaire(st)
    assert g["gaps"][0]["hypothesis_id"] is None                                          # H1 was not chosen
    sent = json.loads(seen[0])
    assert [h["id"] for h in sent["hypotheses"]] == ["H2"]
    assert sent["focus"] == {"personas": [{"name": "小安", "role": "新生"}], "user_note": "想多問賣家"}
    out = Z.extract_evidence(st, {"id": "f"}, TEXT)
    assert out["testimonies"][0]["hypothesis_ids"] == ["H2"] and [h["id"] for h in json.loads(seen[1])["hypotheses"]] == ["H2"]
    _fake(monkeypatch, lambda msgs: seen.append(msgs[1]["content"]) or {})
    Z.gap_questionnaire(_state(persona_debate={"hypotheses": HYPS}))
    assert "focus" not in json.loads(seen[-1])                                            # no gate choice → no focus block


# ------------------------------------------------------------------ recall note (PM 2026-12-20: 5 passages vs 12 on the same transcript)
def test_recall_note_says_how_many_were_taken_and_how_long_the_original_is():
    ai = [{"id": "T1", "extracted_by": "ai", "review_status": "pending"}, {"id": "T2", "extracted_by": "ai", "review_status": "rejected"},
          {"id": "T3", "extracted_by": "user", "review_status": "verified"}]
    assert Z.recall_note([{"id": "f", "lines": 28}], ai) == "這次擷取 2 段，AI 可能漏掉，原文共 28 行：請回頭對照原文"
    assert Z.recall_note([{"id": "f", "lines": 28}, {"id": "g", "lines": 12}], ai) == \
        "這次擷取 2 段（2 個檔案），AI 可能漏掉，原文共 40 行：請回頭對照原文"
    assert Z.recall_note([{"id": "f"}], ai) == "這次擷取 2 段，AI 可能漏掉：請回頭對照原文"            # no line count yet: no made-up M
    assert Z.recall_note([{"id": "f", "lines": 28}], []) == "這次擷取 0 段，AI 可能漏掉，原文共 28 行：請回頭對照原文"
    assert Z.recall_note([], ai) is None


def test_extraction_returns_the_line_count_of_the_original(mock_report):
    st = {"project_id": "p", "research_report": mock_report, "persona_debate": Z.persona_debate({"research_report": mock_report, "project_id": "p"})}
    out = Z.extract_evidence(st, {"id": "file-1"}, M.SAMPLE_TRANSCRIPT)
    assert out["lines"] == Z.line_count(M.SAMPLE_TRANSCRIPT) == len(M.SAMPLE_TRANSCRIPT.splitlines())
    assert max(t["locator"]["line_end"] for t in out["testimonies"]) <= out["lines"]


def test_report_carries_the_note_only_when_the_schema_has_the_field(monkeypatch):
    files, tests = [{"id": "f", "lines": 28}], [{"id": "T1", "extracted_by": "ai", "review_status": "pending", "respondent_label": "A"}]
    monkeypatch.setattr(Z, "_report_has", lambda field: False)
    assert "recall_note" not in Z.evidence_report(files, tests, [])          # EvidenceReport is extra="forbid"
    monkeypatch.setattr(Z, "_report_has", lambda field: field == "recall_note")
    assert Z.evidence_report(files, tests, [])["recall_note"] == "這次擷取 1 段，AI 可能漏掉，原文共 28 行：請回頭對照原文"
