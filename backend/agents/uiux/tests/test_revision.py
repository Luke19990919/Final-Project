"""#2 修訂時鎖住頁面（PM 12/21，離線、LLM_MOCK）。

回歸來源：12/21 早上真實批次「寵物照顧小幫手」（fixtures/pet_revise.json）。
- v2→v3：要修的是首頁和日誌頁，模型卻把 records 的 4 筆示範資料清空，首頁只剩「尚無照顧紀錄」，
  已通過的 AC-2 退步；POC 整份重產，v2 的修正全丟。
- 第 3 輪：驗收把「輸入『今天食慾很好』後列表要出現」判成規格缺口丟給 #2。
  那是測試時使用者自己輸入的值，規格本來就不用寫。

類別：
1. 舊頁面的 route、名稱、順序不變，也不刪。
2. 範圍外的頁逐字沿用上一版；沿用後對不上才留新版。
3. 示範資料被清空就放回；範圍外的集合沿用上一版。
4. changed_pages 只列真的變動的頁（新增、刪除的也列）。
5. 測試值缺口不叫模型、不寫進規格，只記 internal。
"""
import copy
import json
from pathlib import Path

import pytest

from backend.agents.uiux import agent, guard, prompts, revision

PET = json.loads((Path(__file__).parent / "fixtures" / "pet_revise.json").read_text(encoding="utf-8"))


def _pet_state(report: str, spec: str) -> dict:
    issues = [{**r, "owner": "uiux"} for r in PET[report]["results"] if r["status"] != "pass"]
    return {"task": "revise", "project_id": "p", "idea_brief": copy.deepcopy(PET["brief"]),
            "design_spec": copy.deepcopy(PET[spec]), "feedback_for": {"issues": issues}}


def _pg(route, name, *comps):
    return {"name": name, "route": route, "purpose": "p", "maps_to_feature": "f", "components": list(comps),
            "states": ["空白：a"], "copy": {"empty": "a"}}


def _base() -> dict:
    return {
        "app_name": "A",
        "nav": [{"label": "首頁", "to": "/"}, {"label": "清單", "to": "/list"}, {"label": "設定", "to": "/settings"}],
        "data_model": {"items": {"rows": [{"id": 1, "title": "甲"}, {"id": 2, "title": "乙"}]},
                       "prefs": {"rows": [{"id": 1, "days": "3"}]}},
        "pages": [
            _pg("/", "首頁", {"type": "navbar", "title": "A"}, {"type": "list", "collection": "items", "title_field": "title"},
                {"type": "button", "label": "看清單", "to": "/list"}, {"type": "button", "label": "設定", "to": "/settings"}),
            _pg("/list", "清單頁", {"type": "form", "collection": "items", "fields": [{"name": "title", "label": "標題", "type": "text"}],
                                   "submit_label": "儲存", "success_to": "/list"},
                {"type": "list", "collection": "items", "title_field": "title"}),
            _pg("/settings", "設定頁", {"type": "form", "collection": "prefs", "fields": [{"name": "days", "label": "天數", "type": "text"}],
                                     "submit_label": "儲存"}),
        ],
    }


def _routes(spec):
    return [p["route"] for p in spec["pages"]]


def _verbatim(a: dict, b: dict) -> bool:
    """逐字相同（含欄位順序：Dev B 比的是產出的原始碼）。"""
    return json.dumps(a, ensure_ascii=False) == json.dumps(b, ensure_ascii=False)


# ---------------------------------------------------------------- 寵物案（真實回歸）
def test_pet_v2_to_v3_restores_emptied_records_and_marks_only_home():
    st = _pet_state("ar2", "v2")
    before, new = agent._expand(PET["v2"]), agent._expand(PET["v3"])
    assert new["data_model"]["records"]["rows"] == []                       # 模型把示範資料清空了
    issues, notes, typed = revision.split_typed_gaps(st["feedback_for"]["issues"], st, before)
    area = revision.scope(before, issues, st)
    changed, said = revision.pin(before, new, area, allow_nav=revision.wants_nav(issues, st), typed=typed)
    assert changed == ["/"]
    assert new["data_model"]["records"]["rows"] == before["data_model"]["records"]["rows"]   # 4 筆放回來（AC-2 退步的原因）
    assert _routes(new) == _routes(before)
    for i in (1, 2):
        assert _verbatim(new["pages"][i], before["pages"][i])
    assert any("records" in x and "清空" in x for x in said)


def test_pet_round3_typed_gaps_skip_model_and_change_nothing(monkeypatch):
    def no_model(*a, **k):
        raise AssertionError("測試值缺口不該叫模型")
    monkeypatch.setattr(agent, "_call", no_model)
    st = _pet_state("ar3", "v3")
    assert {r["criterion_id"] for r in st["feedback_for"]["issues"]} == {"AC-2", "AC-3", "AC-8"}
    st["feedback_for"]["issues"] = [r for r in st["feedback_for"]["issues"] if r["criterion_id"] != "AC-2"]   # AC-2 是 dev 的
    agent.run(st)
    out = st["design_spec"]
    assert out["changed_pages"] == []
    assert [json.dumps(p, sort_keys=True, ensure_ascii=False) for p in out["pages"]] == \
           [json.dumps(p, sort_keys=True, ensure_ascii=False) for p in PET["v3"]["pages"]]
    assert out["data_model"] == PET["v3"]["data_model"]
    fixed = [v for p in out["pages"] for c in p["components"] for k, v in c.items() if k in ("text", "title", "subtitle", "label")]
    fixed += [v for p in out["pages"] for v in p["copy"].values()]
    assert not any("今天食慾很好" in str(v) or "精神很好有活力" in str(v) for v in fixed)   # 沒有寫成固定文字（placeholder「例：…」可以）
    w = [x for x in out["warnings"] if "今天食慾很好" in x["detail"]]
    assert w and all(x["kind"] == "internal" and x["plain"] == "" for x in w)
    assert "不用寫" in st["messages"][-1]["content"]


# ---------------------------------------------------------------- 1. route／名稱／順序不變、不刪頁
def test_route_rename_reorder_and_delete_are_undone():
    before = _base()
    new = copy.deepcopy(before)
    lst, settings = new["pages"][1], new["pages"][2]
    lst["route"] = "/items"                                                   # 改 route（連結跟著改）
    lst["components"][0]["success_to"] = "/items"
    new["pages"][0]["components"][2]["to"] = "/items?from=home"
    new["nav"][1]["to"] = "/items"
    new["pages"] = [new["pages"][0], lst]                                     # 刪掉設定頁
    new["pages"].insert(0, _pg("/stats", "統計頁", {"type": "chart", "collection": "items"}))   # 新頁放在最前面
    del new["data_model"]["prefs"]
    changed, said = revision.pin(before, new, None)
    assert _routes(new) == ["/", "/list", "/settings", "/stats"]              # 舊頁照原順序，新頁接最後
    assert new["pages"][1]["components"][0]["success_to"] == "/list"
    assert new["pages"][0]["components"][2]["to"] == "/list?from=home"
    assert new["nav"][1]["to"] == "/list"
    assert _verbatim(new["pages"][2], before["pages"][2]) and new["data_model"]["prefs"] == before["data_model"]["prefs"]
    assert changed == ["/", "/stats"]                                         # 首頁的連結多了 ?from=home：真的變了
    assert any("改回 /list" in x for x in said) and any("放回來" in x for x in said)


def test_user_asked_removal_is_allowed_and_listed():
    before = _base()
    new = copy.deepcopy(before)
    new["pages"] = new["pages"][:2]
    st = {"feedback_for": {"issues": [], "user_note": "用不到，請把設定頁拿掉"}}
    drop = revision.removable(before, st)
    assert drop == {"/settings"}
    area = revision.scope(before, [], st)
    changed, _ = revision.pin(before, new, area, remove=drop)
    assert _routes(new) == ["/", "/list"]
    assert changed == ["/settings"]                                           # 刪除的頁也列（架構師 12/21）
    assert all(x["to"] != "/settings" for x in new["nav"])
    assert revision.removable(before, {"feedback_for": {"user_note": "設定頁的字太小"}}) == set()


# ---------------------------------------------------------------- 2. 範圍外的頁逐字沿用
def test_out_of_scope_changes_are_reverted_verbatim():
    before = _base()
    new = copy.deepcopy(before)
    new["pages"][0]["components"][0]["title"] = "模型順手改的"                 # 範圍外
    new["pages"][2] = dict(reversed(list(new["pages"][2].items())))           # 範圍外：內容一樣、欄位順序不同
    new["pages"][1]["components"][1]["subtitle_field"] = "title"              # 範圍內
    changed, said = revision.pin(before, new, {"/list"})
    assert changed == ["/list"]
    assert _verbatim(new["pages"][0], before["pages"][0]) and _verbatim(new["pages"][2], before["pages"][2])
    assert new["pages"][1]["components"][1]["subtitle_field"] == "title"
    assert any("首頁" in x and "沿用上一版" in x for x in said)


def test_out_of_scope_page_keeps_new_version_when_old_one_would_break():
    before = _base()
    new = copy.deepcopy(before)
    new["data_model"]["things"] = new["data_model"].pop("items")             # 範圍內的頁一起改用新集合
    for p in new["pages"][:2]:
        for c in p["components"]:
            if c.get("collection") == "items":
                c["collection"] = "things"
    changed, said = revision.pin(before, new, {"/list"})
    assert new["pages"][0]["components"][1]["collection"] == "things"        # 首頁沿用舊版會連到已經不在的 items
    assert "items" not in new["data_model"]                                   # 不把改名前的集合放回（否則首頁和清單頁各用一個）
    assert changed == ["/", "/list"]
    assert any("對不上" in x and "items" in x for x in said)


def test_unknown_scope_keeps_model_changes_but_still_pins_routes():
    before = _base()
    new = copy.deepcopy(before)
    new["pages"][0]["components"][0]["title"] = "B"
    new["pages"].reverse()
    changed, _ = revision.pin(before, new, None)
    assert _routes(new) == ["/", "/list", "/settings"] and new["pages"][0]["components"][0]["title"] == "B"
    assert changed == ["/"]


# ---------------------------------------------------------------- 3. 示範資料
def test_emptied_rows_come_back_even_in_scope():
    before = _base()
    new = copy.deepcopy(before)
    new["data_model"]["items"]["rows"] = []
    revision.pin(before, new, {"/list", "/"})
    assert new["data_model"]["items"]["rows"] == before["data_model"]["items"]["rows"]


def test_data_only_used_out_of_scope_is_kept_but_in_scope_data_may_change():
    before = _base()
    new = copy.deepcopy(before)
    new["data_model"]["prefs"]["rows"][0]["days"] = "7"                       # 只有設定頁（範圍外）在用
    new["data_model"]["items"]["rows"].append({"id": 3, "title": "丙"})      # 清單頁（範圍內）在用
    revision.pin(before, new, {"/list"})
    assert new["data_model"]["prefs"] == before["data_model"]["prefs"]
    assert len(new["data_model"]["items"]["rows"]) == 3


def test_new_rows_holding_a_typed_value_are_dropped():
    before = _base()
    new = copy.deepcopy(before)
    new["data_model"]["items"]["rows"] += [{"id": 3, "title": "王小明"}, {"id": 4, "title": "丙"}]
    before["data_model"]["items"]["rows"].append({"id": 9, "title": "王小明 "})   # 上一版就有的不動
    new["data_model"]["items"]["rows"].append({"id": 9, "title": "王小明 "})
    _, said = revision.pin(before, new, {"/list"}, typed={"王小明"})
    assert [r["id"] for r in new["data_model"]["items"]["rows"]] == [1, 2, 4, 9]
    assert any("測試值" in x for x in said)


def test_nav_is_pinned_unless_asked_and_new_pages_get_an_entry():
    before = _base()
    new = copy.deepcopy(before)
    new["nav"] = [{"label": "主頁", "to": "/"}, {"label": "統計", "to": "/stats"}]
    new["pages"].append(_pg("/stats", "統計頁", {"type": "chart", "collection": "items"}))
    revision.pin(before, new, {"/list"})
    assert new["nav"] == before["nav"] + [{"label": "統計", "to": "/stats"}]
    again = copy.deepcopy(before)
    again["nav"] = [{"label": "主頁", "to": "/"}]
    revision.pin(before, again, {"/list"}, allow_nav=True)
    assert again["nav"] == [{"label": "主頁", "to": "/"}]
    st = {"idea_brief": {"acceptance_criteria": [{"id": "AC-1", "description": "每一頁頂部都有導覽列"}]}}
    assert revision.wants_nav([{"criterion_id": "AC-1", "note": "/｜V｜導覽列"}], st)


# ---------------------------------------------------------------- 範圍
@pytest.mark.parametrize("note,desc,want", [
    ("/list｜F｜列表沒有更新", "", {"/list"}),
    ("/?state=empty｜V6｜copy.empty", "", {"/"}),
    ("/book/3｜F｜詳情沒顯示", "", {"/book/:id"}),
    ("error｜搜尋｜locator.inputValue: Error（/）", "", {"/"}),
    ("", "在設定頁把天數改成「1」並按儲存", {"/settings"}),
    ("", "在首頁點擊「看清單」", {"/"}),
    ("沒有頁面線索", "按下按鈕後出現提示", None),
])
def test_scope_from_issue(note, desc, want):
    before = _base()
    before["pages"].append(_pg("/book/:id", "書籍詳情", {"type": "detail", "collection": "items"}))
    st = {"idea_brief": {"acceptance_criteria": [{"id": "AC-1", "description": desc}]}, "feedback_for": {}}
    assert revision.scope(before, [{"criterion_id": "AC-1", "note": note}], st) == want


def test_scope_with_user_note():
    before = _base()
    assert revision.scope(before, [], {"feedback_for": {"user_note": "清單頁的卡片太擠"}}) == {"/list"}
    assert revision.scope(before, [], {"feedback_for": {"user_note": "整體字太小"}}) is None


# ---------------------------------------------------------------- 5. 測試值缺口
def _gap_state(desc, plans=None):
    st = {"idea_brief": {"acceptance_criteria": [{"id": "AC-2", "description": desc}]}}
    if plans:
        st["acceptance"] = {"plans": plans}
    return st


def test_typed_value_gaps_are_not_sent_to_the_model():
    st = _gap_state("在清單頁填入姓名「王小明」、學號「123456」並按「儲存」後，列表出現「王小明」")
    issue = {"criterion_id": "AC-2", "note": "/list｜F｜列表出現王小明｜沒出現｜設計規格沒有：「王小明」、「123456」（輸入框的值；placeholder 不算） → 先由 UIUX 補進 DesignSpec（程式判定歸屬）"}
    keep, notes, typed = revision.split_typed_gaps([issue], st, _base())
    assert keep == [] and typed == {"王小明", "123456"}
    assert notes and "測試值" in notes[0]


def test_typed_value_from_the_plan_counts_too():
    st = _gap_state("在清單頁新增一筆後列表出現那一筆",
                    plans={"AC-2": {"steps": [{"action": "fill", "selector": "input", "value": "週末讀書會"}]}})
    issue = {"criterion_id": "AC-2", "note": "/list｜F｜x｜設計規格沒有：「週末讀書會」 → 先由 UIUX 補進 DesignSpec（程式判定歸屬）"}
    keep, _, typed = revision.split_typed_gaps([issue], st, _base())
    assert keep == [] and typed == {"週末讀書會"}


def test_mixed_gap_keeps_the_real_part_only():
    st = _gap_state("在清單頁輸入標題「今天很好」並按「新增」後，列表出現「今天很好」")
    issue = {"criterion_id": "AC-2", "note": "/list｜F｜x｜設計規格沒有：「今天很好」、「新增」（要點擊的元件） → 先由 UIUX 補進 DesignSpec（程式判定歸屬）"}
    keep, notes, _ = revision.split_typed_gaps([issue], st, _base())
    assert len(keep) == 1
    note = keep[0]["note"]
    assert "設計規格沒有：「新增」（要點擊的元件）" in note and "「今天很好」 是驗收時使用者自己輸入的值" in note
    assert "設計規格沒有：「今天很好」" not in note and notes


def test_real_gap_is_untouched():
    st = _gap_state("在首頁點「匯出」後下載檔案")
    issue = {"criterion_id": "AC-2", "note": "/｜F｜x｜設計規格沒有：「匯出」（要點擊的元件） → 先由 UIUX 補進 DesignSpec（程式判定歸屬）"}
    keep, notes, typed = revision.split_typed_gaps([issue], st, _base())
    assert keep == [issue] and notes == [] and typed == set()


def test_typed_gap_stays_when_the_input_never_reaches_a_list():
    spec = _base()
    spec["pages"][1]["components"][1]["collection"] = "prefs"                 # 表單存 items，列表卻顯示 prefs：真的是規格問題
    st = _gap_state("在清單頁輸入標題「今天很好」並按「儲存」後，列表出現「今天很好」")
    issue = {"criterion_id": "AC-2", "note": "/list｜F｜x｜設計規格沒有：「今天很好」 → 先由 UIUX 補進 DesignSpec（程式判定歸屬）"}
    keep, _, _ = revision.split_typed_gaps([issue], st, spec)
    assert len(keep) == 1 and "沒有列表顯示" in keep[0]["note"]


# ---------------------------------------------------------------- 整條流程（LLM_MOCK）
def _designed():
    from backend.agents.uiux.tests.test_mock_chat import TEXTBOOK
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    return st


def test_mock_revise_pins_through_the_whole_pipeline(monkeypatch):
    st = _designed()
    before = copy.deepcopy(st["design_spec"])
    assert "changed_pages" not in before or before["changed_pages"] is None        # 第一次設計：不是修訂
    orig = agent._mock

    def drifted(state=None):
        data = json.loads(orig(state))
        pages = {p["route"]: p for p in data["pages"]}
        pages["/"]["components"].append({"type": "text", "text": "模型順手加的說明"})        # 範圍外
        for p in data["pages"]:
            if p["route"] == "/my":
                p["components"].insert(1, {"type": "text", "text": "交換紀錄會在這裡"})    # 範圍內
        text = json.dumps(data, ensure_ascii=False).replace('"/post"', '"/sell"')         # 改 route（連結一起）
        data = json.loads(text)
        data["pages"].reverse()                                                           # 換順序
        return json.dumps(data, ensure_ascii=False)

    monkeypatch.setattr(agent, "_mock", drifted)
    st.update(task="revise", feedback_for={"issues": [
        {"criterion_id": "AC-4", "status": "fail", "owner": "uiux", "note": "/my｜F｜看不到預約紀錄｜列表沒有那一筆"}]})
    agent.run(st)
    out = st["design_spec"]
    assert _routes(out) == _routes(before)
    old = {p["route"]: p for p in before["pages"]}
    assert _verbatim(out["pages"][0], old["/"])
    assert "/my" in out["changed_pages"] and "/" not in out["changed_pages"] and "/post" not in out["changed_pages"]
    assert all(_verbatim(p, old[p["route"]]) for p in out["pages"] if p["route"] not in out["changed_pages"])
    assert all("/sell" not in json.dumps(x, ensure_ascii=False) for x in (out["pages"], out["nav"]))
    assert any(x["kind"] == "internal" and "（修訂）" in x["detail"] for x in out["warnings"])
    st.update(task="finalize", chosen_style=out["style_options"][0]["id"])
    agent.run(st)
    assert st["design_spec"].get("changed_pages") is None                                  # 只換風格：不是修訂


def test_pin_crash_still_delivers(monkeypatch):
    st = _designed()
    monkeypatch.setattr(revision, "pin", lambda *a, **k: [][1])
    st.update(task="revise", feedback_for={"issues": [{"criterion_id": "AC-4", "owner": "uiux", "note": "/my｜F｜x"}]})
    agent.run(st)
    assert st["design_spec"]["pages"]
    assert any(x["kind"] == "internal" and "revision.pin" in x["detail"] for x in st["design_spec"]["warnings"])


def test_revise_prompt_says_keep_routes_and_pages():
    st = _pet_state("ar2", "v2")
    msg = prompts.revise_messages(st, agent._expand(PET["v2"]), st["feedback_for"]["issues"])[1]["content"]
    assert "route" in msg and "不要刪頁" in msg and "測試值" in msg


def test_guard_internal_notes_are_hidden_from_users():
    guard.start()
    guard.internal("（修訂）頁面「首頁」沿用上一版")
    w = guard.warnings()
    assert w == [{"plain": "", "detail": "（內部說明）（修訂）頁面「首頁」沿用上一版", "kind": "internal"}]
    guard.start()
    assert guard.warnings() == []
