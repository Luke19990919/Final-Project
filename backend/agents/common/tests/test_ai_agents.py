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


def _plans(monkeypatch, plan_for):
    from backend.agents.research import acceptance
    monkeypatch.setattr(acceptance, "plan_steps",
                        lambda brief, spec, build, state: {c.id: plan_for(c) for c in brief.acceptance_criteria})
    return acceptance


def test_acceptance_program_pass_skips_vlm(monkeypatch):
    acc = _plans(monkeypatch, lambda c: {"criterion_id": c.id, "deterministic": True, "checks": ["V5"],
                                         "steps": [{"action": "goto", "value": "#/browse"}, {"action": "assert_text", "value": "找書"},
                                                   {"action": "assert_url", "value": "#/browse"}]})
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
                                         "steps": [{"action": "assert_text", "value": "找書"}]})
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


def test_rpm_window(monkeypatch):
    from backend.agents.common import llm
    clock = [1000.0]
    monkeypatch.setattr(llm.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(llm.time, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    monkeypatch.setenv("LLM_RPM", "2")
    monkeypatch.delenv("LLM_MOCK", raising=False)                         # the limiter only applies to real calls
    llm._call_times.clear()
    notes = []
    with llm.progress_handler("rpm", notes.append):
        waits = [llm._wait_for_rpm_slot("rpm", "t") for _ in range(3)]
    assert waits[:2] == [0.0, 0.0] and 59 < waits[2] < 61 and notes and "每分鐘最多 2 次" in notes[0]
    llm._call_times.clear()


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
