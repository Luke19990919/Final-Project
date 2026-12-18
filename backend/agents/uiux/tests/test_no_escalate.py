"""#2 的模型呼叫策略（PM 12/18 決定）：預設只用 lite（default tier）、最多 2 次語意重寫（共 3 次）、不升級 strong；
UIUX_LLM_RETRIES 可覆寫次數；只有 UIUX_ALLOW_ESCALATE=1（舊名 UIUX_ESCALATE=1）才走共用的升級規則。
JSON 語法小錯在本地修補、截斷多給 1 次，兩者都不佔重寫次數。

跑法：cd backend && uv run python -m pytest agents/uiux/tests -q
"""
from __future__ import annotations

import pytest

from backend.agents.common import llm
from backend.agents.uiux import agent

STATE = {"task": "design", "idea_brief": {"title": "t", "must_have": ["功能A"], "acceptance_criteria": []}}
MSGS = [{"role": "user", "content": "x"}]
BAD = '{"user_flow": "x", "pages": []}'          # 括號完整、語法正確，但自我檢查不過


class _Calls(list):
    replies: list[str]


@pytest.fixture
def calls(monkeypatch):
    """假模型：先回 replies 裡排好的內容，之後每次回 BAD；強模型假裝可用、有額度（真的升級就一定看得到 strong）。"""
    seen = _Calls()
    seen.replies = []

    def fake_complete(msgs, **kw):
        seen.append({"tier": kw.get("tier", "default"), "last": msgs[-1]["content"], "max_tokens": kw.get("max_tokens")})
        return seen.replies.pop(0) if seen.replies else BAD

    monkeypatch.setattr(llm, "complete", fake_complete)
    monkeypatch.setattr(llm, "_strong_differs", lambda tier: True)
    monkeypatch.setattr(llm, "can_use", lambda tier: True)
    for k in ("UIUX_ESCALATE", "UIUX_ALLOW_ESCALATE", "UIUX_LLM_RETRIES"):
        monkeypatch.delenv(k, raising=False)
    return seen


def _tiers(calls):
    return [c["tier"] for c in calls]


def test_default_is_lite_only_three_calls_and_clear_error(calls):
    with pytest.raises(llm.LLMError) as ei:
        agent._call(MSGS, dict(STATE))
    assert _tiers(calls) == ["default"] * 3, _tiers(calls)
    msg = str(ei.value)
    assert msg.startswith("介面設計（#2）連續 3 次沒通過自我檢查，請按重試"), msg
    assert len(msg) < 400, msg                                   # 前端失敗橫幅放得下
    assert ei.value.problems and all(isinstance(p, str) for p in ei.value.problems)


@pytest.mark.parametrize("cap", ["0", "1", "2"])
def test_cap_never_uses_strong(calls, monkeypatch, cap):
    monkeypatch.setenv("UIUX_LLM_RETRIES", cap)
    with pytest.raises(llm.LLMError):
        agent._call(MSGS, dict(STATE))
    assert _tiers(calls) == ["default"] * (int(cap) + 1), _tiers(calls)


@pytest.mark.parametrize("flag", ["UIUX_ALLOW_ESCALATE", "UIUX_ESCALATE"])
def test_escalation_only_when_explicitly_allowed(calls, monkeypatch, flag):
    """對照組：明確打開開關才走共用規則，第 2 次重寫升級 strong（證明上面的測試真的有擋到）。"""
    monkeypatch.setenv(flag, "1")
    with pytest.raises(llm.LLMError):
        agent._call(MSGS, dict(STATE))
    assert "strong" in _tiers(calls), _tiers(calls)


def test_json_syntax_repair_does_not_use_a_rewrite(calls, monkeypatch):
    """lite 常把 states 寫成 ["空白：…", "載入中": "…"]：本地修好後直接進語意檢查，回給模型的是設計問題而不是 JSON 語法錯誤。"""
    monkeypatch.setenv("UIUX_LLM_RETRIES", "1")
    calls.replies.append('{"user_flow": "x", "pages": [], "states": ["空白：a", "載入中": "b"]}')
    with pytest.raises(llm.LLMError):
        agent._call(MSGS, dict(STATE))
    assert len(calls) == 2, _tiers(calls)
    assert "no parseable JSON" not in calls[1]["last"] and "Expecting" not in calls[1]["last"], calls[1]["last"][:200]


def test_truncation_gets_one_extra_call_not_counted(calls, monkeypatch):
    monkeypatch.setenv("UIUX_LLM_RETRIES", "1")
    calls.replies.append('{"user_flow": "x", "pages": [')
    with pytest.raises(llm.LLMError):
        agent._call(MSGS, dict(STATE))
    assert _tiers(calls) == ["default"] * 3, _tiers(calls)      # 截斷 1 次（不算）＋原本的 2 次
    assert calls[1]["last"] == llm.TRUNCATED_MSG and calls[1]["max_tokens"] == 12000


def test_valid_output_returns_after_one_call(calls):
    calls.replies.append(agent._mock(STATE))
    d = agent._call(MSGS, dict(STATE))
    assert d.pages and _tiers(calls) == ["default"], _tiers(calls)
