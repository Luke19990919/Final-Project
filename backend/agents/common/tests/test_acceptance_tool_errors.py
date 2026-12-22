"""Acceptance's own mistakes are not the POC's (PM 12/22: 19 of 120 non-passing results in 31 reports were the tool's).
1. a route written without the # on a HashRouter POC is fixed by code (「/budget」 is a server 404, 「#/budget」 the page);
2. every non-passing result carries a cause (poc｜tool｜ai_unavailable｜template_limit, shared/schemas CriterionResult.cause);
   only poc can fail the POC — the architect's graph sends only poc to the fix loop;
3. the judge may pass by meaning (「紅燈警示」 = a 「紅燈」 label with a warning line) but not with nothing of it on screen.
No model and no browser: plan_steps / judge are replaced, the screenshot tool is a fake."""
import copy
import sqlite3
from pathlib import Path

import pytest

from backend.agents.common import llm
from backend.agents.research import acceptance as A

BASE = "http://127.0.0.1:4173/preview/prj_t/v3/"
_REPO = Path(__file__).resolve().parents[4]


# ------------------------------------------------------------------ 1. routes without the #
@pytest.mark.parametrize("action,value,want", [
    ("goto", "/budget", "#/budget"),
    ("goto", "/history?state=empty", "#/history?state=empty"),
    ("goto", "/?state=empty", "#/?state=empty"),
    ("goto", "/", "#/"),
    ("goto", "/#/charts", "#/charts"),
    ("goto", BASE + "tags", "#/tags"),                       # the preview URL + a path
    ("assert_url", "/budget", "#/budget"),
    ("assert_url", "/", "/"),                                # in every URL: nothing to fix
    ("goto", "#/budget", "#/budget"),
    ("goto", "", ""),
    ("goto", "?state=empty", "?state=empty"),
    ("goto", BASE, BASE),
    ("goto", "https://elsewhere.example/x", "https://elsewhere.example/x"),   # not ours to rewrite (off_preview catches it)
])
def test_hash_routes(action, value, want):
    steps = [{"action": action, "value": value}]
    fixed = A.hash_routes(steps, BASE)
    assert steps[0]["value"] == want and bool(fixed) == (want != value)


def test_only_a_hash_router_poc_is_rewritten(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "main.jsx").write_text("import { BrowserRouter } from 'react-router-dom'", "utf-8")
    assert A.hash_router({"source_path": str(tmp_path)}) is False
    (tmp_path / "src" / "main.jsx").write_text("import { HashRouter } from 'react-router-dom'", "utf-8")
    assert A.hash_router({"source_path": str(tmp_path)}) is True
    assert A.hash_router({"source_path": "/nonexistent"}) is True                # the template's router
    assert A.hash_router({}) is True


DB = _REPO / "backend" / "data" / "test8.db"


@pytest.mark.skipif(not DB.exists(), reason="test8.db (the 12/22 batch) is not on this machine")
@pytest.mark.parametrize("pid", ["prj_e99542537a", "prj_1764fe81c2"])
def test_the_batchs_own_plans_no_longer_leave_the_poc(pid):
    """The very plans of the batch that 404'd (stored planner replies) → every goto is the home page or a hash route."""
    with sqlite3.connect(f"file:{DB}?mode=ro", uri=True) as c:
        outs = [r[0] for r in c.execute("SELECT output FROM llm_raw WHERE project_id=? AND agent='research' AND output LIKE '%\"plans\"%'", (pid,))]
    gotos = []
    for out in outs:
        for p in llm.extract_json(out).get("plans", []):
            steps = copy.deepcopy(p.get("steps") or [])
            before = [s["value"] for s in steps if s.get("action") == "goto"]
            A.hash_routes(steps, f"http://127.0.0.1:4173/preview/{pid}/v3/")
            gotos += list(zip(before, [s["value"] for s in steps if s.get("action") == "goto"]))
    assert any(b.startswith("/") and b != a for b, a in gotos)                    # there was something to fix
    assert all(a == "" or a.startswith("#/") for _, a in gotos), gotos


def test_off_preview():
    steps = [{"action": "goto", "value": "#/x"}, {"action": "goto", "value": "/y"}]
    res = {"steps": [{"url": BASE + "#/x"}, {"url": "http://127.0.0.1:4173/y"}]}
    assert A.off_preview(steps, res, BASE) == ["http://127.0.0.1:4173/y"]
    assert A.off_preview(steps[:1], {"steps": [{"url": BASE + "index.html#/x"}]}, BASE) == []
    assert A.off_preview(steps[:1], {"steps": [{"url": BASE.rstrip("/") + "?state=empty#/x"}]}, BASE) == []


# ------------------------------------------------------------------ a whole run with a fake browser
SPEC = {"app_name": "測試", "nav": [], "pages": [{"name": "首頁", "route": "/", "components": []},
                                               {"name": "預算", "route": "/budget", "components": []}]}


def _brief(*descs):
    from backend.agents.pm import mock as pm_mock
    return {**copy.deepcopy(pm_mock.BRIEF), "acceptance_criteria": [
        {"id": f"AC-{i}", "description": d, "type": "functional", "maps_to_feature": None} for i, d in enumerate(descs, 1)]}


def _run(monkeypatch, plans: dict, screens: dict, verdict, descs):
    """plans: {cid: steps}; screens(url) → visible text; verdict(cid, visible text) → the judge's dict (or an exception)."""
    monkeypatch.setattr(A, "is_mock", lambda: False)
    monkeypatch.setattr(A, "plan_steps", lambda brief, spec, build, state, **kw:
                        {cid: {"criterion_id": cid, "steps": copy.deepcopy(s)} for cid, s in plans.items()})
    monkeypatch.setattr(A.locators, "page_inventory", lambda *a, **k: {})
    sent: dict = {}

    def judge(crit, plan, run, spec, state, theme=None, url_checks=None):
        v = verdict(crit["id"], run["steps"][-1]["visible_text"])
        if isinstance(v, Exception):
            raise v
        return v
    monkeypatch.setattr(A, "judge", judge)

    def tool(url, steps, out_dir, viewport=(1280, 800), **kw):
        out, cur = [], url
        for i, s in enumerate(steps):
            if s["action"] == "goto":
                v = s.get("value") or ""
                cur = url + v if v.startswith(("#", "?")) or not v else (v if "://" in v else url.split("/preview")[0] + v)
            sent.setdefault(out_dir.rsplit("/", 1)[-1], []).append(dict(s))
            out.append({"index": i, "action": s["action"], "ok": True, "error": None, "screenshot": f"{out_dir}/s{i}.png",
                        "url": cur, "visible_text": screens(cur)})
        return {"ok": True, "console_errors": [], "steps": out}
    st = {"project_id": "t-cause", "idea_brief": _brief(*descs), "round": 0, "design_spec": SPEC,
          "poc_build": {"version": 1, "preview_url": BASE, "source_path": "/nonexistent"}}
    st = A.run(st, None, tool)
    return st, {r["criterion_id"]: r for r in st["acceptance_report"]["results"]}, sent


def _screens(url):
    if "#/budget" in url:
        return "預算 本月預算 NT$ 5000"
    if "/preview/" not in url or url.split("#")[0].rstrip("/") != BASE.rstrip("/"):
        return "404 Not Found"
    return "首頁 歡迎"


def _fail_on_404(cid, text):
    if "404" in text:
        return {"status": "fail", "owner": "dev", "note": "/budget｜F｜預算頁｜畫面顯示 404", "design_mismatch": ""}
    return {"status": "pass", "owner": None, "note": "/budget｜F｜預算頁｜看到本月預算", "design_mismatch": ""}


def test_a_route_without_the_hash_reaches_the_page_and_passes(monkeypatch):
    st, res, sent = _run(monkeypatch, {"AC-1": [{"action": "goto", "value": "/budget"}, {"action": "assert_text", "value": "本月預算"}]},
                         _screens, _fail_on_404, ["進入「預算」頁，畫面出現「本月預算」"])
    assert sent["AC-1"][0]["value"] == "#/budget"                                 # the browser was sent to the page, not the 404
    assert res["AC-1"]["status"] == "pass" and res["AC-1"]["cause"] is None
    assert st["acceptance"]["plans"]["AC-1"]["hash_fixed"] == ["/budget → #/budget"]
    assert any("少了 #" in x for x in st["acceptance"]["log"])


def test_a_plan_that_leaves_the_poc_is_the_tools_fault_not_the_pocs(monkeypatch):
    st, res, _ = _run(monkeypatch, {"AC-1": [{"action": "goto", "value": "https://elsewhere.example/budget"}]},
                      _screens, _fail_on_404, ["進入「預算」頁，畫面出現「本月預算」"])
    r = res["AC-1"]
    assert (r["status"], r["cause"], r["owner"]) == ("unknown", "tool", None) and "離開了 POC" in r["note"]
    assert st["acceptance_report"]["verdict"] != "fail"
    assert st["acceptance_report"]["cause_counts"] == {"poc": 0, "tool": 1, "ai_unavailable": 0, "template_limit": 0}
    assert not st["acceptance"]["fail_sig"]                                       # no 「修正沒有進展」 streak either


def test_every_non_passing_result_has_a_cause(monkeypatch):
    descs = ["進入首頁，畫面出現「歡迎」",                    # pass
             "進入首頁，畫面出現「登出」",                    # a real POC failure
             "進入首頁，畫面出現「說明」",                    # the judge cannot tell
             "進入首頁，畫面出現「設定」",                    # the model is out of quota
             "進入首頁，畫面出現「關於」"]                    # the judge crashed
    verdicts = {"AC-1": {"status": "pass", "owner": None, "note": "/｜F｜歡迎｜有", "design_mismatch": ""},
                "AC-2": {"status": "fail", "owner": "dev", "note": "/｜F｜登出｜沒有", "design_mismatch": ""},
                "AC-3": {"status": "unknown", "owner": None, "note": "/｜F｜說明｜看不出", "design_mismatch": ""},
                "AC-4": llm.QuotaExceeded("daily quota exhausted"),
                "AC-5": ValueError("no parseable JSON")}
    plans = {f"AC-{i}": [{"action": "goto", "value": ""}] for i in range(1, 6)}
    st, res, _ = _run(monkeypatch, plans, _screens, lambda cid, t: verdicts[cid], descs)
    got = {cid: (r["status"], r["cause"]) for cid, r in res.items()}
    assert got == {"AC-1": ("pass", None), "AC-2": ("fail", "poc"), "AC-3": ("unknown", "tool"),
                   "AC-4": ("unknown", "ai_unavailable"), "AC-5": ("unknown", "tool")}
    assert res["AC-2"]["owner"] == "dev"
    assert st["acceptance_report"]["cause_counts"] == {"poc": 1, "tool": 2, "ai_unavailable": 1, "template_limit": 0}
    assert any("沒通過的原因：POC 的問題 1、驗收工具 2、AI 暫時不能用 1" in x for x in st["acceptance"]["log"])
    from backend.app import contracts                                             # the architect's contract takes it as it is
    s = {"project_id": "t", "idea_brief": st["idea_brief"], "poc_build": {"version": 1}, "acceptance_report": st["acceptance_report"]}
    assert contracts.validate("verify", None, s, ["acceptance_report"], 0)["acceptance_report"]["cause_counts"] == \
        st["acceptance_report"]["cause_counts"]


def test_settle_causes():
    from shared.schemas import CriterionResult as R
    out = A.settle_causes([R(criterion_id="a", status="pass", cause="tool"), R(criterion_id="b", status="fail", owner="dev"),
                           R(criterion_id="c", status="fail", owner="dev", cause="template_limit"), R(criterion_id="d", status="unknown")])
    assert [(r.status, r.cause, r.owner) for r in out] == [("pass", None, None), ("fail", "poc", "dev"),
                                                          ("unknown", "template_limit", None), ("unknown", "tool", None)]


# ------------------------------------------------------------------ 3. meaning, not wording — but never nothing
AC_LIGHT = "檢查完成後，畫面出現「紅燈警示」"


def _judge_pass(cid, text):
    return {"status": "pass", "owner": None, "note": "/｜F｜紅燈警示｜紅燈標籤加警示說明（語意相符）", "design_mismatch": ""}


def test_meaning_example_a_red_label_with_a_warning_line_passes(monkeypatch):
    _, res, _ = _run(monkeypatch, {"AC-1": [{"action": "goto", "value": "#/result"}]},
                     lambda url: "檢查結果 紅燈 ⚠ 這兩項不能一起用", _judge_pass, [AC_LIGHT])
    assert res["AC-1"]["status"] == "pass"


def test_meaning_counter_example_nothing_of_it_on_screen_is_not_a_pass(monkeypatch):
    _, res, _ = _run(monkeypatch, {"AC-1": [{"action": "goto", "value": "#/result"}]},
                     lambda url: "檢查結果 綠燈 可以一起用", _judge_pass, [AC_LIGHT])
    r = res["AC-1"]
    assert r["status"] == "unknown" and r["cause"] == "tool" and "紅燈警示" in r["note"]


def test_unbacked_pass_helper():
    class C:
        description = AC_LIGHT
    assert A.unbacked_pass(C, {"steps": [{"visible_text": "紅燈 ⚠ 這兩項不能一起用"}]}) == []
    assert A.unbacked_pass(C, {"steps": [{"visible_text": "綠燈 可以一起用"}]}) == ["紅燈警示"]
    assert A.unbacked_pass(C, {"steps": [{"visible_text": ""}]}) == []                     # no screen text: nothing to say
    C.description = "輸入「項目A」並送出後，清單出現「共 N 筆」"                                  # placeholder: skipped
    assert A.unbacked_pass(C, {"steps": [{"visible_text": "清單"}]}) == []


def test_the_judge_is_told_meaning_counts_with_an_example_and_a_counter_example():
    p = A.JUDGE_SYSTEM
    assert "正例" in p and "反例" in p and "紅燈警示" in p and "不能因為「語意可接受」放過真的缺陷" in p
