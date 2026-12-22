"""The Claude path in llm.complete (user 12/22: Haiku 5.5 everyday, Sonnet 5.6 for analysis / design; PM's 5 checks).
No real calls: litellm.completion is replaced by a scripted fake keyed by model name; the image check only builds the request."""
import base64
import os
import tempfile
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

os.environ.setdefault("LLM_MOCK", "1")

from backend.agents.common import image_notes, llm, poc_fill  # noqa: E402

H, S = "anthropic/claude-haiku-5-5", "anthropic/claude-sonnet-5-6"
CREDIT = ('AnthropicException - {"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low '
          'to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits."}}')


def _resp(text="ok"):
    return NS(choices=[NS(message=NS(content=text), finish_reason="stop")], usage=NS(prompt_tokens=10, completion_tokens=5))


def _e529(text=True):
    """What LiteLLM raises for Anthropic's 529 (exception_mapping_utils: overloaded_error → InternalServerError)."""
    body = '{"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}' if text else "upstream error"
    return llm.litellm.InternalServerError(message=f"AnthropicError - {body}", llm_provider="anthropic", model=H,
                                           provider_status_code=529)


def _credit():
    return llm.litellm.BadRequestError(message=CREDIT, model=H, llm_provider="anthropic")


def _e429_minute():
    return llm.litellm.RateLimitError(message='AnthropicException - {"type":"error","error":{"type":"rate_limit_error","message":'
                                              '"This request would exceed the rate limit for your organization of 50 requests '
                                              'per minute."}}', llm_provider="anthropic", model=H)


@pytest.fixture
def claude(monkeypatch):
    """Leave mock mode as the planned Claude setup; returns run(script) -> (calls, sleeps, notes)."""
    for k in ("LLM_MOCK", "LLM_USE_RESERVE", "LLM_FALLBACK_DEFAULT", "LLM_FALLBACK_CHEAP", "LLM_FALLBACK_VISION",
              "LLM_FALLBACK_STRONG", "LLM_MODEL_VISION", "LLM_REASONING_EFFORT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("LLM_MODEL_CHEAP", H)
    monkeypatch.setenv("LLM_MODEL_DEFAULT", H)
    monkeypatch.setenv("LLM_MODEL_STRONG", S)
    monkeypatch.setenv("LLM_COST_MODE", "zero")
    monkeypatch.setenv("LLM_RPM", "0")
    monkeypatch.setenv("LLM_QUOTA_DB", str(Path(tempfile.mkdtemp()) / "q.db"))
    monkeypatch.setattr(llm, "_budget_provider", None)
    monkeypatch.setattr(llm, "_overloaded", {})
    monkeypatch.setattr(llm, "_spent", {})
    sleeps: list[float] = []
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    notes: list[str] = []
    monkeypatch.setattr(llm, "_notify", lambda pid, agent, msg: notes.append(msg))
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
        return calls, sleeps, notes
    return run


def _models(calls):
    return [c["model"] for c in calls]


HI = [{"role": "user", "content": "hi"}]


# ---------------------------------------------------------------- 1. backup order
def test_claude_backup_order(monkeypatch):
    for t in ("LLM_FALLBACK_DEFAULT", "LLM_FALLBACK_CHEAP", "LLM_FALLBACK_VISION", "LLM_FALLBACK_STRONG"):
        monkeypatch.delenv(t, raising=False)
    for tier in ("cheap", "default", "vision"):
        assert llm.fallback_chain(tier, H) == [S]             # Haiku overloaded → Sonnet 5.6
    assert llm.fallback_chain("strong", S) == []              # Sonnet: the caller (analysis_tier / design_tier) goes back to Haiku
    assert llm.fallback_chain("default", S) == []             # never itself
    assert llm.PROVIDER_DEFAULTS["anthropic"] == {"cheap": H, "default": H}


def test_quota_status_lists_the_claude_backups(claude, monkeypatch):
    fb = llm.quota_status()["fallbacks"]
    assert fb["default"] == [S] and fb["vision"] == [S] and fb["strong"] == []   # Sonnet is not added twice as "strong last"


def test_overloaded_haiku_moves_on_to_sonnet(claude):
    calls, sleeps, notes = claude({H: [_e529(), _e529(), _e529()], S: [_resp("from sonnet")]})
    st = {"project_id": "c1"}
    assert llm.complete(HI, state=st) == "from sonnet"
    assert _models(calls) == [H, H, H, S]                     # first try + 2 short retries, then the backup
    assert sum(sleeps) <= 15
    rec = st["llm_usage"][-1]
    assert rec["model"] == S and rec["fallback_from"] == H and "claude-haiku-5-5：過載 503（重試 2 次）" in rec["fallback_tried"]


def test_overloaded_sonnet_gives_up_quickly_so_the_caller_can_use_haiku(claude):
    calls, sleeps, _ = claude({S: [_e529()] * 6})
    with pytest.raises(llm.ModelUnavailable):
        llm.complete(HI, tier="strong")
    assert _models(calls) == [S] * 3 and sum(sleeps) <= 15


def test_research_analysis_falls_back_to_haiku_when_sonnet_is_overloaded(claude, monkeypatch):
    from backend.agents.research import agent as research
    monkeypatch.setenv("IDEA2POC_ANALYSIS_TIER", "strong")
    calls, _, _ = claude({S: [_e529()] * 3, H: [_resp('{"ok": 1}')]})
    warned: list[str] = []
    monkeypatch.setattr(research, "_warn", lambda ctx, msg: warned.append(msg))
    ctx = NS(state={"project_id": "c2"}, log=lambda m: None)
    out = research._analysis(ctx, "競品分析", lambda tier, n: llm.complete(HI, tier=tier, state=ctx.state))
    assert out == '{"ok": 1}' and _models(calls) == [S, S, S, H]
    assert warned and "改用輕量模型" in warned[0]


# ---------------------------------------------------------------- 2. 529 is an overload
@pytest.mark.parametrize("err", [_e529(), _e529(text=False)])
def test_529_is_an_overload(err):
    assert llm._classify(err) == "unavailable"


def test_poc_fill_quick_529_gets_one_try_on_sonnet(claude):
    calls, sleeps, _ = claude({H: [_e529()], S: [_resp("ok")]})
    assert llm.complete(HI, once=True, overload_retry_s=3, timeout=7) == "ok"
    assert _models(calls) == [H, S] and sleeps == []
    assert calls[1]["timeout"] < 7                            # the retry only gets what is left


# ---------------------------------------------------------------- 3. quota / rate limit / credit
def test_claude_429_is_a_per_minute_limit_not_a_day_quota():
    assert llm._classify(_e429_minute()) == "rate"


def test_gemini_quota_429_that_mentions_billing_is_still_quota():
    e = llm.litellm.RateLimitError(message="429 RESOURCE_EXHAUSTED You exceeded your current quota, please check your plan and "
                                           "billing details. GenerateRequestsPerDayPerProjectPerModel-FreeTier",
                                   llm_provider="gemini", model="gemini/x")
    assert llm._classify(e) == "quota"


def test_credit_used_up_is_a_plain_error_and_tries_no_backup(claude):
    calls, sleeps, notes = claude({H: [_credit()], S: [_resp("never")]})
    st = {"project_id": "c3"}
    with pytest.raises(llm.CreditExhausted) as ei:
        llm.complete(HI, state=st)
    e = ei.value
    assert isinstance(e, llm.QuotaExceeded) and e.error_kind == "billing"
    assert str(e).startswith(llm.CREDIT_MSG) and "加值" in str(e)
    assert _models(calls) == [H] and sleeps == []              # same account for Sonnet: no backup, no retry
    assert notes == [llm.CREDIT_MSG]
    assert st["llm_usage"][-1]["error_kind"] == "billing"


def test_credit_used_up_in_once_mode(claude):
    calls, _, notes = claude({H: [_credit()]})
    with pytest.raises(llm.CreditExhausted):
        llm.complete(HI, once=True, overload_retry_s=3, timeout=7)
    assert _models(calls) == [H] and notes == []


def test_credit_used_up_counts_as_ai_unavailable_for_acceptance_and_images():
    from backend.agents.research import acceptance
    e = llm.CreditExhausted(llm.CREDIT_MSG)
    assert acceptance.cause_of_error(e) == "ai_unavailable"
    assert "billing" in image_notes.AI_DOWN


# ---------------------------------------------------------------- 4. images on Haiku
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 600


def test_data_url_image_becomes_a_claude_image_block():
    """poc_fill builds an OpenAI-style image_url part; LiteLLM must turn it into Claude's base64 image block."""
    from litellm.llms.anthropic.chat.transformation import AnthropicConfig
    msgs = poc_fill.prompt("", [{"id": "amount", "label": "金額", "type": "money"}], date(2026, 12, 22), "zh-TW", None,
                           image_url=poc_fill._data_url(("image/png", PNG)))
    req = AnthropicConfig().transform_request(model="claude-haiku-5-5", messages=msgs, optional_params={"max_tokens": 100},
                                              litellm_params={}, headers={})
    parts = [p for m in req["messages"] for p in (m["content"] if isinstance(m["content"], list) else [])]
    img = [p for p in parts if p.get("type") == "image"]
    assert img and img[0]["source"] == {"type": "base64", "media_type": "image/png", "data": base64.b64encode(PNG).decode()}


def test_image_fill_goes_to_haiku_and_an_echoed_image_is_masked(claude):
    url = poc_fill._data_url(("image/png", PNG))
    err = llm.litellm.BadRequestError(message=f"AnthropicException - could not process image {url}", model=H,
                                      llm_provider="anthropic")
    calls, _, _ = claude({H: [err]})
    st = {"project_id": "c4"}
    with pytest.raises(llm.LLMError) as ei:
        llm.complete([{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}}]}], tier="vision",
                     state=st, once=True, overload_retry_s=3, timeout=7)
    assert _models(calls) == [H]                               # vision on Claude = Haiku (LLM_MODEL_VISION unset)
    assert "base64," not in str(ei.value) and "〔圖片〕" in str(ei.value)
    assert ei.value.__cause__ is None and "base64," not in st["llm_usage"][-1]["error"]


def test_upload_formats_are_all_ones_claude_reads():
    from backend.app import images
    assert set(images.EXT) <= {"image/jpeg", "image/png", "image/gif", "image/webp"}
    assert images.MAX_BYTES * 4 // 3 < 5 * 1024 * 1024        # Claude's 5 MB per-image limit, even base64-encoded


def test_images_the_ai_could_not_reach_are_read_again_next_run(monkeypatch):
    state = {"project_id": "c5", "messages": [{"role": "user", "content": "看圖", "images": [{"name": "img-aaaaaaaaaaaa.png"}]}]}
    monkeypatch.setattr(image_notes, "_load", lambda pid, name: ("image/png", PNG))
    answers = [{"ok": False, "kind": "", "text": "", "why": "Claude 帳戶的預付額度用完了，這張圖還沒讀", "down": True},
               {"ok": False, "kind": "", "text": "", "why": "Claude 帳戶的預付額度用完了，這張圖還沒讀", "down": True},
               {"ok": True, "kind": "收據", "text": "合計 120 元", "why": ""}]
    monkeypatch.setattr(image_notes, "read_one", lambda *a, **k: answers.pop(0))
    image_notes.read_new(state, "pm")
    image_notes.read_new(state, "pm")                          # still down: read again, no second "could not read" message
    asked = [m for m in state["messages"] if m["role"] == "assistant"]
    assert len(asked) == 1 and "預付額度" in asked[0]["content"]
    image_notes.read_new(state, "pm")                          # credit added: read for real, then cached
    assert state["image_notes"]["img-aaaaaaaaaaaa.png"]["ok"] and answers == []
    image_notes.read_new(state, "pm")                          # a readable one is never read twice (answers is empty)


# ---------------------------------------------------------------- 5. poc_fill speed on Haiku
def test_poc_fill_asks_claude_for_low_effort_and_leaves_gemini_alone(monkeypatch):
    seen: list[dict] = []

    def fake(msgs, **kw):
        seen.append(kw)
        return '{"records": [], "heard": ""}'
    monkeypatch.setattr(poc_fill, "complete", fake)
    f = [{"id": "amount", "label": "金額", "type": "money"}]
    monkeypatch.setenv("LLM_MODEL_DEFAULT", H)
    monkeypatch.delenv("LLM_MODEL_VISION", raising=False)
    poc_fill.fill_fields("五十元", f, date(2026, 12, 22), "zh-TW")
    poc_fill.fill_fields("", f, date(2026, 12, 22), "zh-TW", image=("image/png", PNG))
    monkeypatch.setenv("LLM_MODEL_DEFAULT", "gemini/gemini-3.5-flash-lite")
    poc_fill.fill_fields("五十元", f, date(2026, 12, 22), "zh-TW")
    assert [k["effort"] for k in seen] == ["low", "low", None]
    assert all(k["timeout"] == poc_fill.CALL_TIMEOUT_S == 7 for k in seen)


def test_effort_is_sent_per_call_and_never_as_none(claude):
    calls, _, _ = claude({H: [_resp("a"), _resp("b")]})
    llm.complete(HI, effort="low")
    llm.complete(HI)
    assert calls[0]["reasoning_effort"] == "low" and "reasoning_effort" not in calls[1]
