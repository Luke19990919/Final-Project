"""spec 不變條件（invariants.py）：每個類別碼都有「違反就抓到」「正確不誤報」，能補的再測「補完後通過」；真實 spec 全部跑過不出錯。
好的 spec＝合成壓力 spec（eval/stress_specs.py：25 種元件、極端內容），每個測試在它上面只改一個地方。
"""
import copy
import json
from pathlib import Path

import pytest

from backend.agents.uiux import invariants as inv
from backend.agents.uiux import agent
from backend.agents.uiux.eval.rerun_specs import rerun_spec
from backend.agents.uiux.eval.stress_specs import base_spec, make

FX = Path(__file__).resolve().parent / "fixtures"
_BASE = base_spec()


def _good(arch="dashboard", nav="top", style="clean"):
    return make(arch, nav, style, _BASE)[0]


def _codes(spec, acs=(), fix=False, messages=()):
    return [x["code"] for x in inv.run(spec, list(acs), list(messages), fix=fix)["left"]]


def _page(spec, route):
    return next(p for p in spec["pages"] if p["route"] == route)


def _comp(spec, route, typ):
    return next(c for c in _page(spec, route)["components"] if c.get("type") == typ)


# ---------------------------------------------------------------- 正確不誤報（每個類別碼）
GOOD = [_good(a, n, s) for a, n, s in (("dashboard", "top", "clean"), ("chat_first", "bottom_tabs", "young"),
                                        ("feed", "sidebar", "warm"), ("wizard", "none", "clean"))]


@pytest.mark.parametrize("code", inv.CODES)
def test_good_specs_are_not_flagged(code):
    for sp in GOOD:
        assert code not in _codes(sp), (code, sp["layout"], [x for x in inv.run(sp, fix=False)["left"] if x["code"] == code])


def test_all_84_stress_specs_pass():
    from backend.agents.uiux import layout as layouts, styles
    for a in layouts.ARCHETYPES:
        for n in layouts.NAVS:
            for s in styles.STYLE_IDS:
                sp, res = make(a, n, s, _BASE)
                assert res["left"] == [], (a, n, s, res["left"])
                assert len({c["type"] for p in sp["pages"] for c in p["components"]}) >= 25


# ---------------------------------------------------------------- 違反就抓到／補完後通過
def _violate(mut, code, acs=(), fixable=False, messages=()):
    sp = _good()
    mut(sp)
    assert code in _codes(copy.deepcopy(sp), acs, messages=messages), f"{code} 沒抓到"
    if fixable:
        res = inv.run(sp, list(acs), list(messages), fix=True)
        assert code not in [x["code"] for x in res["left"]] and any(f[0] == code for f in res["fixed"]), res
    return sp


def test_a1_title_and_routes():
    sp = _violate(lambda s: _page(s, "/stats").update(name=""), "A1", fixable=True)
    assert _page(sp, "/stats")["name"]
    _violate(lambda s: _page(s, "/stats").update(route="/ai"), "A1")


def test_a2_unknown_type_and_missing_keys():
    _violate(lambda s: _page(s, "/notes")["components"].append({"type": "carousel"}), "A2")
    _violate(lambda s: _comp(s, "/stats", "kpi")["items"].append({"agg": "count"}), "A2")
    _violate(lambda s: _comp(s, "/products/new", "ai_lookup").update(plan_id="nope"), "A2")


def test_a3_dead_links():
    _violate(lambda s: _page(s, "/notes")["components"].append({"type": "button", "label": "去", "to": "/nowhere"}), "A3")
    _violate(lambda s: s["nav"].append({"label": "壞掉", "to": "/gone"}), "A3")


def test_a4_missing_fields():
    _violate(lambda s: _comp(s, "/stats", "list").update(title_field="nope"), "A4")
    _violate(lambda s: _comp(s, "/stats", "chart").update(group_by="nope"), "A4")
    sp = _violate(lambda s: _comp(s, "/stats", "list").update(badge_field="nope"), "A4", fixable=True)
    assert "badge_field" not in _comp(sp, "/stats", "list")


def test_a5_duplicate_ids_and_mixed_types():
    _violate(lambda s: s["data_model"]["logs"]["rows"][1].update(id=1), "A5", fixable=True)
    _violate(lambda s: s["data_model"]["orders"]["rows"][0].update(total="很多"), "A5")


def test_a6_few_rows_and_personal_data():
    _violate(lambda s: s["data_model"]["logs"]["rows"].pop(), "A6")
    sp = _violate(lambda s: s["data_model"]["logs"]["rows"][0].update(phone="0912-345-678", mail="amy@gmail.com", pid="A123456789"),
                  "A6", fixable=True)
    r = sp["data_model"]["logs"]["rows"][0]
    assert (r["phone"], r["mail"], r["pid"]) == ("0900-000-000", "amy@example.com", "A000000000")


def test_a6_empty_collection_is_allowed():
    assert "A6" not in _codes(_good())                                 # chats 是空集合（空白狀態），不算筆數不足


def test_b1_nav_count_matches_style():
    def many(s):
        s["layout"]["nav"] = "bottom_tabs"
        s["nav"] = [{"label": p["name"][:4], "to": p["route"]} for p in s["pages"] if ":" not in p["route"]]
    sp = _violate(many, "B1", fixable=True)
    assert len(sp["nav"]) == 5 and sp["nav"][0]["to"] == "/"
    sp = _violate(lambda s: (s["layout"].update(nav="sidebar"), s.update(nav=s["nav"][:2])), "B1", fixable=True)
    assert sp["layout"]["nav"] == "top"


def test_b2_every_page_reachable():
    def cut(s):
        s["nav"] = [n for n in s["nav"] if n["to"] != "/notes"]
        for p in s["pages"]:
            p["components"] = [c for c in p["components"] if c.get("to") != "/notes"]
    sp = _violate(cut, "B2", fixable=True)
    assert any(c.get("to") == "/notes" for c in _page(sp, "/")["components"])


def test_c1_one_mic_per_page():
    _violate(lambda s: _page(s, "/voice")["components"].append({"type": "voice_input", "target": "time", "sample_text": "七點"}), "C1")


def test_c1_chat_home_handing_off_to_ai_chat_is_one_mic():
    sp = _good()
    ai = copy.deepcopy(_comp(sp, "/ai", "ai_result"))
    _page(sp, "/ai")["components"].insert(1, {"type": "chat_home", "voice": True, "fields": []})
    assert "C1" not in _codes(sp)


def test_c1_two_voice_inputs_on_one_form_are_merged():
    from types import SimpleNamespace as NS
    form = {"type": "form", "collection": "p", "fields": [{"name": "name", "label": "姓名", "type": "text"}, {"name": "phone", "label": "電話", "type": "tel"}]}
    pg = NS(components=[{"type": "navbar"}, form, {"type": "voice_input", "target": "name", "sample_text": "王小明"},
                        {"type": "voice_input", "target": "phone", "sample_text": "0900000000"}])
    agent._merge_voice_inputs(NS(pages=[pg], data_model={"p": NS(rows=[])}))
    vis = [c for c in pg.components if c["type"] == "voice_input"]
    assert len(vis) == 1 and [f["id"] for f in vis[0]["fields"]] == ["name", "phone"] and vis[0]["sample_text"] == "王小明，0900000000"


def test_c2_one_thing_per_field():
    _violate(lambda s: _comp(s, "/voice", "form")["fields"].append({"name": "x", "label": "項目與金額", "type": "text"}), "C2")
    sp = _violate(lambda s: _comp(s, "/", "form")["fields"][3].pop("options"), "C2", fixable=True)
    assert _comp(sp, "/", "form")["fields"][3]["options"]


def test_c3_computed_state_not_hardcoded():
    _violate(lambda s: _page(s, "/orders")["components"].append({"type": "text", "text": "本月已超支"}), "C3")


def test_c4_chat_home_fields_match_a_form():
    _violate(lambda s: _comp(s, "/", "chat_home")["fields"].append({"id": "nope", "type": "text", "label": "不存在"}), "C4")


def test_c5_typed_form_not_in_drawer():
    acs = ["在首頁的「項目」欄位輸入「午餐」並按「確認新增」後，清單出現「午餐」"]
    sp = _good()
    assert _comp(sp, "/", "form").get("placement") == "drawer"
    assert "C5" in _codes(copy.deepcopy(sp), acs)
    res = inv.run(sp, acs, fix=True)
    assert "C5" not in [x["code"] for x in res["left"]] and "placement" not in _comp(sp, "/", "form")


def test_c6_icon_only_controls_get_text():
    sp = _violate(lambda s: _page(s, "/notes")["components"].append({"type": "button", "label": "➡️", "to": "/"}), "C6", fixable=True)
    assert _page(sp, "/notes")["components"][-1]["label"] == "➡️ 前往"
    _violate(lambda s: s["nav"].append({"label": "🏠", "to": "/"}), "C6")


def test_c7_spoken_text_has_taigi_when_switch_is_on():
    sp = _violate(lambda s: _comp(s, "/ai", "ai_result")["replies"][0].pop("text_nan"), "C7", fixable=True)
    assert _comp(sp, "/ai", "ai_result")["replies"][0]["text_nan"]


def test_c7_not_needed_without_switch():
    sp = _good()
    _comp(sp, "/", "navbar").pop("lang_switch", None)
    _comp(sp, "/ai", "ai_result")["replies"][0].pop("text_nan")
    assert "C7" not in _codes(sp)


def test_d1_subtitle_is_user_copy():
    sp = _violate(lambda s: _page(s, "/stats").setdefault("copy", {}).update(subtitle="提供各功能快速入口"), "D1", fixable=True)
    assert "subtitle" not in _page(sp, "/stats")["copy"]


def test_d2_test_values_not_on_screen():
    acs = ["在語音頁輸入「陳小美」後，清單出現「陳小美」"]
    _violate(lambda s: _page(s, "/orders")["components"].append({"type": "text", "text": "例如陳小美的訂單"}), "D2", acs)
    sp = _good()
    _page(sp, "/orders")["components"].append({"type": "button", "label": "看陳小美", "to": "/"})
    res = inv.run(sp, acs, fix=True)
    assert "D2" not in [x["code"] for x in res["left"]] and _page(sp, "/orders")["components"][-1]["label"] == "看"


def test_d3_no_overclaimed_capability():
    _violate(lambda s: _page(s, "/orders")["components"].append({"type": "text", "text": "系統已自動聯網爬取最新資料"}), "D3")


def test_d4_looked_up_fields_not_hardcoded():
    sp = _violate(lambda s: s["data_model"]["products"]["rows"][0].update(ref_price="約 100 元"), "D4", fixable=True)
    assert sp["data_model"]["products"]["rows"][0]["ref_price"] == ""


def test_d5_demo_numbers_are_labelled():
    sp = _violate(lambda s: _comp(s, "/stats", "kpi").pop("demo_label"), "D5", fixable=True)
    assert _comp(sp, "/stats", "kpi")["demo_label"] == inv.DEMO_LABEL


def test_d6_style_names_come_from_options():
    sp = _violate(lambda s: s["style_options"][0].update(rationale="效率高。比「海洋藍調」風格冷靜。"), "D6", fixable=True)
    assert sp["style_options"][0]["rationale"] == "效率高。"
    _violate(lambda s: _page(s, "/orders")["components"].append({"type": "text", "text": "建議用「海洋藍調」風格"}), "D6")
    _violate(lambda s: None, "D6", messages=["請從 3 套風格中選一套（我建議「海洋藍調」風格）"])


def test_d6_current_names_are_fine():
    name = _good()["style_options"][0]["name"]
    assert "D6" not in _codes(_good(), messages=[f"我建議「{name}」"])


def test_d7_ai_numbers_are_marked():
    def est(s):
        _comp(s, "/products/new", "form")["fields"].append({"name": "estimate", "label": "估價", "type": "number"})
        _comp(s, "/menu", "card_grid")["meta"].append({"field": "estimate", "label": "估價"})
    sp = _violate(est, "D7", fixable=True)
    assert _comp(sp, "/products/new", "form")["fields"][-1]["label"] == "估價（AI 模擬）"
    assert _comp(sp, "/menu", "card_grid")["meta"][-1]["label"] == "估價（AI 模擬）"
    _violate(lambda s: _page(s, "/orders")["components"].append({"type": "text", "text": "推薦分數 92 分"}), "D7", fixable=True)


def test_d7_plain_prices_are_not_ai():
    assert "D7" not in _codes(_good())                                 # 「售價」「價格」是使用者填的，不是 AI 估的


def test_e1_chosen_style_and_tokens():
    _violate(lambda s: s["chosen_style"].update(id="nope"), "E1")
    _violate(lambda s: s["style_options"][1]["tokens"].pop("primary"), "E1")
    _violate(lambda s: s["style_options"][1]["tokens"].update(shadow="url(x)"), "E1")


def test_e2_contrast_and_font_size():
    _violate(lambda s: s["style_options"][0]["tokens"].update(muted="#DDDDDD"), "E2")
    _violate(lambda s: s["style_options"][0]["tokens"].update(font_size="22px"), "E2")


def test_e3_proposals_differ():
    from backend.agents.uiux import styles
    _violate(lambda s: s["style_options"][1]["tokens"].update({k: s["style_options"][0]["tokens"].get(k) for k in styles.PERSONALITY_KEYS}), "E3")


def test_f1_layout_values_supported():
    _violate(lambda s: s["layout"].update(archetype="magazine"), "F1")
    sp = _violate(lambda s: _comp(s, "/menu", "card_grid").update(variant="carousel"), "F1", fixable=True)
    assert "variant" not in _comp(sp, "/menu", "card_grid")


def test_f2_one_lead_on_non_catalog_home():
    _violate(lambda s: [c.pop("lead", None) for c in _page(s, "/")["components"]], "F2")
    sp = _violate(lambda s: [c.update(lead=True) for c in _page(s, "/")["components"] if c["type"] == "chart"], "F2", fixable=True)
    assert sum(1 for c in _page(sp, "/")["components"] if c.get("lead")) == 1


def test_g1_lookup_plan_matches_form():
    _violate(lambda s: s["lookup_plan"][0]["topics"].append({"key": "nope", "label": "不存在"}), "G1")
    _violate(lambda s: s["lookup_plan"].append({"id": "lk2", "subjects": ["x"], "topics": [{"key": "title", "label": "x"}]}), "G1")
    _violate(lambda s: s["lookup_plan"][0].update(subjects=list("ABCDEFG")), "G1", fixable=True)
    _violate(lambda s: s["lookup_plan"][0].update(domain="astrology"), "G1")
    _violate(lambda s: s["lookup_plan"][0].update(subject_field="nope"), "G1")


def test_g1_too_many_subjects_are_trimmed():
    sp = _good()
    sp["lookup_plan"][0]["subjects"] = list("ABCDEFG")
    res = inv.run(sp, fix=True)
    assert len(sp["lookup_plan"][0]["subjects"]) == 5 and any(f[0] == "G1" for f in res["fixed"])


# ---------------------------------------------------------------- 接上 #2 的流程
def test_rewrite_classes_go_back_to_the_model():
    sp = json.loads((FX / "t8_v4_design_spec.json").read_text())
    d = agent.LLMDesign.model_construct(app_name="x", user_flow="x", nav=sp["nav"], style_notes={}, recommended_style="clean", summary="",
                                        changes=[], data_model={k: agent._Collection.model_validate(v) for k, v in sp["data_model"].items()},
                                        pages=[agent._Page.model_validate({k: v for k, v in p.items() if k in agent._Page.model_fields})
                                               for p in sp["pages"]])
    next(c for c in d.pages[0].components if c.get("type") == "form")["fields"].append({"name": "x", "label": "日期與時間", "type": "text"})
    ps = agent.design_problems(d, None, [], [], False, False)
    assert any(p.startswith("（C2）") for p in ps)
    assert not any(p.startswith("（C2）") for p in agent.design_problems(d, None, [], [], False, False, lenient=True))   # 最後一次不丟回去


def test_design_records_invariants_in_state(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    from backend.agents.uiux.tests.test_mock_chat import TEXTBOOK
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    assert set(st["design_invariants"]) == {"fixed", "left", "errors"}
    assert st["design_invariants"]["errors"] == [] and st["design_spec"]["warnings"] == []
    assert st["design_invariants"]["left"] == []                       # 教科書 Demo 全部過


REAL = [("t8_v4_design_spec.json", "t8_brief.json"), ("t8_family_design_spec.json", "t8_family_brief.json"),
        ("fda_v9_design_spec.json", "fda_brief.json"), ("t8_yaoan_design_spec.json", "t8_yaoan_brief.json"),
        ("t6_design_spec.json", "t6_brief.json"), ("t7_v3_design_spec.json", "t7_brief.json"),
        ("t4_fixed_design_spec.json", None), ("med3_full_design_spec.json", None)]


@pytest.mark.parametrize("spec_file,brief_file", REAL)
def test_real_specs_run_without_errors(spec_file, brief_file):
    brief = json.loads((FX / brief_file).read_text()) if brief_file else {}
    out = rerun_spec(json.loads((FX / spec_file).read_text()), {"idea": "", "idea_brief": brief, "project_id": "p"})
    acs = [a["description"] for a in brief.get("acceptance_criteria") or []]
    res = inv.run(out, acs, fix=True)
    assert all(x["code"] in inv.CODES and x["msg"] for x in res["left"])
    again = inv.run(out, acs, fix=True)                               # 補過一次就穩定：第二次不用再補
    assert again["fixed"] == [] and again["left"] == res["left"]


# ---------------------------------------------------------------- PM 12/21：A6 請模型重寫的範圍、D8 數字要有名稱
def test_a6_single_row_list_goes_back_to_the_model():
    sp = _good()
    sp["data_model"]["logs"]["rows"] = sp["data_model"]["logs"]["rows"][:1]
    left = inv.run(sp, fix=False, only=inv.REWRITE)["left"]
    assert any(x["code"] == "A6" and "logs 只有 1 筆" in x["msg"] for x in left)


def test_a6_two_rows_and_limit_settings_are_warnings_only():
    sp = _good()
    sp["data_model"]["logs"]["rows"] = sp["data_model"]["logs"]["rows"][:2]
    sp["data_model"]["budgets"]["rows"] = sp["data_model"]["budgets"]["rows"][:1]      # 門檻提醒的上限設定：本來就 1 筆
    assert not [x for x in inv.run(copy.deepcopy(sp), fix=False, only=inv.REWRITE)["left"] if x["code"] == "A6"]
    assert any(x["code"] == "A6" and "logs 只有 2 筆" in x["msg"] for x in inv.run(sp, fix=False)["left"])   # 照樣記進 warnings


def test_d8_bare_numbers_get_a_name():
    def bare(s):
        g = _comp(s, "/menu", "card_grid")
        g["meta"] = []
        g["subtitle_field"] = "price"
    sp = _violate(bare, "D8", fixable=True)
    g = _comp(sp, "/menu", "card_grid")
    assert "subtitle_field" not in g and {"field": "price", "label": "售價"} in g["meta"]      # 名稱取自表單欄位
    sp = _violate(lambda s: _comp(s, "/orders", "list")["meta"][0].pop("label"), "D8", fixable=True)
    assert _comp(sp, "/orders", "list")["meta"][0]["label"] == "總額"           # 沒有表單：用常見欄位名（total）


def test_d8_text_subtitles_are_fine():
    assert "D8" not in _codes(_good())                         # 日期、文字副標不動
