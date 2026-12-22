"""#2 長輩取向 3 套風格、key_screens／main_task、選風格時的打字調整（design/prodvigator_0to1/SPEC.md 9.1、9.3；PM 12/20）。

- 長輩或視力不好 → 改用「暖陽大字／診所清爽／夜讀高對比」，推薦暖陽大字；理由的數字全由 tokens 算
- 所有文字色對 bg、surface，按鈕字對按鈕底都 ≥ 4.5；字級 14～32px；值過得了 Dev B codegen 的過濾
- key_screens、main_task 由程式算（不用模型）；schema 還沒有這兩個欄位時 conform 會收掉
- style_note：只調被選提案的 tokens；做不到的誠實回「這項沒辦法調」；改了什麼逐項列出
- 教科書 Demo（非長輩）的輸出跟這次修改前完全一樣（新增欄位除外）
"""
import copy
import hashlib
import itertools
import json
import re

import pytest

from backend.agents.uiux import agent, style_tweak
from backend.agents.uiux.styles import ELDER_PRESETS, STYLE_IDS, STYLE_PRESETS, contrast, get_preset, metrics, text_pairs

from .test_mock_chat import ELDER_CHAT, TEXTBOOK, _brief

# 教科書 Demo（design＋finalize＋兩則訊息）的 sha256；新增欄位（key_screens、main_task、metrics）先拿掉再算。
# BEFORE：長輩提案這次修改前的程式跑出來的。
# NOW：PM 12/20 核准把一般風格 4 個文字色調深（styles.py 開頭註解）之後；把這 4 個色碼換回舊值就要等於 BEFORE，
#      證明除了這 4 個色碼，教科書輸出一個字都沒變。
TEXTBOOK_FLOW_SHA256_BEFORE = "32de3036eab24f0136b6146d777d1e0ac1b0f149f73e9ea458aa43e7c8e8caff"
TEXTBOOK_FLOW_SHA256 = "d594646768201b4b6445c9cb7b5529be34a8b6d943fe04ec7212f474c6e7c92b"
# LAYOUT：回饋 12/20 第 2 點加上 design_spec.layout，設計訊息多一行版面理由之後（PM 同意教科書 mock 這樣改）；
#         拿掉 layout 欄位和那一行就要等於上面的 TEXTBOOK_FLOW_SHA256，證明其他一個字都沒變。
TEXTBOOK_FLOW_SHA256_LAYOUT = "05986503c4d7d386f4b42c6b4efb256686bb5a9844b23bcd81a3ee1799ca1275"
# LOOK：PM 12/20 風格個性 token（字型、圓角、按鈕、卡片、密度、頁首）＋理由後面多「　樣子：…。」；
#       把 token 改回舊值、拿掉新鍵與「樣子」那段，就要等於上面的 TEXTBOOK_FLOW_SHA256_LAYOUT。
TEXTBOOK_FLOW_SHA256_LOOK = "1c8502439ac929aa3b132ae897098bbbc9193951c5da07e9aeba1ecfcf3d50f8"
_SANS = "'Noto Sans TC', 'PingFang TC', 'Microsoft JhengHei', system-ui, sans-serif"
LOOK_1220_OLD = {"clean": {"radius": "8px", "shadow": "0 1px 2px rgba(15,23,42,0.06)"},
                 "young": {"radius": "16px", "font_heading": _SANS, "density": "comfortable"},
                 "warm": {"radius": "12px", "density": "comfortable"}}
LOOK_1220_NEW_KEYS = ("font_weight_heading", "button_shape", "card_style", "header")
# PENDEV：PM 12/20 第二輪，一般三套改用 pen.dev 三組色系（id 不變，名稱、顏色、字級換掉；教科書從紫色變成深色亮黃）；
#         把三套的名稱、audience、tokens 換回 PENDEV_1220_OLD，就要等於上面的 TEXTBOOK_FLOW_SHA256_LOOK。
TEXTBOOK_FLOW_SHA256_PENDEV = "fd10e36f2505d61cd626df25847be676a83ff8062c696d7657db1c5f81191968"
# STYLETALK：PM 12/20，風格名稱只能來自當下的 style_options：模型摘要裡談風格的句子一律拿掉（推薦句由程式用當下名稱寫）；
#            把拿掉的那句放回去，就要等於上面的 TEXTBOOK_FLOW_SHA256_PENDEV。
TEXTBOOK_FLOW_SHA256_STYLETALK = "afaa8989476a76d6cab786baacf5fc3a98f2eed4bfdbe46f8d30e6e6d0ef3d65"
STYLETALK_1220_DROPPED = ("就能上架。", "目標客群是同校大學生，我建議用「活潑年輕」風格。")
# KNOWNLIM：架構師 12/20 加了 DesignSpec.known_limitations，#2 每份 spec 都寫（教科書不是語言學習類＝空清單）；
#           拿掉這個鍵，就要等於上面的 TEXTBOOK_FLOW_SHA256_STYLETALK。
TEXTBOOK_FLOW_SHA256_KNOWNLIM = "07336f2c0a6dc2c4272fbddb5fb2f9f49960c86f8f01891ace012c76a2170820"
# WARNINGS：PM 12/21，自我檢查沒過照樣交出、剩下的問題寫進 spec.warnings（架構師加的欄位）；教科書沒有任何警告＝空清單；
#           拿掉這個鍵，就要等於上面的 TEXTBOOK_FLOW_SHA256_KNOWNLIM。
TEXTBOOK_FLOW_SHA256_WARNINGS = "8b81894cc716b1bee6fe0b9245555d80346fda82f13d6086dcc9eaea91139ef6"
# C10：PM 12/22 驗收條件做得到。AC-1 只填書名、科系、書況就按「刊登」→ 刊登表單的「使用課程」「參考價（元）」改成選填（不然會卡在「請填寫」）；
#      不跑 C10，就要等於上面的 TEXTBOOK_FLOW_SHA256_WARNINGS。
TEXTBOOK_FLOW_SHA256_C10 = "4cfacfc356d9512fbcb82283ff82bae7cf2b82a691b3ebe35d911400d7397fbe"
_ROUND = "'Yuanti TC', 'Yuppy TC', 'PingFang TC', 'Noto Sans TC', sans-serif"
_SERIF = "'Noto Serif TC', 'Songti TC', serif"
PENDEV_1220_OLD = {
    "clean": {"name": "清爽專業", "tokens": {
        "primary": "#2563EB", "primary_fg": "#FFFFFF", "accent": "#0EA5E9", "bg": "#F8FAFC", "surface": "#FFFFFF", "ink": "#0F172A",
        "muted": "#64748B", "line": "#E2E8F0", "danger": "#DC2626", "success": "#12843C", "radius": "6px", "font": _SANS,
        "font_heading": _SANS, "shadow": "none", "density": "compact", "font_weight_heading": "600", "button_shape": "square",
        "card_style": "outline", "header": "minimal"}},
    "young": {"name": "活潑年輕", "audience": "18–24 歲學生與年輕族群、社群／交換／媒合／揪團類服務，常用 IG、Dcard 的使用者", "tokens": {
        "primary": "#7C3AED", "primary_fg": "#FFFFFF", "accent": "#FACC15", "bg": "#FAF5FF", "surface": "#FFFFFF", "ink": "#1E1B4B",
        "muted": "#6B7280", "line": "#E9D5FF", "danger": "#DC1C47", "success": "#0B8059", "radius": "20px", "font": _SANS,
        "font_heading": _ROUND, "shadow": "0 4px 14px rgba(124,58,237,0.12)", "density": "cozy", "font_weight_heading": "800",
        "button_shape": "pill", "card_style": "raised", "header": "solid"}},
    "warm": {"name": "溫暖生活", "tokens": {
        "primary": "#C2410C", "primary_fg": "#FFFFFF", "accent": "#65A30D", "bg": "#FFF7ED", "surface": "#FFFDF9", "ink": "#3F2A1D",
        "muted": "#846C5C", "line": "#F1DFCC", "danger": "#B91C1C", "success": "#4D7C0F", "radius": "14px", "font": _SANS,
        "font_heading": _SERIF, "shadow": "0 2px 8px rgba(63,42,29,0.08)", "density": "roomy", "font_weight_heading": "700",
        "button_shape": "rounded", "card_style": "flat", "header": "centered"}},
}
PENDEV_1220_NAMES = {"夜色活力": "活潑年輕", "暖陽生活": "溫暖生活"}                                  # 新 → 舊
TEXTBOOK_LAYOUT = {"archetype": "catalog", "nav": "top", "variants": {"card_grid": "grid"}}   # 市集目錄＝Dev B 的預設（現在的樣子）
PM_1220_COLORS = {"#12843C": "#16A34A", "#DC1C47": "#E11D48", "#0B8059": "#10B981", "#846C5C": "#8A7060"}   # 新 → 舊

SPEC_TABLE = {  # SPEC 9.1 的數字（12.67／4.96…），四捨五入到小數 1 位，跟 Dev B metrics_for 一樣
    "elder_warm": {"contrast": 12.7, "button_contrast": 5.0, "body_px": 22},
    "elder_clinic": {"contrast": 13.0, "button_contrast": 4.9, "body_px": 18},
    "elder_night": {"contrast": 18.9, "button_contrast": 13.1, "body_px": 24},
}
REQUIRED = {"primary", "primary_fg", "accent", "bg", "surface", "ink", "muted", "line", "danger", "success",
            "radius", "font", "font_heading", "font_size", "font_weight_heading"}
LOW_VISION = _brief("做一個幫視力不好的人讀藥袋的 App", ["慢性病患者"], ["拍藥袋念出藥名"], [], ["拍藥袋後會念出藥名"])


@pytest.fixture
def mock(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)


def _codegen_ok(k: str, v: str) -> bool:
    """同 Dev B codegen 的 theme.css 過濾規則。"""
    v = str(v).strip()
    if k == "font_weight_heading":
        return bool(re.fullmatch(r"[1-9]00", v))
    if k == "font_size":
        return bool(re.fullmatch(r"(1[4-9]|2[0-9]|3[0-2])(\.\d+)?px", v))
    return bool(v) and not re.search(r"[;{}<>\\]|url\(|@import|expression\(", v)


# ---------------------------------------------------------------- 3 套提案
def test_elder_presets_are_complete_and_readable():
    assert [s["name"] for s in ELDER_PRESETS] == ["暖陽大字", "診所清爽", "夜讀高對比"]
    for s in ELDER_PRESETS:
        t = s["tokens"]
        assert REQUIRED <= set(t), s["id"]
        assert metrics(t) == SPEC_TABLE[s["id"]]
        assert min(text_pairs(t).values()) >= 4.5, (s["id"], {k: v for k, v in text_pairs(t).items() if v < 4.5})
        assert all(_codegen_ok(k, v) for k, v in t.items()), s["id"]
    assert get_preset("elder_night")["tokens"]["font_weight_heading"] == "900"


@pytest.mark.parametrize("state,expect", [
    (ELDER_CHAT, "目標使用者是「獨居長輩」"),
    (_brief("長輩用藥提醒", ["家中長輩（接收提醒）", "照顧長輩的家屬"], ["提醒吃藥"], [], ["會提醒"]), "目標使用者是「家中長輩（接收提醒）」"),
    (_brief("幫家屬記錄長輩用藥", ["照顧長輩的家屬"], ["記錄用藥"], [], ["可以記錄"]),       # PM 12/20：照顧長輩也算
     "目標使用者「照顧長輩的家屬」身邊有長輩，畫面也會拿給長輩看"),
    (_brief("用藥小幫手", ["忙碌的上班族"], ["用台語跟長輩對話"], [], ["會說台語"]), "需求要「跟長輩對話」，畫面也會拿給長輩看"),
    (_brief("提醒小幫手", ["忙碌的上班族"], ["每天提醒阿嬤吃藥"], [], ["會提醒"]), "需求要「提醒阿嬤吃藥」，畫面也會拿給長輩看"),
    (_brief("台語學習", ["上班族"], ["用台語跟 AI 練口說"], [], ["會說台語"]), ""),                 # 台語但沒有長輩
    (LOW_VISION, "需求提到「視力不好」"),
    (TEXTBOOK, ""),
])
def test_style_trigger(state, expect):
    assert agent.style_trigger(state) == expect


def test_elder_options_use_computed_numbers():
    opts = agent._style_options({"clean": "模型寫的理由"}, "clean", "目標使用者是「獨居長輩」")
    assert [o["id"] for o in opts] == ["elder_warm", "elder_clinic", "elder_night"]
    assert [agent.is_recommended(o) for o in opts] == [True, False, False]
    for o in opts:
        m = o["metrics"]
        assert f"內文 {m['body_px']}px、文字對比 {m['contrast']:.1f}:1、按鈕對比 {m['button_contrast']:.1f}:1" in o["rationale"]
        assert "模型寫的理由" not in o["rationale"]
    assert "文字對比 12.7:1、按鈕對比 5.0:1" in opts[0]["rationale"]
    warm, clinic, night = (o["rationale"] for o in opts)
    assert "建議這套：目標使用者是「獨居長輩」" in warm and "最大" not in warm and "最高" not in warm
    assert "三套裡字最大、三套裡對比最高" in night and "建議" not in night
    assert "最" not in clinic


def test_elder_design_in_mock_recommends_warm_only(mock):
    st = copy.deepcopy(ELDER_CHAT)
    st["task"] = "design"
    agent.run(st)
    msg = st["messages"][-1]["content"]
    assert "我建議「暖陽大字」" in msg
    assert not any(s["name"] in msg for s in STYLE_PRESETS)          # 模型摘要裡推薦一般風格的句子拿掉了
    ids = [o["id"] for o in st["design_spec"]["style_options"]]
    assert ids == ["elder_warm", "elder_clinic", "elder_night"]


def test_low_vision_also_triggers(mock):
    st = copy.deepcopy(LOW_VISION)
    st["task"] = "design"
    agent.run(st)
    assert st["design_spec"]["style_options"][0]["id"] == "elder_warm"


# ---------------------------------------------------------------- 教科書 Demo 不變
def _norm(spec: dict, drop: tuple = ()) -> dict:
    spec = {k: v for k, v in spec.items() if k not in ("key_screens", "main_task") + drop}
    spec["style_options"] = [{k: v for k, v in o.items() if k != "metrics"} for o in spec.get("style_options") or []]
    if spec.get("chosen_style"):
        spec["chosen_style"] = {k: v for k, v in spec["chosen_style"].items() if k != "metrics"}
    return spec


def _unlook(spec: dict) -> dict:
    spec = copy.deepcopy(spec)
    for o in (spec.get("style_options") or []) + ([spec["chosen_style"]] if spec.get("chosen_style") else []):
        o["tokens"] = {k: v for k, v in {**o["tokens"], **LOOK_1220_OLD.get(o["id"], {})}.items() if k not in LOOK_1220_NEW_KEYS}
        o["rationale"] = re.sub(r"(?:　)?樣子：[^。]*。", "", o.get("rationale", ""))
    return spec


def _unpendev(spec: dict) -> dict:
    spec = copy.deepcopy(spec)
    for o in (spec.get("style_options") or []) + ([spec["chosen_style"]] if spec.get("chosen_style") else []):
        o.update(copy.deepcopy(PENDEV_1220_OLD[o["id"]]))
    return spec


def _old_names(text: str) -> str:
    for new, old in PENDEV_1220_NAMES.items():
        text = text.replace(new, old)
    return text


def _textbook_flow(skip=()):
    from backend.agents.uiux import invariants
    rules = invariants.RULES
    invariants.RULES = [r for r in rules if r[0] not in skip]
    try:
        st = copy.deepcopy(TEXTBOOK)
        st["task"] = "design"
        agent.run(st)
        d1, m1 = _norm(st["design_spec"]), st["messages"][-1]["content"]
        st.update(task="finalize", chosen_style=next(o for o in st["design_spec"]["style_options"] if agent.is_recommended(o))["id"])
        agent.run(st)
        m2 = st["messages"][-1]["content"]
        return hashlib.sha256(json.dumps({"design": d1, "final": _norm(st["design_spec"]), "msgs": [m1, m2]}, ensure_ascii=False,
                                         sort_keys=True).encode()).hexdigest()
    finally:
        invariants.RULES = rules


def test_textbook_flow_is_unchanged(mock, monkeypatch):
    from backend.agents.uiux import invariants
    assert _textbook_flow() == TEXTBOOK_FLOW_SHA256_C10
    monkeypatch.setattr(invariants, "RULES", [r for r in invariants.RULES if r[0] != "C10"])   # 以下逐層拆回去（C10 之前的版本）
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    d1, m1 = _norm(st["design_spec"]), st["messages"][-1]["content"]
    assert [o["id"] for o in st["design_spec"]["style_options"]] == STYLE_IDS
    st.update(task="finalize", chosen_style=next(o for o in st["design_spec"]["style_options"] if agent.is_recommended(o))["id"])
    agent.run(st)
    assert "style_adjustment" not in st
    lay = st["design_spec"]["layout"]
    assert {k: lay[k] for k in TEXTBOOK_LAYOUT} == TEXTBOOK_LAYOUT and lay["why"].startswith("版面用「市集目錄」")
    m2 = st["messages"][-1]["content"]
    blob = json.dumps({"design": d1, "final": _norm(st["design_spec"]), "msgs": [m1, m2]}, ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == TEXTBOOK_FLOW_SHA256_WARNINGS
    assert (d1.pop("warnings"), st["design_spec"].pop("warnings")) == ([], [])
    blob = json.dumps({"design": d1, "final": _norm(st["design_spec"]), "msgs": [m1, m2]}, ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == TEXTBOOK_FLOW_SHA256_KNOWNLIM
    assert (d1.pop("known_limitations"), st["design_spec"].pop("known_limitations")) == ([], [])
    blob = json.dumps({"design": d1, "final": _norm(st["design_spec"]), "msgs": [m1, m2]}, ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == TEXTBOOK_FLOW_SHA256_STYLETALK
    assert agent.style_names_in(m1) == [] or set(agent.style_names_in(m1)) <= {o["name"] for o in d1["style_options"]}
    at, dropped = STYLETALK_1220_DROPPED
    m1 = m1.replace(at, at + dropped, 1)
    blob = json.dumps({"design": d1, "final": _norm(st["design_spec"]), "msgs": [m1, m2]}, ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == TEXTBOOK_FLOW_SHA256_PENDEV
    d1, m1, m2 = _unpendev(d1), _old_names(m1), _old_names(m2)
    st["design_spec"] = _unpendev(st["design_spec"])
    blob = json.dumps({"design": d1, "final": _norm(st["design_spec"]), "msgs": [m1, m2]}, ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == TEXTBOOK_FLOW_SHA256_LOOK
    d1, m1, m2 = _unlook(d1), re.sub(r"(?:　)?樣子：[^。]*。", "", m1), re.sub(r"(?:　)?樣子：[^。]*。", "", m2)
    st["design_spec"] = _unlook(st["design_spec"])
    blob = json.dumps({"design": d1, "final": _norm(st["design_spec"]), "msgs": [m1, m2]}, ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == TEXTBOOK_FLOW_SHA256_LAYOUT
    assert m1.count("\n" + lay["why"] + "\n") == 1                          # 設計訊息多的就是這一行
    blob = json.dumps({"design": _norm(d1, ("layout",)), "final": _norm(st["design_spec"], ("layout",)),
                       "msgs": [m1.replace("\n" + lay["why"], "", 1), m2]}, ensure_ascii=False, sort_keys=True)
    assert hashlib.sha256(blob.encode()).hexdigest() == TEXTBOOK_FLOW_SHA256
    for new, prev in PM_1220_COLORS.items():
        blob = blob.replace(new, prev)
    assert hashlib.sha256(blob.encode()).hexdigest() == TEXTBOOK_FLOW_SHA256_BEFORE


@pytest.mark.parametrize("sid", STYLE_IDS)
def test_general_presets_text_colors_pass(sid):
    """一般風格（教科書 Demo 用）當文字用的顏色對 bg、surface 也都 ≥ 4.5（PM 12/20）。"""
    pairs = text_pairs(get_preset(sid)["tokens"])
    assert min(pairs.values()) >= 4.5, {k: round(v, 2) for k, v in pairs.items() if v < 4.5}


# ---------------------------------------------------------------- key_screens／main_task
def _textbook_spec():
    from backend.agents.uiux import prompts
    st = copy.deepcopy(TEXTBOOK)
    d = agent._call(prompts.design_messages(st), st)
    return agent._build_spec(d, state=st)


def test_textbook_main_task_and_key_screens(mock):
    spec = _textbook_spec()
    assert spec["main_task"] == {"name": "刊登書籍", "steps": 2, "path": ["/", "/post"]}   # 點導覽列 1 下＋送出表單 1 下
    assert spec["key_screens"] == [
        {"route": "/", "name": "首頁", "why": "首頁"},
        {"route": "/post", "name": "刊登書籍", "why": "主要任務「刊登書籍」會經過"},
        {"route": "/browse", "name": "找書", "why": "對應功能「依課程／書名搜尋」"},
    ]
    assert not any(":" in s["route"] for s in spec["key_screens"])


def test_conform_keeps_new_fields_only_when_schema_has_them(mock):
    from shared.schemas.models import DesignSpec, StyleOption
    out = agent.conform(_textbook_spec())
    for k in ("key_screens", "main_task"):
        assert (k in out) == (k in DesignSpec.model_fields)
    assert ("metrics" in out["style_options"][0]) == ("metrics" in StyleOption.model_fields)


def test_main_task_unreachable_or_without_features_is_none():
    pages = [{"route": "/", "name": "首頁", "maps_to_feature": "A", "components": [{"type": "text"}]},
             {"route": "/b", "name": "B", "maps_to_feature": "B", "components": [{"type": "form"}]}]
    assert agent.main_task(pages, [], ["B"]) is None                       # 沒有連結走得到 → 不硬湊
    assert agent.main_task(pages, [{"label": "B", "to": "/b"}], ["B"]) == {"name": "B", "steps": 2, "path": ["/", "/b"]}
    assert agent.main_task(pages, [], []) is None
    assert agent.main_task(pages, [], ["A"]) == {"name": "A", "steps": 0, "path": ["/"]}   # 首頁就是、沒有動作元件


def test_key_screens_skip_param_routes():
    pages = [{"route": "/", "name": "首頁", "maps_to_feature": "A"}, {"route": "/x/:id", "name": "詳情", "maps_to_feature": "A"},
             {"route": "/y", "name": "Y", "maps_to_feature": "A"}, {"route": "/z", "name": "Z", "maps_to_feature": "不在 MVP"}]
    assert [s["route"] for s in agent.key_screens(pages, ["A"], None)] == ["/", "/y"]


# ---------------------------------------------------------------- 打字調整
def _tweak(sid: str, note: str) -> dict:
    return style_tweak.apply_note(get_preset(sid)["tokens"], note)


def test_tweak_applies_and_lists_changed_keys():
    r = _tweak("elder_warm", "字再大一點、顏色更柔，按鈕換藍色")
    keys = [(a["key"], a["from"], a["to"]) for a in r["applied"]]
    assert ("font_size", "22px", "24px") in keys
    assert {k for k, _, _ in keys} == {"font_size", "primary", "accent"}
    assert r["tokens"]["font_size"] == "24px" and r["declined"] == []
    text = style_tweak.summary(r)
    assert "內文字級：22px → 24px（「字再大一點」）" in text and "主色：" in text


@pytest.mark.parametrize("sid,note,why", [
    ("elder_warm", "主色換黃色", "看不出是黃色"),
    ("elder_warm", "字改成 40px", "14～32px"),
    ("elder_warm", "要深色", "夜讀高對比"),
    ("elder_night", "白底", "暖陽大字"),
    ("elder_warm", "標題大一點", "沒辦法只調標題"),
    ("elder_warm", "字型換明體", "只有一種字型"),
    ("elder_warm", "背景換成淡藍色", "背景色"),
    ("elder_warm", "字換紅色", "文字顏色要顧對比"),
    ("elder_warm", "加一個動畫", "版面或功能"),
    ("elder_night", "字很大很大", None),
])
def test_tweak_declines_honestly(sid, note, why):
    r = _tweak(sid, note)
    if why is None:                                 # 24+4=28px 可以
        assert r["applied"][0]["to"] == "28px"
        return
    assert r["applied"] == [] and r["tokens"] == get_preset(sid)["tokens"]
    assert len(r["declined"]) == 1 and why in r["declined"][0]["reason"]
    assert "這項沒辦法調：「" + note + "」" in style_tweak.summary(r)


def test_contradicting_requests_cancel_out():
    r = _tweak("elder_warm", "字再大一點，字小一點")
    assert r["applied"] == [] and r["tokens"] == get_preset("elder_warm")["tokens"]
    assert "互相抵銷" in r["kept"][0]["reason"]


def test_tweak_kept_when_already_so():
    r = _tweak("elder_night", "要深色")
    assert r["applied"] == r["declined"] == [] and "本來就是深色底" in r["kept"][0]["reason"]
    assert _tweak("elder_night", "字改成 24px")["kept"]


def test_tweak_clamps_to_range():
    t = dict(get_preset("elder_night")["tokens"], font_size="30px")
    assert style_tweak.apply_note(t, "字再大很多")["tokens"]["font_size"] == "32px"
    t["font_size"] = "32px"
    r = style_tweak.apply_note(t, "字再大一點")
    assert r["applied"] == [] and "上限 32px" in r["declined"][0]["reason"]


NOTES = ["字再大一點", "字小一點", "顏色更柔", "對比再高一點", "圓角大一點", "標題粗一點", "標題細一點",
         "主色換藍色", "主色換綠色", "主色換紅色", "主色換紫色", "主色換粉紅", "主色換灰色", "主色換黑色", "主色換橘色"]


@pytest.mark.parametrize("sid", [s["id"] for s in ELDER_PRESETS + STYLE_PRESETS])
def test_tweaks_never_push_contrast_below_floor(sid):
    base = get_preset(sid)["tokens"]
    before = text_pairs(base)
    for a, b in itertools.combinations(NOTES, 2):
        r = style_tweak.apply_note(base, f"{a}，{b}")
        after = text_pairs(r["tokens"])
        bad = {k: v for k, v in after.items() if v < 4.5 and v < before[k] - 1e-9}
        assert not bad, (sid, a, b, bad)
        assert all(_codegen_ok(k, v) for k, v in r["tokens"].items()), (sid, a, b)
        changed = {k for k in base if base.get(k) != r["tokens"].get(k)} | {k for k in r["tokens"] if k not in base}
        assert changed == {x["key"] for x in r["applied"]}, (sid, a, b)        # 回覆列的 key＝實際改的 key


def test_finalize_applies_style_note(mock):
    st = copy.deepcopy(ELDER_CHAT)
    st["task"] = "design"
    agent.run(st)
    st.update(task="finalize", chosen_style="elder_warm", style_note="字再大一點，加一個動畫")
    agent.run(st)
    tok = st["design_spec"]["chosen_style"]["tokens"]
    assert tok["font_size"] == "24px" and tok["primary"] == "#B65314"
    from shared.schemas.models import StyleOption
    if "metrics" in StyleOption.model_fields:
        assert st["design_spec"]["chosen_style"]["metrics"]["body_px"] == 24                   # 調整後重算，不是提案時的 22
    msg = st["messages"][-1]["content"]
    assert msg.startswith("已套用「暖陽大字」風格") and "內文字級：22px → 24px" in msg and "這項沒辦法調：「加一個動畫」" in msg
    adj = st["style_adjustment"]
    assert adj["note"] == "字再大一點，加一個動畫" and [a["key"] for a in adj["applied"]] == ["font_size"]
    assert get_preset("elder_warm")["tokens"]["font_size"] == "22px"           # 預設庫沒有被改到


def test_finalize_note_with_nothing_applicable_says_so(mock):
    st = copy.deepcopy(ELDER_CHAT)
    st["task"] = "design"
    agent.run(st)
    st.update(task="finalize", chosen_style="elder_night", style_note="要深色")
    agent.run(st)
    msg = st["messages"][-1]["content"]
    assert "這項不用調" in msg and "沒有改任何設定" in msg
    assert st["design_spec"]["chosen_style"]["tokens"] == get_preset("elder_night")["tokens"]


def test_empty_note_is_same_as_before(mock):
    st = copy.deepcopy(ELDER_CHAT)
    st["task"] = "design"
    agent.run(st)
    st.update(task="finalize", chosen_style="elder_clinic", style_note="  ")
    agent.run(st)
    assert st["messages"][-1]["content"] == "已套用「診所清爽」風格，設計規格交給 #3 開發 Agent 製作 POC。"
    assert "style_adjustment" not in st


def test_contrast_matches_dev_b_formula():
    from backend.agents.dev.style_previews import contrast as dev_contrast, metrics_for
    for s in ELDER_PRESETS + STYLE_PRESETS:
        t = s["tokens"]
        assert round(contrast(t["ink"], t["bg"]), 1) == dev_contrast(t["ink"], t["bg"])
        assert metrics_for(t) == metrics(t)
