"""PM 12/20 語音記帳回饋（prj_e5b6691fd9，test8.db design_spec v4；使用者：「按住說話沒辦法辨識我講的話，自動填入應當的欄位」）：
1. 範例句要像人講的話（「午餐花了120元」），select 選項有同義詞，必填欄位用同義詞就涵蓋；模型給的同義詞先驗過
2. 「項目與金額」一欄兩事 → 拆開
3. Emoji 依類別帶入（derive），收支類型依類別給預設值（確認句照念）
4. 依值變色換 Emoji（tone／icon）、門檻提醒 threshold_alert（點子提到才加），拿掉寫死的「預算已超支」
另外：首頁只留 chat_home 一個麥克風（v4 首頁有 3 個，使用者按到的兩個都不會拆欄位）。
"""
import copy
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from backend.agents.uiux import chat_home as ch
from backend.agents.uiux import field_rules as fr
from backend.agents.uiux.agent import _is_mic, design_problems, needs_voice
from backend.agents.uiux.tests.test_ac_coverage import _design

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
EXTRACT = ROOT / "poc-runtime/template/src/lib/extract.js"
SPEC = json.loads((HERE / "fixtures" / "t8_v4_design_spec.json").read_text())
BRIEF = json.loads((HERE / "fixtures" / "t8_brief.json").read_text())
ACS = BRIEF["acceptance_criteria"]


def _run(sp=None, acs=ACS):
    d = _design(copy.deepcopy(sp or SPEC))
    ps = design_problems(d, None, [c["id"] for c in acs], [c["description"] for c in acs], needs_voice(BRIEF), False)
    return d, ps


def _comp(d, route, typ):
    pg = next(p for p in d.pages if p.route == route)
    return [c for c in pg.components if c.get("type") == typ]


# ---------------------------------------------------------------- 1. 選項同義詞
def test_builtin_option_words():
    kw, items = fr.option_words({"label": "收支類型", "options": ["支出", "收入"]})
    assert "花了" in kw["支出"] and "收到" in kw["收入"] and "薪水" in items["收入"]
    kw, items = fr.option_words({"label": "類別", "options": ["餐飲", "交通", "薪資"]})
    assert not kw and {"午餐", "便當", "咖啡"} <= set(items["餐飲"]) and {"捷運", "計程車", "加油"} <= set(items["交通"])


def test_model_option_words_are_checked_first():
    f = {"label": "類別", "options": ["餐飲", "交通"],
         "keywords": {"餐飲": ["牛肉麵", "吃", "我要", "交通", "類別", "滷肉飯", "加油站"], "交通": ["加油站", "腳踏車"], "不存在": ["x"]}}
    _, items = fr.option_words(f)
    assert "牛肉麵" in items["餐飲"] and "滷肉飯" in items["餐飲"] and "腳踏車" in items["交通"]
    assert not {"吃", "我要", "交通", "類別"} & set(items["餐飲"])              # 單字、贅字、別的選項名、欄位名都不收
    assert "加油站" not in items["餐飲"] + items["交通"]                       # 兩個選項都有 → 撞詞，都不收


# ---------------------------------------------------------------- 2. 一欄兩事拆開
def test_split_item_and_amount():
    d, _ = _run()
    home = _comp(d, "/", "form")[0]
    title = next(f for f in home["fields"] if f["name"] == "title")
    assert title["label"] == "項目" and title["placeholder"] == "午餐"
    assert [r["title"] for r in d.data_model["records"].rows][:4] == ["午餐", "薪水", "高鐵票", "咖啡"]
    assert _comp(d, "/auto-category", "form")[0]["fields"][0]["placeholder"] == "午餐"
    assert _comp(d, "/auto-category", "photo_capture")[0]["fills"]["title"] == "午餐"


def test_split_keeps_numbers_that_are_not_the_amount_and_adds_a_missing_amount_field():
    form = {"type": "form", "collection": "r", "fields": [{"name": "title", "label": "項目和金額", "type": "text", "required": True,
                                                         "placeholder": "午餐 120 元"}]}
    pages = [NS(route="/", components=[form])]
    dm = {"r": NS(rows=[{"title": "午餐 120 元"}, {"title": "iPhone 15"}])}
    fr.split_combined(pages, dm)
    assert [f["label"] for f in form["fields"]] == ["項目", "金額"] and form["fields"][1]["type"] == "number"
    assert dm["r"].rows == [{"title": "午餐", "amount": 120}, {"title": "iPhone 15"}]         # 沒有「元」的數字不是金額
    form2 = {"type": "form", "collection": "s", "fields": [{"name": "title", "label": "品名", "type": "text"},
                                                         {"name": "price", "label": "價格", "type": "number"}]}
    dm2 = {"s": NS(rows=[{"title": "滑鼠 300 元", "price": 300}, {"title": "書 2 本", "price": 500}])}
    fr.split_combined([NS(route="/", components=[form2])], dm2)
    assert [r["title"] for r in dm2["s"].rows] == ["滑鼠", "書 2 本"]                 # 尾巴的數字不是這筆的價格 → 不動


# ---------------------------------------------------------------- 3. 從別欄推出來的欄位
def test_emoji_and_flow_follow_category():
    d, _ = _run()
    fields = {f["name"]: f for f in _comp(d, "/", "form")[0]["fields"]}
    emo = fields["emoji"]
    assert emo["required"] is False and "placeholder" not in emo
    assert emo["derive"] == {"from": "category", "map": {"餐飲": "🍔", "薪資": "💰", "交通": "🚆"}, "default": "🧾", "editable": False}
    assert fields["type"]["derive"] == {"from": "category", "map": {"餐飲": "支出", "交通": "支出", "薪資": "收入"}, "editable": True}


# ---------------------------------------------------------------- 1＋3. 首頁對話：自然範例句、確認句念出預設值
def test_chat_home_samples_sound_like_people():
    from backend.agents.uiux.tests.test_ac_coverage import _main_field_gap
    d, ps = _run()
    assert _main_field_gap(ps, "預算標題") == []
    home = _comp(d, "/", "chat_home")[0]
    assert home["samples"] == ["午餐花了120元", "薪水35000元", "高鐵票花了1450元"]
    assert not any(w in s for s in home["samples"] for w in ("我要", "是", "Emoji", "類別"))
    assert ch.uncovered(home) == [] and all(ch.uncovered(dict(home, samples=[s])) == [] for s in home["samples"])
    ids = [f["id"] for f in home["fields"]]
    assert "emoji" not in ids                                                    # 唯讀推導欄位不用講
    f = {x["id"]: x for x in home["fields"]}
    assert f["title"]["takes_rest"] and "values" not in f["title"]
    assert f["amount"]["unit"] == "元/塊" and "derive" in f["type"]
    assert "收支類型「{type}」" in home["confirm"]["zh"] and "{type}" in home["confirm"]["nan"]
    assert home["placeholder"].startswith("例如：午餐花了120元")
    assert home["sample_text"] == "午餐 120 元"                                   # 原本麥克風的示範句（AC-1 引用）


def test_home_keeps_one_microphone():
    d, _ = _run()
    root = d.pages[0]
    mics = [c for c in root.components if _is_mic(c)]
    assert [c["type"] for c in mics] == ["chat_home"]
    assert not _comp(d, "/", "voice_input")
    assert not _comp(d, "/", "ai_result")                                        # 只回「已記錄：午餐 120 元」的假記錄入口拿掉


def test_talk_idea_keeps_ai_chat_but_only_one_microphone():
    sp = copy.deepcopy(SPEC)
    d = _design(sp)
    design_problems(d, None, [c["id"] for c in ACS], [c["description"] for c in ACS], True, False,
                    ai_talk={"why": "跟 AI 聊天", "voice": True, "speak": True})
    ais = _comp(d, "/", "ai_result")
    assert ais and not any(_is_mic(c) for c in ais)                              # AI 對話留著接抓不到欄位的話，麥克風只在 chat_home
    assert [c["type"] for c in d.pages[0].components if _is_mic(c)] == ["chat_home"]


@pytest.mark.skipif(not shutil.which("node") or not EXTRACT.exists(), reason="需要 node 和 Dev B 的 extract.js")
def test_dev_b_extract_fills_every_required_field_from_natural_sentences():
    d, _ = _run()
    home = _comp(d, "/", "chat_home")[0]
    said = home["samples"] + [home["sample_text"], "早餐60元", "領了獎金5000元", "今天搭計程車花了250元", "買咖啡85塊"]
    js = (f"import {{ extract }} from {json.dumps(EXTRACT.as_uri())};"
          f"const F = {json.dumps(home['fields'], ensure_ascii=False)};"
          f"console.log(JSON.stringify({json.dumps(said, ensure_ascii=False)}.map((s) => [extract(s, F).values, extract(s, F).required_missing.length])))")
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    assert all(miss == 0 for _, miss in out), out
    assert out[0][0] == {"type": "支出", "category": "餐飲", "amount": "120", "title": "午餐"}
    assert out[1][0]["type"] == "收入" and out[1][0]["category"] == "薪資"
    assert out[4][0]["type"] == "支出" and out[4][0]["title"] == "早餐"           # 沒說支出：依類別給預設值


# ---------------------------------------------------------------- 4. 依值變色換 Emoji、門檻提醒
def test_tone_icon_and_threshold_when_the_idea_asks():
    d, _ = _run()
    for route, typ in (("/", "card_grid"), ("/auto-category", "card_grid"), ("/stats", "list")):
        c = _comp(d, route, typ)[0]
        assert c["tone"] == {"field": "type", "map": {"收入": "success", "支出": "danger"}} and c["icon"] == {"field": "emoji"}
    want = {"type": "threshold_alert", "label": "支出合計", "collection": "records", "sum": "amount", "where": {"type": "支出"},
            "limit": {"collection": "budgets", "field": "amount"}, "over_text": "預算已超支（超過 {over} 元）",
            "under_text": "還剩 {left} 元", "tone_over": "danger", "tone_under": "success"}
    assert _comp(d, "/", "threshold_alert") == [want] and _comp(d, "/budget", "threshold_alert") == [want]
    budget = _comp(d, "/budget", "form")[0]
    assert [f["name"] for f in budget["fields"]] == ["title", "amount"]              # 要使用者自己打「預算已超支」的欄位拿掉
    assert budget["success_message"] == "預算儲存成功" and budget["default_status"] == "使用中"
    texts = [c.get("text", "") for p in d.pages for c in p.components if c.get("type") == "text"]
    assert not any("超支" in t for t in texts)


def test_nothing_added_when_the_idea_does_not_ask():
    acs = [{"id": "AC-1", "description": "在首頁點擊語音輸入按鈕後記錄清單出現新記錄"}]
    sp = copy.deepcopy(SPEC)
    sp["app_name"], sp["summary"] = "記帳", ""
    d = _design(sp)
    design_problems(d, None, ["AC-1"], [acs[0]["description"]], True, False)
    assert not [c for p in d.pages for c in p.components if c.get("type") == "threshold_alert" or "tone" in c or "icon" in c]


def test_idea_colour_words_decide_the_tone():
    pages = [NS(route="/", components=[{"type": "list", "collection": "r"}])]
    dm = {"r": NS(rows=[{"type": "收入"}, {"type": "支出"}])}
    fr.tone_icon(pages, dm, "收入用紅色、支出用綠色（股票習慣）")
    assert pages[0].components[0]["tone"]["map"] == {"收入": "danger", "支出": "success"}


def test_rules_are_idempotent():
    d, _ = _run()
    once = json.dumps([p.components for p in d.pages], ensure_ascii=False, sort_keys=True)
    design_problems(d, None, [c["id"] for c in ACS], [c["description"] for c in ACS], needs_voice(BRIEF), False)
    assert json.dumps([p.components for p in d.pages], ensure_ascii=False, sort_keys=True) == once


def test_ac_budget_is_really_exceeded_by_demo_data():
    d, _ = _run()                                                                 # AC-4：預算「5000」、要看到超支；原本支出合計 1655
    rows = d.data_model["records"].rows
    assert len(rows) == 5 and sum(r["amount"] for r in rows if r["type"] == "支出") > 5000
    assert rows[-1]["id"] == 5 and rows[-1]["type"] == "支出"
    low = [dict(c, description="把預算改成 1000 並儲存後，出現「預算已超支」") if c["id"] == "AC-4" else c for c in ACS]
    d, _ = _run(acs=low)
    assert len(d.data_model["records"].rows) == 4                                 # 1655 > 1000：不用補


def test_ac_emoji_is_put_into_the_category_map():
    acs = [dict(c, description="在首頁點擊語音輸入按鈕後，系統自動辨識並帶入「餐飲」類別與對應 Emoji「🍱」") if c["id"] == "AC-2" else c
           for c in ACS]
    d, ps = _run(acs=acs)
    emo = next(f for f in _comp(d, "/", "form")[0]["fields"] if f["name"] == "emoji")
    assert emo["derive"]["map"]["餐飲"] == "🍱"
    rows = {r["title"]: r["emoji"] for r in d.data_model["records"].rows}
    assert rows["午餐"] == "🍱" and rows["咖啡"] == "☕"                          # 原本用舊 emoji 的才換；咖啡自己的不動
    assert not [x for x in ps if "🍱" in x]
    acs = [dict(c, description="說出「搭捷運30元」後卡片顯示「🚇」") if c["id"] == "AC-2" else c for c in ACS]
    d, _ = _run(acs=acs)                                                          # 沒寫類別：用項目「捷運」的同義詞對到交通
    assert next(f for f in _comp(d, "/", "form")[0]["fields"] if f["name"] == "emoji")["derive"]["map"]["交通"] == "🚇"
