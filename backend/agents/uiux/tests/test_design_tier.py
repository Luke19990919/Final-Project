"""PM 12/22：設計步驟改用 Flash 的開關 IDEA2POC_DESIGN_TIER（照競品分析的 IDEA2POC_ANALYSIS_TIER）。
類別：「第一次產生 DesignSpec 用哪一級模型，用不了時怎麼退」。
- 沒開（預設 cheap）→ 一律 lite（default tier），跟以前一樣。
- strong → 每個點子只有第一次產生 DesignSpec 用強模型；修正輪（revise）、已經有 design_spec 再設計 → lite。
- 強模型今天沒額度（can_use）、這一步時間不夠（time_for）、呼叫時額度用完／過載／限速／步驟時限 → 同一份請求改用 lite，
  設計訊息寫一句「強模型今天用完，設計改用輕量模型」這類原因；其他錯誤照舊往外丟。
- 強模型只重寫 1 次（額度少）。
全部用 LLM_MOCK（罐頭回覆），不打真模型；只把 llm.complete 包一層記下 tier。
"""
import copy

import pytest

from backend.agents.common import llm
from backend.agents.uiux import agent
from backend.agents.uiux.tests.test_elder_styles import TEXTBOOK

NOTE = "設計改用輕量模型"


@pytest.fixture
def tiers(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)
    monkeypatch.delenv("UIUX_LLM_RETRIES", raising=False)
    monkeypatch.delenv("UIUX_ALLOW_ESCALATE", raising=False)
    monkeypatch.delenv("UIUX_ESCALATE", raising=False)
    seen, real, fail = [], llm.complete, {}

    def complete(msgs, **kw):
        seen.append(kw.get("tier"))
        if kw.get("tier") == "strong" and "strong" in fail:
            raise fail["strong"]
        return real(msgs, **kw)
    monkeypatch.setattr(llm, "complete", complete)
    return seen, fail


def _design(state=None):
    st = copy.deepcopy(state or TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    return st


@pytest.mark.parametrize("env", [None, "", "cheap", "lite", "STRONGER"])
def test_switch_off_means_lite_only(tiers, monkeypatch, env):
    seen, _ = tiers
    if env is None:
        monkeypatch.delenv(agent.DESIGN_ENV, raising=False)
    else:
        monkeypatch.setenv(agent.DESIGN_ENV, env)
    st = _design()
    assert agent.design_tier() == "cheap" and seen and set(seen) == {"default"}
    assert NOTE not in st["messages"][-1]["content"]


@pytest.mark.parametrize("env", ["strong", " Strong "])
def test_first_design_uses_the_strong_model(tiers, monkeypatch, env):
    seen, _ = tiers
    monkeypatch.setenv(agent.DESIGN_ENV, env)
    st = _design()
    assert seen == ["strong"] and st["design_spec"]["pages"]
    assert NOTE not in st["messages"][-1]["content"] and "design_model_note" not in st


def test_only_the_first_design_is_strong(tiers, monkeypatch):
    seen, _ = tiers
    monkeypatch.setenv(agent.DESIGN_ENV, "strong")
    st = _design()
    assert seen == ["strong"]
    seen.clear()
    again = copy.deepcopy(st)                                    # 已經有 design_spec：再設計一次用 lite
    agent.run(again)
    assert seen and set(seen) == {"default"}
    seen.clear()
    st.update(task="revise", feedback_for={"issues": [{"criterion_id": "AC-1", "owner": "uiux", "note": "刊登按鈕要更明顯"}]})
    agent.run(st)                                                # 修正輪：lite
    assert seen and set(seen) == {"default"}


@pytest.mark.parametrize("why, check, said", [
    ("quota", "can_use", "強模型今天用完，設計改用輕量模型"),
    ("time", "time_for", "這一步剩下的時間不夠用強模型，設計改用輕量模型"),
])
def test_no_strong_quota_or_time_goes_lite_and_says_so(tiers, monkeypatch, why, check, said):
    seen, _ = tiers
    monkeypatch.setenv(agent.DESIGN_ENV, "strong")
    monkeypatch.setattr(llm, check, lambda *a, **k: False)
    st = _design()
    assert "strong" not in seen and set(seen) == {"default"}     # 沒有先白打一次強模型
    msg = st["messages"][-1]["content"]
    assert said + "。" in msg and msg.index(said) < msg.index("請從 3 套風格")
    assert any(said in w["detail"] and w["kind"] == "internal" and w["plain"] == "" for w in st["design_spec"]["warnings"])


@pytest.mark.parametrize("err, said", [
    (llm.QuotaExceeded("daily quota"), "強模型今天用完，設計改用輕量模型"),
    (llm.ModelUnavailable("503"), "強模型目前過載，設計改用輕量模型"),
    (llm.RateLimited("429"), "強模型被限速，設計改用輕量模型"),
    (llm.StepDeadline("deadline"), "強模型來不及在這一步的時限內回覆，設計改用輕量模型"),
])
def test_strong_call_failing_falls_back_to_lite(tiers, monkeypatch, err, said):
    seen, fail = tiers
    monkeypatch.setenv(agent.DESIGN_ENV, "strong")
    fail["strong"] = err
    st = _design()
    assert seen[0] == "strong" and set(seen[1:]) == {"default"} and len(seen) >= 2
    assert said + "。" in st["messages"][-1]["content"] and st["design_spec"]["pages"]


def test_other_errors_are_not_swallowed(tiers, monkeypatch):
    _, fail = tiers
    monkeypatch.setenv(agent.DESIGN_ENV, "strong")
    fail["strong"] = llm.BudgetExceeded("budget")
    with pytest.raises(llm.BudgetExceeded):
        _design()


def test_strong_rewrites_at_most_once(tiers, monkeypatch):
    """強模型的輸出一直沒過自我檢查：最多 2 次強模型呼叫（1 次重寫），之後照 never-fail 交出，不會再多花強模型額度。"""
    seen, _ = tiers
    monkeypatch.setenv(agent.DESIGN_ENV, "strong")
    monkeypatch.setattr(agent, "design_problems", lambda *a, lenient=False, **k: [] if lenient else ["（測試）一直不過"])
    st = _design()
    assert seen == ["strong", "strong"] and st["design_spec"]["pages"]
