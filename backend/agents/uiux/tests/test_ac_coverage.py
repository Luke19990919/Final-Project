"""#2 的 AC 覆蓋檢查（離線，不呼叫模型）。

回歸來源：12/19 使用者第 3 次實測 prj_de182278a6（用藥：語音＋拍照＋鬧鐘），修正 6 輪未過——
AC 指定的按鈕文字、提示、帶入值設計裡都沒有（或寫在畫面不會顯示的 copy key、placeholder），#2 卻放行。
fixtures/med3_v3＝該專案最後一版 DesignSpec（要被抓）；fixtures/med3_full＝用 Dev B 12/19 新元件（photo_capture、voice_input 的
retry／success、navbar back／title）修好的版本，AC-1～AC-8 全部涵蓋（要通過）。
"""
import json
from pathlib import Path

from backend.agents.uiux.agent import LLMDesign, _normalize_page, design_problems, needs_photo, needs_voice

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
CASES = ROOT / "backend/agents/uiux/eval/cases"
RESULTS = ROOT / "backend/agents/uiux/eval/results"


def _brief(case: str) -> dict:
    return json.loads((CASES / f"{case}.json").read_text())["state"]["idea_brief"]


def _design(sp: dict) -> LLMDesign:
    return LLMDesign.model_construct(
        user_flow="flowchart LR", nav=sp.get("nav", []), app_name=sp.get("app_name", ""),
        style_notes={"clean": "a", "young": "b", "warm": "c"}, recommended_style="clean",
        data_model={k: type("C", (), {"rows": v["rows"]})() for k, v in sp["data_model"].items()},
        pages=[type("P", (), dict(name=p["name"], route=p["route"], purpose=p.get("purpose", ""), maps_to_feature="x",
                                  components=[c for c in p["components"] if isinstance(c, dict)],
                                  states=p.get("states") or ["空白：a", "載入中：b", "錯誤：c"],
                                  copy=p.get("copy") or {"empty": "a", "loading": "b", "error": "c"}))()
               for p in sp["pages"]])


def _problems(sp: dict, brief: dict) -> list[str]:
    acs = brief.get("acceptance_criteria") or []
    return design_problems(_design(sp), None, [c["id"] for c in acs], [c["description"] for c in acs],
                           needs_voice(brief), needs_photo(brief))


def _ac(aid: str, text: str) -> dict:
    return {"acceptance_criteria": [{"id": aid, "description": text}]}


def _fixture(name: str) -> dict:
    return json.loads((HERE / "fixtures" / f"{name}_design_spec.json").read_text())


def _hits(ps, word):
    return [x for x in ps if word in x]


# ---------------------------------------------------------------- 用藥實測回歸
def test_med3_last_spec_is_caught():
    ps = _problems(_fixture("med3_v3"), _brief("medphoto"))
    ac2 = _hits(ps, "驗收條件 AC-2")
    assert ac2 and "「重新講一次」（按鈕）" in ac2[0] and "copy.reset_prompt" in ac2[0]      # 寫在畫面不會顯示的 copy key
    ac3 = _hits(ps, "驗收條件 AC-3")
    assert ac3 and "「阿斯匹靈」（帶入值" in ac3[0] and "placeholder" in ac3[0]               # placeholder 不是帶入
    assert _hits(ps, "to=/medicines/1 寫死了某一筆") and _hits(ps, "detail 不能再寫 record_id")
    assert _hits(ps, "image_field")                                                       # AC-7 卡片封面圖示
    assert _hits(ps, "沒有 photo_capture")                                                 # AC-3 拍照頁只是一顆連結
    assert _hits(ps, "導覽列有返回鍵") and _hits(ps, "導覽列有頁面標題")                     # AC-6 沒引號也要抓
    ac1 = _hits(ps, "驗收條件 AC-1")                                                       # 提示寫在送出後的 success_message：時機不對
    assert ac1 and "success_text" in ac1[0]


def test_med3_fixed_spec_covers_ac1_to_ac8_with_real_components():
    sp = _fixture("med3_full")
    assert _main_field_gap(_problems(sp, _brief("medphoto")), "提醒標題") == []
    assert not [c for p in sp["pages"] for c in p["components"] if c.get("type") == "custom"]   # 沒有缺口
    types = {c.get("type") for p in sp["pages"] for c in p["components"]}
    assert {"voice_input", "photo_capture"} <= types


def test_old_voice_project_specs_are_still_caught():
    brief = _brief("medvoice")                                                            # prj_fda46e421d 的 brief
    for v in (3, 6, 9):
        ps = _problems(_fixture(f"fda_v{v}"), brief)
        assert _hits(ps, "to 是這一頁自己"), v
        assert _hits(ps, "沒有 voice_input"), v
        assert _hits(ps, "驗收條件 AC-1") and "（帶入值" in _hits(ps, "驗收條件 AC-1")[0], v


def test_known_good_specs_have_no_coverage_problems():
    pairs = [("20261213-1700-live-textbook", "textbook"), ("20261213-1832-live-textbook", "textbook"),
             ("20261213-1700-live-coffee", "coffee"), ("20261213-1700-live-petsitting", "petsitting"),
             ("20261213-1832-live-petsitting", "petsitting"), ("20261218-2138-live-medvoice", "medvoice")]
    files = [(RESULTS / f"{n}.design_spec.json", c) for n, c in pairs]
    files += [(ROOT / "poc-runtime/fixtures/petsitting_design_spec.json", "petsitting"),
              (ROOT / "poc-runtime/fixtures/coffee_design_spec.json", "coffee"),
              (ROOT / "backend/agents/uiux/examples/demo_design_spec.json", "textbook")]
    for f, case in files:
        ps = _problems(json.loads(f.read_text()), _brief(case))
        bad = [x for x in ps if x.startswith(("驗收條件 AC", "驗收條件 第")) or "寫死了某一筆" in x or "record_id" in x]
        assert not bad, (f.name, bad)


# ---------------------------------------------------------------- 單項規則
BASE = {
    "nav": [{"label": "首頁", "to": "/"}, {"label": "鬧鐘", "to": "/alarm"}],
    "data_model": {"alarms": {"rows": [{"id": 1, "time": "07:00", "title": "早安吃藥", "status": "已啟用"},
                                       {"id": 2, "time": "21:00", "title": "睡前吃藥", "status": "已啟用"}]}},
    "pages": [
        {"name": "首頁", "route": "/", "components": [{"type": "list", "collection": "alarms", "title_field": "title"},
                                                     {"type": "button", "label": "設定鬧鐘", "to": "/alarm"}]},
        {"name": "鬧鐘設定", "route": "/alarm", "components": [
            {"type": "form", "collection": "alarms", "submit_label": "儲存", "success_message": "已儲存", "default_status": "已啟用",
             "fields": [{"name": "time", "label": "時間", "type": "text", "placeholder": "08:00"}]}]},
    ],
}


def _spec(**changes) -> dict:
    sp = json.loads(json.dumps(BASE))
    form = sp["pages"][1]["components"][0]
    form.update(changes.pop("form", {}))
    for k, v in changes.items():
        sp[k] = v
    return sp


def test_button_label_must_match_the_ac_text():
    brief = _ac("AC-4", "在鬧鐘設定頁輸入鬧鐘時間「08:00」並點擊「儲存鬧鐘」按鈕後，列表出現新鬧鐘")
    assert _hits(_problems(_spec(), brief), "「儲存鬧鐘」（按鈕）")
    assert not _hits(_problems(_spec(form={"submit_label": "儲存鬧鐘"}), brief), "驗收條件")    # 「08:00」是使用者輸入的，不用寫進設計


def test_displayed_text_in_success_message_counts_but_hidden_copy_key_does_not():
    brief = _ac("AC-9", "點擊儲存後顯示「鬧鐘設定成功」提示")
    assert not _hits(_problems(_spec(form={"success_message": "鬧鐘設定成功"}), brief), "驗收條件")
    sp = _spec()
    sp["pages"][1]["copy"] = {"empty": "a", "loading": "b", "error": "c", "saved": "鬧鐘設定成功"}
    hit = _hits(_problems(sp, brief), "驗收條件 AC-9")
    assert hit and "copy.saved" in hit[0]


def test_fill_needs_a_real_filler_not_a_placeholder():
    brief = _ac("AC-1", "在鬧鐘設定頁點擊麥克風按鈕後，時間輸入框被填入「08:00」")
    assert _hits(_problems(_spec(), brief), "（帶入值；目前只寫在")
    sp = _spec()
    sp["pages"][1]["components"].insert(0, {"type": "voice_input", "target": "time", "sample_text": "08:00", "label": "按住說話"})
    assert not _hits(_problems(sp, brief), "驗收條件")


def test_composite_text_can_come_from_a_derive_template():
    brief = _ac("AC-2", "輸入時間「08:00」並按「儲存」後，列表出現「08:00：每日吃藥」項目")
    assert _hits(_problems(_spec(), brief), "「08:00：每日吃藥」")
    ok = _spec(form={"derive": {"title": "{time}：每日吃藥"}})
    assert not _hits(_problems(ok, brief), "驗收條件")


def test_card_clicks_and_templates_are_not_buttons():
    brief = _ac("AC-5", "在首頁點擊「早安吃藥」卡片後，畫面顯示「共 N 筆」")
    assert not _hits(_problems(_spec(), brief), "驗收條件")                                 # 卡片文字在資料裡；「共 N 筆」是範本


def test_custom_gap_exempts_its_ac():
    brief = _ac("AC-3", "在鬧鐘設定頁點擊「拍照」按鈕後，欄位帶入「阿斯匹靈」")
    sp = _spec()
    assert _hits(_problems(sp, brief), "驗收條件 AC-3")
    sp["pages"][1]["components"].append({"type": "custom", "name": "拍照辨識", "description": "拍照後帶入藥名", "acceptance_ids": ["AC-3"]})
    assert not _hits(_problems(sp, brief), "驗收條件 AC-3")


def test_record_links_and_card_image():
    sp = _spec()
    sp["pages"].append({"name": "鬧鐘詳情", "route": "/alarm/:id",
                        "components": [{"type": "detail", "collection": "alarms", "title_field": "title", "record_id": 1}]})
    sp["pages"][0]["components"][0]["to"] = "/alarm/1"
    ps = _problems(sp, _ac("AC-7", "鬧鐘卡片顯示圖示與時間"))
    assert _hits(ps, "寫死了某一筆") and _hits(ps, "detail 不能再寫 record_id") and _hits(ps, "image_field")



# ---------------------------------------------------------------- Dev B 12/19 新元件與頁面位置
def _home_and_list(home_extra=None, list_extra=None):
    return {"nav": [{"label": "首頁", "to": "/"}, {"label": "藥品清單", "to": "/medicines"}],
            "data_model": {"medicines": {"rows": [{"id": 1, "name": "降血壓藥"}, {"id": 2, "name": "阿斯匹靈"}]}},
            "pages": [{"name": "首頁", "route": "/", "components": [{"type": "navbar"}, {"type": "button", "label": "看清單", "to": "/medicines"}]
                       + (home_extra or [])},
                      {"name": "藥品清單", "route": "/medicines", "components": [{"type": "navbar"},
                       {"type": "list", "collection": "medicines", "title_field": "name"}] + (list_extra or [])}]}


def test_button_must_be_on_the_page_the_ac_names():
    brief = _ac("AC-6", "首頁上方有文字為「新增藥品」的按鈕")
    only_on_list = _home_and_list(list_extra=[{"type": "button", "label": "新增藥品", "to": "/"}])
    hit = _hits(_problems(only_on_list, brief), "驗收條件 AC-6")
    assert hit and "要放在頁面「首頁」" in hit[0]
    on_home = _home_and_list(home_extra=[{"type": "button", "label": "新增藥品", "to": "/medicines"}])
    assert not _hits(_problems(on_home, brief), "驗收條件 AC-6")


def test_navbar_back_and_title_are_required_even_without_quotes():
    brief = _ac("AC-6", "首頁上方導覽列包含返回鍵與頁面標題")
    ps = _problems(_home_and_list(), brief)
    assert _hits(ps, "導覽列有返回鍵：頁面「首頁」") and _hits(ps, "導覽列有頁面標題：頁面「首頁」")
    sp = _home_and_list()
    sp["pages"][0]["components"][0] = {"type": "navbar", "back": True, "title": "用藥小幫手"}
    assert not _hits(_problems(sp, brief), "導覽列")


def test_normalize_keeps_navbar_back_and_title_when_moving_it_first():
    pg = _normalize_page({"name": "x", "route": "/x", "components": [{"type": "text", "text": "a"},
                                                                    {"type": "navbar", "back": True, "title": "結果"}]})
    assert pg["components"][0] == {"type": "navbar", "back": True, "title": "結果"}


def test_photo_requirement_and_fills():
    brief = _ac("AC-3", "在拍照辨識頁點擊拍攝按鈕後，畫面切換至辨識結果頁，且藥品欄位自動填入「阿斯匹靈」")
    form = {"type": "form", "collection": "medicines", "submit_label": "儲存", "success_message": "已儲存", "default_status": "服用中",
            "fields": [{"name": "name", "label": "藥品名稱", "type": "text"}]}
    base = {"nav": [{"label": "首頁", "to": "/"}, {"label": "拍照", "to": "/camera"}],
            "data_model": {"medicines": {"rows": [{"id": 1, "name": "降血壓藥"}, {"id": 2, "name": "維他命C"}]}},
            "pages": [{"name": "首頁", "route": "/", "components": [{"type": "list", "collection": "medicines", "title_field": "name"},
                                                                  {"type": "button", "label": "拍照新增", "to": "/camera"}]},
                      {"name": "拍照辨識", "route": "/camera", "components": [{"type": "button", "label": "拍攝", "to": "/camera-result"}]},
                      {"name": "辨識結果", "route": "/camera-result", "components": [form]}]}
    ps = _problems(base, brief)
    assert _hits(ps, "沒有 photo_capture") and _hits(ps, "（帶入值")
    sp = json.loads(json.dumps(base))
    sp["pages"][1]["components"] = [{"type": "photo_capture", "label": "拍攝", "fills": {"drug": "阿斯匹靈"}}]
    ps = _problems(sp, brief)
    assert _hits(ps, "要設 success_to")
    sp["pages"][1]["components"][0]["success_to"] = "/camera-result"
    assert _hits(_problems(sp, brief), "fills 欄位 ['drug'] 不在頁面「辨識結果」的 form 裡")
    sp["pages"][1]["components"][0]["fills"] = {"name": "阿斯匹靈"}
    assert [x for x in _problems(sp, brief) if "photo" in x or "驗收條件" in x] == []


def test_voice_texts_after_mic_must_be_voice_input_texts():
    brief = _ac("AC-1", "在首頁點擊麥克風按鈕後，藥品名稱輸入框被填入「降血壓藥」，並顯示「模擬語音辨識成功」提示")
    form = {"type": "form", "collection": "medicines", "submit_label": "儲存", "success_message": "模擬語音辨識成功", "default_status": "服用中",
            "fields": [{"name": "name", "label": "藥品名稱", "type": "text"}]}
    vi = {"type": "voice_input", "target": "name", "sample_text": "降血壓藥", "label": "按住說話"}
    sp = _home_and_list(home_extra=[vi, form])
    hit = _hits(_problems(sp, brief), "驗收條件 AC-1")
    assert hit and "success_text" in hit[0]                                               # 寫在送出後的 success_message＝時機不對
    vi["success_text"] = "模擬語音辨識成功"
    assert not _hits(_problems(_home_and_list(home_extra=[vi, form]), brief), "驗收條件 AC-1")


def test_needs_photo_from_pm_constraint_and_honest_photo_copy():
    brief = {"constraints": ["POC 以模擬方式呈現：拍照／掃描辨識：不會開啟相機，按下後以預設的示範照片與辨識結果代替"]}
    assert needs_photo(brief) and not needs_photo({"constraints": ["POC 以模擬方式呈現：推播通知：…"]})
    sp = _home_and_list(home_extra=[{"type": "text", "text": "拍照後自動辨識藥袋"}])
    ps = design_problems(_design(sp), None, [], [], False, True)
    assert _hits(ps, "沒有 photo_capture") and _hits(ps, "拍照／掃描辨識")
    sp["pages"][0]["components"].append({"type": "photo_capture", "label": "拍照辨識", "fills": {"name": "阿斯匹靈"}})
    sp["pages"][0]["components"].append({"type": "form", "collection": "medicines", "submit_label": "儲存", "success_message": "ok",
                                         "default_status": "服用中", "fields": [{"name": "name", "label": "藥品", "type": "text"}]})
    ps = design_problems(_design(sp), None, [], [], False, True)
    assert not _hits(ps, "photo_capture") and not _hits(ps, "拍照／掃描辨識")


# ---------------------------------------------------------------- AC 能不能用假資料成立（12/19 實測 prj_a7a41c5c15）
def test_t4_last_spec_is_caught_and_fixed_spec_passes():
    brief = _brief("readcards")
    ps = _problems(_fixture("t4_v2"), brief)
    only = _hits(ps, "要搜尋「科技」後只顯示「人工智慧發展迅速」")
    assert only and "「區塊鏈技術應用」" in only[0]                                         # 兩筆都是 tag=科技
    pre = _hits(ps, "要在操作後才出現「科技」")
    assert pre and "「人工智慧發展迅速」" in pre[0]                                          # 新增前就已經是科技
    assert _problems(_fixture("t4_fixed"), brief) == []


CARDS = {"nav": [{"label": "首頁", "to": "/"}],
         "data_model": {"cards": {"rows": [{"id": 1, "title": "人工智慧", "tag": "AI"}, {"id": 2, "title": "區塊鏈", "tag": "金融"},
                                           {"id": 3, "title": "時間管理", "tag": "生活"}]}},
         "pages": [{"name": "卡片庫", "route": "/", "components": [{"type": "search"}, {"type": "filter", "field": "tag"},
                                                                  {"type": "list", "collection": "cards", "title_field": "title"}]}]}


def _cards(**row_changes):
    sp = json.loads(json.dumps(CARDS))
    for rid, ch in row_changes.items():
        sp["data_model"]["cards"]["rows"][int(rid[1:]) - 1].update(ch)
    return sp


def test_only_shows_uses_all_fields_like_the_poc_search():
    brief = _ac("AC-4", "在卡片庫搜尋框輸入「金融」時列表僅顯示「區塊鏈」")
    assert not _hits(_problems(_cards(), brief), "後只顯示")
    hit = _hits(_problems(_cards(r3={"note": "金融小知識"}), brief), "後只顯示")           # 搜尋比對所有欄位，不只標題
    assert hit and "「時間管理」" in hit[0]


def test_filter_only_shows_uses_field_equality():
    brief = _ac("AC-5", "在卡片庫篩選「生活」後，列表只顯示「時間管理」")
    ps = _problems(_cards(r1={"note": "生活化的 AI"}), brief)
    assert not _hits(ps, "後只顯示") and not _hits(ps, "要能依「時間」篩選"), ps          # 篩選看欄位值；結果裡的「時間」不是篩選條件
    assert _hits(_problems(_cards(r1={"tag": "生活"}), brief), "後只顯示")


def test_count_must_be_reachable_with_the_data():
    assert not _hits(_problems(_cards(), _ac("AC-6", "搜尋「人」後顯示共 1 筆")), "要顯示")
    assert _hits(_problems(_cards(), _ac("AC-6", "卡片庫一開始顯示共 5 筆")), "要顯示 5 筆")
    assert not _hits(_problems(_cards(), _ac("AC-6", "新增一張卡片後，卡片庫顯示共 4 筆")), "要顯示")   # 3 筆＋新增 1 筆
    assert not _hits(_problems(_cards(), _ac("AC-6", "每張卡片顯示書名、科系、書況 3 個欄位")), "要顯示")


def test_value_added_by_the_action_must_not_preexist():
    brief = _ac("AC-4", "點擊新增標籤按鈕並輸入「科技」後，該卡片顯示「科技」標籤")
    assert not _hits(_problems(_cards(), brief), "操作後才出現")
    # 加標籤：別筆本來就有「科技」沒關係（篩選「科技」的驗收還需要它，test6 AC-2＋AC-8）；被點名的那筆或每一筆都有才看不出來
    assert not _hits(_problems(_cards(r2={"tag": "科技"}), brief), "操作後才出現")
    named = _ac("AC-4", "在「區塊鏈」卡片點擊新增標籤按鈕並輸入「科技」後，該卡片顯示「科技」標籤")
    hit = _hits(_problems(_cards(r2={"tag": "科技"}), named), "操作後才出現「科技」")
    assert hit and "「區塊鏈」" in hit[0]
    assert _hits(_problems(_cards(r1={"tag": "科技"}, r2={"tag": "科技"}, r3={"tag": "科技"}), brief), "操作後才出現「科技」")
    # 搜尋框輸入「X」後列表只顯示別的字：結果裡沒有再出現「X」→ 不是「新增 X」，不檢查
    assert not _hits(_problems(_cards(r2={"tag": "科技"}), _ac("AC-9", "在搜尋框輸入「金融」後，列表顯示「區塊鏈」")), "操作後才出現")



def test_search_input_is_not_an_added_value():
    """PM mock 的 AC-2：搜尋框輸入「微積分」後只顯示書名含「微積分」的書——是搜尋，不是新增（slow e2e 回歸）。"""
    brief = _ac("AC-2", "在卡片庫搜尋框輸入「金融」後，列表只顯示標題包含「金融」的卡片")
    assert not _hits(_problems(_cards(r2={"tag": "金融"}), brief), "操作後才出現")


def _main_field_gap(ps, label):
    """PM 12/22：主欄位（記的是什麼）必填、條件只按送出 → C10 不放寬、請模型改（固定的文字預設值模板不套，真的會卡在「請填寫」）。
    這份舊 fixture 正好有這個缺口：其他問題要是空的，C10 只回報這一條。"""
    c10 = [p for p in ps if p.startswith("（C10）")]
    assert len(c10) == 1 and f"「{label}」 必填" in c10[0] and "action_button" in c10[0], c10
    return [p for p in ps if p not in c10]
