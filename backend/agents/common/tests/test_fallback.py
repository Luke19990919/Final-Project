"""Overload fallback in llm.complete (PM 12/20): 503 → short retries → next backup of the same tier → Flash last (can_use) → ModelUnavailable.
No real calls: litellm.completion is replaced by a scripted fake keyed by model name."""
import json
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("LLM_MOCK", "1")

from backend.agents.common import llm  # noqa: E402

P, A, B, G, S = "gemini/test-lite", "gemini/fb-a", "gemini/fb-b", "gemini/gemma-test", "gemini/test-strong"


def _resp(text="ok", finish="stop"):
    return NS(choices=[NS(message=NS(content=text), finish_reason=finish)], usage=NS(prompt_tokens=10, completion_tokens=5))


def _e503():
    try:
        return llm.litellm.ServiceUnavailableError(message='{"code": 503, "message": "This model is currently experiencing high demand.", '
                                                           '"status": "UNAVAILABLE"}', llm_provider="gemini", model=P)
    except TypeError:
        return Exception("503 UNAVAILABLE high demand")


def _e429_day():
    try:
        return llm.litellm.RateLimitError(message="429 RESOURCE_EXHAUSTED GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                                          llm_provider="gemini", model=P)
    except TypeError:
        return Exception("429 RESOURCE_EXHAUSTED PerDay")


def _e404():
    try:
        return llm.litellm.NotFoundError(message="404 model no longer available to new users", llm_provider="gemini", model=A)
    except TypeError:
        return Exception("404 NOT_FOUND")


@pytest.fixture
def real(monkeypatch):
    """Leave mock mode with a fresh ledger; returns run(script, fallbacks=...) -> (calls, sleeps, notes)."""
    monkeypatch.delenv("LLM_MOCK", raising=False)
    monkeypatch.delenv("LLM_USE_RESERVE", raising=False)
    monkeypatch.setenv("LLM_COST_MODE", "zero")
    monkeypatch.setenv("LLM_RPM", "0")
    monkeypatch.setenv("LLM_MODEL_DEFAULT", P)
    monkeypatch.setenv("LLM_MODEL_STRONG", S)
    monkeypatch.setenv("LLM_FALLBACK_DEFAULT", f"{A},{B}")
    monkeypatch.setenv("LLM_QUOTA_DB", str(Path(tempfile.mkdtemp()) / "q.db"))
    monkeypatch.setattr(llm, "_budget_provider", None)
    monkeypatch.setattr(llm, "_overloaded", {})
    sleeps: list[float] = []
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    calls: list[dict] = []

    def run(script: dict):
        def fake(**kw):
            calls.append(kw)
            q = script.get(kw["model"])
            assert q, f"unexpected call to {kw['model']}"
            r = q.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        monkeypatch.setattr(llm.litellm, "completion", fake)
        return calls, sleeps
    return run


def _models(calls):
    return [c["model"] for c in calls]


def test_overloaded_primary_switches_to_next_backup_and_logs_it(real):
    calls, sleeps = real({P: [_e503()] * 3, A: [_resp("from a")]})
    st, seen = {"project_id": "f1"}, []
    with llm.progress_handler("f1", seen.append):
        assert llm.complete([{"role": "user", "content": "hi"}], state=st) == "from a"
    assert _models(calls) == [P, P, P, A]                       # 2 short retries on the primary, then the backup
    rec = st["llm_usage"][-1]
    assert rec["model"] == A and rec["fallback_from"] == P and rec["ok"] and rec["retries"] == 2
    assert rec["fallback_tried"] == ["test-lite：過載 503（重試 2 次）"]
    assert sum(sleeps) <= 15
    assert any("改用備援模型 fb-a" in m for m in seen)
    used = llm.quota.status([P, A])["models"]
    assert used[P]["used_today"] == 3 and used[A]["used_today"] == 1   # every attempt is counted on the model really called


def test_long_retry_delay_switches_at_once_instead_of_waiting(real):
    long = Exception('503 UNAVAILABLE high demand "retryDelay": "40s"')
    calls, sleeps = real({P: [long], A: [_resp()]})
    llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "f2"})
    assert sleeps == [] and _models(calls) == [P, A]


def test_short_retry_waits_never_exceed_15_seconds(real, monkeypatch):
    for delay in ("6s", "7.4s", "9s", "14.9s"):
        monkeypatch.setattr(llm, "_overloaded", {})
        e = Exception(f'503 UNAVAILABLE high demand "retryDelay": "{delay}"')
        calls, sleeps = real({P: [e] * 3, A: [_resp()]})
        sleeps.clear()
        llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "f2b"})
        assert sum(sleeps) <= 15, (delay, sleeps)


def test_success_on_primary_after_one_retry_does_not_fall_back(real):
    calls, _ = real({P: [_e503(), _resp("p")]})
    st = {"project_id": "f3"}
    assert llm.complete([{"role": "user", "content": "hi"}], state=st) == "p"
    assert _models(calls) == [P, P] and st["llm_usage"][-1]["fallback_from"] == ""


def test_flash_is_the_very_last_backup(real):
    calls, _ = real({P: [_e503()] * 3, A: [_e503()] * 3, B: [_e503()] * 3, S: [_resp("strong")]})
    st = {"project_id": "f4"}
    assert llm.complete([{"role": "user", "content": "hi"}], state=st) == "strong"
    assert _models(calls) == [P] * 3 + [A] * 3 + [B] * 3 + [S]
    assert st["llm_usage"][-1]["model"] == S and st["llm_usage"][-1]["fallback_from"] == P


def test_flash_is_skipped_when_only_its_reserve_is_left(real, monkeypatch):
    monkeypatch.setenv("LLM_RPD_TEST_STRONG", "3")
    monkeypatch.setenv("LLM_RPD_RESERVE_TEST_STRONG", "3")          # general quota 0, reserve 3: must not be touched
    calls, _ = real({P: [_e503()] * 3, A: [_e503()] * 3, B: [_e503()] * 3})
    st = {"project_id": "f5"}
    with pytest.raises(llm.ModelUnavailable) as ei:
        llm.complete([{"role": "user", "content": "hi"}], state=st)
    assert S not in _models(calls)
    assert llm.quota.status([S])["models"][S]["used_today"] == 0
    msg = str(ei.value)
    assert "test-lite" in msg and "fb-a" in msg and "fb-b" in msg and "保留額度不動" in msg
    assert ei.value.error_kind == "unavailable" and st["llm_usage"][-1]["error_kind"] == "unavailable"


def test_all_overloaded_gives_one_clear_error(real, monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_STRONG", "0")
    calls, _ = real({P: [_e503()] * 3, A: [_e503()] * 3, B: [_e503()] * 3})
    seen = []
    with llm.progress_handler("f6", seen.append), pytest.raises(llm.ModelUnavailable) as ei:
        llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "f6"})
    assert str(ei.value).startswith("test-lite 和所有備援模型都過載或不能用")
    assert "test-lite：過載 503（重試 2 次）；fb-a：過載 503（重試 2 次）；fb-b：過載 503（重試 2 次）" in str(ei.value)
    assert any("全部過載" in m for m in seen)


def test_daily_quota_on_primary_moves_on_to_the_backup(real):
    """PM 12/22（使用者要求）：主 lite 今天額度用完 → 改用備援（備援是另一份額度），不再讓專案直接失敗。"""
    calls, _ = real({P: [_e429_day()], A: [_resp("from a"), _resp("again a")]})
    st, seen = {"project_id": "f7"}, []
    with llm.progress_handler("f7", seen.append):
        assert llm.complete([{"role": "user", "content": "hi"}], state=st) == "from a"
    rec = st["llm_usage"][-1]
    assert _models(calls) == [P, A] and rec["model"] == A and rec["fallback_from"] == P and rec["ok"]
    assert rec["fallback_tried"] == ["test-lite：今日額度用完（429）"]
    assert any("改用備援模型 fb-a" in m for m in seen)
    assert llm.spent_today(P)
    # the next call does not ask the used-up model again
    assert llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "f7"}) == "again a"
    assert _models(calls) == [P, A, A]


def test_daily_quota_in_the_ledger_also_moves_on(real, monkeypatch):
    monkeypatch.setenv("LLM_RPD_TEST_LITE", "1")
    llm.quota.record(P)                                              # the ledger already counts the day's only call
    calls, _ = real({A: [_resp("from a")]})
    assert llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "f7b"}) == "from a"
    assert _models(calls) == [A]


def test_every_model_out_of_quota_is_one_quota_error(real, monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_STRONG", "0")
    calls, _ = real({P: [_e429_day()], A: [_e429_day()], B: [_e429_day()]})
    st, seen = {"project_id": "f7c"}, []
    with llm.progress_handler("f7c", seen.append), pytest.raises(llm.QuotaExceeded) as ei:
        llm.complete([{"role": "user", "content": "hi"}], state=st)
    assert _models(calls) == [P, A, B]
    assert ei.value.error_kind == "quota" and st["llm_usage"][-1]["error_kind"] == "quota"
    assert "test-lite" in str(ei.value) and "fb-a" in str(ei.value)
    assert any("備援模型也是" in m for m in seen)


def test_poc_fill_once_moves_on_after_quota(real, monkeypatch):
    calls, _ = real({P: [_e429_day()], A: [_resp("{}")]})
    out = llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "f7d"}, once=True, overload_retry_s=3.0, timeout=7)
    assert out == "{}" and _models(calls) == [P, A]


def test_backup_out_of_quota_or_broken_is_skipped(real):
    calls, _ = real({P: [_e503()] * 3, A: [_e404()], B: [_e429_day()], S: [_resp("s")]})
    st = {"project_id": "f8"}
    assert llm.complete([{"role": "user", "content": "hi"}], state=st) == "s"
    tried = st["llm_usage"][-1]["fallback_tried"]
    assert tried[0].startswith("test-lite：過載") and tried[1].startswith("fb-a：NotFoundError") and tried[2] == "fb-b：今日額度用完（429）"


def test_no_fallback_configured_keeps_the_old_long_retries(real, monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_DEFAULT", "none")
    monkeypatch.setenv("LLM_MAX_RETRIES", "4")
    calls, _ = real({P: [_e503()] * 5})
    with pytest.raises(llm.ModelUnavailable) as ei:
        llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "f9"})
    assert _models(calls) == [P] * 5 and "重試 4 次仍過載" in str(ei.value)


def test_recently_overloaded_model_is_tried_after_the_others(real):
    calls, _ = real({P: [_e503()] * 3 + [_resp("p")], A: [_resp("a1"), _resp("a2")]})
    assert llm.complete([{"role": "user", "content": "1"}], state={"project_id": "f10"}) == "a1"
    st = {"project_id": "f10"}
    assert llm.complete([{"role": "user", "content": "2"}], state=st) == "a2"   # second call goes straight to the backup
    assert _models(calls) == [P, P, P, A, A] and st["llm_usage"][-1]["fallback_from"] == P


def test_strong_tier_has_no_backups(real, monkeypatch):
    monkeypatch.setenv("LLM_UNAVAILABLE_RETRIES", "1")   # strong: short retries only (PM 12/22), then the caller's own lite fallback
    calls, _ = real({S: [_e503()] * 2})
    with pytest.raises(llm.ModelUnavailable):
        llm.complete([{"role": "user", "content": "hi"}], tier="strong", state={"project_id": "f11"})
    assert _models(calls) == [S, S]


def test_json_mode_per_model_and_gemma_list_is_unwrapped(real, monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_DEFAULT", G)
    monkeypatch.setenv("LLM_FALLBACK_STRONG", "0")
    calls, _ = real({P: [_e503()] * 3, G: [_resp('[{"title": "x", "n": 1}]')]})
    from pydantic import BaseModel

    class M(BaseModel):
        title: str
        n: int
    st = {"project_id": "f12"}
    out = llm.complete_json([{"role": "user", "content": "hi"}], M, state=st, escalate=False)
    assert out == M(title="x", n=1)
    assert all(c.get("response_format") == {"type": "json_object"} for c in calls)
    assert st["llm_usage"][-1]["model"] == G


def test_gemma_unwrap_leaves_other_shapes_alone():
    assert llm._unwrap_gemma('[{"a": 1}]') == '{"a": 1}'
    for t in ('{"a": 1}', '[{"a": 1}, {"a": 2}]', '[1]', 'not json'):
        assert llm._unwrap_gemma(t) == t


def test_default_chain_and_env_override(monkeypatch):
    monkeypatch.delenv("LLM_FALLBACK_DEFAULT", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_VISION", raising=False)
    lite = "gemini/gemini-3.5-flash-lite"
    chain = llm.fallback_chain("default", lite)
    assert chain == ["gemini/gemini-3.1-flash-lite", "gemini/gemini-3.1-flash-lite-preview", "gemini/gemma-4-26b-a4b-it"]
    assert lite not in chain and not any("3.8-flash" in m or "2.5-flash" in m or "latest" in m for m in chain)
    assert not any("gemma" in m for m in llm.fallback_chain("vision", lite))
    assert llm.fallback_chain("strong", "gemini/gemini-3.8-flash") == []
    assert llm.fallback_chain("default", "anthropic/claude-haiku-5-5") == ["anthropic/claude-sonnet-5-6"]   # Claude: Haiku → Sonnet
    monkeypatch.setenv("LLM_FALLBACK_DEFAULT", f"{lite}, gemini/x ,gemini/x")
    assert llm.fallback_chain("default", lite) == ["gemini/x"]


def test_quota_status_lists_backups(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_DEFAULT", "gemini/gemini-3.5-flash-lite")
    monkeypatch.setenv("LLM_MODEL_CHEAP", "gemini/gemini-3.5-flash-lite")
    monkeypatch.setenv("LLM_MODEL_STRONG", "gemini/gemini-3.8-flash")
    monkeypatch.delenv("LLM_FALLBACK_DEFAULT", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_STRONG", raising=False)
    monkeypatch.setenv("LLM_QUOTA_DB", str(Path(tempfile.mkdtemp()) / "q.db"))
    fb = llm.quota_status()["fallbacks"]
    assert fb["default"][-1] == "gemini/gemini-3.8-flash" and fb["default"][0] == "gemini/gemini-3.1-flash-lite"
    assert fb["strong"] == []
    json.dumps(fb)


def test_mock_mode_is_unaffected(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    st = {"project_id": "f13"}
    assert llm.complete([{"role": "user", "content": "hi"}], state=st, mock_response="m") == "m"
    assert st["llm_usage"][-1]["fallback_from"] == "" and st["llm_usage"][-1]["fallback_tried"] == []


def test_overloaded_strong_tier_gives_up_quickly_so_the_caller_can_use_lite(real, monkeypatch):
    """PM 12/22 real run: Flash 503s got the long backoff (198 s + 298 s) and the research step ran out of time before its lite
    fallback. Now the strong tier gets the short retries only (≤ LLM_UNAVAILABLE_MAX_WAIT) and then ModelUnavailable."""
    calls, sleeps = real({S: [_e503(), _e503(), _e503(), _e503(), _e503(), _e503()]})
    with pytest.raises(llm.ModelUnavailable):
        llm.complete([{"role": "user", "content": "hi"}], tier="strong")
    assert _models(calls) == [S] * 3          # first try + 2 short retries, not 1 + 5 long ones
    assert sum(sleeps) <= 15
