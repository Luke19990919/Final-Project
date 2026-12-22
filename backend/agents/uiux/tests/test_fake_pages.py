"""#2 禁止假頁面＋新元件（export_download／copy_button／ai_result／tag_editor）檢查（離線，不呼叫模型）。

回歸來源：12/19 使用者最近兩個真實專案——test4 prj_a7a41c5c15（fixtures/t4_v2）與 test3 prj_de182278a6（fixtures/med3_v3）——
「匯出為 Markdown 筆記」「AI 自動生成標籤」「拍照辨識藥袋」等頁只有文字和換頁按鈕，「立即匯出紀錄」只會導到 /medicines，
vocabulary_gaps 卻是 0 筆：做不到的功能被默默做成假頁面。
fixtures/t4_fixed、med3_full＝用 Dev B 12/19 新元件修好的版本（要 0 問題）。
"""
import json
from pathlib import Path

from backend.agents.uiux.agent import COMPONENT_TYPES, LLMDesign, _fake_page_problems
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
    from backend.agents.uiux.tests.test_ac_coverage import _main_field_gap
    assert _main_field_gap(_problems(_fixture("med3_full"), _brief("medphoto")), "提醒標題") == []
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
    brief = _ac("AC-4", "在筆記庫頁的「斷食筆記」新增標籤「健康」後，該筆記顯示「健康」標籤")
    assert _hits(_problems(_spec(page), brief), "要在操作後才出現「健康」")              # 被點名那筆的 tags 陣列一開始就有「健康」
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
    assert _hits(ps, "也會被搜到")                                                      # 第 2 筆標題、標籤都含「讀書」


# ---------------------------------------------------------------- test6（PM 12/19 第五次實測）
def _t6():
    import pathlib
    here = pathlib.Path(__file__).parent / "fixtures"
    return json.loads((here / "t6_design_spec.json").read_text(encoding="utf-8")), \
        json.loads((here / "t6_brief.json").read_text(encoding="utf-8"))


T6_FEATS = ["選取示範文章段落並用AI查詢翻譯", "手動分類與加標籤筆記", "檢視歷史查詢紀錄列表", "一鍵匯出筆記為文字檔", "點擊朗讀選取文字發音"]


def _t6_check(sp):
    from backend.agents.uiux import agent, prompts
    brief = _t6()[1]
    st = {"idea_brief": brief, "selected_mvp": [{"title": f} for f in T6_FEATS]}
    acs = brief["acceptance_criteria"]
    m = type("Chk", (agent.LLMDesign,), {"_features": prompts.features(st), "_ac_ids": [a["id"] for a in acs],
                                         "_ac_texts": [a["description"] for a in acs], "_ai_talk": agent.needs_ai_talk(st)})
    d = {k: sp[k] for k in ("app_name", "summary", "user_flow", "nav", "data_model", "pages") if k in sp}
    d["style_notes"] = {"clean": "a", "young": "b", "warm": "c"}
    try:
        return m.model_validate(d), []
    except Exception as e:                       # pydantic ValidationError：訊息裡逐行列出問題
        return None, [l.strip("- ").strip() for l in str(e).splitlines() if "驗收條件" in l or "功能「" in l or "頁面「" in l]


def _t6_page(sp, route):
    return next(p for p in sp["pages"] if p["route"] == route)


def _t6_nocustom(sp):
    pg = _t6_page(sp, "/tags")
    pg["components"] = [c for c in pg["components"] if c["type"] != "custom"]
    return sp


def test_t6_filter_pick_is_a_data_value_not_a_button():
    """AC-8「在篩選下拉選單點擊「職場英文」標籤後…」：選項由資料（含 tags 陣列）產生，不要求按鈕 label。"""
    sp, _ = _t6()
    assert _t6_check(sp)[0] is not None                                           # 實測最後一版（用 custom 繞過）照樣過
    no_data = _t6_nocustom(json.loads(json.dumps(sp)))                             # 拿掉 custom、資料沒有任何「職場英文」
    _, ps = _t6_check(no_data)
    assert ps and all("按鈕 label" not in p for p in ps) and "要在篩選裡點「職場英文」" in ps[0] and "AC-8" in ps[0]
    ok = _t6_nocustom(json.loads(json.dumps(sp)))
    ok["data_model"]["history"]["rows"][1]["tags"] = ["效率", "職場英文"]           # 一筆帶、一筆不帶 → 篩選和 AC-2 加標籤都驗得出來
    assert _t6_check(ok)[0] is not None
    every = _t6_nocustom(json.loads(json.dumps(sp)))
    for r in every["data_model"]["history"]["rows"]:
        r["tags"] = r["tags"] + ["職場英文"]
    _, ps = _t6_check(every)
    assert any("AC-2 要在操作後才出現「職場英文」" in p for p in ps)                 # 每一筆都已經有 → AC-2 看不出加成功


def test_filter_pick_needs_a_filter_and_display_tag_is_not_a_pick():
    from backend.agents.uiux.agent import _filter_picks
    assert _filter_picks("在篩選下拉選單點擊「職場英文」標籤後，列表僅顯示包含該標籤的紀錄項目") == {"職場英文"}
    assert _filter_picks("點選「科技」分類後只顯示科技文章") == {"科技"}
    assert not _filter_picks("點擊新增標籤按鈕並輸入「職場英文」後，該筆記錄下方顯示「職場英文」標籤")
    assert not _filter_picks("在右鍵選單點擊「AI 查詢」後顯示翻譯")                       # 右鍵選單是按鈕
    sp = _spec({"name": "清單", "route": "/list", "components": [{"type": "list", "collection": "notes", "title_field": "title"}]},
               data={"notes": {"rows": [{"id": 1, "title": "a", "tags": ["科技"]}, {"id": 2, "title": "b", "tags": ["效率"]}]}})
    hit = _hits(_problems(sp, _ac("AC-8", "在篩選下拉選單點擊「科技」標籤後，列表僅顯示包含該標籤的紀錄")), "要在篩選裡點「科技」")
    assert hit and "沒有篩選元件" in hit[0]


def test_t6_feature_map_near_miss_is_fixed_locally():
    """實測：最後一版頁名「歷史紀錄列表」，maps_to_feature 沒照抄「檢視歷史查詢紀錄列表」→ 連續失敗。現在本地修正，不佔重寫次數。"""
    sp, _ = _t6()
    for wrong in ("歷史紀錄列表", "歷史查詢紀錄", "手動分類與加標籤筆記"):          # 寫頁名／寫短／寫成已有別頁的功能
        bad = json.loads(json.dumps(sp))
        _t6_page(bad, "/history")["maps_to_feature"] = wrong
        m, ps = _t6_check(bad)
        assert m is not None, (wrong, ps)
        assert next(p for p in m.pages if p.route == "/history").maps_to_feature == "檢視歷史查詢紀錄列表"
    bad = json.loads(json.dumps(sp))                                                # 認不出來時：訊息指名要照抄、該改哪頁或新增一頁
    _t6_page(bad, "/history")["maps_to_feature"] = "瀏覽過去內容"
    _t6_page(bad, "/history")["name"] = "瀏覽過去內容"
    _, ps = _t6_check(bad)
    msg = [p for p in ps if "功能「檢視歷史查詢紀錄列表」沒有任何頁面對應" in p]
    assert msg and "一字不差照抄" in msg[0] and "新增一頁" in msg[0]


# ---------------------------------------------------------------- revise 不能改壞已通過的驗收（PM 12/20，test6 v2→v3：4/9 退步）
def _t6_revise_state(plans=None):
    """照 graph._after_verify 組 state：feedback_for.issues＝失敗項目、keep_passing＝通過的需求驗收。"""
    _, brief = _t6()
    ar = json.loads((Path(__file__).parent / "fixtures" / "t6_ar_v2.json").read_text(encoding="utf-8"))
    desc = {c["id"]: c["description"] for c in brief["acceptance_criteria"]}
    st = {"idea_brief": brief, "acceptance_report": ar,
          "feedback_for": {"issues": [r for r in ar["results"] if r["status"] == "fail"],
                           "keep_passing": [{"id": r["criterion_id"], "description": desc[r["criterion_id"]]}
                                            for r in ar["results"] if r["status"] == "pass"]}}
    if plans:
        st["acceptance"] = {"plans": plans}
    return st


def _keep_check(after: dict, before: dict, st: dict) -> list[str]:
    from backend.agents.uiux.agent import _keep_passing_problems, keep_passing, revise_targets
    return _keep_passing_problems(_design(after), before, keep_passing(st), revise_targets(st))


def _t6_v3():
    return json.loads((Path(__file__).parent / "fixtures" / "t6_v3_design_spec.json").read_text(encoding="utf-8"))


def test_t6_revise_must_not_replace_data_used_by_passing_ac():
    v2, _ = _t6()
    st = _t6_revise_state()
    ps = _keep_check(_t6_v3(), v2, st)
    assert len(ps) == 1 and "AC-3" in ps[0] and "「Machine Learning」" in ps[0] and "新增一筆" in ps[0]   # 實測 v3 把它換成 Artificial Intelligence
    good = json.loads(json.dumps(v2))                                     # 正確修法：原資料不動，在既有資料加值
    good["pages"] = _t6_v3()["pages"]
    good["data_model"]["history"]["rows"][1]["tags"] = ["效率", "職場英文"]
    assert _keep_check(good, v2, st) == []
    added = json.loads(json.dumps(v2))                                    # 或新增一筆
    added["data_model"]["history"]["rows"].append({**_t6_v3()["data_model"]["history"]["rows"][0], "id": 3})
    assert _keep_check(added, v2, st) == []


def test_keep_uses_frozen_acceptance_plan_values():
    """#1 下一輪沿用上一輪的測試步驟：計畫裡 assert 的字（不在 AC 引號裡）所在的那筆也不能換掉。"""
    v2, _ = _t6()
    gone = json.loads(json.dumps(v2))
    gone["data_model"]["history"]["rows"][1]["title"] = "Efficiency"         # Productivity 改名
    assert _keep_check(gone, v2, _t6_revise_state()) == []                   # 沒有計畫、AC 也沒提到 → 不擋
    plans = {"AC-6": {"steps": [{"action": "assert_text", "value": "Productivity"}]},
             "AC-2": {"steps": [{"action": "click", "selector": "text=\"新增標籤\""}]}}
    ps = _keep_check(gone, v2, _t6_revise_state(plans))
    assert ps and "AC-6" in ps[0] and "「Productivity」" in ps[0]


def test_keep_card_fields_and_needed_components():
    v2, _ = _t6()
    st = _t6_revise_state()
    more = json.loads(json.dumps(v2))                                       # 卡片多塞欄位 → AC-5／AC-9 會壞
    _t6_page(more, "/history")["components"][3]["meta"].append({"field": "id", "label": "編號"})
    ps = _keep_check(more, v2, st)
    assert ps and "AC-5" in ps[0] and "card_grid" in ps[0] and "改回原本" in ps[0]
    st_card = _t6_revise_state()                                             # 這次的問題就是卡片 → 准改
    st_card["feedback_for"]["user_note"] = "卡片不要顯示日期"
    assert not [p for p in _keep_check(more, v2, st_card) if "card_grid" in p]
    no_search = json.loads(json.dumps(v2))                                  # AC-3 要搜尋框，整個拿掉
    for pg in no_search["pages"]:
        pg["components"] = [c for c in pg["components"] if c["type"] != "search"]
    assert any("AC-3" in p and "搜尋框" in p for p in _keep_check(no_search, v2, st))


def test_keep_allows_changing_rows_the_failing_ac_is_about():
    from backend.agents.uiux.agent import _keep_passing_problems
    before = {"data_model": {"notes": {"rows": [{"id": 1, "title": "讀書計畫", "tags": ["讀書"]}, {"id": 2, "title": "斷食筆記", "tags": ["健康"]}]}},
              "pages": [{"name": "首頁", "route": "/", "components": [{"type": "search"}, {"type": "list", "collection": "notes"}]}]}
    after = json.loads(json.dumps(before))
    after["data_model"]["notes"]["rows"][0]["title"] = "時間管理"
    keep = [{"id": "AC-1", "description": "在首頁搜尋「讀書計畫」後列表只顯示一筆"}]
    assert _keep_passing_problems(_design(after), before, keep, "")                         # 通過的 AC 會找它 → 擋
    assert not _keep_passing_problems(_design(after), before, keep, "AC-2 搜尋「讀書」後只顯示斷食筆記")  # 失敗的 AC 就是針對它 → 准改


def test_tag_added_then_filtered_in_same_ac_is_clickable():
    """Dev B 12/20：FilterBar 選項執行期動態產生，同一條 AC 先新增標籤「X」再篩選 X，資料裡沒有 X 也點得到。"""
    v2, _ = _t6()
    sp = _t6_nocustom(json.loads(json.dumps(v2)))
    ac = "在筆記與標籤頁新增標籤「職場英文」後，在篩選下拉選單點擊「職場英文」標籤，列表僅顯示該筆紀錄"
    assert not _hits(_problems(sp, _ac("AC-8", ac)), "篩選裡點")
    only_pick = "在篩選下拉選單點擊「職場英文」標籤後，列表僅顯示包含該標籤的紀錄項目"            # 沒先新增 → 資料要有
    assert _hits(_problems(sp, _ac("AC-8", only_pick)), "要在篩選裡點「職場英文」")


def test_revise_prompt_lists_passing_acs_and_keeps_rest():
    from backend.agents.uiux import prompts
    v2, _ = _t6()
    st = _t6_revise_state()
    msg = prompts.revise_messages(st, v2, st["feedback_for"]["issues"])[1]["content"]
    assert "上一輪已通過的驗收條件（不能改壞" in msg and "- AC-3｜" in msg and "只改跟上面問題有關的部分" in msg
    assert "不要替換或刪掉原有資料" in msg


def test_revise_wires_keep_passing_and_targets_into_validator(monkeypatch):
    from backend.agents.common import llm
    from backend.agents.uiux import agent
    seen = {}

    def fake(_llm, messages, model, retries, state):
        seen.update(keep=model._keep, targets=model._targets)
        raise llm.LLMError("stop")

    monkeypatch.setattr(agent, "_complete_lite", fake)
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    v2, _ = _t6()
    st = {**_t6_revise_state(plans={"AC-3": {"steps": [{"action": "assert_text", "value": "Machine Learning"}]}}),
          "task": "revise", "design_spec": v2}
    try:
        agent._revise(st)
    except llm.LLMError:
        pass
    assert [k["id"] for k in seen["keep"]] == ["AC-1", "AC-2", "AC-3", "AC-4", "AC-5", "AC-6", "AC-9"]
    assert "Machine Learning" in next(k for k in seen["keep"] if k["id"] == "AC-3")["values"]
    assert "職場英文" in seen["targets"]                                       # 失敗的 AC-8 原文＝這次准改的範圍
    monkeypatch.setattr(llm, "is_mock", lambda: True)                           # 罐頭 mock 不檢查（跟「等於沒改」一致）
    try:
        agent._revise(st)
    except llm.LLMError:
        pass
    assert seen["keep"] == []
