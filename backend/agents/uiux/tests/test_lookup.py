"""#2 ai_lookup 通用判斷（PM 12/21 健身營養查詢 prj_9cffb70f2d：點子寫「AI 自動查出食物的熱量和蛋白質」，spec 卻沒有 lookup_plan）。
類別：點子／需求／回饋說要 AI 查資料 → 表單旁放 ai_lookup、寫 lookup_plan（架構師契約）。不寫任何領域的名稱表：
主題從「AI…查出／帶出…（X 的）A 和 B」抓，對到表單欄位；domain 依主題字分類。
"""
import copy

import pytest

from backend.agents.uiux import agent, invariants, lookup_rules as L

FIT = "健身新手的菜單小幫手，記錄每天吃了什麼，AI 自動查出食物的熱量和蛋白質，看今天有沒有吃夠"


def _pages(fields, rows):
    form = {"type": "form", "collection": "meals", "submit_label": "記下來", "default_status": "已記錄", "fields": fields}
    pages = [{"name": "首頁", "route": "/", "components": [{"type": "navbar"}, form,
                                                          {"type": "list", "collection": "meals", "title_field": "food"}]}]
    return pages, {"meals": {"rows": rows}}


FIT_FIELDS = [{"name": "food", "label": "食物名稱", "type": "text", "required": True},
              {"name": "calories", "label": "熱量（大卡）", "type": "number", "required": True},
              {"name": "protein", "label": "蛋白質（g）", "type": "number"},
              {"name": "date", "label": "日期", "type": "date"}]
FIT_ROWS = [{"id": 1, "food": "雞胸肉", "calories": 165, "protein": 31, "date": "2027-01-02"},
            {"id": 2, "food": "白飯", "calories": 280, "protein": 5, "date": "2027-01-02"},
            {"id": 3, "food": "茶葉蛋", "calories": 75, "protein": 7, "date": "2027-01-03"}]


@pytest.mark.parametrize("text,subject,topics", [
    (FIT, "食物", ["熱量", "蛋白質"]),
    ("長輩用藥提醒，AI 上網查藥品的副作用、交互作用", "藥品", ["副作用", "交互作用"]),
    ("輸入書名 AI 自動帶出作者和定價", "", ["作者", "定價"]),
    ("希望可以讓 AI 查詢每個景點的營業時間", "景點", ["營業時間"]),
])
def test_asks_are_found_generically(text, subject, topics):
    assert L.asks(text) == [{"subject": subject, "topics": topics}]


@pytest.mark.parametrize("text", ["說「午餐花了120元」就自動記下來，依類別自動帶入 Emoji", "查詢空教室（依大樓、時段與即時有空狀態）",
                                  "AI 對話陪伴長輩", "大學生二手教科書交換平台"])
def test_no_lookup_when_not_asked(text):
    pages, data = _pages(copy.deepcopy(FIT_FIELDS), copy.deepcopy(FIT_ROWS))
    assert L.apply(pages, data, text) == []
    assert not any(c["type"] == "ai_lookup" for c in pages[0]["components"])


def test_fitness_idea_gets_lookup_on_its_form():
    pages, data = _pages(copy.deepcopy(FIT_FIELDS), copy.deepcopy(FIT_ROWS))
    plan = L.apply(pages, data, FIT, ["在首頁的食物名稱輸入「香蕉」後按「AI 查詢」"])
    assert plan == [{"id": "lk1", "domain": "food", "subject_field": "food", "subjects": ["香蕉", "雞胸肉", "白飯", "茶葉蛋"],
                     "topics": [{"key": "calories", "label": "熱量（大卡）"}, {"key": "protein", "label": "蛋白質（g）"}]}]   # 數字欄帶單位（Dev B 12/21）
    comps = pages[0]["components"]
    assert comps[2] == {"type": "ai_lookup", "plan_id": "lk1", "collection": "meals", "name_field": "food", "label": "AI 查詢熱量、蛋白質"}
    cal = next(f for f in comps[1]["fields"] if f["name"] == "calories")
    assert cal["required"] is False and cal["placeholder"] == L.HINT                # 查的人填，使用者不用自己算
    assert [r["calories"] for r in data["meals"]["rows"]] == [165, 280, 75]          # 非醫療的數字是示範資料，照留
    spec = {"pages": pages, "data_model": data, "lookup_plan": plan}
    left = invariants.run(spec, fix=False, only=("G1", "D4"))["left"]
    assert left == []                                                                # 架構師契約＋不寫死查詢結果


def test_medical_topics_are_added_and_left_blank():
    fields = [{"name": "drug", "label": "藥品名稱", "type": "text"}, {"name": "time", "label": "服藥時間", "type": "time"}]
    rows = [{"id": 1, "drug": "降血壓藥", "time": "08:00"}, {"id": 2, "drug": "維他命C", "time": "12:00"},
            {"id": 3, "drug": "胃藥", "time": "20:00"}]
    pages, data = _pages(fields, rows)
    plan = L.apply(pages, data, "長輩用藥提醒，AI 上網查藥品的副作用、交互作用")
    assert plan[0]["domain"] == "medical" and plan[0]["subject_field"] == "drug"
    assert [t["key"] for t in plan[0]["topics"]] == ["副作用", "交互作用"]
    assert all(r["副作用"] == "" and r["交互作用"] == "" for r in data["meals"]["rows"])   # 醫療內容不寫示範值


def test_apply_is_idempotent():
    pages, data = _pages(copy.deepcopy(FIT_FIELDS), copy.deepcopy(FIT_ROWS))
    a = L.apply(pages, data, FIT)
    snap = copy.deepcopy((pages, data))
    assert L.apply(pages, data, FIT) == a and (pages, data) == snap


def test_wired_into_design_and_spec(monkeypatch):
    from backend.agents.uiux.tests.test_never_fail import ROOMS
    out = copy.deepcopy(ROOMS)
    out["pages"][0]["components"].append({"type": "form", "collection": "meals", "submit_label": "記下來", "default_status": "已記錄",
                                          "fields": copy.deepcopy(FIT_FIELDS)})
    out["data_model"]["meals"] = {"rows": copy.deepcopy(FIT_ROWS)}
    M = type("M", (agent.LLMDesign,), {"_lookup_about": FIT, "_deliver": True})
    d = M.model_validate(out)
    assert d.lookup_plan and d.lookup_plan[0]["topics"][0]["key"] == "calories"
    spec = agent._build_spec(d, state={"idea": FIT, "idea_brief": {}})
    assert spec["lookup_plan"] == d.lookup_plan
    assert any(c.get("type") == "ai_lookup" for p in spec["pages"] for c in p["components"])
    assert agent.conform(spec)["lookup_plan"] == d.lookup_plan                       # 共用 DesignSpec 有這個欄位


def test_scope_includes_feedback_for_revise():
    st = {"idea": "記錄每天吃什麼", "idea_brief": {}, "feedback_for": {"user_note": "希望 AI 自動查出食物的熱量"}}
    assert L.asks(agent._scope(st))                                                   # 試用回饋要 AI 查 → revise 也會加


def test_same_sentence_in_idea_and_brief_is_one_plan():
    """點子和 must_have 常寫同一句（12/21 mock 抓到 lk1、lk2 重複、其中一個沒有元件用它 → G1）。"""
    pages, data = _pages(copy.deepcopy(FIT_FIELDS), copy.deepcopy(FIT_ROWS))
    plan = L.apply(pages, data, FIT + "\n" + "AI 自動查出食物的熱量和蛋白質\n記錄每餐")
    assert [p["id"] for p in plan] == ["lk1"]
    assert sum(c["type"] == "ai_lookup" for c in pages[0]["components"]) == 1


def test_unrelated_form_is_left_alone():
    """要查的東西在設計裡沒有對應表單（查食物熱量，表單是換書）→ 不硬加，不在換書表單長出「熱量」欄。"""
    fields = [{"name": "title", "label": "書名", "type": "text"}, {"name": "note", "label": "備註", "type": "textarea"}]
    rows = [{"id": i, "title": t, "note": ""} for i, t in enumerate(["微積分", "線性代數", "經濟學"], 1)]
    pages, data = _pages(fields, rows)
    snap = copy.deepcopy((pages, data))
    assert L.apply(pages, data, FIT) == [] and (pages, data) == snap


def test_name_just_before_the_ai_phrase_counts():
    fields = [{"name": "isbn", "label": "ISBN", "type": "text"}, {"name": "title", "label": "書名", "type": "text"}]
    rows = [{"id": i, "isbn": f"978{i}", "title": t} for i, t in enumerate(["微積分", "線性代數", "經濟學"], 1)]
    pages, data = _pages(fields, rows)
    plan = L.apply(pages, data, "輸入書名 AI 自動帶出作者和定價")
    assert plan[0]["subject_field"] == "title" and plan[0]["domain"] == "price"
    assert [t["key"] for t in plan[0]["topics"]] == ["作者", "定價"]
