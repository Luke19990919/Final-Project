"""#2 的「誠實 UI」程式檢查（離線，不呼叫模型）。

回歸來源：12/18 使用者實測 prj_fda46e421d（長者用藥語音記錄）——語音頁的按鈕連回自己、文案承諾語音辨識，
以及 Dev B 新增的 voice_input 元件。
"""
import json
from pathlib import Path

from backend.agents.uiux.agent import LLMDesign, design_problems

ROOT = Path(__file__).resolve().parents[4]
VOICE_FIXTURE = ROOT / "poc-runtime" / "fixtures" / "voice_design_spec.json"
MED_ACS = [c["description"] for c in json.loads(
    (ROOT / "backend/agents/uiux/eval/cases/medvoice.json").read_text())["state"]["idea_brief"]["acceptance_criteria"]]
STATES = ["空白：還沒有資料", "載入中：讀取中", "錯誤：讀取失敗"]


def _design(pages, data, nav=None):
    nav = [{"label": n, "to": r} for n, r, _, _ in pages] if nav is None else nav
    return LLMDesign.model_construct(
        user_flow="flowchart LR", nav=nav, style_notes={"clean": "a", "young": "b", "warm": "c"}, recommended_style="clean",
        data_model={k: type("C", (), {"rows": v})() for k, v in data.items()},
        pages=[type("P", (), dict(name=n, route=r, maps_to_feature="x", components=cs, states=p.get("states", STATES),
                                  copy=p.get("copy", {"empty": "還沒有資料", "loading": "讀取中", "error": "讀取失敗"})))()
               for n, r, cs, p in pages])


ROWS = [{"id": 1, "title": "降血壓藥", "status": "已記錄"}, {"id": 2, "title": "維他命C", "status": "已記錄"}]
FORM = {"type": "form", "collection": "records", "default_status": "已記錄", "submit_label": "儲存",
        "success_message": "已儲存", "fields": [{"name": "title", "label": "藥品", "type": "text"}]}
LIST = {"type": "list", "collection": "records", "title_field": "title"}


def _voice_page(extra, copy_=None):
    p = {"copy": copy_} if copy_ else {}
    return [("首頁", "/", [LIST, {"type": "button", "label": "新增", "to": "/voice"}], {}),
            ("語音輸入頁", "/voice", extra + [FORM], p)]


def _hits(ps, word):
    return [x for x in ps if word in x]


def test_button_linking_to_its_own_page_is_caught():
    d = _design(_voice_page([{"type": "button", "label": "🎙️ 點擊開始語音輸入", "to": "/voice"}]), {"records": ROWS})
    assert _hits(design_problems(d), "to 是這一頁自己")


def test_hero_cta_to_own_page_and_query_string_are_caught():
    hero = {"type": "hero", "title": "t", "cta": {"label": "開始", "to": "/voice?x=1"}}
    d = _design(_voice_page([hero]), {"records": ROWS})
    assert _hits(design_problems(d), "to 是這一頁自己")


def test_button_to_other_page_is_fine():
    d = _design(_voice_page([{"type": "button", "label": "看紀錄", "to": "/"}]), {"records": ROWS})
    assert not _hits(design_problems(d), "to 是這一頁自己")


def test_voice_promise_without_component_is_caught_once_per_page():
    copy_ = {"empty": "請點擊麥克風開始說話", "loading": "語音辨識處理中...", "error": "語音辨識失敗"}
    d = _design(_voice_page([{"type": "text", "text": "請說出藥品名稱"}], copy_), {"records": ROWS})
    hits = _hits(design_problems(d), "承諾了 POC 做不到的語音輸入")
    assert len(hits) == 1 and "處文案" in hits[0]


def test_honestly_labelled_simulation_is_allowed():
    d = _design(_voice_page([{"type": "text", "text": "模擬語音輸入（Demo）：請在下方輸入，正式版支援麥克風"}]), {"records": ROWS})
    assert not _hits(design_problems(d), "承諾了 POC")


def test_voice_copy_is_allowed_when_voice_input_is_on_the_page():
    vi = {"type": "voice_input", "target": "title", "sample_text": "降血壓藥和維他命C", "label": "按住說話"}
    copy_ = {"empty": "請點擊麥克風開始說話", "loading": "語音辨識中", "error": "語音辨識失敗"}
    d = _design(_voice_page([vi], copy_), {"records": ROWS})
    assert design_problems(d) == []


def test_photo_and_push_promises_are_caught_but_feature_words_are_not():
    t = [{"type": "text", "text": "拍照上傳健保卡就能自動帶入"}, {"type": "text", "text": "時間到會推播即時通知您"},
         {"type": "text", "text": "已通知賣家，請等待回覆"}, {"type": "section_title", "text": "語音輸入"}]
    ps = design_problems(_design(_voice_page(t), {"records": ROWS}))
    assert _hits(ps, "拍照／掃描辨識") and _hits(ps, "推播／即時通知")
    assert not any("已通知賣家" in x for x in ps) and not _hits(ps, "語音輸入（沒有")


def test_auto_fill_is_fine_with_ref_collection():
    form = dict(FORM, ref_collection="records", ref_label="藥品")
    d = _design([("首頁", "/", [LIST, {"type": "button", "label": "新增", "to": "/add"}], {}),
                 ("新增", "/add", [{"type": "text", "text": "從紀錄進來就會自動帶入藥品"}, form], {})], {"records": ROWS})
    assert not _hits(design_problems(d), "承諾了 POC")


def test_voice_input_target_must_be_a_field_of_a_form_on_the_same_page():
    vi = {"type": "voice_input", "target": "drug", "sample_text": "", "label": "按住說話"}
    ps = design_problems(_design(_voice_page([vi]), {"records": ROWS}))
    assert _hits(ps, "target='drug'") and _hits(ps, "要有 sample_text")


def test_voice_ac_requires_voice_input_and_quoted_sample_text():
    ps = design_problems(_design(_voice_page([]), {"records": ROWS}), None, None, MED_ACS)
    assert _hits(ps, "沒有 voice_input")
    vi = {"type": "voice_input", "target": "title", "sample_text": "感冒藥", "label": "按住說話"}
    ps = design_problems(_design(_voice_page([vi]), {"records": ROWS}), None, None, MED_ACS)
    assert _hits(ps, "sample_text 設成「降血壓藥和維他命C」")


def test_dev_b_voice_fixture_has_no_voice_or_honesty_problems():
    sp = json.loads(VOICE_FIXTURE.read_text())
    pages = [(p["name"], p["route"], [c for c in p["components"] if isinstance(c, dict)], {}) for p in sp["pages"]]
    ps = design_problems(_design(pages, {k: v["rows"] for k, v in sp["data_model"].items()}))
    assert not [x for x in ps if "voice_input" in x or "承諾了 POC" in x or "這一頁自己" in x]


def test_only_the_collection_the_ac_says_starts_empty_may_be_empty():
    home_copy = {"empty": "尚無用藥紀錄，請點擊下方語音按鈕新增", "loading": "讀取中", "error": "讀取失敗"}
    vi = {"type": "voice_input", "target": "title", "sample_text": "降血壓藥和維他命C", "label": "按住說話"}
    rem_form = {"type": "form", "collection": "reminders", "default_status": "已啟用", "submit_label": "新增",
                "success_message": "已新增", "fields": [{"name": "time", "label": "時間", "type": "text"}]}
    pages = [("首頁", "/", [LIST, {"type": "button", "label": "新增", "to": "/voice"}], {"copy": home_copy}),
             ("語音輸入頁", "/voice", [vi, FORM], {}),
             ("提醒", "/reminders", [{"type": "list", "collection": "reminders", "title_field": "time"}, rem_form], {})]
    one = [{"id": 1, "time": "08:00", "status": "已啟用"}]
    ps = design_problems(_design(pages, {"records": [], "reminders": one}), None, None, MED_ACS)
    rows_msg = _hits(ps, "至少 2 筆假資料")
    assert len(rows_msg) == 1 and "reminders" in rows_msg[0] and "records" not in rows_msg[0]
    ps = design_problems(_design(pages, {"records": [], "reminders": one * 2}), None, None, MED_ACS)
    assert not _hits(ps, "data_model")
    # 沒有這種驗收條件時，空集合照樣要假資料
    assert _hits(design_problems(_design(pages, {"records": [], "reminders": one * 2})), "data_model.records")


def test_list_on_empty_collection_may_use_form_fields():
    vi = {"type": "voice_input", "target": "title", "sample_text": "降血壓藥和維他命C", "label": "按住說話"}
    lst = {"type": "list", "collection": "records", "title_field": "title", "badge_field": "status"}
    pages = [("首頁", "/", [lst, {"type": "button", "label": "新增", "to": "/voice"}],
              {"copy": {"empty": "尚無用藥紀錄，請點擊下方語音按鈕新增", "loading": "讀取中", "error": "讀取失敗"}}),
             ("語音輸入頁", "/voice", [vi, FORM], {})]
    ps = design_problems(_design(pages, {"records": []}), None, None, MED_ACS)
    assert [x for x in ps if not x.startswith(("驗收條件 AC", "驗收條件 第", "（C10）驗收條件"))] == []   # 只驗空集合規則；這份小設計本來就沒涵蓋全部 AC


def test_saved_good_specs_are_not_flagged():
    res = ROOT / "backend/agents/uiux/eval/results"
    files = [res / "20261213-1832-live-textbook.design_spec.json", res / "20261213-1700-live-coffee.design_spec.json",
             res / "20261213-1832-live-petsitting.design_spec.json", ROOT / "poc-runtime/fixtures/coffee_design_spec.json",
             ROOT / "poc-runtime/fixtures/petsitting_design_spec.json"]
    for f in files:
        sp = json.loads(f.read_text())
        pages = [(p["name"], p["route"], [c for c in p["components"] if isinstance(c, dict)],
                  {"copy": p.get("copy") or {"empty": "a", "loading": "b", "error": "c"}, "states": p.get("states") or STATES})
                 for p in sp["pages"]]
        ps = design_problems(_design(pages, {k: v["rows"] for k, v in sp["data_model"].items()}))
        assert not [x for x in ps if "承諾了 POC" in x or "這一頁自己" in x or "voice_input" in x], (f.name, ps)


def test_voice_page_must_be_in_nav():
    """Dev B 12/18 V1：語音頁是主要入口，只能靠首頁按鈕進去不夠。"""
    vi = {"type": "voice_input", "target": "title", "sample_text": "降血壓藥和維他命C", "label": "按住說話"}
    pages = _voice_page([vi])
    assert _hits(design_problems(_design(pages, {"records": ROWS}, nav=[{"label": "首頁", "to": "/"}])), "請放進 nav")
    assert not _hits(design_problems(_design(pages, {"records": ROWS})), "請放進 nav")


def test_simulated_voice_constraint_from_pm_requires_voice_input():
    """#0 在 constraints 寫「POC 以模擬方式呈現：語音輸入：…」時，就算功能名稱和驗收條件沒寫「語音」，也要有 voice_input。"""
    from backend.agents.uiux.agent import needs_voice
    brief = {"constraints": ["POC 以模擬方式呈現：語音輸入：瀏覽器支援且允許麥克風時會嘗試真的語音辨識；不支援或未授權時，按下麥克風會填入標示「模擬」的示範內容"]}
    assert needs_voice(brief) and not needs_voice({"constraints": ["假設：採用手機 App 介面呈現"]}) and not needs_voice(None)
    plain = _design(_voice_page([]), {"records": ROWS})
    assert _hits(design_problems(plain, None, None, [], True), "沒有 voice_input")
    assert not _hits(design_problems(plain, None, None, [], False), "沒有 voice_input")
