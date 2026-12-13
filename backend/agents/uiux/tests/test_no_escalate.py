"""設了 UIUX_LLM_RETRIES 時，#2 不論自我檢查失敗幾次都不會呼叫 strong tier，且最多 retries+1 次。

跑法：cd backend && uv run python -m pytest agents/uiux/tests -q
"""
from __future__ import annotations

import pytest

from backend.agents.common import llm
from backend.agents.uiux import agent

STATE = {"task": "design", "idea_brief": {"title": "t", "must_have": ["功能A"], "acceptance_criteria": []}}


@pytest.fixture
def calls(monkeypatch):
    """假模型：每次都回一個檢查不過的 JSON（括號完整，不會觸發截斷重試）；強模型假裝可用、有額度。"""
    seen: list[str] = []

    def fake_complete(msgs, **kw):
        seen.append(kw.get("tier", "default"))
        return '{"user_flow": "x", "pages": []}'

    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(llm, "_strong_differs", lambda tier: True)
    monkeypatch.setattr(llm, "can_use", lambda tier: True)
    monkeypatch.delenv("UIUX_ESCALATE", raising=False)
    return seen


@pytest.mark.parametrize("cap", ["0", "1", "2"])
def test_cap_never_uses_strong(calls, monkeypatch, cap):
    monkeypatch.setenv("UIUX_LLM_RETRIES", cap)
    with pytest.raises(llm.LLMError):
        agent._call([{"role": "user", "content": "x"}], dict(STATE))
    assert calls, "應該至少呼叫一次"
    assert all(t in ("cheap", "default") for t in calls), calls
    assert len(calls) == int(cap) + 1, calls


def test_without_cap_escalates(calls, monkeypatch):
    """對照組：沒設上限時，共用規則第 2 次重寫會升級 strong（證明上面的測試真的有擋到）。"""
    monkeypatch.delenv("UIUX_LLM_RETRIES", raising=False)
    with pytest.raises(llm.LLMError):
        agent._call([{"role": "user", "content": "x"}], dict(STATE))
    assert "strong" in calls, calls
