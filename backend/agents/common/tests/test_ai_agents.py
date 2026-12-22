from pathlib import Path
"""AI engineer's nodes (#0, #1 research, #0 MVP, #1 acceptance) running inside the architect's orchestrator; offline (LLM_MOCK=1).

Run: cd <repo> && PYTHONPATH=. uv run --project backend pytest backend/agents/common/tests -q
"""
import os
import tempfile

os.environ["LLM_MOCK"] = "1"
os.environ["IDEA2POC_AGENTS"] = "auto"
os.environ["IDEA2POC_DB"] = os.path.join(tempfile.mkdtemp(), "t.db")
os.environ["LLM_USAGE_LOG"] = os.path.join(tempfile.mkdtemp(), "usage.jsonl")
os.environ["RESEARCH_CACHE_DIR"] = tempfile.mkdtemp()

from fastapi.testclient import TestClient  # noqa: E402

from backend.app import registry  # noqa: E402
from backend.app.main import app  # noqa: E402
from backend.agents.pm import agent as pm_agent  # noqa: E402
from backend.agents.pm.mock import BRIEF  # noqa: E402
from backend.agents.pm.quality import validate_brief  # noqa: E402
from shared.schemas import IdeaBrief  # noqa: E402


def test_registry_uses_real_nodes(monkeypatch):
    monkeypatch.setenv("IDEA2POC_AGENTS", "auto")
    for key in ("pm_clarify", "pm_mvp", "research", "verify"):
        assert registry.get_agent(key)[1], key


def test_pm_brief_within_5_turns_direct():
    st = {"project_id": "t", "idea": "大學生二手教科書交換平台"}
    turns = 0
    while True:
        turns += 1
        st = pm_agent.run(st)
        qs = st["pm"].get("pending_questions") or []
        assert len(qs) <= 3 and all(2 <= len(q["options"]) <= 4 for q in qs)
        if not st["awaiting_user"]:
            break
        st["pm"]["answers"] = {q["id"]: q["options"][0] for q in qs}
    assert turns <= 5
    assert validate_brief(IdeaBrief.model_validate(st["idea_brief"])) == []


def test_quality_catches_vague_and_uncovered():
    b = IdeaBrief.model_validate(BRIEF)
    b.acceptance_criteria[0].description = "刊登流程要很直覺好用"
    b.must_have.append("書況評分")
    issues = validate_brief(b)
    assert any("AC-1" in i for i in issues) and any("書況評分" in i for i in issues)


def test_flow_through_api_to_mvp_gate(monkeypatch):
    monkeypatch.setenv("IDEA2POC_AGENTS", "auto")
    monkeypatch.setenv("LLM_MOCK", "1")
    with TestClient(app) as c:
        s = c.post("/api/projects?wait=true", json={"idea": "大學生二手教科書交換平台"}).json()
        pid = s["id"]
        for _ in range(5):
            if s.get("pending_checkpoint"):
                break
            assert s["waiting_for"]["type"] == "message"
            s = c.post(f"/api/projects/{pid}/messages?wait=true", json={"content": "同校、面交"}).json()
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "confirm_brief"
        # revise once, then approve
        s = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true",
                   json={"option_ids": ["revise"], "text": "加上書況評分"}).json()
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "confirm_brief", s
        s = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision?wait=true", json={"option_ids": ["approve"]}).json()
        cp = s["pending_checkpoint"]
        assert cp["kind"] == "select_mvp", s
        assert [o["id"] for o in cp["options"]][:1] == ["mvp-1"]
        assert cp["options"][0].get("recommended") is True
        rr = c.get(f"/api/projects/{pid}/artifacts/research_report").json()
        assert len(rr["data"]["competitors"] if "data" in rr else rr["competitors"]) >= 3


# ------------------------------------------------------------------ acceptance: program verdicts / stub (fake screenshot tool, no browser)
def _fake_tool(texts_ok=True, url_after="http://x/#/browse", blank=False, console=None):
    def tool(url, steps, out_dir, viewport=(1280, 800)):
        out = []
        all_steps = steps if steps and steps[0].get("action") == "goto" else [{"action": "goto", "value": ""}] + steps
        for i, st in enumerate(all_steps):
            ok = texts_ok or st["action"] != "assert_text"
            out.append({"index": i, "action": st["action"], "ok": ok, "error": None if ok else "text not found",
                        "screenshot": f"{out_dir}/s{i}.png", "url": url_after if i else "http://x/#/",
                        "visible_text": "" if blank else "書換書 首頁 找書", "note": st.get("note")})
        return {"ok": all(s["ok"] for s in out), "steps": out, "console_errors": console or []}
    return tool


def _acc_state(**opts):
    return {"project_id": "t-acc", "idea_brief": BRIEF, "round": 0, "options": opts,
            "poc_build": {"version": 1, "preview_url": "http://x/", "source_path": "/nonexistent"}}


def _cover(c):
    """The AC's own actions (click / fill) + assert_text for every 「」 string: a program pass needs the plan to do and check
    everything the AC asks for."""
    import re as _re
    from backend.agents.research.coverage import ac_actions
    acts = [{"action": "click", "selector": f"text={a['target']}"} if a["kind"] == "click" else
            {"action": "fill", "selector": "role=textbox", "value": a["target"]} for a in ac_actions(c.description)]
    return acts + [{"action": "assert_text", "value": q} for q in _re.findall(r"「([^「」]{1,40})」", c.description)]


def _plans(monkeypatch, plan_for):
    from backend.agents.research import acceptance
    monkeypatch.setattr(acceptance, "plan_steps",
                        lambda brief, spec, build, state, **kw: {c.id: plan_for(c) for c in brief.acceptance_criteria})
    return acceptance


def test_acceptance_program_pass_skips_vlm(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True, "checks": ["V5"],
                                         "steps": [{"action": "goto", "value": "#/browse"}, {"action": "assert_text", "value": "找書"},
                                                   *_cover(c), {"action": "assert_url", "value": "#/browse"}]})
    st = acc.run(_acc_state(), None, _fake_tool())
    assert st["acceptance_report"]["verdict"] == "pass"
    assert st["acceptance"]["stats"] == {"program": 8, "vlm": 0, "stub": 0}
    assert not [u for u in st.get("llm_usage", []) if u["tier"] == "vision"]      # no VLM call at all


def test_acceptance_failed_assert_goes_to_vlm_not_auto_fail(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True,
                                         "steps": [{"action": "assert_text", "value": "不存在的字"}]})
    st = acc.run(_acc_state(), None, _fake_tool(texts_ok=False))
    assert st["acceptance"]["stats"]["vlm"] == 8                          # a failed assertion is not auto-failed; the VLM looks at it
    assert st["acceptance_report"]["verdict"] == "unknown"                # mock VLM = unknown


def test_acceptance_wrong_url_goes_to_vlm(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True,
                                         "steps": [{"action": "click", "selector": "text=刊登"}, {"action": "assert_url", "value": "#/browse"}]})
    st = acc.run(_acc_state(), None, _fake_tool(url_after="http://x/#/post"))
    assert st["acceptance"]["stats"]["vlm"] == 8


def test_acceptance_blank_page_with_console_error_is_dev_fail(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "steps": [{"action": "screenshot"}]})
    st = acc.run(_acc_state(), None, _fake_tool(blank=True, console=["TypeError: x is undefined"]))
    rep = st["acceptance_report"]
    assert rep["verdict"] == "fail" and {r["owner"] for r in rep["results"]} == {"dev"}
    assert all("畫面空白" in r["note"] for r in rep["results"])


def test_acceptance_stub_controls_verdict(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "steps": [{"action": "screenshot"}]})
    stub = {"default": "pass", "fail": {"AC-2": {"owner": "dev", "rounds": [1]}, "AC-6": {"owner": "uiux"}}}
    r1 = acc.run(_acc_state(acceptance_stub=stub), None, _fake_tool())["acceptance_report"]
    assert {(r["criterion_id"], r["owner"]) for r in r1["results"] if r["status"] == "fail"} == {("AC-2", "dev"), ("AC-6", "uiux")}
    st2 = _acc_state(acceptance_stub=stub)
    st2["round"] = 1
    r2 = acc.run(st2, None, _fake_tool())["acceptance_report"]
    assert r2["round"] == 2 and [r["criterion_id"] for r in r2["results"] if r["status"] == "fail"] == ["AC-6"]


# ------------------------------------------------------------------ budget: once a provider is registered it is the only standard
def test_budget_provider_is_sole_standard(monkeypatch):
    import pytest as _pytest
    from backend.agents.common import llm
    monkeypatch.setenv("LLM_BUDGET_USD", "0.0001")                       # lower than the provider: must not matter
    monkeypatch.setattr(llm, "_budget_provider", None)
    llm.set_budget_provider(lambda pid: (5.0, 1.0))
    assert llm.budget_status({"project_id": "p"}) == (5.0, 1.0, "backend")
    llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "p"}, mock_response="x")   # not blocked
    llm.set_budget_provider(lambda pid: (1.0, 1.5))
    with _pytest.raises(llm.BudgetExceeded):
        llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "p"}, mock_response="x")


def test_budget_cli_fallback_and_mock_cost(monkeypatch):
    import pytest as _pytest
    from backend.agents.common import llm
    monkeypatch.setattr(llm, "_budget_provider", None)
    monkeypatch.setenv("LLM_BUDGET_USD", "0.25")
    monkeypatch.setenv("LLM_MOCK_COST_USD", "0.1")
    st = {"project_id": "cli-budget"}
    for _ in range(3):                                                     # 0.1, 0.2, 0.3 → the 4th call is blocked
        llm.complete([{"role": "user", "content": "hi"}], state=st, mock_response="x")
    assert abs(st["llm_usage"][-1]["cost_usd"] - 0.1) < 1e-9
    with _pytest.raises(llm.BudgetExceeded):
        llm.complete([{"role": "user", "content": "hi"}], state=st, mock_response="x")


def test_acceptance_placeholder_page_is_dev_fail(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True,
                                         "steps": [{"action": "assert_text", "value": "找書"}]})
    st = _acc_state()
    st["design_spec"] = {"pages": [{"name": "刊登書籍", "maps_to_feature": "刊登書籍"}]}
    st["poc_build"]["known_limitations"] = ["第 2 次修正：Page3.jsx 無法 build，改用占位頁（頁面「刊登書籍」功能降級）"]
    rep = acc.run(st, None, _fake_tool())["acceptance_report"]
    bad = {r["criterion_id"]: r for r in rep["results"] if r["status"] == "fail"}
    assert set(bad) == {"AC-1", "AC-7"} and {r["owner"] for r in bad.values()} == {"dev"}   # both ACs that map to 刊登書籍
    assert "占位頁" in bad["AC-1"]["note"] and rep["verdict"] == "fail"


def test_acceptance_vocabulary_gap_is_unknown_not_dev(monkeypatch, tmp_path):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True,
                                         "steps": [{"action": "assert_text", "value": "找書"}, *_cover(c)]})
    st = _acc_state()
    st["design_spec"] = {"pages": [{"name": "找書", "maps_to_feature": "依課程／書名搜尋"}]}
    # 1) poc_meta.json vocabulary_gaps.acceptance_ids takes priority
    (tmp_path / "poc_meta.json").write_text('{"vocabulary_gaps": [{"page": "刊登", "kind": "custom", "name": "拍照辨識", '
                                            '"acceptance_ids": ["AC-7"]}]}', "utf-8")
    st["poc_build"]["source_path"] = str(tmp_path)
    rep = acc.run(st, None, _fake_tool())["acceptance_report"]
    got = {r["criterion_id"]: r for r in rep["results"]}
    assert got["AC-7"]["status"] == "unknown" and got["AC-7"]["owner"] is None and "詞彙表缺口" in got["AC-7"]["note"]
    assert got["AC-1"]["status"] == "pass"
    # 2) without meta: known_limitations page → feature → AC
    st2 = _acc_state()
    st2["design_spec"] = st["design_spec"]
    st2["poc_build"]["known_limitations"] = ["[詞彙表缺口] 頁面「找書」custom「地圖篩選」超出詞彙表，暫以文字占位呈現"]
    rep2 = acc.run(st2, None, _fake_tool())["acceptance_report"]
    unk = {r["criterion_id"] for r in rep2["results"] if r["status"] == "unknown"}
    assert unk == {"AC-2", "AC-3", "AC-6"} and rep2["verdict"] == "unknown"     # all ACs for 依課程／書名搜尋


def test_local_asserts_order_and_hscroll():
    from backend.agents.research import acceptance as A
    steps = [{"action": "goto", "value": ""}, {"action": "assert_visible", "selector": "testid=a"},
             {"action": "assert_visible", "selector": "testid=b"},
             {"action": "assert_order", "value": ["testid=a", "testid=b"]},
             {"action": "assert_order", "value": ["testid=b", "testid=a"]},
             {"action": "wait", "value": "1", "viewport": [375, 812]}, {"action": "assert_no_hscroll"}]
    ts, lc = A._split_local(steps)
    assert [s["action"] for s in ts] == ["goto", "assert_visible", "assert_visible", "wait"]
    res = {"steps": [{"index": 0, "ok": True}, {"index": 1, "ok": True, "boxes": [{"y": 100}]},
                     {"index": 2, "ok": True, "boxes": [{"y": 300}]},
                     {"index": 3, "ok": True, "scroll_width": 420, "client_width": 375}]}
    assert [c["ok"] for c in A._eval_local(ts, lc, res)] == [True, False, False]   # correct order passes, reversed fails, horizontal scroll fails


def test_acceptance_stub_off_after_first_trial(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "steps": [{"action": "screenshot"}]})
    monkeypatch.setenv("ACCEPTANCE_STUB", '{"default": "pass", "fail": {"AC-1": {"owner": "dev"}}}')
    stub = {"default": "pass", "fail": {"AC-2": {"owner": "dev", "rounds": [1]}}}
    for st in (_acc_state(acceptance_stub=stub), _acc_state()):           # options and env behave the same
        st["acceptance_first_run"] = False
        out = acc.run(st, None, _fake_tool())
        assert "stub" not in (out["acceptance"].get("stats") or {}) or out["acceptance"]["stats"]["stub"] == 0
        assert out["acceptance_report"]["verdict"] == "unknown"            # real (mock VLM) judging, not replaced by default=pass


def test_websearch_taiwan_localization_filter():
    from backend.agents.research.sources.websearch import is_local
    assert not is_local("https://www.zju.edu.cn/x", "二手书在漂流")
    assert not is_local("https://world.taobao.com/x", "二手教科書")
    assert not is_local("https://example.com/x", "二手课本交易平台推荐：闲鱼、转转，这些平台让你买卖旧书更方便")
    assert is_local("https://www.dcard.tw/f/ntu/p/1", "#情報 Uber + Uber Eat 十月份 優惠序號整理 二手課本去哪裡買比較便宜")
    assert is_local("https://www.ptt.cc/bbs/Textbook/M.1.html", "[售] 微積分 二手課本 面交")


# ------------------------------------------------------------------ LLM layer: Gemini / rate limiting / truncation (fake litellm.completion, no real calls)
from types import SimpleNamespace as _NS  # noqa: E402


def _resp(text, finish="stop"):
    return _NS(choices=[_NS(message=_NS(content=text), finish_reason=finish)], usage=_NS(prompt_tokens=10, completion_tokens=5))


def _real_mode(monkeypatch, llm, replies):
    """Leave mock mode; litellm.completion returns / raises from replies in order. Returns the list of kwargs for each call."""
    monkeypatch.delenv("LLM_MOCK", raising=False)
    monkeypatch.setenv("LLM_COST_MODE", "zero")
    monkeypatch.setenv("LLM_MODEL_DEFAULT", "gemini/test-flash")
    monkeypatch.setattr(llm, "_budget_provider", None)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    import tempfile as _tf
    monkeypatch.setenv("LLM_QUOTA_DB", str(Path(_tf.mkdtemp()) / "q.db"))
    calls, it = [], iter(replies)

    def fake(**kw):
        calls.append(kw)
        r = next(it)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(llm.litellm, "completion", fake)
    return calls


def _rate_error(msg):
    from backend.agents.common import llm
    try:
        return llm.litellm.RateLimitError(message=msg, llm_provider="gemini", model="gemini/test-flash")
    except TypeError:
        return Exception("429 " + msg)


def test_json_in_fence_and_trailing_comma():
    from backend.agents.common.llm import extract_json
    assert extract_json('好的，以下是結果：\n```json\n{"a": [1, 2,], "b": "x",}\n```\n希望有幫助') == {"a": [1, 2], "b": "x"}
    assert extract_json('```\n{"pages": []}\n```') == {"pages": []}


def test_truncated_json_retries_once_with_concise_prompt(monkeypatch):
    from backend.agents.common import llm
    full = '{"pages": [{"name": "首頁"}, {"name": "找書"}]}'
    calls = _real_mode(monkeypatch, llm, [_resp('```json\n{"pages": [{"name": "首頁"}, {"na', "length"), _resp(f"```json\n{full}\n```")])
    st = {"project_id": "trunc"}
    out = llm.complete_json([{"role": "user", "content": "design"}], tier="default", state=st, max_tokens=8000)
    assert out == {"pages": [{"name": "首頁"}, {"name": "找書"}]}
    assert len(calls) == 2 and calls[1]["max_tokens"] == 12000
    assert "被截斷" in calls[1]["messages"][-1]["content"]
    assert calls[0]["response_format"] == {"type": "json_object"}          # Gemini uses JSON mode


def test_rate_limit_backoff_then_success_with_progress(monkeypatch):
    from backend.agents.common import llm
    _real_mode(monkeypatch, llm, [_rate_error('RESOURCE_EXHAUSTED "retryDelay": "7s"'), _resp("ok")])
    seen = []
    st = {"project_id": "rl"}
    with llm.progress_handler("rl", seen.append):
        assert llm.complete([{"role": "user", "content": "hi"}], state=st) == "ok"
    assert st["llm_usage"][-1]["retries"] == 1 and st["llm_usage"][-1]["ok"]
    assert any("模型限速" in m and "8 秒" in m for m in seen), seen        # honours retryDelay 7s (+ jitter)


def test_daily_quota_is_its_own_error_kind(monkeypatch):
    import pytest as _pytest
    from backend.agents.common import llm
    monkeypatch.setenv("LLM_FALLBACK_DEFAULT", "none")      # no backup to move on to (moving on: test_fallback.py)
    _real_mode(monkeypatch, llm, [_rate_error("Quota exceeded for metric: GenerateRequestsPerDayPerProjectPerModel-FreeTier")])
    st = {"project_id": "q"}
    with _pytest.raises(llm.QuotaExceeded) as ei:
        llm.complete([{"role": "user", "content": "hi"}], state=st)
    assert ei.value.error_kind == "quota" and st["llm_usage"][-1]["error_kind"] == "quota"


def test_rate_limited_after_max_retries(monkeypatch):
    import pytest as _pytest
    from backend.agents.common import llm
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    _real_mode(monkeypatch, llm, [_rate_error("429 per minute")] * 3)
    with _pytest.raises(llm.RateLimited):
        llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "r"})


def test_provider_selection(monkeypatch):
    import pytest as _pytest
    from backend.agents.common import llm
    for k in ("ANTHROPIC_API_KEY", "LLM_PROVIDER", "LLM_MODEL_CHEAP", "LLM_MODEL_DEFAULT", "LLM_MODEL_VISION"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert llm.provider() == "gemini" and llm.has_api_key()
    monkeypatch.delenv("LLM_MOCK", raising=False)
    with _pytest.raises(llm.LLMError):                                    # Gemini names not confirmed yet: must be set explicitly
        llm.model_for("default")
    monkeypatch.setenv("LLM_MODEL_DEFAULT", "gemini/flash-x")
    assert llm.model_for("vision") == "gemini/flash-x"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "y")
    monkeypatch.delenv("LLM_MODEL_DEFAULT")
    assert llm.provider() == "anthropic" and llm.model_for("default").startswith("anthropic/")


def test_guard_blocks_real_calls_under_pytest(monkeypatch):
    import pytest as _pytest
    from backend.agents.common import llm
    monkeypatch.delenv("LLM_MOCK", raising=False)
    monkeypatch.setenv("LLM_MODEL_DEFAULT", "gemini/x")
    monkeypatch.setattr(llm.litellm, "completion", llm._ORIGINAL_COMPLETION)
    with _pytest.raises(llm.LLMError, match="pytest"):
        llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "g"})


def test_mock_mode_never_waits_on_rpm(monkeypatch):
    from backend.agents.common import llm
    monkeypatch.setenv("LLM_RPM", "1")
    monkeypatch.setattr(llm.time, "sleep", lambda s: (_ for _ in ()).throw(AssertionError("slept in mock")))
    for _ in range(3):
        llm.complete([{"role": "user", "content": "hi"}], state={"project_id": "m"}, mock_response="x")


def test_is_configured(monkeypatch):
    from backend.agents.common import llm
    assert llm.is_configured()                                            # LLM_MOCK
    monkeypatch.delenv("LLM_MOCK", raising=False)
    for k in ("ANTHROPIC_API_KEY", "LLM_PROVIDER", "LLM_MODEL_CHEAP", "LLM_MODEL_DEFAULT"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "x")
    assert not llm.is_configured()                                        # key present but no model names
    monkeypatch.setenv("LLM_MODEL_CHEAP", "gemini/a")
    monkeypatch.setenv("LLM_MODEL_DEFAULT", "gemini/b")
    assert llm.is_configured()
    monkeypatch.delenv("GEMINI_API_KEY")
    assert not llm.is_configured()


_BAD: dict = {}


def test_pm_escalates_to_strong_when_cheap_brief_fails_quality(monkeypatch):
    from backend.agents.pm import agent as pm_agent, mock as pm_mock
    import json as _json
    bad = _json.loads(_json.dumps(pm_mock.BRIEF))
    for ac in bad["acceptance_criteria"]:
        ac["description"] = "畫面要好看、操作流暢"                                # vague → validate_brief issues
    tiers, notes = [], []

    def fake_cj(msgs, model_cls=None, *, tier, tag="", mock_response=None, **kw):
        tiers.append((tier, tag))
        return model_cls.model_validate(bad if tier == "cheap" else pm_mock.BRIEF)
    _BAD["v"] = bad
    monkeypatch.setattr(pm_agent, "complete_json", fake_cj)
    monkeypatch.setattr(pm_agent, "notify", lambda pid, agent, msg: notes.append(msg))
    monkeypatch.setattr(pm_agent, "PM_TIER", "cheap")
    monkeypatch.setattr(pm_agent, "can_use", lambda tier: True)
    st = {"project_id": "esc", "idea": "x", "pm": {"round": 4}}
    pm_agent.run(st)
    assert tiers == [("cheap", ""), ("cheap", ""), ("strong", "escalated_from=cheap")]   # 1st repair on lite, 2nd on strong
    assert st["pm"]["escalations"] == 1 and notes == ["正在補強需求摘要"] and st["pm"]["brief_issues"] == []


def test_pm_no_escalation_when_cheap_brief_ok(monkeypatch):
    from backend.agents.pm import agent as pm_agent, mock as pm_mock
    tiers = []

    def fake_cj(msgs, model_cls=None, *, tier, tag="", mock_response=None, **kw):
        tiers.append(tier)
        return model_cls.model_validate(pm_mock.BRIEF) if model_cls else {"ready": True}
    monkeypatch.setattr(pm_agent, "complete_json", fake_cj)
    monkeypatch.setattr(pm_agent, "PM_TIER", "cheap")
    st = {"project_id": "ok", "idea": "x", "pm": {"round": 1}}
    pm_agent.run(st)
    assert tiers == ["cheap", "cheap"] and "escalations" not in st["pm"]


def test_extract_by_segment_ids_is_verbatim(monkeypatch):
    from backend.agents.research import agent as ra
    from backend.agents.research.sources.base import Document
    from shared.schemas import IdeaBrief
    from backend.agents.pm import mock as pm_mock
    text = "期末才發現原文書要三千多。學長的舊版本又對不上頁碼！\n想在系上找人換書，但公告欄的資訊都過期了。"
    segs = ra.segments(text)
    assert all(s in text for s in segs) and len(segs) == 3
    doc = Document(url="https://www.ptt.cc/x", title="t", text=text, platform="PTT", source_type="爬蟲")
    captured = {}

    def fake_cj(msgs, *a, **kw):
        captured["body"] = msgs[-1]["content"]
        return {"items": [{"seg": "0.0-0.1", "complaint": "原文書貴又版本不合"}, {"seg": "0.2", "complaint": "換書資訊過期"},
                          {"seg": "0.9", "complaint": "幻覺"}, {"seg": "0.0-0.2x", "complaint": "壞格式"}]}
    monkeypatch.setattr(ra, "complete_json", fake_cj)
    ctx = ra._Ctx({"project_id": "seg"}, None)
    kept = ra.extract_complaints([doc], IdeaBrief.model_validate(pm_mock.BRIEF), ctx)
    assert "[0.2] 想在系上找人換書" in captured["body"]
    assert [k["quote"] for k in kept] == [segs[0] + segs[1], segs[2]]
    assert all(k["quote"] in text for k in kept)
    assert ctx.rs["stats"]["complaints_dropped_unverified"] == 2


def test_pm_keeps_lite_brief_with_warning_when_no_strong_quota(monkeypatch):
    from backend.agents.pm import agent as pm_agent, mock as pm_mock
    import json as _json
    bad = _json.loads(_json.dumps(pm_mock.BRIEF))
    for ac in bad["acceptance_criteria"]:
        ac["description"] = "畫面要好看、操作流暢"
    tiers, notes = [], []

    def fake_cj(msgs, model_cls=None, *, tier, tag="", mock_response=None, **kw):
        tiers.append(tier)
        return model_cls.model_validate(bad)
    monkeypatch.setattr(pm_agent, "complete_json", fake_cj)
    monkeypatch.setattr(pm_agent, "notify", lambda pid, agent, msg: notes.append(msg))
    monkeypatch.setattr(pm_agent, "PM_TIER", "cheap")
    monkeypatch.setattr(pm_agent, "can_use", lambda tier: False)
    st = {"project_id": "nq", "idea": "x", "pm": {"round": 4}}
    pm_agent.run(st)
    assert tiers == ["cheap", "cheap"] and st["idea_brief"] and st["pm"]["brief_issues"]
    assert "額度已用完" in st["pm"]["quality_warning"] and "額度已用完" in notes[0]


def _two_tiers(monkeypatch):
    monkeypatch.setenv("LLM_MODEL_DEFAULT", "gemini/lite")
    monkeypatch.setenv("LLM_MODEL_STRONG", "gemini/strong")


def test_escalation_rule_second_rewrite_goes_strong(monkeypatch):
    from backend.agents.common import llm
    from pydantic import BaseModel

    class M(BaseModel):
        n: int
    calls = _real_mode(monkeypatch, llm, [_resp('{"n": "x"}'), _resp('{"n": "y"}'), _resp('{"n": 3}')])
    _two_tiers(monkeypatch)
    st = {"project_id": "esc2"}
    assert llm.complete_json([{"role": "user", "content": "q"}], M, retries=1, tier="default", state=st).n == 3
    assert [c["model"] for c in calls] == ["gemini/lite", "gemini/lite", "gemini/strong"]
    assert [u["tag"] for u in st["llm_usage"]] == ["", "", "escalated_from=default"]


def test_truncation_retry_stays_on_lite(monkeypatch):
    from backend.agents.common import llm
    calls = _real_mode(monkeypatch, llm, [_resp('{"a": [1, 2', "length"), _resp('{"a": [1, 2]}')])
    _two_tiers(monkeypatch)
    assert llm.complete_json([{"role": "user", "content": "q"}], tier="default", state={"project_id": "t"}) == {"a": [1, 2]}
    assert [c["model"] for c in calls] == ["gemini/lite", "gemini/lite"]


def test_no_strong_quota_fails_without_strong_call(monkeypatch):
    import pytest as _pytest
    from backend.agents.common import llm
    calls = _real_mode(monkeypatch, llm, [_resp("not json"), _resp("still not")])
    _two_tiers(monkeypatch)
    monkeypatch.setenv("LLM_RPD_STRONG", "1")
    llm.quota.record("gemini/strong", 1)                                   # strong already used up today
    notes = []
    with llm.progress_handler("nsq", notes.append), _pytest.raises(llm.LLMError):
        llm.complete_json([{"role": "user", "content": "q"}], tier="default", state={"project_id": "nsq"})
    assert [c["model"] for c in calls] == ["gemini/lite", "gemini/lite"] and any("額度已用完" in n for n in notes)


def test_quota_ledger_rpd_reserve_and_shared_counting(monkeypatch, tmp_path):
    import pytest as _pytest
    from backend.agents.common import quota
    monkeypatch.setenv("LLM_QUOTA_DB", str(tmp_path / "q.db"))
    monkeypatch.delenv("LLM_USE_RESERVE", raising=False)
    m = "gemini/gemini-3.8-flash"                                          # built-in: rpm 4, rpd 20, reserve 5
    assert quota.limits(m) == {"rpm": 4, "rpd": 20, "reserve": 5}
    monkeypatch.setenv("LLM_RPM_GEMINI_3_8_FLASH", "0")                    # env override: no RPM wait in this test
    quota.record(m, 14)
    quota.acquire(m)                                                       # 15th: last general-use slot
    assert quota.remaining(m) == 0 and quota.remaining(m, include_reserve=True) == 5
    with _pytest.raises(quota.QuotaUnavailable, match="per day"):
        quota.acquire(m)
    monkeypatch.setenv("LLM_USE_RESERVE", "1")
    quota.acquire(m)                                                       # the Demo can use the reserve
    st = quota.status([m])["models"][m]
    assert st["used_today"] == 16 and st["remaining"] == 4 and st["remaining_general"] == 0


def test_quota_rpm_waits_across_connections(monkeypatch, tmp_path):
    from backend.agents.common import quota
    monkeypatch.setenv("LLM_QUOTA_DB", str(tmp_path / "q.db"))
    monkeypatch.setenv("LLM_RPM_X", "2")
    clock = [1_000_000.0]
    monkeypatch.setattr(quota.time, "time", lambda: clock[0])
    slept, notes = [], []

    def fake_sleep(s):
        slept.append(s)
        clock[0] += s
    assert quota.acquire("p/x", sleep=fake_sleep) == 0 and quota.acquire("p/x", sleep=fake_sleep) == 0
    w = quota.acquire("p/x", sleep=fake_sleep, on_wait=notes.append)
    assert 59 < w < 61 and notes and "每分鐘最多 2 次" in notes[0]


def test_quota_reset_is_pacific_midnight(monkeypatch):
    from backend.agents.common import quota
    from datetime import datetime, timezone
    monkeypatch.delenv("LLM_QUOTA_RESET_TZ", raising=False)
    t = datetime(2026, 12, 13, 8, 30, tzinfo=timezone.utc).timestamp()     # Taiwan 16:30 = Pacific 00:30
    assert quota.day_key(t) == "2026-12-13"
    assert quota.day_key(t - 3600) == "2026-12-12"                         # Taiwan 15:30 is still the previous day
    assert quota.reset_at(t).astimezone(timezone.utc) == datetime(2026, 12, 14, 8, 0, tzinfo=timezone.utc)


def test_failed_targets_only_counts_routed_pages(tmp_path):
    from backend.agents.research.acceptance import failed_targets
    gen = tmp_path / "src" / "generated"
    (gen / "pages").mkdir(parents=True)
    (gen / "App.jsx").write_text('<Route path="/" element={<Page1 />} />\nconst nav=[{"label":"找書"}]', "utf-8")
    (gen / "pages" / "Page1.jsx").write_text('<div data-testid="browse-card_grid-1">', "utf-8")
    (gen / "pages" / "Page3.jsx").write_text('<h1>刊登書籍</h1>', "utf-8")              # not mounted on a Route
    plan = {"steps": [{"action": "click", "selector": "text=刊登書籍"}, {"action": "click", "selector": "[data-testid=browse-card_grid-1] a"}]}
    run = {"steps": [{"index": 0, "action": "click", "ok": False}, {"index": 1, "action": "click", "ok": False}]}
    out = failed_targets(plan, run, {"source_path": str(tmp_path)})
    assert "不存在" in out[0] and "「存在」" in out[1]


def test_quality_requires_8_acs_and_concrete_strings():
    import json as _json
    from shared.schemas import IdeaBrief
    from backend.agents.pm import mock as pm_mock
    from backend.agents.pm.quality import validate_brief
    assert validate_brief(IdeaBrief.model_validate(pm_mock.BRIEF)) == []
    b = _json.loads(_json.dumps(pm_mock.BRIEF))
    for a in b["acceptance_criteria"]:
        if a["maps_to_feature"] == pm_mock.F_POST:
            a["description"] = "在刊登頁填好資料後送出，畫面出現成功提示並回到列表"
    b["acceptance_criteria"] = b["acceptance_criteria"][:7] if False else b["acceptance_criteria"]
    issues = validate_brief(IdeaBrief.model_validate(b))
    assert any("concrete test string" in i and pm_mock.F_POST in i for i in issues)
    b["acceptance_criteria"] = [a for a in b["acceptance_criteria"] if a["type"] == "functional" or a["id"] != "AC-8"]
    assert any("8-15" in i for i in validate_brief(IdeaBrief.model_validate(b)))


def _unavail_error():
    from backend.agents.common import llm
    try:
        return llm.litellm.ServiceUnavailableError(message='{"code": 503, "message": "The model is overloaded. high demand", "status": "UNAVAILABLE"}',
                                                    llm_provider="gemini", model="gemini/test-flash")
    except TypeError:
        return Exception("503 UNAVAILABLE high demand")


def test_503_retried_like_429_and_counted_in_ledger(monkeypatch):
    from backend.agents.common import llm
    _real_mode(monkeypatch, llm, [_unavail_error(), _unavail_error(), _resp("ok")])
    seen = []
    st = {"project_id": "u"}
    with llm.progress_handler("u", seen.append):
        assert llm.complete([{"role": "user", "content": "hi"}], state=st) == "ok"
    assert st["llm_usage"][-1]["retries"] == 2
    assert sum("負載過高" in m for m in seen) == 2
    assert llm.quota.status(["gemini/test-flash"])["models"]["gemini/test-flash"]["used_today"] == 3   # every attempt counted


def test_503_exhausted_gives_unavailable_kind(monkeypatch):
    import pytest as _pytest
    from backend.agents.common import llm
    monkeypatch.setenv("LLM_MAX_RETRIES", "2")
    monkeypatch.setenv("LLM_FALLBACK_DEFAULT", "none")      # no backups: the old long-retry path (backups: test_fallback.py)
    _real_mode(monkeypatch, llm, [_unavail_error()] * 3)
    st = {"project_id": "u2"}
    with _pytest.raises(llm.ModelUnavailable) as ei:
        llm.complete([{"role": "user", "content": "hi"}], state=st)
    assert ei.value.error_kind == "unavailable" and st["llm_usage"][-1]["error_kind"] == "unavailable"


def test_program_pass_requires_quoted_strings_covered():
    from types import SimpleNamespace as NS
    from backend.agents.research.acceptance import uncovered_strings
    c = NS(description="找書頁搜尋結果上方顯示「共 N 筆」；在搜尋框輸入「微積分」後，顯示「共 1 筆」")
    weak = {"steps": [{"action": "fill", "selector": "input", "value": "微積分"}, {"action": "assert_text", "value": "微積分"}]}
    strong = {"steps": [{"action": "fill", "selector": "input", "value": "微積分"}, {"action": "assert_text", "value": "共 1 筆"}]}
    assert uncovered_strings(c, weak) == ["共 1 筆"]                      # 「共 N 筆」 is a template, skipped
    assert uncovered_strings(c, strong) == []


def test_quality_rejects_colour_codes_and_fonts_in_visual_acs():
    import json as _json
    from shared.schemas import IdeaBrief
    from backend.agents.pm import mock as pm_mock
    from backend.agents.pm.quality import validate_brief
    for bad_text in ("整體背景色為米白色（#F9F6F0），主按鈕為墨綠色（#2C4A3E）且文字為白色",
                     "所有頁面標題字型為 Noto Sans TC，內文字體為思源黑體"):
        b = _json.loads(_json.dumps(pm_mock.BRIEF))
        v = next(a for a in b["acceptance_criteria"] if a["type"] == "visual")
        v["description"] = bad_text
        issues = validate_brief(IdeaBrief.model_validate(b))
        assert any(v["id"] in i and "colour code or font" in i for i in issues), issues
    b = _json.loads(_json.dumps(pm_mock.BRIEF))
    next(a for a in b["acceptance_criteria"] if a["type"] == "visual")["description"] = "每一頁主要按鈕顏色和導覽列一致，按鈕文字清晰可見於按鈕上"
    assert not [i for i in validate_brief(IdeaBrief.model_validate(b)) if "colour code" in i]


# ------------------------------------------------------------------ acceptance: false-pass guards (prj_fda46e421d v6)
_VOICE_AC = "在語音輸入頁點擊麥克風按鈕並說出「降血壓藥和維他命C」後，輸入框顯示文字「降血壓藥和維他命C」"


def test_self_fulfilling_fill_is_flagged_but_user_typing_is_not():
    from types import SimpleNamespace as NS
    from backend.agents.research.acceptance import self_fulfilling_fills
    voice = NS(type="functional", description=_VOICE_AC)
    steps = [{"action": "click", "selector": "text=麥克風"}, {"action": "fill", "selector": "role=textbox", "value": "降血壓藥和維他命C"},
             {"action": "assert_text", "value": "降血壓藥和維他命C"}]
    assert self_fulfilling_fills(voice, steps) == [1]
    echo = NS(type="functional", description="在衝突查詢頁輸入「斯斯」與「B群」並按「開始查詢」後，畫面上出現「可能產生輕微交互作用」警示文字")
    assert self_fulfilling_fills(echo, [{"action": "fill", "value": "斯斯"}, {"action": "fill", "value": "可能產生輕微交互作用"}]) == [1]
    chat = NS(type="functional", description="在聊天室輸入框輸入「請問 250 元可以面交嗎？」後按送出，聊天紀錄出現「請問 250 元可以面交嗎？」")
    assert self_fulfilling_fills(chat, [{"action": "fill", "value": "請問 250 元可以面交嗎？"}]) == []
    search = NS(type="functional", description="在找書頁搜尋框輸入「微積分」後，列表出現「微積分（第八版）」")
    assert self_fulfilling_fills(search, [{"action": "fill", "value": "微積分"}]) == []


def _sig_tool(change_on_click: bool, late: bool = False):
    """Fake tool with url / visible_text / dom_hash / inputs; a click changes the DOM (immediately or only at the last step)."""
    def tool(url, steps, out_dir, viewport=(1280, 800)):
        all_steps = steps if steps and steps[0].get("action") == "goto" else [{"action": "goto", "value": ""}] + steps
        out, changed = [], False
        for i, st in enumerate(all_steps):
            if st["action"] == "click" and change_on_click and not late:
                changed = True
            if late and change_on_click and i == len(all_steps) - 1:
                changed = True
            ok = st["action"] != "assert_value" or changed
            out.append({"index": i, "action": st["action"], "ok": ok, "error": None if ok else "value mismatch",
                        "screenshot": f"{out_dir}/s{i}.png", "url": "http://x/#/voice-input",
                        "visible_text": "語音輸入 點擊開始語音輸入", "dom_hash": "2:b" if changed else "1:a",
                        "inputs": [{"testid": "voice-form-2", "value": "降血壓藥和維他命C" if changed else "",
                                    "placeholder": "例：降血壓藥和維他命C"}], "note": st.get("note")})
        return {"ok": all(s["ok"] for s in out), "steps": out, "console_errors": []}
    return tool


def _voice_state():
    import json
    brief = json.loads(json.dumps(BRIEF))
    brief["acceptance_criteria"] = [{"id": "AC-1", "type": "functional", "maps_to_feature": brief["must_have"][0], "description": _VOICE_AC},
                                    {"id": "AC-2", "type": "visual", "maps_to_feature": None,
                                     "description": "語音輸入頁的麥克風按鈕尺寸大於其他操作按鈕，且置於畫面顯眼位置"}]
    return {"project_id": "t-voice", "idea_brief": brief, "round": 0, "options": {}, "acceptance_first_run": False,
            "poc_build": {"version": 1, "preview_url": "http://x/", "source_path": "/nonexistent"}}


def _voice_plans(monkeypatch):
    from backend.agents.research import acceptance
    plans = {"AC-1": {"criterion_id": "AC-1", "deterministic": True, "steps": [
                {"action": "goto", "value": "#/voice-input"}, {"action": "click", "selector": "testid=voice-input-button-3"},
                {"action": "fill", "selector": "role=textbox[name=藥單]", "value": "降血壓藥和維他命C"},       # self-fulfilling → removed
                {"action": "assert_value", "selector": "role=textbox[name=藥單]", "value": "降血壓藥和維他命C"}]},
             "AC-2": {"criterion_id": "AC-2", "deterministic": False, "checks": ["V4"], "steps": [
                {"action": "goto", "value": "#/voice-input"}, {"action": "assert_visible", "selector": "testid=voice-input-button-3"},
                {"action": "click", "selector": "testid=voice-input-button-3", "expect_change": True}]}}
    monkeypatch.setattr(acceptance, "plan_steps", lambda brief, spec, build, state, **kw: plans)
    return acceptance


def test_dead_microphone_button_fails_both_functional_and_visual(monkeypatch):
    acc = _voice_plans(monkeypatch)
    st = acc.run(_voice_state(), None, _sig_tool(change_on_click=False))
    got = {r["criterion_id"]: r for r in st["acceptance_report"]["results"]}
    assert (got["AC-1"]["status"], got["AC-1"]["owner"]) == ("fail", "dev") and "沒有變化" in got["AC-1"]["note"]
    assert (got["AC-2"]["status"], got["AC-2"]["owner"]) == ("fail", "dev")             # looks right, but a fake button
    assert st["acceptance"]["judged_by"] == {"AC-1": "program", "AC-2": "program"}


def test_working_simulated_voice_passes_and_late_change_is_not_dead(monkeypatch):
    acc = _voice_plans(monkeypatch)
    for late in (False, True):                                                       # late: value appears only after a delay
        st = acc.run(_voice_state(), None, _sig_tool(change_on_click=True, late=late))
        got = {r["criterion_id"]: r for r in st["acceptance_report"]["results"]}
        assert got["AC-1"]["status"] != "fail", (late, got["AC-1"])
        assert not st["acceptance"]["dead_clicks"]["AC-1"]


def test_focus_click_on_input_is_never_a_trigger():
    from types import SimpleNamespace as NS
    from backend.agents.research.acceptance import trigger_clicks
    c = NS(type="functional", description="在找書頁點擊搜尋框輸入「微積分」後，列表出現「微積分（第八版）」")
    steps = [{"action": "click", "selector": "role=textbox[name=搜尋]"}, {"action": "fill", "selector": "role=textbox[name=搜尋]", "value": "微積分"},
             {"action": "assert_text", "value": "微積分（第八版）"}]
    assert trigger_clicks(c, steps) == []
    assert trigger_clicks(c, [{"action": "click", "selector": "testid=voice-input-button-3"}, {"action": "assert_text", "value": "x"}]) == [0]


def test_judge_sees_value_not_placeholder():
    from backend.agents.research.acceptance import _inputs_txt
    txt = _inputs_txt({"steps": [{"inputs": [{"testid": "voice-form-2", "value": "", "placeholder": "例：降血壓藥和維他命C"}]}]})
    assert 'value=""' in txt and "placeholder" in txt
    assert "不可當成內容" in _inputs_txt({"steps": [{}]})


def test_preexisting_result_blocks_program_pass_and_auto_click():
    from types import SimpleNamespace as NS
    from backend.agents.research.acceptance import preexisting_results, auto_click
    c = NS(type="functional", description="在衝突查詢頁輸入「斯斯」與「B群」並按「開始查詢」後，畫面上出現「可能產生輕微交互作用」警示文字")
    steps = [{"action": "goto", "value": "#/conflicts"}, {"action": "fill", "value": "斯斯"}, {"action": "click", "selector": "text=開始查詢"},
             {"action": "assert_text", "value": "可能產生輕微交互作用"}]
    res = {"steps": [{"visible_text": "查詢結果歷史 可能產生輕微交互作用"}, {}, {}, {}]}
    assert preexisting_results(c, steps, res) == ["可能產生輕微交互作用"]
    res["steps"][0]["visible_text"] = "查詢結果歷史 請輸入藥品"
    assert preexisting_results(c, steps, res) == []
    v = NS(type="visual", description="語音輸入頁的麥克風按鈕尺寸大於其他操作按鈕，且置於畫面顯眼位置")
    out = auto_click(v, [{"action": "goto", "value": "#/voice-input"}, {"action": "assert_visible", "selector": "testid=voice-input-button-3"}])
    assert out[-2]["selector"] == "testid=voice-input-button-3" and out[-2]["expect_change"] and out[-1]["value"] == "7000"
    hero = NS(type="visual", description="首頁有標語與「開始找書」按鈕，下方以卡片呈現書籍")
    assert auto_click(hero, [{"action": "assert_visible", "selector": "testid=home-hero-1"}])[-2]["selector"] == 'text="開始找書"'
    assert auto_click(hero, [{"action": "click", "selector": "text=開始找書"}]) is None            # plan already clicks


# ------------------------------------------------------------------ #0: simulated capabilities / literal feedback / triage
def test_brief_flags_simulated_capabilities_up_front(monkeypatch):
    from backend.agents.pm import agent as pm_agent, mock as pm_mock
    monkeypatch.setattr(pm_agent, "complete_json", lambda msgs, model_cls=None, **kw: model_cls.model_validate(pm_mock.BRIEF))
    st = {"project_id": "sim", "idea": "我想要用語音輸入藥單，或是健保卡紀錄，提醒吃藥，查藥物和保健食品衝突", "pm": {"round": 4}}
    pm_agent.run(st)
    cons = [c for c in st["idea_brief"]["constraints"] if c.startswith("POC 以模擬方式呈現：")]
    assert any("語音輸入" in c and "模擬" in c for c in cons) and any("推播通知" in c for c in cons) and any("健保卡" in c for c in cons)
    assert "模擬方式呈現" in st["messages"][-1]["content"]
    pm_agent.run({**st, "pm": {**st["pm"], "feedback": "改一下"}, "user_feedback": "改一下"})        # revise: no duplicate lines
    assert len([c for c in st["idea_brief"]["constraints"] if "語音輸入：" in c]) == 1


def test_mvp_feedback_is_literal_no_inflated_features(monkeypatch):
    from backend.agents.pm import mvp
    base = [{"id": "mvp-1", "title": "語音輸入藥單", "description": "", "recommended": True, "recommend_reason": "必做"},
            {"id": "mvp-2", "title": "用藥提醒", "description": "", "recommended": True, "recommend_reason": "必做"},
            {"id": "mvp-3", "title": "匯出紀錄", "description": "", "recommended": False, "recommend_reason": None}]
    fb = "沒有語音對話功能，語音輸入頁沒有麥克風的按鈕"
    llm_out = {"candidates": [{"id": "mvp-new-1", "title": "雙向即時語音對話", "quote": "雙向即時語音對話", "recommended": True},  # not verbatim → dropped
                              {"id": "mvp-new-2", "title": "語音對話", "quote": "沒有語音對話功能", "recommended": True},
                              *base], "reply": "ok"}
    monkeypatch.setattr(mvp, "complete_json", lambda *a, **k: llm_out)
    st = mvp.run({"project_id": "m", "mvp_candidates": base, "user_feedback": fb})
    titles = [c["title"] for c in st["mvp_candidates"]]
    assert "雙向即時語音對話" not in titles and "「沒有語音對話功能」" in titles
    assert titles.index("「沒有語音對話功能」") > titles.index("用藥提醒")                  # never above the must items


def test_mvp_uses_triage_new_features_verbatim_without_llm(monkeypatch):
    from backend.agents.pm import mvp
    monkeypatch.setattr(mvp, "complete_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no LLM call expected")))
    base = [{"id": "mvp-1", "title": "刊登書籍", "description": "", "recommended": True, "recommend_reason": "必做"}]
    st = mvp.run({"project_id": "m2", "mvp_candidates": base, "user_feedback": "希望可以直接用信用卡付款買書",
                  "feedback_triage": {"kind": "new_feature", "items": [{"kind": "new_feature", "quote": "希望可以直接用信用卡付款買書",
                                                                        "summary": "付款不在目前範圍"}]}})
    assert [c["title"] for c in st["mvp_candidates"]] == ["刊登書籍", "「希望可以直接用信用卡付款買書」"]
    assert "要放在" not in st["mvp_candidates"][1]["description"]                     # no place named
    st = mvp.run({"project_id": "m3", "mvp_candidates": base, "user_feedback": "首頁要像 ChatGPT 用語音對話",
                  "design_spec": {"pages": [{"name": "首頁", "route": "/"}, {"name": "提醒", "route": "/remind"}]},
                  "feedback_triage": {"kind": "new_feature", "items": [{"kind": "new_feature", "quote": "首頁要像 ChatGPT 用語音對話",
                                                                        "summary": "s", "at": ["/"]}]}})
    assert st["mvp_candidates"][1]["description"].endswith("｜要放在：首頁（/）")             # UIUX reads it in selected_mvp


def _triage_state(fb):
    return {"project_id": "tri", "user_feedback": fb, "selected_mvp": [{"id": "mvp-1", "title": "語音輸入藥單與健保卡紀錄"},
                                                                      {"id": "mvp-2", "title": "用藥時間提醒通知"}],
            "design_spec": {"pages": [{"name": "語音輸入", "route": "/voice-input", "components": [{"type": "button", "label": "點擊開始語音輸入"}]},
                                      {"name": "提醒設定", "route": "/reminders", "components": [{"type": "form"}]}]}}


def test_triage_mock_and_contract_shape():
    from backend.agents.pm import triage
    from backend.app import contracts
    st = triage.run(_triage_state("語音輸入頁沒有麥克風的按鈕，沒辦法直接用講的輸入文字"))
    t = st["feedback_triage"]
    assert t["kind"] == "fix" and "uiux" in t["targets"] and t["items"][0]["maps_to"] == "/voice-input"
    assert all(i["quote"] in st["user_feedback"] for i in t["items"])
    contracts.validate("pm_triage", "triage", st, [], 0)                                  # raises ContractError when invalid


def test_triage_repairs_quotes_and_unmappable_fix(monkeypatch):
    from backend.agents.pm import triage
    raw = {"items": [{"kind": "fix", "targets": [], "quote": "麥克風按鈕沒反應（改寫過）", "maps_to": "語音輸入", "summary": "缺按鈕"},
                     {"kind": "fix", "targets": ["dev"], "quote": "希望可以匯出 PDF", "maps_to": "/nowhere", "summary": "x"}], "summary": "s"}
    monkeypatch.setattr(triage, "complete_json", lambda *a, **k: raw)
    fb = "語音輸入頁的麥克風按鈕沒反應，另外希望可以匯出 PDF"
    t = triage.run(_triage_state(fb))["feedback_triage"]
    a, b = t["items"]
    assert a["kind"] == "fix" and a["maps_to"] == "/voice-input" and a["targets"] == ["uiux", "dev"] and a["quote"] in fb
    assert b["kind"] == "new_feature" and b["maps_to"] is None                          # could not map → new feature
    assert t["kind"] == "fix" and t["targets"] == ["uiux", "dev"]


_T7_PAGES = [{"name": "首頁", "route": "/", "components": [{"type": "navbar"}, {"type": "hero"}, {"type": "button", "label": "進入AI語音對話提醒"}]},
             {"name": "吃藥提醒與AI語音對話", "route": "/remind", "components": [{"type": "navbar"}, {"type": "ai_result"}, {"type": "card_grid"}]},
             {"name": "打卡紀錄與家屬檢視", "route": "/logs", "components": [{"type": "list"}, {"type": "button"}]},
             {"name": "拍照辨識藥袋", "route": "/photo", "components": [{"type": "photo_capture"}]}]
_T7_NAV = [{"label": "首頁", "to": "/"}, {"label": "AI對話提醒", "to": "/remind"}, {"label": "打卡紀錄", "to": "/logs"},
           {"label": "拍照辨識", "to": "/photo"}]
_T7_ASK = "首頁的地方見面要像一般的open AI或是Cloud的界面只用語音輸入方式可以跟長輩對話"


def test_feedback_naming_a_page_is_checked_on_that_page():
    """test7: the user asked for voice AI chat ON 首頁; UIUX built it on a new /remind page → the trial card must say so."""
    from backend.agents.pm import placement as pl
    assert pl.named_pages(_T7_ASK, _T7_PAGES) == ["/"]
    assert pl.named_pages("打卡紀錄的地方要能匯出", _T7_PAGES, _T7_NAV) == ["/logs"]               # navbar label as the place
    assert pl.named_pages("新增藥品時可以拍照", _T7_PAGES, _T7_NAV) == []                         # no place named
    why = pl.placement_gap({"quote": _T7_ASK, "at": None}, _T7_PAGES)                             # old record: at from the quote
    assert why and "「首頁」" in why and "用語音和 AI 對話" in why and "/remind" in why
    placed = [dict(_T7_PAGES[0], components=_T7_PAGES[0]["components"] + [{"type": "ai_result"}])] + _T7_PAGES[1:]
    assert pl.placement_gap({"quote": _T7_ASK, "at": ["/"]}, placed) is None                     # ai_result also listens/speaks
    # the place words are not part of the request: 「打卡紀錄」 is where, not a wanted 打卡 button; 「拍照辨識」 used as a feature stays
    assert "匯出" in (pl.placement_gap({"quote": "打卡紀錄的地方要能匯出"}, _T7_PAGES, _T7_NAV) or "")
    assert "拍照" in (pl.placement_gap({"quote": "在首頁就能拍照辨識藥袋"}, _T7_PAGES, _T7_NAV) or "")
    for nothing in ({"quote": "首頁的字太小"}, {"quote": "輸出的文字可以用AI的聯發科語音唸出文字"}, {"quote": _T7_ASK, "at": []}, {}):
        assert pl.placement_gap(nothing, _T7_PAGES) is None                                      # cosmetic / no place / not checkable
    assert pl.placement_gap({"quote": _T7_ASK, "at": ["/gone"]}, _T7_PAGES).count("已經不在設計規格裡") == 1
    assert pl.placement_gap({"quote": 5, "at": "x"}, None) is None                               # never raises


def test_trial_card_lists_a_request_not_built_where_asked_and_not_as_usable():
    """The architect's trial_notes calls pm.placement: test7's request is unmet, and its quoted feature is not 「可以試用」."""
    from backend.app import trial_notes
    log = [{"n": 1, "quote": _T7_ASK, "kind": "new_feature", "targets": [], "summary": "s", "deferred": [], "closed": True,
            "items": [{"kind": "new_feature", "targets": [], "quote": _T7_ASK, "maps_to": None, "summary": "x"}],
            "steps": [{"agent": "uiux", "what": "新增頁面：吃藥提醒與AI語音對話", "changed": True}]}]
    poc = {"project_id": "p", "version": 3, "known_limitations": [],
           "features_implemented": ["「首頁的地方見面要像一般的open AI或是Cl…」", "顯示大字介面的吃藥時間與藥名提醒"]}
    n = trial_notes.build("p", poc, None, {"pages": _T7_PAGES}, None, None, log)
    unmet = [i for i in n["not_implemented"] if i["source"] == "unmet_request"]
    assert len(unmet) == 1 and "「首頁」" in unmet[0]["detail"] and "/remind" in unmet[0]["detail"]
    assert [i["name"] for i in n["usable"]] == ["顯示大字介面的吃藥時間與藥名提醒"]


def test_core_ai_chat_criteria_say_home_page():
    """UIUX 12/20: an idea whose core is talking with AI gets the conversation on "/" (named after the feature) → ACs say 在首頁."""
    from backend.agents.pm.placement import core_chat_on_home
    acs = [{"id": "AC-1", "description": "在AI陪伴對話頁點擊麥克風按鈕後，出現 AI 回覆"},
           {"id": "AC-2", "description": "在聊天頁輸入「你好」後，畫面出現回覆"},
           {"id": "AC-3", "description": "在提醒頁新增「降血壓藥」後，列表出現它"}]
    assert core_chat_on_home(["和 AI 陪伴聊天（用說的，AI 也用說的回）", "吃藥提醒"], acs) == ["AC-1", "AC-2"]
    assert [a["description"][:4] for a in acs] == ["在首頁點", "在首頁輸", "在提醒頁"]
    other = [{"id": "AC-1", "description": "在聊天頁輸入「你好」後"}]
    assert core_chat_on_home(["刊登二手書", "和 AI 聊天"], other) == [] and other[0]["description"].startswith("在聊天頁")  # core is not chat
    brief = IdeaBrief.model_validate(BRIEF)                                         # pydantic objects too (agent._finish)
    assert core_chat_on_home(brief.must_have, brief.acceptance_criteria) == []      # demo brief: core is not a conversation


def test_feedback_new_feature_criterion_is_checkable_and_names_the_place():
    """PM decision 5a: one AC per new feature picked from trial feedback (architect's graph._feedback_acs calls this)."""
    from backend.agents.pm.feedback_acs import criterion_for
    from backend.agents.research.coverage import ac_actions
    c = criterion_for({"quote": _T7_ASK, "at": ["/"]}, _T7_PAGES, _T7_NAV)
    assert c["type"] == "functional" and c["description"].startswith("在首頁") and "AI 的回覆" in c["description"]
    assert _T7_ASK not in c["description"] and {a["target"] for a in ac_actions(c["description"])} == {"麥克風", "你好"}
    speak = criterion_for({"quote": "輸出的文字可以用AI的聯發科語音唸出文字", "at": []}, _T7_PAGES)
    assert speak["type"] == "functional" and "念出來" in speak["description"] and speak["description"].startswith("在相關頁面")
    assert criterion_for({"quote": "打卡紀錄的地方要能匯出"}, _T7_PAGES, _T7_NAV)["description"].startswith("在「打卡紀錄與家屬檢視」頁按匯出")
    look = criterion_for({"quote": "首頁的字太小", "at": ["/"]}, _T7_PAGES)
    assert look["type"] == "visual" and "「" not in look["description"]             # no action component → UIUX checks the screen


def test_triage_items_record_the_named_place(monkeypatch):
    from backend.agents.pm import triage
    fb = _T7_ASK + "然後輸出的文字可以用AI的聯發科語音唸出文字"
    raw = {"items": [{"kind": "new_feature", "targets": [], "quote": _T7_ASK, "maps_to": None, "summary": "a"},
                     {"kind": "new_feature", "targets": [], "quote": "輸出的文字可以用AI的聯發科語音唸出文字", "maps_to": None, "summary": "b"}],
           "summary": "s"}
    monkeypatch.setattr(triage, "complete_json", lambda *a, **k: raw)
    st = {"project_id": "t7", "user_feedback": fb, "selected_mvp": [], "design_spec": {"pages": _T7_PAGES, "nav": _T7_NAV}}
    t = triage.run(st)["feedback_triage"]
    assert [i["at"] for i in t["items"]] == [["/"], []] and t["kind"] == "new_feature"           # new_feature items carry it too


def test_auto_click_finds_mic_in_design_spec_when_plan_only_screenshots():
    from types import SimpleNamespace as NS
    from backend.agents.research.acceptance import auto_click
    spec = {"pages": [{"name": "首頁", "route": "/", "components": [{"type": "navbar"}]},
                      {"name": "語音輸入", "route": "/voice-input", "components": [
                          {"type": "navbar"}, {"type": "section_title", "text": "x"}, {"type": "text", "text": "y"},
                          {"type": "button", "label": "🎙️ 點擊開始語音輸入", "to": "/voice-input"}]}]}
    v = NS(type="visual", description="語音輸入頁的麥克風按鈕尺寸大於其他操作按鈕，且置於畫面顯眼位置")
    out = auto_click(v, [{"action": "goto", "value": "#/voice-input"}, {"action": "screenshot"}], spec)
    assert out[-2]["selector"] == "testid=voice-input-button-3"
    other = NS(type="visual", description="首頁的按鈕顏色一致")                                   # not a voice control: no guess
    assert auto_click(other, [{"action": "goto", "value": "#/"}, {"action": "screenshot"}], spec) is None


def test_missing_route_and_theme_scope():
    from backend.agents.research.acceptance import missing_routes, _about_theme
    spec = {"pages": [{"route": "/"}, {"route": "/post"}, {"route": "/books/:id"}]}
    steps = [{"action": "goto", "value": "#/post"}, {"action": "fill", "selector": "role=textbox[name=書名]", "value": "x"}]
    assert missing_routes(steps, {"steps": [{"ok": True, "url": "http://x/v1/#/"}, {"ok": False}]}, spec) == ["/post"]
    assert missing_routes(steps, {"steps": [{"ok": True, "url": "http://x/v1/#/post"}, {"ok": True}]}, spec) == []
    detail = [{"action": "goto", "value": "#/books/3"}]
    assert missing_routes(detail, {"steps": [{"ok": True, "url": "http://x/#/books/3"}]}, spec) == []
    assert missing_routes([{"action": "goto", "value": "#/nowhere"}], {"steps": [{"ok": True, "url": "http://x/#/"}]}, spec) == []  # not in spec
    hero = {"type": "visual", "description": "首頁有主標語與「開始找書」按鈕，下方以卡片呈現「最新上架」"}
    assert not _about_theme(hero, {"checks": ["V1", "V4"]}) and _about_theme(hero, {"checks": ["V3"]})
    assert _about_theme({"type": "visual", "description": "整體主色為深青色"}, {})


def test_simulated_voice_line_contract():
    """UIUX's needs_voice() looks for these exact strings in brief.constraints."""
    from backend.agents.pm import simulated
    cons, added = simulated.annotate([], "用講的輸入藥單")
    assert added == ["語音輸入"] and "以模擬方式呈現" in cons[0] and "語音輸入" in cons[0]


def test_simulated_photo_and_voice_lines_match_component_behaviour():
    """photo_capture really opens the camera (or a picker), only the recognition result is demo data; voice really recognises
    when the preview gets the microphone (PM 12/19)."""
    from backend.agents.pm import simulated
    cons, _ = simulated.annotate([], "拍照辨識藥袋，也可以用講的")
    photo = next(c for c in cons if "拍照" in c)
    voice = next(c for c in cons if "語音輸入" in c)
    assert "會開啟相機" in photo and "示範資料" in photo and "不會開啟相機" not in photo
    assert "真的語音辨識" in voice and "示範句子" in voice and "AI 聽懂" in voice             # PM 12/21 wording


def test_brief_scope_blocks_browser_only_mechanisms():
    """prj_a7a41c5c15: must_have「右鍵選單分析文字」 + AC「點擊右鍵選單的…」 became a fake right-click page. Such mechanisms must be
    rewritten (or moved to nice_to_have); simulated capabilities (voice, photo, AI result, reminders) stay allowed."""
    from shared.schemas import IdeaBrief
    from backend.agents.pm import scope, simulated
    from backend.agents.pm.quality import validate_brief
    b = IdeaBrief.model_validate({**BRIEF, "must_have": ["右鍵選單分析文字", "知識卡片庫", "標籤分類與搜尋"],
                                  "acceptance_criteria": [{"id": "AC-1", "type": "functional", "maps_to_feature": "右鍵選單分析文字",
                                                           "description": "在網頁中選取文字並點擊右鍵選單的「AI 重點分析」後，出現分析視窗"}]})
    issues = scope.scope_issues(b)
    assert len(issues) == 2 and all(i.startswith(scope.SCOPE_TAG) for i in issues)
    assert any("右鍵選單分析文字" in i for i in issues) and any(i.startswith(f"{scope.SCOPE_TAG} AC-1") for i in issues)
    assert set(issues) <= set(validate_brief(b))
    _, added = simulated.annotate([], "google擴充功能，用AI幫忙分析選取的文字")
    assert "瀏覽器擴充功能／右鍵選單" in added and "AI 分析／生成" in added
    ok = IdeaBrief.model_validate({**BRIEF, "must_have": ["語音輸入藥品", "拍照辨識藥袋", "設定吃藥鬧鐘提醒", "匯出服藥紀錄", "AI 分析文字"]})
    assert scope.scope_issues(ok) == [] and scope.scope_warnings(ok) == []
    assert scope.components_for("匯出為 Markdown 筆記") == ["export_download"]


def test_mvp_options_not_buildable_are_not_recommended():
    from backend.agents.pm import mvp
    st = mvp.run({"research_report": {"mvp_suggestions": [
        {"id": "mvp-1", "title": "右鍵選單分析文字", "priority": "must", "rationale": "即時分析"},
        {"id": "mvp-2", "title": "知識卡片庫", "priority": "must", "rationale": "累積"},
        {"id": "mvp-3", "title": "AI 自動生成標籤", "priority": "could", "rationale": "省力"}]}})
    c = {x["id"]: x for x in st["mvp_candidates"]}
    assert [x["id"] for x in st["mvp_candidates"]] == ["mvp-2", "mvp-1", "mvp-3"]
    assert not c["mvp-1"]["recommended"] and "前端 POC 做不到" in c["mvp-1"]["description"]
    assert c["mvp-2"]["recommended"] and "模擬" in c["mvp-3"]["description"]


# ------------------------------------------------------------------ acceptance: real-page selectors / reuse / ownership (test3)
import json  # noqa: E402
_MED_SPEC = {"app_name": "用藥小幫手", "nav": [{"label": "首頁", "to": "/"}],
             "pages": [{"name": "首頁", "route": "/", "components": [{"type": "navbar"}, {"type": "hero", "title": "安心用藥", "cta": {"label": "新增藥品", "to": "/voice"}}]},
                       {"name": "語音", "route": "/voice", "components": [
                           {"type": "navbar"}, {"type": "voice_input", "target": "name", "sample_text": "降血壓藥", "label": "按住說話"},
                           {"type": "form", "collection": "medicines", "fields": [{"name": "name", "label": "藥品名稱", "type": "text"}]}]},
                       {"name": "拍照結果", "route": "/camera-result", "components": [
                           {"type": "navbar"}, {"type": "form", "collection": "medicines",
                                                "fields": [{"name": "name", "label": "藥品名稱", "type": "text", "placeholder": "阿斯匹靈"}]}]}]}


def test_selector_syntax_is_checked_and_rewritten():
    from backend.agents.research.locators import syntax_error, normalize, prepare
    bad = "[data-testid=medicines-card_grid-2] role=button[name=降血壓藥]"
    assert syntax_error(bad) and normalize(bad)[0] == ('[data-testid="medicines-card_grid-2"] a:has-text("降血壓藥"), '
                                                      '[data-testid="medicines-card_grid-2"] button:has-text("降血壓藥")')   # scope kept
    assert normalize("role=link[name*=人工智慧發展迅速]")[0] == "role=link[name=人工智慧發展迅速]"                      # name kept
    assert normalize("testid=search-search-3 >> role=textbox")[0] == '[data-testid="search-search-3"] >> role=textbox'
    assert normalize("role=button[name=a] >> text=b")[0] is None                                                  # cannot keep → unusable
    for ok in ("role=button[name=拍攝藥袋（示範版）]", "testid=voice-btn", '[data-testid="x"] a', '[data-testid="x"] >> text=降血壓藥', "text=刊登@1"):
        assert syntax_error(ok) is None, ok
    assert normalize("[data-testid=home-hero-1]")[0] == "testid=home-hero-1"
    steps, fixes = prepare([{"action": "goto", "value": "#/medicines"}, {"action": "click", "selector": bad}], {})
    assert "降血壓藥" in steps[1]["selector"] and "medicines-card_grid-2" in steps[1]["selector"] and fixes[0]["from"] == bad
    steps, _ = prepare([{"action": "goto", "value": "#/popup"}, {"action": "click", "selector": "testid=popup-button-4"}], {})
    assert steps[1]["selector"].startswith('[data-testid="popup-button-4"] a')                                  # wrapper → inner control
    # with the real page's controls: a spec button with `to` is a link on screen
    inv = {"/medicines": {"controls": [{"role": "link", "name": "💊 降血壓藥 每日一次"}]}}
    steps, fixes = prepare([{"action": "goto", "value": "#/medicines"}, {"action": "click", "selector": "role=button[name=降血壓藥]"}], inv)
    assert steps[1]["selector"] == "role=link[name=降血壓藥]"


def test_repair_finds_real_control_when_spec_label_differs():
    from backend.agents.research.locators import repair
    exists = {'[data-testid="voice-voice_input-1"] [data-testid="voice-btn"]'}
    def tool(url, steps, out_dir, viewport=(1280, 800)):
        out = []
        for i, st in enumerate(steps):
            sel, ok, err = st.get("selector"), True, None
            if st["action"] in ("click", "assert_count") and sel not in exists:
                ok, err = False, "locator.click: Timeout 5000ms exceeded." if st["action"] == "click" else f"count 0 does not satisfy >=1: {sel}"
            out.append({"index": i, "action": st["action"], "ok": ok, "error": err, "boxes": [{"visible": True}] if ok else []})
        return {"ok": all(s["ok"] for s in out), "steps": out}
    steps = [{"action": "goto", "value": "#/voice"}, {"action": "click", "selector": "role=button[name=按住說話]", "expect_change": True}]
    res = tool("u", steps, "/tmp")
    fixed, res2, fixes = repair(steps, res, _MED_SPEC, tool, "u", Path("/tmp/x"))
    assert fixed[1]["selector"] == '[data-testid="voice-voice_input-1"] [data-testid="voice-btn"]' and res2["ok"] and len(fixes) == 1


def test_owner_rule_spec_missing_is_uiux_present_is_dev():
    from backend.agents.research.ownership import decide
    # AC-3: the value only exists as a placeholder in the spec → the spec lacks a prefill → uiux
    plan = {"steps": [{"action": "goto", "value": "#/camera-result"},
                      {"action": "assert_value", "selector": "input[name=name]", "value": "阿斯匹靈"}]}
    res = {"steps": [{"ok": True}, {"ok": False, "error": 'value "" != "阿斯匹靈"'}]}
    d = decide("在拍照辨識頁點擊拍攝按鈕後，藥品欄位自動填入「阿斯匹靈」", plan, res, {"owner": "dev", "note": ""}, _MED_SPEC, "/camera-result")
    assert d and d[0] == "uiux" and "阿斯匹靈" in d[1]
    # AC-6: navbar back button / page title never specified → uiux
    v6 = {"owner": "dev", "note": "/｜V1｜導覽列包含返回鍵與頁面標題｜缺少返回鍵與頁面標題"}
    d = decide("首頁上方導覽列包含返回鍵、頁面標題", {"steps": [{"action": "goto", "value": "#/"}]}, {"steps": [{"ok": True}]}, v6, _MED_SPEC, "/")
    assert d and d[0] == "uiux" and "返回鍵" in d[1]
    spec2 = json.loads(json.dumps(_MED_SPEC))
    spec2["pages"][0]["components"][0] = {"type": "navbar", "back": {"label": "返回"}, "title": "首頁"}
    assert decide("首頁上方導覽列包含返回鍵、頁面標題", {"steps": [{"action": "goto", "value": "#/"}]}, {"steps": [{"ok": True}]}, v6, spec2, "/") is None
    # voice sample_text is a real value source → present → the judge's dev stays
    plan1 = {"steps": [{"action": "goto", "value": "#/voice"}, {"action": "assert_value", "selector": "input[name=name]", "value": "降血壓藥"}]}
    assert decide("點擊麥克風後輸入框被填入「降血壓藥」", plan1, {"steps": [{"ok": True}, {"ok": False}]}, {"owner": "dev"}, _MED_SPEC, "/voice") is None


def test_plan_is_reused_when_criterion_and_pages_unchanged(monkeypatch):
    from backend.agents.research import acceptance
    brief = json.loads(json.dumps(BRIEF))
    brief["acceptance_criteria"] = brief["acceptance_criteria"][:2]
    calls = []
    def plan(brief_, spec, build, state, page_info="", prior=None, only=None):
        calls.append(sorted(only or []))
        return {c.id: {"criterion_id": c.id, "deterministic": True, "steps": [{"action": "goto", "value": "#/"}, *_cover(c),
                                                                            {"action": "assert_text", "value": "x"}]}
                for c in brief_.acceptance_criteria if not only or c.id in only}
    monkeypatch.setattr(acceptance, "plan_steps", plan)
    verdict = {"status": "pass", "owner": None, "note": "n"}
    monkeypatch.setattr(acceptance, "judge", lambda *a, **k: dict(verdict))
    st = {"project_id": "reuse", "idea_brief": brief, "design_spec": json.loads(json.dumps(_MED_SPEC)), "round": 0,
          "poc_build": {"version": 1, "preview_url": "http://x/", "source_path": "/nonexistent"}}
    st = acceptance.run(st, None, _fake_tool())
    st = acceptance.run(st, None, _fake_tool())
    assert len(calls) == 1 and all(p.get("reused") for p in st["acceptance"]["plans"].values())
    st["design_spec"]["pages"][0]["components"][1]["title"] = "安心用藥每一天"               # the page changed → plan again
    st = acceptance.run(st, None, _fake_tool())
    assert len(calls) == 2 and calls[-1] == sorted(st["acceptance"]["plans"])
    verdict.update(status="fail", owner="dev")                                    # failed last round → always plan again
    st = acceptance.run(st, None, _fake_tool(texts_ok=False))
    st = acceptance.run(st, None, _fake_tool(texts_ok=False))
    # run 4 reuses (run 3 passed) and fails; run 5 must plan again because run 4 failed
    assert len(calls) == 3 and not any(p.get("reused") for p in st["acceptance"]["plans"].values())


def test_brief_must_not_invent_ui_elements():
    from backend.agents.pm.quality import copy_issues, copy_warnings, COPY_TAG
    b = json.loads(json.dumps(BRIEF))
    b["acceptance_criteria"][0]["description"] = "首頁上方導覽列包含返回鍵，點擊「新增」按鈕後顯示「模擬語音辨識成功」提示"
    brief = IdeaBrief.model_validate(b)
    iss = copy_issues(brief, "我想用語音把藥品輸入到 App")
    assert any("返回鍵" in i and i.startswith(COPY_TAG) for i in iss)
    assert not copy_issues(brief, "我想用語音輸入藥品，每頁上面要有返回鍵")                   # the user asked for it
    assert any("模擬語音辨識成功" in w for w in copy_warnings(brief, "我想用語音把藥品輸入到 App"))


# ------------------------------------------------------------------ feature audit → SMOKE-n acceptance results (POC quality item 1)
_AUDIT = {"usable": 3, "total": 6, "skipped": 1, "truncated": False, "elapsed_sec": 4.2,
          "pages": [{"route": "/", "visit": "/", "ok": False, "issues": []},
                    {"route": "/export", "visit": "/export", "ok": False,
                     "issues": ["fake_feature_page: 這頁被當成「匯出／下載」功能的入口（例如「前往筆記匯出」），但頁面上沒有對應的功能元件"]}],
          "fake_feature_pages": ["/export"],
          "controls": [{"route": "/", "label": "找書", "kind": "link", "outcome": "works", "detail": "", "to_route": "/browse"},
                       {"route": "/", "label": "刊登", "kind": "button", "outcome": "works", "detail": "", "to_route": "/post"},
                       {"route": "/", "label": "書名", "kind": "field", "outcome": "works", "detail": ""},
                       {"route": "/", "label": "收藏到雲端", "kind": "button", "outcome": "no_effect", "detail": "點了沒變"},
                       {"route": "/", "label": "前往不存在", "kind": "link", "outcome": "dead_link", "detail": "/nowhere"},
                       {"route": "/", "label": "匯出 Markdown", "kind": "button", "outcome": "nav_only_action",
                        "detail": "承諾「匯出／下載」，但只是換到 /export", "to_route": "/export"},
                       {"route": "/", "label": "AI 分析", "kind": "button", "outcome": "nav_only_action",
                        "detail": "承諾「分析／生成」，但只是換到 /ai", "to_route": "/ai"},
                       {"route": "/", "label": "更多", "kind": "button", "outcome": "skipped", "detail": ""},
                       {"route": "/", "label": "回首頁", "kind": "link", "outcome": "works", "detail": "", "to_route": "/"}]}
_AUDIT_SPEC = {"app_name": "x", "nav": [], "pages": [
    {"name": "首頁", "route": "/", "components": [{"type": "hero", "title": "x"}]},
    {"name": "匯出", "route": "/export", "components": [{"type": "text", "body": "匯出"}]},
    {"name": "AI", "route": "/ai", "components": [{"type": "ai_result", "button_label": "產生"}]}]}


def test_smoke_results_follow_the_agreed_format():
    from backend.agents.research import smoke
    items, summ = smoke.to_results(_AUDIT, _AUDIT_SPEC)
    got = {r.note.split("｜")[1]: r for r in items}
    assert [r.criterion_id for r in items] == [f"SMOKE-{i}" for i in range(1, 9)]          # every checked control, works included
    assert set(got) == {"找書", "刊登", "收藏到雲端", "前往不存在", "匯出 Markdown", "AI 分析", "回首頁", "匯出／下載"}  # no field, no skipped
    fake = got.pop("匯出／下載")                                                       # page-level: fake feature page
    assert fake.note.startswith("fake_page｜匯出／下載｜") and (fake.status, fake.owner) == ("fail", "uiux")
    assert got["找書"].status == "pass" and got["找書"].note.startswith("works｜")
    assert (got["收藏到雲端"].status, got["收藏到雲端"].owner) == ("fail", "dev")
    assert (got["前往不存在"].status, got["前往不存在"].owner) == ("fail", "dev")
    assert (got["匯出 Markdown"].owner, got["AI 分析"].owner) == ("uiux", "dev")   # spec has no export component / has ai_result
    assert (summ["usable"], summ["total"], summ["fake_pages"]) == (3, 7, 1) and len(summ["issues"]) == 5     # N/M = controls only
    from backend.app.trial_notes import build, parse_smoke                            # the architect's parser reads it back
    parsed = parse_smoke([r.model_dump() for r in items])
    assert [p["outcome"] for p in parsed].count("works") == 3 and {p["label"] for p in parsed} == set(got) | {"匯出／下載"}
    notes = build("x", None, None, None, {"results": [r.model_dump() for r in items]})
    assert (notes["smoke"]["works"], notes["smoke"]["total"]) == (3, 7)


def test_smoke_trusts_the_dom_over_the_audit_wording_guess():
    """test7 /remind: the audit guessed 「分析／生成」 was missing (no button wording matched) although ai_result was on the page;
    smoke said 「規格有 ai_result 元件，畫面沒有做出來」 three rounds in a row → no_progress. The page's DOM decides."""
    from backend.agents.research import smoke
    spec = {"app_name": "x", "nav": [], "pages": [
        {"name": "首頁", "route": "/", "components": [{"type": "hero", "title": "x"}]},
        {"name": "吃藥提醒與AI語音對話", "route": "/remind", "components": [{"type": "ai_result", "button_label": "送出對話"}]},
        {"name": "匯出", "route": "/export", "components": [{"type": "export_download"}]}]}
    fake = "fake_feature_page: 這頁被當成「分析／生成」功能的入口（例如「進入AI語音對話提醒」），但頁面上沒有對應的功能元件"
    old = {"pages": [{"route": "/", "issues": []}, {"route": "/remind", "issues": [fake]},
                     {"route": "/export", "issues": [fake.replace("分析／生成", "匯出／下載")]}],
           "controls": [{"route": "/", "label": "進入AI語音對話提醒", "kind": "link", "outcome": "works", "to_route": "/remind"},
                        {"route": "/", "label": "產生摘要", "kind": "button", "outcome": "nav_only_action",
                         "detail": "承諾「分析／生成」，但只是換到 /remind", "to_route": "/remind"},
                        {"route": "/remind", "label": "送出對話", "kind": "button", "outcome": "works", "testid": "ai-btn", "scope": "ai-result"},
                        # route /export: wrapper testids start with export- but are NOT the export_download component
                        {"route": "/export", "label": "下一步", "kind": "button", "outcome": "works", "testid": "export-button-2"}]}
    assert smoke.dom_components(old, "/remind") == {"ai_result"} and smoke.dom_components(old, "/export") == {"button"}
    assert smoke.dom_components({"pages": [], "controls": []}, "/remind") is None
    items, summ = smoke.to_results(old, spec)
    notes = {r.note.split("｜")[1]: r for r in items}
    assert "分析／生成" not in notes and summ["dismissed"] == ["/「產生摘要」", "/remind「分析／生成」"]
    assert notes["產生摘要"].status == "pass" and notes["產生摘要"].note.startswith("works｜")
    # /export really lacks the component: still reported, but without claiming what the DOM has (no comps reported)
    exp = notes["匯出／下載"]
    assert (exp.status, exp.owner) == ("fail", "dev") and "巡檢在這頁沒有找到它" in exp.note and "沒有做出來" not in exp.note
    assert summ["fake_pages"] == 1 and (summ["usable"], summ["total"]) == (4, 4)
    # the new audit reports each page's data-components: they decide alone, and only then is 「沒有做出來」 said
    new = {**old, "pages": [{"route": "/", "issues": [], "comps": ["hero"]},
                            {"route": "/remind", "issues": [fake], "comps": ["ai_result", "voice_input"]},
                            {"route": "/export", "issues": [fake.replace("分析／生成", "匯出／下載")], "comps": ["button"]}]}
    items, summ = smoke.to_results(new, spec)
    assert [r.note.split("｜")[1] for r in items if r.status == "fail"] == ["匯出／下載"] and "畫面沒有做出來" in items[-1].note


def test_acceptance_appends_smoke_results_and_stays_contract_valid(monkeypatch):
    from backend.app.contracts import validate
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True,
                                         "steps": [{"action": "goto", "value": "#/browse"}, *_cover(c), {"action": "assert_url", "value": "#/browse"}]})
    calls = []
    st = acc.run(_acc_state(), None, _fake_tool(), auditor=lambda url, **kw: calls.append(kw) or _AUDIT)
    rep = st["acceptance_report"]
    smoke_ids = [r["criterion_id"] for r in rep["results"] if r["criterion_id"].startswith("SMOKE-")]
    assert len(smoke_ids) == 8 and rep["verdict"] == "fail" and calls
    assert st["acceptance"]["smoke_summary"]["usable"] == 3
    assert any("可用功能 3/7" in line for line in st["acceptance"]["log"])
    s = {**_acc_state(), "acceptance_report": rep}
    validate("verify", None, s, ["acceptance_report"], 0)                             # raises on contract problems
    # off by option; and a fake screenshot tool without an explicit auditor never starts the real audit
    st = acc.run({**_acc_state(), "options": {"smoke": False}}, None, _fake_tool())
    assert not any(r["criterion_id"].startswith("SMOKE-") for r in st["acceptance_report"]["results"])
    st = acc.run(_acc_state(), None, _fake_tool(), auditor=lambda url, **kw: {"error": "node missing"})
    assert not any(r["criterion_id"].startswith("SMOKE-") for r in st["acceptance_report"]["results"])
    assert st["acceptance_report"]["verdict"] != "fail" and "error" in st["acceptance"]["smoke_summary"]   # report unchanged


# ------------------------------------------------------------------ test5 (prj_145f3f7bde): feature names, owner rules, cache, ineffective fixes
_T5_IDEA = "幫我做一個能夠不定時在特定時間關懷獨居老人，陪他們說說話，關心他們的日常，給他們安心有人陪的感覺的AI Agent應用程式"


def test_feature_names_must_be_user_value_not_component_names():
    from shared.schemas import IdeaBrief
    from backend.agents.pm.scope import FEATURE_TAG, feature_name_issues, is_component_name
    from backend.agents.pm.quality import validate_brief
    assert is_component_name("AI 結果") and is_component_name("表單頁") and is_component_name("匯出下載功能")
    assert not is_component_name("一鍵緊急求助按鈕") and not is_component_name("語音輸入藥品")
    acs = [{"id": "AC-1", "type": "functional", "maps_to_feature": "表單", "description": "在表單頁填入「王大明」並按「儲存」後，列表出現「王大明」"}]
    bad = IdeaBrief.model_validate({**BRIEF, "must_have": ["語音輸入", "吃藥和活動提醒", "AI 結果", "表單"], "acceptance_criteria": acs})
    issues = feature_name_issues(bad, _T5_IDEA)
    assert all(i.startswith(FEATURE_TAG) for i in issues)
    assert sum("是畫面元件的名稱" in i for i in issues) == 3 and any("表單頁" in i for i in issues)
    assert any("和 AI 對話／陪伴聊天" in i for i in issues)                        # the core intent got lost
    assert set(issues) <= set(validate_brief(bad, "", _T5_IDEA))
    good = IdeaBrief.model_validate({**BRIEF, "must_have": ["和 AI 陪伴聊天（用說的，AI 也用說的回）", "吃藥提醒", "一鍵緊急求助"]})
    assert feature_name_issues(good, _T5_IDEA) == []
    textbook = IdeaBrief.model_validate(BRIEF)                                     # the shared mock brief stays clean
    assert feature_name_issues(textbook, "讓大學生可以在校內交換或便宜買到二手教科書，不用再去臉書社團爬文") == []


def test_simulated_ai_talk_line_contract():
    """UIUX's needs_ai_talk() looks for lines starting with this exact text in brief.constraints."""
    from backend.agents.pm import simulated
    cons, _ = simulated.annotate([], _T5_IDEA)
    assert any(c.startswith("POC 以模擬方式呈現：AI 對話") for c in cons)


def test_simulated_ai_chat_line_and_scope():
    from backend.agents.pm import scope, simulated
    _, added = simulated.annotate([], _T5_IDEA)
    assert "AI 對話（可說可聽）" in added
    assert scope.components_for("和 AI 陪伴聊天") == ["ai_result"] and scope.components_for("一鍵緊急求助") == ["action_button"]


def _run_with_text(texts):
    return {"steps": [{"index": i, "action": a, "ok": True, "visible_text": t, "url": "http://x/#/p"} for i, (a, t) in enumerate(texts)]}


def test_owner_rule_component_behaviour_and_one_click_form_are_uiux():
    from backend.agents.research.ownership import decide, one_click_vs_form
    spec = {"pages": [{"route": "/emergency", "components": [
        {"type": "form", "collection": "e", "submit_label": "發送緊急求助", "fields": [{"name": "title", "label": "求助主旨", "required": True}]}]},
        {"route": "/post", "components": [{"type": "form", "collection": "b", "submit_label": "刊登",
                                           "fields": [{"name": "t", "label": "書名", "required": True}]}]},
        {"route": "/ai", "components": [{"type": "ai_result", "button_label": "生成摘要"}]}]}
    ac4 = "在一鍵緊急求助頁點擊「發送緊急求助」按鈕後，畫面上出現求助已發送的成功提示"
    d = decide(ac4, {"steps": [{"action": "goto", "value": "#/emergency"}, {"action": "click", "selector": "x"}]},
               _run_with_text([("goto", "x"), ("click", "請填寫求助主旨")]), {"owner": "dev"}, spec, "/emergency")
    assert d and d[0] == "uiux" and "一鍵" in d[1] and "求助主旨" in d[1]
    assert one_click_vs_form("刊登頁漏填書名就按「刊登」時，書名欄位附近出現錯誤提示文字", spec, "/post") is None   # tests validation
    assert one_click_vs_form("在刊登頁填入書名、科系並按「刊登」後，列表出現新書", spec, "/post") is None           # fills, unquoted
    ac3 = "在摘要頁點擊「生成摘要」按鈕後，畫面上顯示示範結果「長輩今日心情平穩」"
    d = decide(ac3, {"steps": [{"action": "goto", "value": "#/ai"}, {"action": "click", "selector": "testid=ai-btn"}]},
               _run_with_text([("goto", "x"), ("click", "請先輸入或選取一段文字")]), {"owner": "dev"}, spec, "/ai")
    assert d and d[0] == "uiux" and "共用元件" in d[1]


def test_result_already_on_screen_but_added_again_counts_as_produced():
    from types import SimpleNamespace
    from backend.agents.research.acceptance import preexisting_results
    c = SimpleNamespace(description="在長輩資料頁填入「王大明」並按「儲存」後，資料列表顯示「王大明」")
    steps = [{"action": "goto", "value": "#/profile"}, {"action": "fill", "value": "王大明"}, {"action": "click"},
             {"action": "goto", "value": "#/profile"}, {"action": "assert_text", "value": "王大明"}]
    page = lambda t, r="/profile": {"visible_text": t, "url": f"http://x/#{r}", "ok": True}
    res = {"steps": [page("請填寫長輩姓名王大明"), page("請填寫長輩姓名王大明"), page("儲存成功", "/"),
                     page("請填寫長輩姓名王大明 王大明 0912"), page("請填寫長輩姓名王大明 王大明 0912")]}
    assert preexisting_results(c, steps, res) == []                                 # 1 → 2 occurrences: the save produced it
    res["steps"][3] = res["steps"][4] = page("請填寫長輩姓名王大明")
    assert preexisting_results(c, steps, res) == ["王大明"]


def test_coverage_accepts_shared_component_testids():
    from backend.agents.research.coverage import missing_actions
    spec = {"pages": [{"route": "/ai", "components": [{"type": "ai_result", "button_label": "生成今日關懷摘要", "voice": {"label": "說給 AI 聽"}}]},
                      {"route": "/x", "components": [{"type": "action_button", "label": "發送緊急求助"}]}]}
    d = "在陪伴頁點擊「生成今日關懷摘要」按鈕後，畫面顯示回覆"
    assert missing_actions(d, [{"action": "goto", "value": "#/ai"}, {"action": "click", "selector": "testid=ai-btn"}], spec) == []
    assert missing_actions(d, [{"action": "goto", "value": "#/ai"}, {"action": "click", "selector": "testid=export-btn"}], spec)
    assert missing_actions("點擊「發送緊急求助」後出現提示", [{"action": "click", "selector": "testid=action-btn"}], spec) == []


def _dom_tool(texts_ok=False):
    def tool(url, steps, out_dir, viewport=(1280, 800)):
        all_steps = steps if steps and steps[0].get("action") == "goto" else [{"action": "goto", "value": ""}] + steps
        out = [{"index": i, "action": st["action"], "ok": texts_ok or st["action"] != "assert_text", "error": None if texts_ok or st["action"] != "assert_text" else "text not found",
                "screenshot": f"{out_dir}/s{i}.png", "url": "http://x/#/", "visible_text": "書換書 首頁", "dom_hash": f"h{i}"}
               for i, st in enumerate(all_steps)]
        return {"ok": all(s["ok"] for s in out), "steps": out, "console_errors": []}
    return tool


def test_same_screens_reuse_the_verdict_and_ineffective_fix_is_flagged(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True,
                                         "steps": [{"action": "goto", "value": "#/"}, *_cover(c), {"action": "assert_text", "value": "不存在"}]})
    judged = []
    monkeypatch.setattr(acc, "judge", lambda crit, *a, **k: judged.append(crit["id"]) or {"status": "fail", "owner": "dev", "note": "壞了"})
    st = acc.run(_acc_state(), None, _dom_tool())
    n1 = len(judged)
    assert n1 == 8 and st["acceptance"]["ineffective_fixes"] == {}
    st["poc_build"] = {**st["poc_build"], "version": 2,
                       "known_limitations": ["依驗收問題（AC-1, AC-2）修改 2 個檔案（default）：修正"]}
    st = acc.run(st, None, _dom_tool())
    visual = {a["id"] for a in BRIEF["acceptance_criteria"] if a["type"] == "visual"}
    assert sorted(judged[n1:]) == sorted(visual)        # identical pages: functional ACs reuse the verdict; visual ones key on pixels,
    assert st["acceptance"]["stats"].get("cache") == 8 - len(visual)   # and the fake tool writes no screenshot files → asked again
    eff = st["acceptance"]["ineffective_fixes"]
    assert set(eff) == {"AC-1", "AC-2"} and eff["AC-1"]["from_version"] == 1 and eff["AC-1"]["to_version"] == 2
    note = {r["criterion_id"]: r["note"] for r in st["acceptance_report"]["results"]}
    assert "修正無效" in note["AC-1"] and "修正無效" not in note["AC-3"]               # AC-3 was not part of the fix
    st["poc_build"] = {**st["poc_build"], "version": 3, "known_limitations": ["LLM 修正未套用（default：JSONDecodeError）"]}
    st = acc.run(st, None, _dom_tool())
    assert st["acceptance"]["ineffective_fixes"] == {}                              # no applied fix → never flagged


# ------------------------------------------------------------------ test6 (prj_0cc1abfc6f): stale data in reused plans, confirm dialogs
_T6_SPEC = {"app_name": "AI 查詞助手", "nav": [], "pages": [{"route": "/history", "name": "歷史紀錄", "components": [
    {"type": "search", "placeholder": "輸入關鍵字搜尋..."},
    {"type": "card_grid", "collection": "history", "title_field": "title",
     "row_actions": [{"label": "刪除", "kind": "delete", "confirm": "確定要刪除這筆紀錄嗎？", "message": "已成功刪除紀錄"},
                     {"label": "查看", "kind": "navigate", "to": "/sidebar", "confirm": "要離開嗎？"}]}]}],
    "data_model": {"history": {"rows": [{"id": 1, "title": "Machine Learning", "tags": ["科技"]}]}, "other": {"rows": []}}}


def _t6_spec_v3():
    import copy
    sp = copy.deepcopy(_T6_SPEC)
    sp["data_model"]["history"]["rows"][0] = {"id": 1, "title": "Artificial Intelligence", "tags": ["職場英文", "科技"]}
    return sp


def test_plan_key_and_anchors_follow_the_mock_data():
    import copy
    from backend.agents.research import locators
    from backend.agents.research.acceptance import judge_key
    from types import SimpleNamespace
    steps = [{"action": "goto", "value": "#/history"}, {"action": "fill", "selector": "role=textbox[name=搜尋]", "value": "Artificial Intelligence"},
             {"action": "assert_text", "value": "Machine Learning"}]
    v2, v3 = _T6_SPEC, _t6_spec_v3()
    assert locators.plan_key("functional", "d", v2, steps) != locators.plan_key("functional", "d", v3, steps)   # history data changed
    other = copy.deepcopy(v2)
    other["data_model"]["other"]["rows"] = [{"id": 9, "title": "x"}]
    assert locators.plan_key("functional", "d", v2, steps) == locators.plan_key("functional", "d", other, steps)  # unrelated data
    anchors = locators.plan_anchors(steps, v2)
    assert "Machine Learning" in anchors and "Artificial Intelligence" not in anchors   # the asserted title is from the spec, the typed text not
    assert locators.stale_values(anchors, v3) == ["Machine Learning"] and locators.stale_values(anchors, v2) == []
    c = SimpleNamespace(type="functional", description="d")
    res = {"steps": [{"action": "goto", "ok": True, "dom_hash": "h", "url": "http://x/#/history", "visible_text": "t"}]}
    assert judge_key(c, steps, res, [], v2, None) != judge_key(c, steps, res, [], v3, None)   # the verdict cache sees the data too


def test_reused_plan_with_vanished_values_is_replanned_and_planner_is_told(monkeypatch):
    from backend.agents.research import acceptance
    seen = []
    stale_plan = {"criterion_id": "AC-1", "deterministic": True, "steps": [
        {"action": "goto", "value": "#/history"}, {"action": "assert_text", "value": "Machine Learning"}]}

    def planner(brief, spec, build, state, prior=None, only=None, **kw):
        seen.append((sorted(only or []), {k: v.get("stale_values") for k, v in (prior or {}).items()}))
        return {c.id: dict(stale_plan, criterion_id=c.id) for c in brief.acceptance_criteria}
    monkeypatch.setattr(acceptance, "plan_steps", planner)
    monkeypatch.setattr(acceptance, "judge", lambda *a, **k: {"status": "pass", "owner": None, "note": "ok"})
    tool = lambda url, steps, out_dir, viewport=(1280, 800): {"ok": True, "console_errors": [], "steps": [
        {"index": i, "action": s["action"], "ok": True, "screenshot": f"{out_dir}/s{i}.png", "url": "http://x/#/history",
         "visible_text": "刊登成功 Machine Learning"} for i, s in enumerate(steps)]}     # the judge's pass needs the AC's 「刊登成功」 on screen
    st = {**_acc_state(), "design_spec": _T6_SPEC}
    st = acceptance.run(st, None, tool)
    assert st["acceptance"]["plan_anchors"]["AC-1"] == ["Machine Learning"]
    same = acceptance.run({**st, "round": 1}, None, tool)            # control: nothing changed → the passed plan is reused
    assert same["acceptance"]["plans"]["AC-1"].get("reused")
    st["design_spec"] = _t6_spec_v3()                             # UIUX replaced the title in the mock data; page structure unchanged
    n1 = len(seen)
    st = acceptance.run(st, None, tool)
    only, stale = seen[n1]                                          # the main planning call of the second run
    assert "AC-1" in only and stale.get("AC-1") == ["Machine Learning"]
    assert not st["acceptance"]["plans"]["AC-1"].get("reused")
    assert any("不在規格裡" in line for line in st["acceptance"]["log"])


def test_planner_prompt_lists_values_that_left_the_spec(monkeypatch):
    from shared.schemas import IdeaBrief
    from backend.agents.research import acceptance
    got = {}
    monkeypatch.setattr(acceptance, "complete_json", lambda messages, **kw: got.update(user=messages[-1]["content"]) or {"plans": []})
    acceptance.plan_steps(IdeaBrief.model_validate(BRIEF), _t6_spec_v3(), {"source_path": "/nonexistent"}, {},
                          prior={"AC-3": {"steps": [], "stale_values": ["Machine Learning"]}}, only={"AC-3"})
    assert "已經沒有的值" in got["user"] and "AC-3：「Machine Learning」" in got["user"]


def test_confirm_dialog_click_is_added_from_the_spec():
    from backend.agents.research.locators import CONFIRM_SEL, add_confirm_steps
    steps = [{"action": "goto", "value": "#/history"}, {"action": "click", "selector": "role=button[name=刪除]@0", "expect_change": True},
             {"action": "assert_text", "value": "已成功刪除紀錄"}]
    out, added = add_confirm_steps(steps, _T6_SPEC)
    assert [s.get("selector") for s in out] == [None, "role=button[name=刪除]@0", CONFIRM_SEL, None] and added == ["確定要刪除這筆紀錄嗎？"]
    already = steps[:2] + [{"action": "click", "selector": "role=button[name=確定]"}] + steps[2:]
    assert add_confirm_steps(already, _T6_SPEC)[1] == []                       # the plan already confirms
    nav = [steps[0], {"action": "click", "selector": "text=查看"}]
    assert add_confirm_steps(nav, _T6_SPEC)[1] == []                           # navigate actions never ask
    assert add_confirm_steps([{"action": "goto", "value": "#/other"}, steps[1]], _T6_SPEC)[1] == []   # not on that page


def test_confirm_dialog_seen_on_the_page_gets_confirmed_and_rerun(monkeypatch):
    from backend.agents.research.locators import confirm_after_run
    base = [{"name": "刪除", "scope": "row"}]
    dialog = base + [{"name": "取消", "scope": "my-confirm"}, {"name": "確定刪除", "scope": "my-confirm"}]
    steps = [{"action": "goto", "value": "#/x"}, {"action": "click", "selector": "text=刪除"}, {"action": "assert_text", "value": "已刪除"}]
    res = {"steps": [{"ok": True, "controls": base}, {"ok": True, "controls": dialog}, {"ok": False}]}
    assert confirm_after_run(steps, res) == [(1, '[data-testid=my-confirm] button:has-text("確定刪除")')]
    assert confirm_after_run(steps, {"steps": [{"ok": True, "controls": base}, {"ok": True, "controls": base + [{"name": "確定", "scope": "f"}]},
                                                {"ok": False}]}) == []            # a lone 確定 (e.g. a form) is not a dialog
    form = steps[:2] + [{"action": "fill", "selector": "role=textbox", "value": "x"}]
    assert confirm_after_run(form, res) == []                                     # the plan goes on typing: leave it
    calls = []

    def tool(url, st, out_dir, viewport=(1280, 800)):
        calls.append([s.get("selector") for s in st])
        confirmed = any("my-confirm" in str(s.get("selector")) for s in st)
        out = []
        for i, s in enumerate(st):
            ctrls = dialog if s.get("selector") == "text=刪除" else base
            ok = s["action"] != "assert_text" or confirmed
            out.append({"index": i, "action": s["action"], "ok": ok, "controls": ctrls, "screenshot": f"{out_dir}/s{i}.png",
                        "url": "http://x/#/x", "visible_text": "已刪除" if confirmed else "", "dom_hash": f"h{i}{confirmed}"})
        return {"ok": all(o["ok"] for o in out), "steps": out, "console_errors": []}
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True, "steps": [dict(s) for s in steps]})
    monkeypatch.setattr(acc, "judge", lambda *a, **k: {"status": "fail", "owner": "dev", "note": "x"})
    st = acc.run(_acc_state(smoke=False), None, tool)
    p = st["acceptance"]["plans"]["AC-1"]
    assert any(s.get("auto_confirm") for s in p["steps"]) and p.get("auto_confirm")
    assert sum(1 for c in calls if "text=刪除" in c) >= 2                           # ran again with the confirm click
    assert any("跳出確認框" in line for line in st["acceptance"]["log"])


def test_only_a_plan_that_operates_the_language_gate_runs_without_the_preset_language(monkeypatch):
    """Dev B 12/20: the tool presets 國語 (poc.lang=zh) so runs land on the home page; a plan that clicks lang-option-* must run with
    default_lang=None (also its repair / dead-click probes), every other plan keeps the preset (fake tools never see the kwarg)."""
    from backend.agents.research.coverage import missing_actions
    from backend.agents.research.locators import needs_lang_gate
    gate = [{"action": "goto", "value": ""}, {"action": "click", "selector": "testid=lang-option-nan", "expect_change": True},
            {"action": "assert_visible", "selector": "[data-testid=lang-switch-nan][aria-pressed=true]"}]
    assert needs_lang_gate(gate) and not needs_lang_gate([{"action": "click", "selector": "testid=lang-switch-nan"}])
    assert missing_actions("第一次打開時點「台語」後，導覽列的台語切換呈現選取", gate) == []     # lang-option-nan is the 「台語」 click
    seen = {}

    def tool(url, steps, out_dir, viewport=(1280, 800), **kw):
        seen.setdefault(out_dir.rsplit("/", 1)[-1], []).append(kw)
        return _fake_tool()(url, steps, out_dir)
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True,
                                         "steps": [dict(s) for s in gate] if c.id == "AC-1" else [{"action": "goto", "value": "#/browse"}]})
    monkeypatch.setattr(acc, "judge", lambda *a, **k: {"status": "pass", "owner": None, "note": "x"})
    st = acc.run(_acc_state(smoke=False), None, tool)
    assert seen["AC-1"] and all(k == {"default_lang": None} for k in seen["AC-1"])
    assert all(k == {} for cid, ks in seen.items() if cid != "AC-1" for k in ks)
    assert st["acceptance"]["plans"]["AC-1"].get("lang_gate") is True


def test_coverage_typed_and_filter_values_are_one_action():
    from backend.agents.research.coverage import ac_actions
    assert ac_actions("在歷史紀錄頁面點擊搜尋框輸入「Artificial Intelligence」後，列表僅出現符合該關鍵字的查詢記錄項目") == \
        [{"kind": "fill", "target": "Artificial Intelligence"}]
    assert ac_actions("在篩選下拉選單點擊「職場英文」標籤後，列表僅顯示包含該標籤的紀錄項目") == [{"kind": "click", "target": "職場英文"}]
    assert ac_actions("點擊「新增」後輸入「書名」") == [{"kind": "click", "target": "新增"}, {"kind": "fill", "target": "書名"}]


def test_vlm_verdict_flip_is_marked_for_people_only(monkeypatch):
    from backend.agents.research.acceptance import verdict_flip
    prev = {"status": "pass", "note": "/history｜V4｜卡片顯示 4 欄｜畫面正確顯示這四個欄位"}
    assert verdict_flip("vlm", "fail", "vlm", prev, 1) == "｜判讀與上一輪不同（上一輪 v1：pass，畫面正確顯示這四個欄位）"
    assert verdict_flip("cache", "fail", "vlm", prev, 1) == ""            # a reused verdict cannot flip
    assert verdict_flip("vlm", "fail", "program", prev, 1) == ""          # the program passed it: a real change, not a flip
    assert verdict_flip("vlm", "unknown", "vlm", prev, 1) == ""           # only pass ↔ fail
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": False, "steps": [{"action": "goto", "value": "#/"}, *_cover(c)]})
    verdict = {"status": "pass"}
    monkeypatch.setattr(acc, "judge", lambda crit, *a, **k: {"status": verdict["status"], "owner": "uiux", "note": "/｜V4｜x｜看到的畫面"})

    def tool_with(tag):
        def tool(url, steps, out_dir, viewport=(1280, 800)):
            out = [{"index": i, "action": s["action"], "ok": True, "screenshot": f"{out_dir}/s{i}.png", "url": "http://x/#/",
                    "visible_text": "書換書", "dom_hash": f"{tag}{i}"} for i, s in enumerate(steps)]
            return {"ok": True, "steps": out, "console_errors": []}
        return tool
    st = acc.run(_acc_state(smoke=False), None, tool_with("a"))
    assert st["acceptance"]["verdict_flips"] == []
    verdict["status"] = "fail"
    st = acc.run({**st, "round": 1}, None, tool_with("b"))                  # the page changed: no cache, the VLM now says fail
    r = {x["criterion_id"]: x for x in st["acceptance_report"]["results"]}
    visual = [a["id"] for a in BRIEF["acceptance_criteria"] if a["type"] == "visual"]
    assert r[visual[0]]["status"] == "fail" and r[visual[0]]["owner"] == "uiux"          # the verdict itself is untouched
    assert "判讀與上一輪不同（上一輪 v1：pass，看到的畫面）" in r[visual[0]]["note"]
    assert sorted(st["acceptance"]["verdict_flips"]) == sorted(x for x in r if "判讀與上一輪不同" in r[x]["note"])
    assert any("跟上一輪相反" in line for line in st["acceptance"]["log"])
