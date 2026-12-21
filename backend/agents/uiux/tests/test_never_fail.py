"""PM 12/21 第 1 批真實批次：3 個點子在 #2「連續 3 次沒通過自我檢查」→ 專案失敗。
類別：「自我檢查修不好時，不能讓專案失敗」。
- 最後一次嘗試還沒過 → 本地確定性補救（AC 要的按鈕／文字放到看得到的地方，放不了就 custom 標缺口）→ 照樣交出，剩下的問題進 spec.warnings。
- 丟回給模型的問題要寫具體改法（哪一頁、哪個元件、哪個鍵）。
- 檢查／後處理本身出錯 → 略過那一步（記進 spec.warnings），不能當成「模型沒寫好」要它重寫。
- 不變條件的問題排最後，不能把結構問題擠出清單。
證據（模型原始輸出沒存，依 events 的 problems 重建草稿；brief 是當次的真實 brief）：
  空教室 prj_86026288a3：AC-1「查詢」只寫在首頁 purpose、AC-3「套用篩選」只寫在 states → batch1_rooms_llm_out.json／batch1_rooms_brief.json
  語音記帳 prj_2ac1e6263f：AC-2「交通」是按麥克風後由類別欄位抽出的字，卻被要求寫在 voice_input 文案 → t8_v4＋batch1_voice_brief.json
"""
import copy
import re
import json
from pathlib import Path

import pytest

from backend.agents.common import llm
from backend.agents.uiux import agent, guard, invariants
from backend.agents.uiux.tests.test_salvage import _llm_out

FX = Path(__file__).resolve().parent / "fixtures"
ROOMS = json.loads((FX / "batch1_rooms_llm_out.json").read_text())
ROOMS_BRIEF = json.loads((FX / "batch1_rooms_brief.json").read_text())
VOICE_BRIEF = json.loads((FX / "batch1_voice_brief.json").read_text())


def _acs(brief):
    a = brief["acceptance_criteria"]
    return [c["id"] for c in a], [c["description"] for c in a]


def _model(brief, **extra):
    ids, texts = _acs(brief)
    return type("M", (agent.LLMDesign,), {"_ac_ids": ids, "_ac_texts": texts, **extra})


def _fake_llm(monkeypatch, out):
    calls = []
    monkeypatch.setattr(llm, "complete", lambda msgs, **kw: (calls.append(msgs[-1]["content"]), json.dumps(out, ensure_ascii=False))[1])
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    return calls


def _state(brief):
    return {"task": "design", "idea": brief.get("one_liner", ""), "idea_brief": brief, "project_id": "p"}


def _page(spec, route):
    return next(p for p in spec["pages"] if p["route"] == route)


# ---------------------------------------------------------------- 1. 證據重現：問題訊息寫具體改法
def test_rooms_draft_reproduces_the_batch_failure_with_concrete_instructions():
    with pytest.raises(ValueError) as e:
        _model(ROOMS_BRIEF).model_validate(copy.deepcopy(ROOMS))
    msg = str(e.value)
    assert "AC-1 的 「查詢」（按鈕；目前只寫在頁面「首頁」purpose" in msg
    assert "AC-3 的 「套用篩選」（按鈕；目前只寫在頁面「設備篩選」states" in msg
    assert '把「查詢」做成頁面「首頁」的按鈕：在 filter 元件加 "apply_label":"查詢"' in msg               # 具體到元件和鍵
    assert '把「套用篩選」做成頁面「設備篩選」的按鈕：在 filter 元件加 "apply_label":"套用篩選"' in msg


# ---------------------------------------------------------------- 2. 模型 3 次都寫在 purpose → 專案不失敗、AC 的字看得到
def test_rooms_project_does_not_fail_and_ac_words_are_visible(monkeypatch):
    calls = _fake_llm(monkeypatch, ROOMS)
    st = agent.run(_state(ROOMS_BRIEF))
    assert len(calls) == 3                                                       # 3 次都沒過（模型一直寫在 purpose）
    spec = st["design_spec"]
    home_filters = [c for c in _page(spec, "/")["components"] if c.get("type") == "filter"]
    assert any(c.get("apply_label") == "查詢" for c in home_filters)               # AC-1 的按鈕在首頁、一字不差
    assert any(c.get("apply_label") == "套用篩選" for c in _page(spec, "/filter")["components"] if c.get("type") == "filter")
    w = spec["warnings"]
    assert any(x["detail"].startswith("（本地補救）AC-1") for x in w) and any(x["detail"].startswith("（本地補救）AC-3") for x in w)
    assert not any(x["kind"] == "unresolved" for x in w)                           # 補完就過了
    plains = [x["plain"] for x in w if x["kind"] == "fixed"]                       # 試用卡「系統補的」（PM 的例句）
    assert "驗收要的「查詢」按鈕是系統補的（在「首頁」頁）" in plains
    assert any(p.startswith("驗收要的「套用篩選」按鈕是系統補的") for p in plains)
    assert not any(re.search(r"AC-\d|apply_label|filter", p) for p in plains)    # 不帶內部編號、鍵名


def test_after_fix_the_coverage_check_passes():
    d = _model(ROOMS_BRIEF, _lenient=True).model_validate(copy.deepcopy(ROOMS))   # 最後一次：本地補救後通過
    ids, texts = _acs(ROOMS_BRIEF)
    assert agent._ac_coverage_problems(d, ids, texts) == []


def test_unfixable_problems_are_delivered_as_warnings(monkeypatch):
    out = copy.deepcopy(ROOMS)
    _page(out, "/")["components"].append({"type": "button", "label": "看說明", "to": "/nowhere"})   # 修不了的硬問題
    _fake_llm(monkeypatch, out)
    st = agent.run(_state(ROOMS_BRIEF))
    assert st["design_spec"]["pages"]
    hit = [x for x in st["design_spec"]["warnings"] if x["kind"] == "unresolved" and "/nowhere" in x["detail"]]
    assert hit and hit[0]["detail"].startswith("（自我檢查沒過）")
    assert hit[0]["plain"] == "有連結點了可能找不到頁面"                           # 白話、不寫 route


def test_unparseable_output_still_fails(monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda msgs, **kw: "這不是 JSON")
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    with pytest.raises(llm.LLMError):                                           # 沒有東西可以交，照舊請使用者重試
        agent.run(_state(ROOMS_BRIEF))


@pytest.mark.parametrize("ac,q,kind", [
    ("在首頁點擊「開始配對」後，切換到配對頁", "開始配對", "button"),
    ("在詳情頁點擊「加入我的最愛」按鈕後，按鈕文字變更為「已收藏」", "已收藏", "after_text"),
    ("在首頁看到「今日推薦」標題", "今日推薦", "text"),
])
def test_fix_places_or_marks_every_kind(ac, q, kind):
    d = _model({"acceptance_criteria": []}).model_validate(copy.deepcopy(ROOMS))
    if kind == "button":                                                         # 有下一頁可去：加按鈕連過去
        d.pages.append(agent._Page.model_validate({"name": "配對", "route": "/match", "maps_to_feature": "x", "components": [],
                                                   "states": [], "copy": {}}))
    missing = agent._ac_coverage_missing(d, ["AC-9"], [ac])
    assert [m["kind"] for m in missing] == [kind]
    done = agent._ac_coverage_fix(d, ["AC-9"], [ac])
    assert done and agent._ac_coverage_missing(d, ["AC-9"], [ac]) == []
    if kind == "after_text":                                                    # 按了之後才出現的字不放成固定文字，標缺口
        assert any(c.get("type") == "custom" and c.get("acceptance_ids") == ["AC-9"] for p in d.pages for c in p.components)


# ---------------------------------------------------------------- 3. 語音記帳：麥克風抽欄位產生的字也算
def test_voice_category_from_mic_extraction_counts():
    d = _model(VOICE_BRIEF, _lenient=True, _deliver=True).model_validate(_llm_out("t8_v4"))
    ids, texts = _acs(VOICE_BRIEF)
    assert not [m for m in agent._ac_coverage_missing(d, ids, texts) if m["aid"] == "AC-2"]


def test_voice_category_missing_everywhere_is_still_caught(monkeypatch):
    out = _llm_out("t8_v4")
    for p in out["pages"]:
        for c in p["components"]:
            for f in c.get("fields") or []:
                if isinstance(f, dict) and "交通" in (f.get("options") or []):
                    f["options"] = [x for x in f["options"] if x != "交通"] + ["通勤"]
    for col in out["data_model"].values():
        for r in col["rows"]:
            for k, v in list(r.items()):
                if v == "交通":
                    r[k] = "通勤"
    d = _model({"acceptance_criteria": []}, _deliver=True).model_validate(out)
    ids, texts = _acs(VOICE_BRIEF)
    hit = [m for m in agent._ac_coverage_missing(d, ids, texts) if m["aid"] == "AC-2"]
    assert hit and hit[0]["q"] == "交通"


# ---------------------------------------------------------------- 4. 檢查本身出錯 ≠ 模型沒寫好
def test_crash_inside_a_check_is_not_a_rewrite(monkeypatch):
    from backend.agents.uiux import field_rules
    monkeypatch.setattr(field_rules, "tone_icon", lambda *a, **k: int("壞掉"))      # ValueError：以前會被當成「自我檢查沒過」
    from backend.agents.uiux.tests.test_mock_chat import TEXTBOOK
    calls, orig = [], llm.complete
    monkeypatch.setattr(llm, "complete", lambda *a, **k: (calls.append(1), orig(*a, **k))[1])
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)                                                                # 教科書罐頭回覆本來一次就過
    assert len(calls) == 1                                                       # 沒有因此多花呼叫
    assert any(e["step"] == "field_rules.tone_icon" for e in st["design_invariants"]["errors"])
    w = [x for x in st["design_spec"]["warnings"] if "field_rules.tone_icon" in x["detail"]]
    assert w and w[0]["kind"] == "internal" and w[0]["plain"] == ""                 # 內部檢查錯誤不給使用者看（PM 12/21）


def test_crash_in_post_processing_still_delivers(monkeypatch):
    from backend.agents.uiux import skeleton
    monkeypatch.setattr(skeleton, "apply", lambda *a, **k: {}["boom"])
    monkeypatch.setattr(invariants, "RULES", [("A1", lambda *a: [][1])] + invariants.RULES[1:])
    monkeypatch.setenv("LLM_MOCK", "1")
    from backend.agents.uiux.tests.test_mock_chat import TEXTBOOK
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    w = st["design_spec"]["warnings"]
    assert st["design_spec"]["pages"]
    assert any("skeleton.apply" in x["detail"] for x in w) and any("invariants.A1" in x["detail"] for x in w)
    assert all(x["plain"] == "" for x in w if x["kind"] == "internal")
    assert {e["step"] for e in st["design_invariants"]["errors"]} >= {"skeleton.apply", "invariants.A1"}


def test_invariant_rule_crash_strict_mode_raises():
    sp = {"pages": None}
    bad = [("A1", lambda *a: [][1])]
    old = invariants.RULES
    try:
        invariants.RULES = bad
        assert invariants.run(sp)["left"] == []
        with pytest.raises(IndexError):
            invariants.run(sp, strict=True)
    finally:
        invariants.RULES = old


def test_finalize_keeps_design_warnings(monkeypatch):
    calls = _fake_llm(monkeypatch, ROOMS)
    st = agent.run(_state(ROOMS_BRIEF))
    before = [x for x in st["design_spec"]["warnings"] if x["kind"] == "fixed"]
    st.update(task="finalize", chosen_style=st["design_spec"]["style_options"][0]["id"])
    agent.run(st)
    assert before and all(x in st["design_spec"]["warnings"] for x in before)


# ---------------------------------------------------------------- 5. 不變條件的問題排最後、不擠掉結構問題
def test_invariant_problems_rank_last():
    probs = ["（C2）欄位「日期與時間」一格兩件事", "頁面「首頁」route 要以 / 開頭", "驗收條件 AC-1 的 「查詢」 在設計裡找不到"]
    text = agent.format_problems(probs, ["/"])
    assert text.index("（C2）") > text.index("route") and text.index("（C2）") > text.index("AC-1")


def test_invariant_problems_do_not_crowd_out(monkeypatch):
    many = [f"驗收條件 AC-{i} 的 「X{i}」 在設計裡找不到" for i in range(agent._MAX_LINES)]
    monkeypatch.setattr(agent, "_ac_coverage_problems", lambda *a, **k: many)
    monkeypatch.setattr(invariants, "run", lambda *a, **k: {"fixed": [], "left": [{"code": "C2", "msg": "一格兩件事"}]})
    d = _model({"acceptance_criteria": []}, _deliver=True).model_validate(_llm_out("t8_v4"))
    ps = agent.design_problems(d, None, [], [], False, False)
    assert not any(p.startswith("（C2）") for p in ps)                            # 清單已滿：不變條件的問題不加
