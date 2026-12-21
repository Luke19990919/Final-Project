"""#2 台語版回覆（PM 12/20：使用者核可台語朗讀用 Meta MMS；text_nan 由程式經 taibun 轉拼音，只認得道地台語漢字）。

- 長輩／台語情境（user_context 的 lang）才要 text_nan／default_reply_nan；其他情境不要求
- 道地檢查用 AI 工程師的函式：剩下的漢字或華語詞 → 前 2 次請模型重寫；最後一次保留原樣（Dev B 對那一句退回誠實提示）
- 沒裝 taibun（或模組還沒有）→ 跳過道地檢查
前半用假的檢查函式測流程；後半用 AI 工程師的 backend.agents.common.taigi（沒裝 taibun 會 skip）。
"""
import copy

import pytest

from backend.agents.uiux import agent
from backend.agents.uiux.agent import design_problems
from backend.agents.uiux.prompts import COMPONENT_VOCAB, SYSTEM
from backend.agents.uiux.tests.test_ac_coverage import _design
from backend.agents.uiux.tests.test_ai_talk import _page, _spec

LANG = {"lang": "目標使用者「家中長輩」"}
_HUAYU = ("吃", "很", "今天", "什麼", "喝")


def _fake_check(text):
    mandarin = [w for w in _HUAYU if w in text]
    return [w for w in mandarin if len(w) == 1], [w for w in mandarin if len(w) > 1]


def _sp(text_nan="你今仔日身體有好無？", default_nan="我佇遮陪你"):
    ai = {"type": "ai_result", "mode": "chat", "samples": ["今天身體好一點"],
          "replies": [{"keywords": ["身體"], "text": "您今天身體好嗎？", "text_nan": text_nan}],
          "default_reply": "我在這裡陪您", "default_reply_nan": default_nan}
    sp = _spec(_page("AI 陪伴", "/ai", ai))
    sp["pages"][0]["components"].append({"type": "button", "label": "前往 AI 陪伴", "to": "/ai"})
    return sp


@pytest.fixture
def checker(monkeypatch):
    monkeypatch.setattr(agent, "_nan_check", lambda: _fake_check)


def test_authentic_taigi_passes(checker):
    assert design_problems(_design(_sp()), None, [], [], ctx=LANG) == []


def test_mandarin_wording_is_sent_back_then_kept_on_the_last_attempt(checker):
    sp = _sp(text_nan="你今天吃藥了嗎？", default_nan="我很想你")
    ps = design_problems(_design(copy.deepcopy(sp)), None, [], [], ctx=LANG)
    assert len(ps) == 1 and "「AI 陪伴」" in ps[0] and all(f"「{w}」" in ps[0] for w in ("今天", "吃", "很"))
    assert "改成教育部推薦的台語漢字" in ps[0]
    d = _design(copy.deepcopy(sp))
    assert design_problems(d, None, [], [], ctx=LANG, lenient=True) == []                  # 不讓設計失敗
    ai = next(c for p in d.pages for c in p.components if c.get("type") == "ai_result")
    assert ai["replies"][0]["text_nan"] == "你今天吃藥了嗎？"                                   # 保留原樣，不亂改


def test_no_taigi_context_no_requirement(checker):
    sp = _sp(text_nan="你今天吃藥了嗎？")                  # 回饋 12/20 第 4 點：視障→回覆自動念＝有會唸的文字→台語版也要道地
    ps = design_problems(_design(sp), None, [], [], ctx={"auto_speak": "目標使用者「視障朋友」"})
    assert len(ps) == 1 and "華語用字" in ps[0]
    sp = _sp()                                             # 沒有長輩、台語，也不會唸 → 不要求台語版
    for r in sp["pages"][1]["components"][0]["replies"]:
        r.pop("text_nan")
    assert design_problems(_design(sp), None, [], []) == []


def test_without_taibun_only_presence_is_checked(monkeypatch):
    monkeypatch.setattr(agent, "_nan_check", lambda: None)
    assert design_problems(_design(_sp(text_nan="你今天吃藥了嗎？")), None, [], [], ctx=LANG) == []
    sp = _sp()
    sp["pages"][1]["components"][0].pop("default_reply_nan")
    ps = design_problems(_design(sp), None, [], [], ctx=LANG)
    assert len(ps) == 1 and '"default_reply_nan"' in ps[0]


def test_prompt_has_moe_wording_and_examples():
    assert "教育部推薦用字" in SYSTEM and "不要用華語字和華語句型" in SYSTEM
    examples = ["記得準時食藥仔喔", "你今仔日身體有好無？", "今仔日天氣真寒，愛加穿一領衫", "食飽了後，愛會記得啉水", "暗時欲睏進前，愛量血壓喔"]
    assert all(e in SYSTEM for e in examples)
    assert "按時→準時" in SYSTEM and "口語的藥→藥仔" in SYSTEM and "入聲字" in SYSTEM                 # 使用者聽過選的版本（PM 12/20）
    assert "記得準時食藥仔喔" in COMPONENT_VOCAB
    assert "沒有長輩、台語、也沒有會唸出來的文字（沒開 speak）就不用寫台語版" in SYSTEM


# ---------------------------------------------------------------- 真的檢查函式（backend.agents.common.taigi）
taigi = pytest.importorskip("backend.agents.common.taigi")
real = pytest.mark.skipif(not getattr(taigi, "AVAILABLE", False), reason="沒裝 taibun：道地檢查跳過")


@real
def test_prompt_examples_pass_the_real_check():
    import re
    rule = SYSTEM[SYSTEM.index("25. 目標使用者是長輩"):SYSTEM.index("26. ")]
    taigi_side = [m for m in re.findall(r"→「([^「」]+)」", rule)]
    assert len(taigi_side) == 5
    for t in taigi_side + ["我佇遮陪你", "聽著你較好矣，我真歡喜", "8點愛食藥，血壓130", "藥仔袋"]:
        assert taigi.check(t) == ([], []), t
        assert taigi.leftover(t) == [], t


@real
def test_real_check_sends_back_mandarin_with_suggestions():
    sp = _sp(text_nan="你今天吃藥了嗎？", default_nan="不要擔心，我在這裡")
    ps = design_problems(_design(copy.deepcopy(sp)), None, [], [], ctx=LANG)
    assert len(ps) == 1
    for pair in ("「今天」→今仔日", "「吃」→食"):
        assert pair in ps[0], ps[0]
    assert design_problems(_design(sp), None, [], [], ctx=LANG, lenient=True) == []


@real
def test_english_in_text_nan_is_rewritten_or_sent_back():
    sp = _sp(text_nan="OK，有我佇遮", default_nan="有代誌就用 LINE 揣我")
    d = _design(copy.deepcopy(sp))
    ps = design_problems(d, None, [], [], ctx=LANG)
    ai = next(c for p in d.pages for c in p.components if c.get("type") == "ai_result")
    assert ai["replies"][0]["text_nan"] == "好，有我佇遮"                                     # 常見英文本地先改
    assert len(ps) == 1 and "LINE" in ps[0]                                                # 改不了的請模型改


@real
def test_style_hints_only_ride_along():
    if not hasattr(taigi, "hints"):
        pytest.skip("taigi 沒有 hints")
    sp = _sp(text_nan="記得按時食藥", default_nan="我佇遮陪你")
    assert design_problems(_design(copy.deepcopy(sp)), None, [], [], ctx=LANG) == []        # 風格建議不擋、不多花呼叫
    sp["nav"].append({"label": "壞", "to": "/nope"})
    ps = design_problems(_design(sp), None, [], [], ctx=LANG)
    assert ps[-1] == "台語版可以念得更自然（建議，不是錯誤）：「按時」→準時、「食藥」→食藥仔"
