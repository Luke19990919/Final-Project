"""#2 LLM_MOCK：罐頭範例（二手教科書）沒有 ai_result，聊天點子過不了「跟 AI 對話」自我檢查（AI 工程師回報，PM 12/20 核准）。

- 點子要跟 AI 對話 → mock 輸出在 "/" 的 navbar 後面放一個 chat 的 ai_result，第 1 次就過自我檢查
- 長輩／台語情境附道地台語版（text_nan、default_reply_nan）
- 非聊天點子（教科書 Demo）mock 輸出逐位元不變；有設 UIUX_MOCK_FILE（評估腳本）不動
"""
import copy
import hashlib
import json

import pytest

from backend.agents.common import llm
from backend.agents.pm import mock as pm_mock
from backend.agents.uiux import agent

# 修改前的教科書 mock 輸出（examples/demo_llm_output.json＋功能重新對應）的 sha256，鎖住 Demo 不被這次改動影響
TEXTBOOK_SHA256 = "b04806fc7c614fda408ed3b8ec3c1f39d317abcf2ca99e8f799369786da82f58"


def _brief(idea, users, must, constraints, acs):
    return {"idea": idea, "idea_brief": {
        "one_liner": idea, "target_users": users, "must_have": must, "constraints": constraints,
        "acceptance_criteria": [{"id": f"AC-{i + 1}", "description": a, "type": "functional", "maps_to_feature": must[min(i, len(must) - 1)]}
                                for i, a in enumerate(acs)]}}


ELDER_CHAT = _brief("做一個讓獨居長輩可以用說的跟 AI 聊天的陪伴 App", ["獨居長輩"], ["AI 語音陪伴對話", "每日問候提醒"],
                    ["POC 以模擬方式呈現：AI 對話"], ["在首頁按麥克風說「你好」後，AI 會回覆並唸出來", "首頁可以看到今天的問候提醒"])
TYPED_CHAT = _brief("做一個讓上班族用打字跟 AI 聊天抒壓的 App", ["上班族"], ["AI 聊天抒壓"], [],
                    ["在聊天頁輸入「好累」後 AI 會回覆一句安慰的話"])
TEXTBOOK = {"idea": "大學生二手教科書交換平台", "idea_brief": copy.deepcopy(pm_mock.BRIEF)}


@pytest.fixture
def mock_mode(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)
    calls = []
    real = llm.complete
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (calls.append(1), real(*a, **k))[1])
    return calls


def _root_ai(d):
    root = next(p for p in d.pages if p.route == "/")
    return root, [c for c in root.components if c.get("type") == "ai_result"]


def test_elder_voice_chat_passes_first_time_in_mock(mock_mode):
    d = agent._call([{"role": "user", "content": "x"}], copy.deepcopy(ELDER_CHAT))
    assert len(mock_mode) == 1                                                       # 第 1 次就過，不用重寫
    root, ais = _root_ai(d)
    assert [c.get("type") for c in root.components][:3] == ["navbar", "chat_home", "ai_result"]    # 回饋 12/20 第 3 點
    c = ais[0]
    assert c["mode"] == "chat" and c["voice"]["auto_send"] is True and c["speak"]
    assert c["replies"][0]["text_nan"] and c["default_reply_nan"]
    assert "added_by" not in c                                                       # mock 是罐頭範例，不是系統補救
    assert agent.system_notes(d) == []


def test_typed_chat_has_no_microphone(mock_mode):
    d = agent._call([{"role": "user", "content": "x"}], copy.deepcopy(TYPED_CHAT))
    assert len(mock_mode) == 1
    _, ais = _root_ai(d)
    assert len(ais) == 1 and ais[0]["mode"] == "chat" and "voice" not in ais[0] and "text_nan" not in ais[0]["replies"][0]


def test_textbook_mock_output_is_byte_identical(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)
    for state in (None, copy.deepcopy(TEXTBOOK)):
        out = agent._mock(state)
        assert hashlib.sha256(out.encode()).hexdigest() == TEXTBOOK_SHA256
    raw = json.loads(agent._MOCK_PATH.read_text(encoding="utf-8"))                   # 跟「原檔＋功能重新對應」逐字相同
    agent._remap_features(raw["pages"], agent.prompts.features(TEXTBOOK))
    assert agent._mock(copy.deepcopy(TEXTBOOK)) == json.dumps(raw, ensure_ascii=False)
    assert "ai_result" not in agent._mock(copy.deepcopy(TEXTBOOK))


def test_eval_mock_file_is_left_alone(monkeypatch, tmp_path):
    f = tmp_path / "case.mock.json"
    f.write_text(agent._MOCK_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("UIUX_MOCK_FILE", str(f))
    assert "ai_result" not in agent._mock(copy.deepcopy(ELDER_CHAT))


def test_existing_ai_result_in_mock_data_is_not_duplicated():
    data = json.loads(agent._MOCK_PATH.read_text(encoding="utf-8"))
    data["pages"][1]["components"].append({"type": "ai_result", "mode": "chat"})
    agent._mock_chat(data, copy.deepcopy(ELDER_CHAT))
    assert sum(c.get("type") == "ai_result" for p in data["pages"] for c in p["components"]) == 1


taigi = pytest.importorskip("backend.agents.common.taigi")


@pytest.mark.skipif(not getattr(taigi, "AVAILABLE", False), reason="沒裝 taibun：道地檢查跳過")
def test_taigi_replies_are_authentic():
    c = agent._system_chat({"voice": True, "speak": True}, {}, {"lang": "目標使用者「獨居長輩」"}, mark=False)
    for t in (c["replies"][0]["text_nan"], c["default_reply_nan"]):
        assert taigi.leftover(t) == [] and taigi.check(t) == ([], []), t
