"""雙語（使用者回饋 12/20 第 4 點；PM 拍板範圍）：點子只要有會唸出來的文字，就寫國語、台語兩版並開 lang_switch；
規則 25 的道地用字檢查照樣適用。會唸的文字（Dev B 12/20）：ai_result 開 speak 的 replies／default_reply、chat_home 的 confirm／missing。
語言學習、翻譯類（回覆本身要教外語）不寫台語版。
"""
import copy

import pytest

from backend.agents.common import taigi
from backend.agents.uiux import agent
from backend.agents.uiux.agent import design_problems, user_context

from .test_ac_coverage import _design
from .test_ai_talk import _page, _spec
from .test_mock_chat import ELDER_CHAT, TEXTBOOK, TYPED_CHAT, _brief

SPEAKING = _brief("做一個讓上班族用說的跟 AI 聊天抒壓、AI 會唸出回覆的 App", ["上班族"], ["AI 語音抒壓聊天"], [], [])
VOICE_FORM = _brief("用說的就能記下每天吃的藥", ["慢性病患者"], ["語音記錄吃藥"], ["POC 以模擬方式呈現：語音輸入：說出藥名"], [])
ENGLISH = _brief("用 AI 對話練習英文單字，AI 會唸出發音", ["大學生"], ["AI 英文單字對話練習"], [], [])
real = pytest.mark.skipif(not taigi.AVAILABLE, reason="沒裝 taibun：道地檢查跳過")


@pytest.fixture
def mock(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)


@pytest.mark.parametrize("state,why", [
    (ELDER_CHAT, "目標使用者「獨居長輩」"),                                   # 規則 25 原本的情境：照舊
    (SPEAKING, "AI 回覆會唸出來（「"),
    (VOICE_FORM, "需求有語音輸入，首頁對話的確認句會唸出來"),
    (TYPED_CHAT, None),                                                        # 打字聊天、不會唸：不用台語版
    (ENGLISH, None),                                                           # 教英文：不寫台語版
    (TEXTBOOK, None),
])
def test_lang_follows_spoken_text(state, why):
    lang = user_context(copy.deepcopy(state)).get("lang")
    assert (lang is None) if why is None else lang.startswith(why), lang


def _design_run(state: dict) -> dict:
    st = copy.deepcopy(state)
    st["task"] = "design"
    agent.run(st)
    return st["design_spec"]


def _nav(spec: dict) -> dict:
    root = next(p for p in spec["pages"] if p["route"] == "/")
    return next(c for c in root["components"] if c.get("type") == "navbar")


@real
def test_speaking_idea_gets_switch_and_authentic_taigi(mock):
    spec = _design_run(SPEAKING)
    assert _nav(spec).get("lang_switch") is True
    ais = [c for p in spec["pages"] for c in p["components"] if c.get("type") == "ai_result" and c.get("speak")]
    assert ais
    for c in ais:
        texts = [r["text_nan"] for r in c["replies"]] + [c["default_reply_nan"]]
        assert all(t and taigi.check(t) == ([], []) for t in texts), texts


@pytest.mark.parametrize("state", [TYPED_CHAT, TEXTBOOK])
def test_quiet_ideas_stay_single_language(mock, state):
    spec = _design_run(state)
    assert "lang_switch" not in _nav(spec)
    assert not [k for p in spec["pages"] for c in p["components"] for k in c if k.endswith("_nan")]


def _speak_spec(reply: str, default: str) -> dict:
    ai = {"type": "ai_result", "mode": "chat", "speak": True, "samples": ["好累"],
          "replies": [{"keywords": ["累"], "text": reply}], "default_reply": default}
    sp = _spec(_page("AI 陪伴", "/ai", ai))
    sp["pages"][0]["components"].append({"type": "button", "label": "前往 AI 陪伴", "to": "/ai"})
    return sp


def test_speak_found_in_design_turns_on_switch_and_asks_for_taigi():
    d = _design(_speak_spec("辛苦了，先休息一下。", "我在這裡聽你說"))
    ps = design_problems(d, None, [], [])
    assert len(ps) == 1 and ps[0].startswith("頁面「AI 陪伴」的 AI 回覆會唸出來：") and '要加 "text_nan"' in ps[0]
    assert next(c for c in d.pages[0].components if c.get("type") == "navbar")["lang_switch"] is True


@real
def test_last_attempt_fills_missing_taigi_only_when_it_passes_the_check():
    d = _design(_speak_spec("辛苦了，先休息一下。", "我在這裡聽你說"))
    assert design_problems(d, None, [], [], lenient=True) == []
    ai = d.pages[1].components[0]
    assert ai["replies"][0]["text_nan"] == "辛苦矣，先休息一下。" and ai["default_reply_nan"] == "我佇遮聽你講"
    assert ai["nan_auto"] is True                                              # 試用卡可以寫「台語版由系統轉寫」
    d = _design(_speak_spec("Hello！今天 OK 嗎？", "我在這裡聽你說"))            # 轉不乾淨（英文字母）就不填
    design_problems(d, None, [], [], lenient=True)
    ai = d.pages[1].components[0]
    assert "text_nan" not in ai["replies"][0] and ai["default_reply_nan"] == "我佇遮聽你講"


def test_language_learning_design_is_not_asked_for_taigi():
    sp = _speak_spec("apple 是蘋果，跟我念一次：apple", "再說一次英文單字")
    sp["app_name"] = "AI 英文單字教練"
    d = _design(sp)
    assert design_problems(d, None, [], []) == []
    assert not [c for p in d.pages for c in p.components if c.get("lang_switch")]


@real
def test_voice_form_idea_confirm_is_spoken_in_both_languages():
    from .test_chat_home import MED_FORM, MED_ROWS
    from backend.agents.uiux import chat_home as ch
    comp = ch.build(MED_FORM, MED_ROWS, voice=True)
    for k in ("confirm", "missing"):
        zh, nan = comp[k]["zh"], comp[k]["nan"]
        filled = nan.replace("{time}", "08:00").replace("{drug}", "降血壓藥").replace("{label}", "食藥仔時間")
        assert zh and taigi.check(filled) == ([], []), filled
