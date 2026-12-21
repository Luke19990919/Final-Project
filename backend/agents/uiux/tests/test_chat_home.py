"""AI 對話首頁 chat_home（使用者回饋 12/20 第 3 點；格式與 Dev B 12/20 對齊，見 chat_home.py）。

- 點子有 AI 對話或語音輸入 → "/" 放 chat_home（navbar 後面）、同頁 ai_result 對話緊接在下面、hero 拿掉但連結留著
- fields 從要自動填的表單推（id、類型、同義詞、範例、假資料值、選項、單位）
- 巡檢會把 samples 輸進對話框：samples 加起來要涵蓋所有必填欄位（PM 12/20，用程式檢查）
- confirm.nan／missing.nan 會唸：道地台語漢字（taigi.check 沒有華語用字、沒有念不出來的字）
"""
import copy
import json
import re

import pytest

from backend.agents.common import taigi
from backend.agents.uiux import agent
from backend.agents.uiux import chat_home as ch
from backend.agents.uiux.agent import design_problems

from .test_ac_coverage import _design
from .test_mock_chat import ELDER_CHAT, TEXTBOOK, TYPED_CHAT

MOCK = json.loads(agent._MOCK_PATH.read_text(encoding="utf-8"))
POST = next(c for p in MOCK["pages"] if p["route"] == "/post" for c in p["components"] if c.get("type") == "form")
BOOKS = MOCK["data_model"]["books"]["rows"]
MED_FORM = {"type": "form", "collection": "reminders", "submit_label": "新增提醒",
            "fields": [{"name": "time", "label": "吃藥時間", "type": "time", "required": True},
                       {"name": "drug", "label": "藥名", "type": "text", "required": True, "placeholder": "例：降血壓藥"}]}
MED_ROWS = [{"id": 1, "time": "08:00", "drug": "降血壓藥"}, {"id": 2, "time": "21:00", "drug": "維他命C"}]


@pytest.fixture
def mock(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)


def _nan_ok(text: str, fields: list[dict]) -> bool:
    """佔位換成範例值再檢查（{label} 換成欄位的台語 label）。沒裝 taibun 就跳過。"""
    for f in fields:
        text = text.replace("{" + f["id"] + "}", str((f.get("examples") or ["1"])[0]))
    text = text.replace("{label}", fields[0].get("label_nan", fields[0]["label"]) if fields else "藥名")
    res = taigi.check(text)
    return res is None or res == ([], [])


# ---------------------------------------------------------------- 欄位、範例句
def test_fields_come_from_the_form_and_fake_data():
    comp = ch.build(POST, BOOKS, form_route="/post", voice=True)
    f = {x["id"]: x for x in comp["fields"]}
    assert list(f) == ["title", "course", "price", "condition", "trade", "wants"]
    assert [x["id"] for x in comp["fields"] if x["required"]] == ["title", "course", "price", "condition"]
    assert f["price"]["type"] == "number" and f["price"]["unit"] == "元" and "多少錢" in f["price"]["synonyms"]
    assert f["condition"]["options"] == ["全新", "九成新", "八成新", "七成新以下"]
    assert f["title"]["values"][0] == BOOKS[0]["title"] and "書名" in f["title"]["synonyms"]
    assert "—" not in sum((x.get("values", []) for x in comp["fields"]), [])          # 佔位符號不算假資料值
    assert comp["collection"] == "books" and comp["form_route"] == "/post" and comp["voice"] is True


def test_samples_cover_every_required_field():
    comp = ch.build(POST, BOOKS, form_route="/post")
    assert len(comp["samples"]) == 2 and ch.uncovered(comp) == []
    for s in comp["samples"]:                                                       # 每一句都涵蓋全部必填欄位
        assert ch.uncovered(dict(comp, samples=[s])) == []
    assert comp["samples"][0].startswith("我要刊登，書名是微積分（第八版）")


def test_uncovered_reports_required_fields_missing_from_samples():
    comp = ch.build(POST, BOOKS)
    assert ch.uncovered(dict(comp, samples=[])) == ["title", "course", "price", "condition"]
    assert ch.uncovered(dict(comp, samples=["我要刊登，書名是微積分（第八版），使用課程是微積分（一），參考價350元"])) == ["condition"]


def test_medicine_uses_pm_templates():
    comp = ch.build(MED_FORM, MED_ROWS, form_route="/remind", voice=True, auto_save=False)      # 只填表單：PM 12/20 的模板
    assert comp["confirm"] == {"zh": "已幫你設定{time}吃{drug}", "nan": "已經共你設好{time}食{drug}喔"}
    saving = ch.build(MED_FORM, MED_ROWS, form_route="/remind", voice=True)                        # 自動存：還缺欄位才出現，不能說已設定
    assert saving["confirm"] == {"zh": "已幫你填好：{time}吃{drug}", "nan": "已經共你填好矣：{time}食{drug}喔"}
    assert saving["missing"] == {"zh": "還差「{label}」，直接講就好。", "nan": "猶欠「{label}」，直接講就好喔。"}
    assert comp["samples"] == ["08:00吃降血壓藥", "21:00吃維他命C"] and ch.uncovered(comp) == []
    f = {x["id"]: x for x in comp["fields"]}
    assert f["time"]["label_nan"] == "食藥仔時間" and "label_nan" not in f["drug"]    # missing.nan 的 {label} 念這個
    assert "幾點" in f["time"]["synonyms"] and "藥名" in f["drug"]["synonyms"]


def test_spoken_taigi_is_authentic():
    for comp in (ch.build(POST, BOOKS, voice=True), ch.build(MED_FORM, MED_ROWS, voice=True), ch.build(None, [], talk=True),
                 ch.build(POST, BOOKS, voice=True, auto_save=False), ch.build(MED_FORM, MED_ROWS, voice=True, auto_save=False)):
        assert _nan_ok(comp["greeting_nan"], comp["fields"]), comp["greeting_nan"]
        for k in ("confirm", "missing"):
            if k in comp:
                assert _nan_ok(comp[k]["nan"], comp["fields"]), comp[k]["nan"]
                assert set(re.findall(r"\{(\w+)\}", comp[k]["zh"])) == set(re.findall(r"\{(\w+)\}", comp[k]["nan"]))


def test_greeting_and_placeholder_follow_voice():
    typed = ch.build(None, [], talk=True)
    assert typed["greeting"] == "你好！想聊什麼都可以，直接打字告訴我。" and typed["placeholder"] == "輸入想說的話"
    assert "confirm" not in typed and typed["fields"] == []
    spoken = ch.build(POST, BOOKS, voice=True)                          # 有表單、有集合＝講完就存（PM 12/21）
    demo = ch.demo(spoken["fields"], BOOKS)                              # 歡迎詞示範一句完整的話（PM 12/21）
    assert demo and spoken["greeting"] == f"你好！要刊登的話，直接講就會記下來。例如：「{demo}」" and "麥克風" in spoken["placeholder"]
    assert spoken["auto_save"] is True and "記下來" in spoken["placeholder"]
    fill_only = ch.build(POST, BOOKS, voice=True, auto_save=False)       # 只填表單：照舊叫人說或打字
    assert fill_only["greeting"] == f"你好！要刊登的話，直接用說的或打字告訴我就好。例如：「{demo}」" and fill_only["auto_save"] is False
    bare = ch.texts(spoken["fields"], POST, False, True, True)          # 沒有例句可示範：歡迎詞照舊
    assert bare["greeting"] == "你好！要刊登的話，直接講就會記下來。"


# ---------------------------------------------------------------- 放到首頁
def test_textbook_has_no_chat_home(mock):
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    assert not [c for p in st["design_spec"]["pages"] for c in p["components"] if c.get("type") == "chat_home"]


@pytest.mark.parametrize("state,voice", [(ELDER_CHAT, True), (TYPED_CHAT, False)])
def test_chat_ideas_get_chat_home_above_the_chat(mock, state, voice):
    st = copy.deepcopy(state)
    st["task"] = "design"
    agent.run(st)
    root = next(p for p in st["design_spec"]["pages"] if p["route"] == "/")
    assert [c["type"] for c in root["components"]][:3] == ["navbar", "chat_home", "ai_result"]
    assert "hero" not in [c["type"] for c in root["components"]]
    home, ai = root["components"][1], root["components"][2]
    assert home["fields"] == [] and home["samples"] == ai["samples"][:3]             # 沒表單：整句交給 ai_result
    assert home["voice"] is voice
    assert st["design_spec"]["layout"]["archetype"] == "chat_first"


def _voice_spec(ac_hero: bool = False) -> tuple:
    sp = copy.deepcopy(MOCK)
    post = next(p for p in sp["pages"] if p["route"] == "/post")
    post["components"].insert(1, {"type": "voice_input", "target": "title", "sample_text": "微積分", "label": "按住說話"})
    sp["data_model"] = {k: v for k, v in sp["data_model"].items()}
    acs = ["首頁顯示「" + next(c for c in sp["pages"][0]["components"] if c.get("type") == "hero")["title"] + "」"] if ac_hero else []
    return _design(sp), acs


def test_voice_input_idea_fills_that_form_and_hero_links_stay():
    d, acs = _voice_spec()
    hero = copy.deepcopy(next(c for c in d.pages[0].components if c.get("type") == "hero"))
    assert agent._fix_chat_home(d, None, acs, {}, {}, True) == []
    root = d.pages[0]
    assert [c["type"] for c in root.components][:2] == ["navbar", "chat_home"] and "hero" not in [c["type"] for c in root.components]
    assert root.components[1]["form_route"] == "/post" and ch.uncovered(root.components[1]) == []
    buttons = [(c["label"], c["to"]) for c in root.components if c.get("type") == "button"]
    assert (hero["cta"]["label"], hero["cta"]["to"]) in buttons                       # hero 的連結變成按鈕，頁面照樣走得到


def test_hero_quoted_by_acceptance_stays():
    d, acs = _voice_spec(ac_hero=True)
    agent._fix_chat_home(d, None, acs, {}, {}, True)
    assert [c["type"] for c in d.pages[0].components][:3] == ["navbar", "chat_home", "hero"]


def test_fix_is_idempotent():
    d, acs = _voice_spec()
    agent._fix_chat_home(d, None, acs, {}, {}, True)
    once = copy.deepcopy(d.pages[0].components)
    agent._fix_chat_home(d, None, acs, {}, {}, True)
    assert d.pages[0].components == once


def test_required_field_without_any_example_is_a_problem():
    d, _ = _voice_spec()
    post = next(p for p in d.pages if p.route == "/post")
    form = next(c for c in post.components if c.get("type") == "form")
    form["fields"].append({"name": "isbn", "label": "ISBN 碼", "type": "text", "required": True})   # 假資料沒有、也沒有 placeholder
    ps = [x for x in design_problems(d, None, [], [], needs_voice=True) if "chat_home" in x]
    assert len(ps) == 1 and "「ISBN 碼」" in ps[0] and "placeholder" in ps[0]
    assert not [x for x in design_problems(d, None, [], [], needs_voice=True, lenient=True) if "chat_home" in x]   # 最後一次不擋


def test_no_talk_no_voice_no_chat_home():
    d, _ = _voice_spec()
    for pg in d.pages:
        pg.components = [c for c in pg.components if c.get("type") != "voice_input"]
    before = copy.deepcopy(d.pages[0].components)
    assert agent._fix_chat_home(d, None, [], {}, {}, False) == []
    assert d.pages[0].components == before


def test_text_fields_without_data_still_have_values_and_use_label_is_value():
    """Dev B 12/20：文字欄位的值要在 values 裡，或寫成「label是值」才填得到。"""
    form = {"type": "form", "collection": "alarms", "submit_label": "儲存鬧鐘",
            "fields": [{"name": "time", "label": "鬧鐘時間", "type": "text", "required": True, "placeholder": "08:00"},
                       {"name": "title", "label": "提醒標題", "type": "text", "required": True, "placeholder": "例：每日吃藥提醒"}]}
    comp = ch.build(form, [])
    f = {x["id"]: x for x in comp["fields"]}
    assert f["time"]["values"] == ["08:00"] and f["title"]["values"] == ["每日吃藥提醒"]
    assert comp["samples"][0] == "我要儲存鬧鐘，鬧鐘時間是08:00，提醒標題是每日吃藥提醒" and ch.uncovered(comp) == []
