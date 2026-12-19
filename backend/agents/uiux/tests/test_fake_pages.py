"""#2 禁止假頁面＋新元件（export_download／copy_button／ai_result／tag_editor）檢查（離線，不呼叫模型）。

回歸來源：12/19 使用者最近兩個真實專案——test4 prj_a7a41c5c15（fixtures/t4_v2）與 test3 prj_de182278a6（fixtures/med3_v3）——
「匯出為 Markdown 筆記」「AI 自動生成標籤」「拍照辨識藥袋」等頁只有文字和換頁按鈕，「立即匯出紀錄」只會導到 /medicines，
vocabulary_gaps 卻是 0 筆：做不到的功能被默默做成假頁面。
fixtures/t4_fixed、med3_full＝用 Dev B 12/19 新元件修好的版本（要 0 問題）。
"""
import json
from pathlib import Path

from backend.agents.uiux.agent import COMPONENT_TYPES, LLMDesign, _fake_page_problems, design_problems
from backend.agents.uiux.prompts import COMPONENT_VOCAB, SYSTEM
from backend.agents.uiux.tests.test_ac_coverage import RESULTS, ROOT, _ac, _brief, _fixture, _hits, _problems

FAKE = "假頁面"


def _design(sp: dict) -> LLMDesign:
    """同 test_ac_coverage._design，但保留 maps_to_feature（功能層級檢查要用）。"""
    return LLMDesign.model_construct(
        user_flow="flowchart LR", nav=sp.get("nav", []), app_name=sp.get("app_name", ""),
        style_notes={"clean": "a", "young": "b", "warm": "c"}, recommended_style="clean",
        data_model={k: type("C", (), {"rows": v["rows"]})() for k, v in sp["data_model"].items()},
        pages=[type("P", (), dict(name=p["name"], route=p["route"], purpose=p.get("purpose", ""), maps_to_feature=p.get("maps_to_feature", "x"),
                                  components=[c for c in p["components"] if isinstance(c, dict)],
                                  states=["空白：a", "載入中：b", "錯誤：c"], copy={"empty": "a", "loading": "b", "error": "c"}))()
               for p in sp["pages"]])


def _spec(*pages, data=None, nav=None):
    data = data or {"notes": {"rows": [{"id": 1, "title": "斷食筆記", "body": "16:8", "tags": ["健康"]},
                                       {"id": 2, "title": "React 效能", "body": "先量測", "tags": ["工程"]}]}}
    pages = [{"name": "首頁", "route": "/", "components": [{"type": "list", "collection": "notes", "title_field": "title"}]}] + list(pages)
    return {"nav": nav if nav is not None else [{"label": p["name"], "to": p["route"]} for p in pages], "data_model": data, "pages": pages}


def _fake(sp: dict) -> list[str]:
    return _fake_page_problems(_design(sp))


# ---------------------------------------------------------------- 兩個真實專案要抓到
def test_t4_last_spec_fake_pages_are_caught():
    ps = _fake(_fixture("t4_v2"))
    for name in ("右鍵選單分析文字", "彈出分析視窗", "匯出為 Markdown 筆記", "AI 自動生成標籤"):
        assert _hits(ps, f"頁面「{name}」名稱寫"), name
    assert _hits(ps, "按鈕「複製 Markdown 格式」寫「複製／分享」卻只連到「AI 自動生成標籤」")
    assert _hits(ps, "按鈕「執行 AI 自動標籤」")
    assert _hits(_fake(_fixture("t4_v2")), "用 export_download") and _hits(ps, "用 ai_result")
    # AC-4「點擊新增標籤按鈕」沒有引號也要抓：知識卡片庫沒有 tag_editor
    assert _hits(_problems(_fixture("t4_v2"), _brief("readcards")), "驗收條件 AC-4 要「新增標籤」")


def test_med3_last_spec_fake_pages_are_caught():
    ps = _fake(_fixture("med3_v3"))
    assert _hits(ps, "頁面「拍照辨識藥袋」名稱寫「拍照／辨識」")
    assert _hits(ps, "頁面「匯出服藥紀錄給醫生看」名稱寫「匯出／下載」")
    assert _hits(ps, "按鈕「立即匯出紀錄（示範版）」寫「匯出／下載」卻只連到「藥品清單」")


def test_fixed_specs_with_new_components_pass():
    assert _problems(_fixture("t4_fixed"), _brief("readcards")) == []
    assert _problems(_fixture("med3_full"), _brief("medphoto")) == []
    types = {c.get("type") for p in _fixture("t4_fixed")["pages"] for c in p["components"]}
    assert {"ai_result", "export_download", "copy_button", "tag_editor"} <= types


def test_known_good_specs_have_no_fake_pages():
    good = [RESULTS / f"{n}.design_spec.json" for n in
            ("20261213-1700-live-textbook", "20261213-1832-live-textbook", "20261213-1825-live-textbook", "20261213-1700-live-coffee",
             "20261213-1700-live-petsitting", "20261213-1832-live-petsitting", "20261218-2138-live-medvoice")]
    good += [ROOT / f"poc-runtime/fixtures/{n}_design_spec.json" for n in ("coffee", "petsitting", "voice", "medphoto", "tools", "demo")]
    good += [ROOT / "backend/agents/uiux/examples/demo_llm_output.json", ROOT / "backend/agents/uiux/examples/demo_design_spec.json"]
    for f in good:
        assert _fake(json.loads(f.read_text())) == [], f.name


# ---------------------------------------------------------------- 規則細節
def test_page_named_with_action_needs_a_component_or_custom_gap():
    page = {"name": "匯出筆記", "route": "/export", "components": [{"type": "list", "collection": "notes", "title_field": "title"},
                                                               {"type": "button", "label": "前往首頁", "to": "/"}]}
    assert _hits(_fake(_spec(page)), "頁面「匯出筆記」名稱寫「匯出／下載」")
    ok = dict(page, components=page["components"] + [{"type": "export_download", "collection": "notes", "label": "匯出"}])
    assert _fake(_spec(ok)) == []
    gap = dict(page, components=page["components"] + [{"type": "custom", "name": "匯出 PDF", "description": "產生 PDF", "acceptance_ids": []}])
    assert _fake(_spec(gap)) == []                                                    # 誠實標成缺口就可以


def test_result_page_reached_from_the_action_page_is_not_fake():
    act = {"name": "AI 摘要", "route": "/ai", "components": [
        {"type": "ai_result", "samples": ["斷食筆記"], "replies": [{"keywords": ["斷食"], "text": "重點：營養均衡"}]},
        {"type": "button", "label": "前往分析結果", "to": "/ai/result"}]}
    res = {"name": "分析紀錄", "route": "/ai/result", "components": [{"type": "list", "collection": "notes", "title_field": "title"}]}
    assert _fake(_spec(act, res)) == []                                               # 「分析紀錄」從有 ai_result 的頁連過來
    assert _hits(_fake(_spec(res)), "頁面「分析紀錄」名稱寫「AI 分析／生成」")          # 單獨存在就是假頁面


def test_feature_name_is_checked_when_the_page_was_renamed():
    page = {"name": "設定頁", "route": "/settings", "maps_to_feature": "雙向即時語音對話",
            "components": [{"type": "form", "collection": "notes", "fields": [{"name": "title", "label": "名稱"}]}]}
    assert _hits(_fake(_spec(page)), "功能「雙向即時語音對話」（頁面 設定頁）寫「語音」")


def test_list_and_detail_pages_are_not_asked_to_create():
    pages = [{"name": "我的預約", "route": "/bookings", "components": [{"type": "list", "collection": "notes", "title_field": "title"}]},
             {"name": "預約詳情", "route": "/bookings/:id", "components": [{"type": "detail", "collection": "notes", "title_field": "title"}]}]
    assert _fake(_spec(*pages)) == []


def test_action_button_must_reach_a_page_that_does_it():
    exp = {"name": "匯出", "route": "/export", "components": [{"type": "export_download", "collection": "notes", "label": "下載"}]}
    home_btn = lambda to: {"name": "筆記", "route": "/notes", "components": [{"type": "button", "label": "立即匯出", "to": to}]}
    assert _fake(_spec(exp, home_btn("/export"))) == []
    assert _hits(_fake(_spec(exp, home_btn("/"))), "按鈕「立即匯出」寫「匯出／下載」卻只連到「首頁」")
    assert _fake(_spec(exp, dict(home_btn("/"), components=[{"type": "button", "label": "前往匯出", "to": "/"}]))) == []


def test_ac_action_needs_component_on_the_named_page():
    sp = _spec({"name": "筆記庫", "route": "/notes", "components": [{"type": "list", "collection": "notes", "title_field": "title"}]})
    brief = _ac("AC-3", "在筆記庫頁點擊新增標籤按鈕並輸入「讀書」後，該筆記顯示「讀書」標籤")
    assert _hits(_problems(sp, brief), "驗收條件 AC-3 要「新增標籤」，但頁面「筆記庫」")
    sp["pages"][1]["components"].append({"type": "tag_editor", "collection": "notes"})
    assert not _hits(_problems(sp, brief), "AC-3")                                    # tag_editor 新增的標籤＝使用者輸入的值
    assert _hits(_problems(_spec(), _ac("AC-5", "點擊「匯出」按鈕後下載 Markdown 檔")), "要「匯出／下載」")


# ---------------------------------------------------------------- 新元件寫法與覆蓋檢查
def test_new_components_are_in_vocab_and_prompt():
    for t in ("export_download", "copy_button", "ai_result", "tag_editor"):
        assert t in COMPONENT_TYPES and f'"type":"{t}"' in COMPONENT_VOCAB
    assert "不要做假頁面" in SYSTEM and "此功能尚未實作" in COMPONENT_VOCAB


def test_tool_component_format_problems():
    bad = {"name": "工具", "route": "/tools", "components": [
        {"type": "export_download", "collection": "notes", "format": "pdf", "fields": [{"field": "nope", "label": "x"}]},
        {"type": "copy_button", "label": "複製"},
        {"type": "ai_result", "samples": ["今天天氣"], "replies": [{"keywords": ["斷食"], "text": "重點"}], "save_to": "nope"},
        {"type": "tag_editor", "collection": "notes", "tags_field": "labels"}]}
    ps = _problems(_spec(bad), {})
    for word in ("format 只能是", "export_download 的 fields", "copy_button 要指定複製什麼", "samples 沒有一段含 replies 的關鍵字",
                 "save_to='nope' 不在 data_model", "tag_editor 引用了不存在的欄位 ['labels']"):
        assert _hits(ps, word), word
    assert _hits(_problems(_spec({"name": "AI", "route": "/ai", "components": [{"type": "ai_result"}]}), {}), "ai_result 要有 replies")


def test_coverage_counts_new_component_texts():
    page = {"name": "AI 摘要", "route": "/ai", "components": [
        {"type": "ai_result", "button_label": "產生摘要", "samples": ["斷食可以控制體重"],
         "replies": [{"keywords": ["斷食"], "text": "重點：斷食要搭配均衡營養"}], "save_to": "notes", "save_label": "存成筆記"},
        {"type": "copy_button", "label": "複製摘要", "text": "重點"}]}
    brief = _ac("AC-2", "在 AI 摘要頁輸入「斷食可以控制體重」並點擊「產生摘要」後，顯示「重點：斷食要搭配均衡營養」，點擊「存成筆記」與「複製摘要」都有反應")
    assert not _hits(_problems(_spec(page), brief), "AC-2")
    ps = _problems(_spec(dict(page, components=page["components"][:1])), brief)
    assert _hits(ps, "「複製摘要」")                                                    # 拿掉 copy_button 就找不到


def test_added_tag_must_not_preexist_in_tag_arrays():
    page = {"name": "筆記庫", "route": "/notes", "components": [{"type": "tag_editor", "collection": "notes"}]}
    brief = _ac("AC-4", "在筆記庫頁新增標籤「健康」後，該筆記顯示「健康」標籤")
    assert _hits(_problems(_spec(page), brief), "要在操作後才出現「健康」")              # tags 陣列裡一開始就有「健康」
    assert not _hits(_problems(_spec(page), _ac("AC-4", "在筆記庫頁新增標籤「讀書」後，該筆記顯示「讀書」標籤")), "AC-4")


def test_save_button_that_only_changes_page_is_fake():
    btn = lambda to: {"name": "分析", "route": "/a", "components": [{"type": "button", "label": "儲存到卡片庫", "to": to}]}
    lib = {"name": "卡片庫", "route": "/lib", "components": [{"type": "list", "collection": "notes", "title_field": "title"}]}
    assert _hits(_fake(_spec(lib, btn("/lib"))), "按鈕「儲存到卡片庫」寫「儲存／送出」")       # Dev B 巡檢判 nav_only_action
    form = {"name": "新增", "route": "/new", "components": [{"type": "form", "collection": "notes", "fields": [{"name": "title"}]}]}
    assert not _hits(_fake(_spec(lib, form, btn("/new"))), "儲存到卡片庫")                  # 連到真的有表單的頁


def test_search_plus_tag_editor_alone_supports_add_tag_then_search():
    """Dev B 12/19：tag_editor 改用 useFiltered，同頁 search 也篩它的列表——不用另外放 card_grid。"""
    page = {"name": "筆記庫", "route": "/notes", "components": [{"type": "search"}, {"type": "tag_editor", "collection": "notes"}]}
    brief = _ac("AC-4", "在筆記庫頁新增標籤「讀書」後，搜尋框輸入「讀書」時列表只顯示「斷食筆記」")
    assert not _hits(_problems(_spec(page), brief), "AC-4")
    data = {"notes": {"rows": [{"id": 1, "title": "斷食筆記", "tags": ["健康"]}, {"id": 2, "title": "讀書計畫", "tags": ["讀書"]}]}}
    ps = _problems(_spec(page, data=data), brief)
    assert _hits(ps, "也會被搜到") and _hits(ps, "要在操作後才出現「讀書」")             # 第 2 筆標題、標籤都含「讀書」
