"""#2 真模型最後一次的本地補救：需要 AI 對話（PM 12/20 核准）。

- 整份設計完全沒有 ai_result → 最後一次在 "/" 的 navbar 後面補一個 chat，帶 "added_by":"system"
  （元件 dict 的鍵：design_spec.pages[route="/"].components[i].added_by；架構師 trial_notes 讀它，codegen 忽略）
- 已經有 ai_result、只是沒開需要的 voice／speak → 最後一次直接打開，不加標記（是真的能用的功能）
- 兩種都寫進 changes，#2 的對話訊息會說明；前 2 次照樣請模型重寫；非聊天點子不補
"""
import copy
import json

import pytest

from backend.agents.common import llm
from backend.agents.uiux import agent
from backend.agents.uiux.tests.test_mock_chat import ELDER_CHAT, TEXTBOOK, _brief

TALK = "跟 AI 對話"                                                   # _ai_talk_problems 的訊息開頭


def _textbook_design(state, extra=None):
    raw = json.loads(agent._MOCK_PATH.read_text(encoding="utf-8"))
    agent._remap_features(raw["pages"], agent.prompts.features(state))
    if extra:
        raw["pages"][0]["components"].insert(1, copy.deepcopy(extra))
    return raw


def _run(monkeypatch, state, extra=None):
    """假模型每次都回同一份設計（不會自己補對話）；走完整 _call 路徑。"""
    sp, sent = _textbook_design(state, extra), []
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    monkeypatch.setattr(llm, "complete", lambda msgs, **kw: (sent.append(copy.deepcopy(msgs)), json.dumps(sp, ensure_ascii=False))[1])
    return agent._call([{"role": "user", "content": "x"}], state), sent


def _ais(d):
    return [(p, c) for p in d.pages for c in p.components if c.get("type") == "ai_result"]


def test_chat_is_added_only_on_the_last_attempt(monkeypatch):
    state = copy.deepcopy(ELDER_CHAT)
    d, sent = _run(monkeypatch, state)
    assert len(sent) == 3                                                            # 前 2 次照樣請模型重寫
    assert all(TALK in m[-1]["content"] for m in sent[1:])
    root = next(p for p in d.pages if p.route == "/")
    assert [c.get("type") for c in root.components][:2] == ["navbar", "ai_result"]
    c = root.components[1]
    assert c["added_by"] == "system" and c["mode"] == "chat" and c["voice"] and c["speak"]
    assert c["replies"][0]["text_nan"] and c["default_reply_nan"]                    # 長輩情境附台語版
    assert agent.system_notes(d) == [agent.SYSTEM_CHAT_NOTE]
    spec = agent.conform(agent._build_spec(d))                                       # 交給 #3／trial_notes 的規格裡還在
    comp = next(x for p in spec["pages"] if p["route"] == "/" for x in p["components"] if isinstance(x, dict) and x.get("type") == "ai_result")
    assert comp["added_by"] == "system"


def test_design_message_says_the_system_added_it(monkeypatch):
    state = copy.deepcopy(ELDER_CHAT)
    d, _ = _run(monkeypatch, state)
    monkeypatch.setattr(agent, "_call", lambda *a, **k: d)
    monkeypatch.setattr(agent.prompts, "design_messages", lambda st: [])
    out = agent._design(state)
    assert "AI 對話元件由系統補上" in out["messages"][-1]["content"]


def test_non_chat_idea_gets_nothing(monkeypatch):
    d, sent = _run(monkeypatch, copy.deepcopy(TEXTBOOK))
    assert len(sent) == 1 and _ais(d) == [] and agent.system_notes(d) == []


def test_no_salvage_before_the_last_attempt():
    state = copy.deepcopy(ELDER_CHAT)
    need = agent.needs_ai_talk(state)
    from backend.agents.uiux.tests.test_ac_coverage import _design
    d = _design(_textbook_design(state))
    ps = agent.design_problems(d, None, [], [], ai_talk=need, ctx=agent.user_context(state))
    assert any(TALK in p for p in ps) and _ais(d) == []                              # 一般嘗試：只回報、不補
    d = _design(_textbook_design(state))
    ps = agent.design_problems(d, None, [], [], ai_talk=need, ctx=agent.user_context(state), lenient=True)
    assert not any(TALK in p for p in ps) and len(_ais(d)) == 1


VOICE_SPEAK_CHAT = _brief("做一個讓上班族用說的跟 AI 聊天抒壓、AI 會唸出回覆的 App", ["上班族"], ["依課程／書名搜尋", "刊登書籍"], [],
                          ["在找書頁搜尋「微積分」會列出相關書籍"])
BARE_AI = {"type": "ai_result", "mode": "chat", "label": "跟 AI 說", "samples": ["今天好累"],
           "replies": [{"keywords": ["累"], "text": "辛苦了，先休息一下。"}], "default_reply": "我在這裡聽你說"}


def test_flags_are_turned_on_only_on_the_last_attempt_without_marker(monkeypatch):
    d, sent = _run(monkeypatch, copy.deepcopy(VOICE_SPEAK_CHAT), BARE_AI)
    assert len(sent) == 3 and all(TALK in m[-1]["content"] for m in sent[1:])       # 前 2 次照樣請模型重寫
    (pg, c), = _ais(d)                                                               # 沒有另外補一個
    assert c["voice"] == {"label": "按住說話", "sample_text": "今天好累", "lang": "zh-TW", "auto_send": True}
    assert c["speak"] is True and "added_by" not in c                                # 真的能用的功能，不加標記
    note, = agent.system_notes(d)
    assert "麥克風、朗讀由系統打開" in note and f"「{pg.name}」" in note


def test_flags_message_in_design_and_revise(monkeypatch):
    state = copy.deepcopy(VOICE_SPEAK_CHAT)
    d, _ = _run(monkeypatch, state, BARE_AI)
    monkeypatch.setattr(agent, "_call", lambda *a, **k: d)
    monkeypatch.setattr(agent.prompts, "design_messages", lambda st: [])
    assert "由系統打開" in agent._design(copy.deepcopy(state))["messages"][-1]["content"]
    monkeypatch.setattr(agent.prompts, "revise_messages", lambda *a, **k: [])
    st = copy.deepcopy(state)
    st["design_spec"] = agent.conform(agent._build_spec(d))
    assert "由系統打開" in agent._revise(st)["messages"][-1]["content"]


def test_flags_already_on_are_left_alone(monkeypatch):
    ok = dict(BARE_AI, voice={"label": "按住說話", "sample_text": "今天好累"}, speak=True,      # 會唸 → 要有台語版（回饋 12/20 第 4 點）
              replies=[dict(BARE_AI["replies"][0], text_nan="辛苦矣，先歇睏一下")], default_reply_nan="我佇遮聽你講")
    d, sent = _run(monkeypatch, copy.deepcopy(VOICE_SPEAK_CHAT), ok)
    assert len(sent) == 1 and agent.system_notes(d) == []


taigi = pytest.importorskip("backend.agents.common.taigi")


@pytest.mark.skipif(not getattr(taigi, "AVAILABLE", False), reason="沒裝 taibun：道地檢查跳過")
def test_added_chat_taigi_passes_leftover(monkeypatch):
    d, _ = _run(monkeypatch, copy.deepcopy(ELDER_CHAT))
    (_, c), = _ais(d)
    for t in (c["replies"][0]["text_nan"], c["default_reply_nan"]):
        assert taigi.leftover(t) == [], t
