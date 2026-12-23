"""Interview page transcripts (architect 12/23, PM): only the 受訪者答 turns are testimony. A quote found only in a 訪談者問 line or
the header is dropped; a quote that is also in an answer points at the answer line. Mock / fake model only."""
import copy
import os

os.environ.setdefault("LLM_MOCK", "1")

from backend.agents.pm import mock as pm_mock  # noqa: E402
from backend.agents.research import zero_to_one as Z  # noqa: E402

IV = ("訪談逐字稿｜受訪者：A01｜同意範圍：只用在這次產品研究\n"      # 1
      "\n"                                                              # 2
      "訪談者問（Q1）：你平常怎麼記錄這件事？\n"                       # 3
      "受訪者答：我都寫在紙上，常常找不到。\n"                         # 4
      "訪談者問（Q2）：如果有一個 App 幫你自動整理，你會用嗎？\n"      # 5
      "受訪者答（語音轉文字，可能有錯字）：除非不用自己打字，不然我不會用。\n"   # 6
      "訪談者問（Q3）：你覺得麻煩的地方是什麼？\n"                     # 7
      "受訪者答：麻煩的地方是什麼都要自己記，\n"                       # 8
      "而且一忙就忘了。\n")                                             # 9 (continues the answer above)


def _one(quote, label=None, file=None):
    raw = {"support": [{"quote": quote, "respondent_label": label, "hypothesis_ids": ["H1"]}]}
    return Z.build_testimonies(raw, IV, file or {"id": "f"}, {"H1"})


def test_the_format_is_recognised_and_free_form_transcripts_are_not():
    assert Z.interview_format(IV)
    assert not Z.interview_format("訪談者：上學期怎麼買？\n受訪者A：我先去社團找。\n")
    assert Z.header_respondent(IV) == "A01"


def test_a_quote_of_the_question_line_is_dropped():
    t, _, d = _one("如果有一個 App 幫你自動整理，你會用嗎？")
    assert t == []
    assert [x["reason"] for x in d] == [Z.QUESTION_REASON]


def test_the_header_cannot_be_quoted():
    t, _, d = _one("只用在這次產品研究")
    assert t == [] and d[0]["reason"] == Z.QUESTION_REASON


def test_a_phrase_in_both_the_question_and_the_answer_points_at_the_answer():
    t, _, d = _one("麻煩的地方是什麼")                # line 7 (question) comes first in the file; the answer is line 8
    assert d == [] and [x["locator"] for x in t] == [{"line_start": 8, "line_end": 8}]


def test_the_answer_prefix_is_not_part_of_the_quote():
    t, _, d = _one("受訪者答：我都寫在紙上，常常找不到。")
    assert d == [] and t[0]["quote"] == "我都寫在紙上，常常找不到。" and t[0]["locator"] == {"line_start": 4, "line_end": 4}


def test_a_voice_answer_counts_as_an_answer():
    t, _, d = _one("除非不用自己打字，不然我不會用。")
    assert d == [] and t[0]["locator"]["line_start"] == 6


def test_a_line_without_a_prefix_continues_the_answer_above():
    t, _, d = _one("麻煩的地方是什麼都要自己記，而且一忙就忘了。")
    assert d == [] and t[0]["locator"] == {"line_start": 8, "line_end": 9}


def test_question_and_answer_joined_keeps_only_the_answer():
    t, _, d = _one("你覺得麻煩的地方是什麼？麻煩的地方是什麼都要自己記，")
    assert [x["locator"]["line_start"] for x in t] == [8]
    assert [x["reason"] for x in d] == [Z.QUESTION_REASON]


def test_made_up_text_still_gets_the_usual_reason():
    _, _, d = _one("我每天都用三個 App 記")
    assert d[0]["reason"] == "逐字稿裡找不到這段話"


def test_the_label_comes_from_the_header_not_the_model():
    assert _one("我都寫在紙上，常常找不到。", label="受訪者答")[0][0]["respondent_label"] == "A01"
    assert _one("我都寫在紙上，常常找不到。", label="訪談者")[0][0]["respondent_label"] == "A01"
    assert _one("我都寫在紙上，常常找不到。", file={"id": "f", "respondent_label": "B02"})[0][0]["respondent_label"] == "B02"
    no_head = IV.split("\n", 2)[2]                      # no header line: still the format (it has 訪談者問 turns)
    raw = {"support": [{"quote": "我都寫在紙上，常常找不到。", "respondent_label": "受訪者答"}]}
    assert Z.build_testimonies(raw, no_head, {"id": "f"}, set())[0][0]["respondent_label"] == "受訪者"


def test_free_form_transcripts_behave_as_before():
    text = "訪談者：上學期怎麼買課本？\n受訪者A：我先去社團找。\n"
    raw = {"support": [{"quote": "我先去社團找。", "respondent_label": "受訪者A"}]}
    t, _, d = Z.build_testimonies(raw, text, {"id": "f"}, set())
    assert d == [] and t[0]["respondent_label"] == "受訪者A" and t[0]["locator"]["line_start"] == 2


def test_the_prompt_says_only_answer_lines():
    assert "受訪者答" in Z.EVIDENCE_SYSTEM and "訪談者問" in Z.EVIDENCE_SYSTEM


def test_mock_extraction_quotes_only_answers():
    st = {"project_id": "z", "idea_brief": copy.deepcopy(pm_mock.BRIEF)}
    out = Z.extract_evidence(st, {"id": "file-1"}, IV)
    assert out["dropped"] == [] and out["testimonies"]
    lines = IV.splitlines()
    for t in out["testimonies"]:
        assert lines[t["locator"]["line_start"] - 1].startswith("受訪者答") and t["respondent_label"] == "A01"
