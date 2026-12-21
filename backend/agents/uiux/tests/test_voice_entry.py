"""語音入口：講一句話就記好（PM 12/21，使用者第 4 次實測 prj_e99542537a：講完還要按「手動新增紀錄」，跟一般記帳軟體沒有差別）。

問題類別與測試：
1. 語音入口要存的表單「必填而且沒有預設值」太多，一句話講不完 → 程式給預設值（日期 today、分類「其他」＋自動判斷、圖示依分類），
   還是太多才給時間 now、select 最常見的值，再多就改選填（驗收提到必填的不改）。每種欄位形狀都測，不只這次的記帳表單。
2. 入口沒指到存得到的表單、集合 → chat_home／有 fields 的 voice_input 一律帶 collection＋auto_save（格式與 Dev B 12/21 對齊）。
3. 文字叫使用者「手動新增」「請按…」→ 歡迎詞、提示寫「直接講就會記下來」，同頁叫人手動新增的那句換掉。
   存好時 Dev B 用固定的「已記下 ✓」；confirm＋missing 只在還缺欄位（還沒存）時出現 →「已幫你填好：…。還差「…」，直接講就好。」，不說已記下。
不變條件 C8 把 1～3 鎖住（違反就抓到、補完後通過、補一次就穩定）。
"""
import copy
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from backend.agents.common import taigi
from backend.agents.uiux import agent, guard, prompts
from backend.agents.uiux import chat_home as ch
from backend.agents.uiux import invariants as inv
from backend.agents.uiux import voice_entry as ve
from backend.agents.uiux.agent import design_problems, needs_voice

from .test_ac_coverage import _design
from .test_mock_chat import TEXTBOOK

HERE = Path(__file__).resolve().parent
EXTRACT = HERE.parents[3] / "poc-runtime/template/src/lib/extract.js"
FX = json.loads((HERE / "fixtures" / "voice_autosave.json").read_text())
BRIEF, SPEC = FX["brief"], FX["spec"]
ACS = BRIEF["acceptance_criteria"]
MANUAL_WORDS = ("手動", "請確認後按", "請點擊", "按鈕開始")


@pytest.fixture
def mock(monkeypatch):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.delenv("UIUX_MOCK_FILE", raising=False)


def _run(sp=None):
    guard.start()
    d = _design(copy.deepcopy(sp or SPEC))
    ps = design_problems(d, None, [a["id"] for a in ACS], [a["description"] for a in ACS], needs_voice(BRIEF), False)
    return d, ps


def _home(d):
    return next(c for c in d.pages[0].components if c.get("type") == "chat_home")


def _form(d, route="/"):
    return next(c for p in d.pages if p.route == route for c in p.components if c.get("type") == "form")


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


# ---------------------------------------------------------------- 實測案例：語音記帳（6 個必填、叫人手動新增）
def test_live_case_one_sentence_is_enough_and_it_saves():
    assert len(ve.must_say(_form(_design(copy.deepcopy(SPEC)))["fields"])) == 6           # 修正前：6 個必填都要講
    d, ps = _run()
    assert ps == []
    form, home = _form(d), _home(d)
    by = {f["name"]: f for f in form["fields"]}
    assert [f["name"] for f in ve.must_say(form["fields"])] == ["title", "amount"]           # 只要講項目和金額
    assert by["date"]["default"] == "today"
    assert by["category"]["type"] == "select" and by["category"]["default"] == "其他" and "其他" in by["category"]["options"]
    assert by["emoji"]["derive"]["from"] == "category" and by["emoji"]["required"] is False      # 圖示依分類帶入
    assert by["type"]["derive"]["from"] == "category"                                           # 收支類型依分類給預設，講到動詞再改
    assert home["collection"] == "records" and home["auto_save"] is True and "records" in d.data_model
    hf = {f["id"]: f for f in home["fields"]}
    assert hf["date"]["default"] == "today" and hf["category"]["default"] == "其他"
    assert "早餐" in hf["category"]["item_keywords"]["餐飲"]                                    # 分類由講到的項目判斷
    assert home["samples"][0] == "早餐花了100元" and not any(w in s for s in home["samples"] for w in ("我要", "是", "今天", "2027"))
    assert ch.uncovered(home) == []


def test_live_case_texts_say_it_is_recorded_not_manual():
    d, _ = _run()
    home = _home(d)
    assert "直接講就會記下來" in home["greeting"] and "直接講就會記起來" in home["greeting_nan"]
    assert "直接講就會記下來" in home["placeholder"]
    assert home["confirm"]["zh"].startswith("已幫你填好：") and home["confirm"]["nan"].startswith("已經共你填好矣：")
    assert home["missing"] == {"zh": "還差「{label}」，直接講就好。", "nan": "猶欠「{label}」，直接講就好喔。"}
    assert not any(w in home["confirm"]["zh"] + home["confirm"]["nan"] for w in ("已記下", "記起來", "請"))         # 還沒存：不說已記下
    for s in [home["greeting"], home["greeting_nan"], home["placeholder"], home["confirm"]["zh"], home["confirm"]["nan"]] + home["samples"]:
        assert not any(w in s for w in MANUAL_WORDS), s
    assert d.pages[0].copy["empty"] == "尚無任何記帳資料，直接講就會記下來。"                    # 原本「請點擊上方按鈕開始記錄」
    notes = [w["detail"] for w in guard.warnings() if w["kind"] == "internal"]
    assert any("日期" in n and "今天" in n for n in notes) and all(w["plain"] == "" for w in guard.warnings() if w["kind"] == "internal")


def test_live_case_taigi_texts_are_authentic():
    d, _ = _run()
    home = _home(d)
    for s in (home["greeting_nan"], home["confirm"]["nan"], home["missing"]["nan"].replace("{label}", home["fields"][1]["label"])):
        for f in home["fields"]:
            s = s.replace("{" + f["id"] + "}", str((f.get("examples") or ["1"])[0]))
        res = taigi.check(s)
        assert res is None or res == ([], []), (s, res)


def test_live_case_is_idempotent():
    d, _ = _run()
    once = copy.deepcopy([p.components for p in d.pages]), copy.deepcopy(d.pages[0].copy)
    agent._fix_chat_home(d, None, [a["description"] for a in ACS], {}, {}, True)
    assert (copy.deepcopy([p.components for p in d.pages]), d.pages[0].copy) == once


@pytest.mark.skipif(not shutil.which("node") or not EXTRACT.exists(), reason="需要 node 和 Dev B 的 extract.js")
def test_dev_b_extract_saves_from_one_natural_sentence():
    """Dev B 的規則抽取（套完 default 之後）：範例句、驗收句、平常講法都不缺必填 → 自動存。"""
    d, _ = _run()
    home = _home(d)
    said = home["samples"] + ["早餐花了一百元", "午餐120元", "看電影花了300元", "買咖啡85塊"]
    js = (f"import {{ extract }} from {json.dumps(EXTRACT.as_uri())};"
          f"const F = {json.dumps(home['fields'], ensure_ascii=False)};"
          f"console.log(JSON.stringify({json.dumps(said, ensure_ascii=False)}.map((s) => [extract(s, F).values, extract(s, F).required_missing.map((f) => f.id)])))")
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout)
    if not any("date" in v for v, _ in out):
        pytest.skip("這版 extract.js 還沒套 fields[].default")
    assert all(miss == [] for _, miss in out), list(zip(said, out))
    assert out[0][0]["title"] == "早餐" and out[0][0]["amount"] == "100" and out[0][0]["category"] == "餐飲" and out[0][0]["type"] == "支出"
    assert out[-2][0]["category"] == "其他" and out[-2][0]["title"] == "看電影"                  # 判斷不出分類 → 其他


@pytest.mark.skipif(not shutil.which("node") or not EXTRACT.exists(), reason="需要 node 和 Dev B 的 extract.js")
def test_dev_b_reply_when_something_is_missing_does_not_claim_it_is_saved():
    """還缺欄位（沒存）：Dev B 的 reply() 接 confirm＋missing →「已幫你填好：…。還差「金額」，直接講就好。」"""
    d, _ = _run()
    home = _home(d)
    js = (f"import {{ extract, reply }} from {json.dumps(EXTRACT.as_uri())};"
          f"const F = {json.dumps(home['fields'], ensure_ascii=False)};"
          f"const C = {json.dumps(home['confirm'], ensure_ascii=False)}, M = {json.dumps(home['missing'], ensure_ascii=False)};"
          "const res = extract('早餐', F);"
          "console.log(JSON.stringify([res.required_missing.map((f) => f.id), reply(res, {confirm: C.zh, missing: M.zh}).say,"
          " reply(res, {confirm: C.nan, missing: M.nan, nan: true}).say]))")
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    need, zh, nan = json.loads(r.stdout)
    assert need == ["amount"]
    assert zh.startswith("已幫你填好：項目名稱「早餐」") and zh.endswith("還差「金額」，直接講就好。"), zh
    assert "已記下" not in zh and "按" not in zh and "表單" not in zh
    res = taigi.check(re.sub(r"「[^」]*」", "", nan))
    assert nan.endswith("猶欠「金額」，直接講就好喔。") and (res is None or res == ([], [])), nan


# ---------------------------------------------------------------- 類別 1：一句話講得完（各種欄位形狀）
def _f(name, label, typ="text", required=True, **kw):
    return {"name": name, "label": label, "type": typ, "required": required, **kw}


@pytest.mark.parametrize("field,rows,want", [
    (_f("d", "日期", "date"), [], {"default": "today"}),
    (_f("d", "記錄日", "date"), [], {"default": "today"}),
    (_f("d", "生日", "date"), [], {}),                                             # 不是當下的日期：不猜
    (_f("d", "到期日", "date"), [], {}),
    (_f("d", "預約日期", "date"), [], {}),
    (_f("c", "類別"), [{"c": "甲"}, {"c": "乙"}, {"c": "甲"}], {"type": "select", "options": ["甲", "乙", "其他"], "default": "其他"}),
    (_f("c", "分類"), [{"c": "甲"}], {"type": "text", "default": "其他"}),            # 假資料不夠變選項：文字＋預設「其他」
    (_f("c", "種類", "select", options=["甲", "乙"]), [], {"options": ["甲", "乙", "其他"], "default": "其他"}),
    (_f("c", "category", "select", options=["甲", "其它"]), [], {"options": ["甲", "其它"], "default": "其它"}),
    (_f("i", "圖示"), [{"i": "⭐"}, {"i": "⭐"}, {"i": "🔥"}], {"default": "⭐"}),       # 沒有分類可依：最常見的值
    (_f("i", "icon"), [], {"default": "🧾"}),
])
def test_always_safe_defaults(field, rows, want):
    form = {"type": "form", "collection": "x", "fields": [copy.deepcopy(field)]}
    ve.fit(form, rows)
    got = form["fields"][0]
    for k, v in want.items():
        assert got.get(k) == v, (field, got)
    if not want:
        assert "default" not in got and got["required"] is True


def test_flow_select_is_not_a_category():
    form = {"type": "form", "collection": "x", "fields": [_f("k", "收支類別", "select", options=["收入", "支出"])]}
    ve.fit(form, [])
    assert form["fields"][0]["options"] == ["收入", "支出"] and "default" not in form["fields"][0]


def test_three_or_fewer_to_say_keeps_time_and_choices_required():
    """要講的 ≤ 3（例：時間＋藥名）：時間不給 now、選項不猜，照舊要講。"""
    form = {"type": "form", "collection": "x", "fields": [_f("t", "吃藥時間", "time"), _f("n", "藥名"), _f("s", "狀態", "select", options=["甲", "乙"])]}
    ve.fit(form, [{"t": "08:00", "n": "A", "s": "甲"}])
    assert [f["name"] for f in ve.must_say(form["fields"])] == ["t", "n", "s"]
    assert all("default" not in f for f in form["fields"])


def test_too_many_gets_time_now_then_most_common_choice():
    rows = [{"s": "乙"}, {"s": "乙"}, {"s": "甲"}]
    form = {"type": "form", "collection": "x", "fields": [_f("n", "名稱"), _f("q", "數量", "number"), _f("t", "時間", "time"),
                                                          _f("s", "狀態", "select", options=["甲", "乙"]), _f("p", "電話", "tel")]}
    notes = ve.fit(form, rows)
    by = {f["name"]: f for f in form["fields"]}
    assert by["t"]["default"] == "now" and by["s"]["default"] == "乙"
    assert len(ve.must_say(form["fields"])) <= ve.MAX_SAY and len(notes) == 2


def test_still_too_many_become_optional_keeping_name_number_date():
    form = {"type": "form", "collection": "x", "fields": [_f("p", "電話", "tel"), _f("n", "姓名"), _f("e", "信箱", "email"),
                                                          _f("d", "預約日期", "date"), _f("q", "人數", "number")]}
    notes = ve.fit(form, [])
    assert [f["name"] for f in ve.must_say(form["fields"])] == ["n", "d", "q"]
    assert {f["name"] for f in form["fields"] if not f["required"]} == {"p", "e"} and all("選填" in n for n in notes)


def test_fields_named_by_a_must_fill_criterion_stay_required():
    form = {"type": "form", "collection": "x", "fields": [_f("p", "電話", "tel"), _f("n", "姓名"), _f("e", "信箱", "email"),
                                                          _f("d", "預約日期", "date"), _f("q", "人數", "number")]}
    ve.fit(form, [], ["電話沒填時顯示「請填電話」"])
    assert next(f for f in form["fields"] if f["name"] == "p")["required"] is True
    assert len(ve.must_say(form["fields"])) == 4                                    # 留給 C8 回報


def test_fit_is_idempotent_and_never_crashes_on_odd_input():
    form = {"type": "form", "collection": "x", "fields": [_f("n", "名稱"), _f("d", "日期", "date"), _f("c", "分類"), _f("i", "圖示")]}
    rows = [{"c": "甲", "i": "⭐"}, {"c": "乙", "i": "🔥"}]
    ve.fit(form, rows)
    once = copy.deepcopy(form)
    assert ve.fit(form, rows) == [] and form == once
    for odd in ({"fields": "abc"}, {"fields": None}, {"fields": [None, 3, {"type": "date"}]}, {},
                {"collection": "x", "fields": [_f("c", "類別", "select", options="甲乙")]}):
        ve.fit(odd, None)


# ---------------------------------------------------------------- 類別 2：指到存得到的表單、集合
def test_chat_home_without_a_collection_does_not_auto_save():
    form = {"type": "form", "fields": [_f("n", "名稱")]}
    assert ch.build(form, [], voice=True)["auto_save"] is False                     # 有表單、沒集合：只填表單，不自動存
    assert "auto_save" not in ch.build(None, [], voice=True, talk=True)            # 沒表單：整句交給 AI 對話
    comp = ch.build(dict(form, collection="x"), [], voice=True)
    assert comp["auto_save"] is True and comp["collection"] == "x"


def _vi_design(fields, targets):
    sp = {"app_name": "t", "nav": [{"label": "首頁", "to": "/"}], "data_model": {"x": {"rows": [{"id": 1, "n": "甲", "p": "0912000000"}]}},
          "pages": [{"name": "首頁", "route": "/", "components": [{"type": "navbar"}, {"type": "list", "collection": "x"}]},
                    {"name": "新增", "route": "/add", "components": [{"type": "navbar"}]
                     + [{"type": "voice_input", "target": t, "sample_text": "甲", "label": "說"} for t in targets]
                     + [{"type": "form", "collection": "x", "submit_label": "存", "fields": fields}]}]}
    return _design(sp)


def test_merged_voice_input_saves_when_it_covers_what_must_be_said():
    d = _vi_design([_f("n", "姓名"), _f("p", "電話", "tel"), _f("d", "日期", "date")], ["n", "p"])
    agent._merge_voice_inputs(d)
    vi = next(c for c in d.pages[1].components if c.get("type") == "voice_input")
    assert vi["collection"] == "x" and vi["auto_save"] is True                    # 日期給 today，要講的姓名、電話都在
    assert next(f for f in _form(d, "/add")["fields"] if f["name"] == "d")["default"] == "today"


def test_merged_voice_input_only_fills_when_the_form_needs_more():
    d = _vi_design([_f("n", "姓名"), _f("p", "電話", "tel"), _f("a", "地址")], ["n", "p"])
    agent._merge_voice_inputs(d)
    vi = next(c for c in d.pages[1].components if c.get("type") == "voice_input")
    assert vi["collection"] == "x" and vi["auto_save"] is False                   # 地址也要講、它卻填不到 → 只填表單
    assert all(f["required"] for f in _form(d, "/add")["fields"])                  # voice_input 不把必填改選填


def test_single_target_voice_input_is_left_alone():
    d = _vi_design([_f("n", "姓名"), _f("p", "電話", "tel")], ["n"])
    agent._merge_voice_inputs(d)
    vi = next(c for c in d.pages[1].components if c.get("type") == "voice_input")
    assert "auto_save" not in vi and "collection" not in vi                        # Dev B：單欄只填那一格，不自動存


# ---------------------------------------------------------------- 類別 3：文字不叫人手動
@pytest.mark.parametrize("text,want", [
    ("尚無任何資料，請點擊上方按鈕開始記錄。", "尚無任何資料，直接講就會記下來。"),
    ("還沒有紀錄，按下右下角＋按鈕新增一筆", "還沒有紀錄，直接講就會記下來。"),
    ("請手動新增紀錄", "直接講就會記下來。"),
    ("目前沒有資料，可以手動輸入或用說的", "目前沒有資料，直接講就會記下來。"),
    ("尚無記錄", "尚無記錄"),                                                       # 沒叫人手動：不動
    ("按下按鈕看看統計", "按下按鈕看看統計"),
])
def test_unmanual(text, want):
    assert ve.unmanual(text) == want


def test_unmanual_keeps_text_quoted_by_acceptance_and_typed_entry_says_send():
    assert ve.unmanual("請點擊上方按鈕開始記錄", ["點擊上方按鈕開始記錄"]) == "請點擊上方按鈕開始記錄"
    assert ve.unmanual("請點擊上方按鈕開始記錄", voice=False) == "送出就會記下來。"


def test_page_hints_only_on_auto_save_pages():
    page = NS(copy={"empty": "請點擊上方按鈕開始記錄"}, components=[{"type": "text", "text": "也可以手動新增"}])
    assert ve.page_hints(page, {"type": "chat_home", "auto_save": False}) == []
    assert ve.page_hints(page, {"type": "chat_home", "voice": True, "auto_save": True}) == ["copy.empty", "text"]
    assert page.copy["empty"] == "直接講就會記下來。" and page.components[0]["text"] == "直接講就會記下來。"


@pytest.mark.parametrize("submit", ["手動新增紀錄", "手寫新增", "確認新增", "送出", ""])
def test_auto_save_texts_never_ask_to_press_or_do_it_by_hand(submit):
    form = {"type": "form", "collection": "x", "submit_label": submit,
            "fields": [_f("n", "名稱"), _f("q", "數量", "number"), _f("d", "日期", "date", default="today")]}
    for voice in (True, False):
        comp = ch.build(form, [{"n": "甲", "q": 1}], voice=voice)
        for s in (comp["greeting"], comp["greeting_nan"], comp["placeholder"], comp["confirm"]["zh"], comp["confirm"]["nan"]):
            assert "手動" not in s and "手寫" not in s and "按「" not in s and "揤「" not in s, s
        assert ("直接講就會記下來" if voice else "直接打字就會記下來") in comp["greeting"]
        assert "日期「{d}」" in comp["confirm"]["zh"]                                # 沒講就用的預設值也念出來，讓人有機會改
        assert comp["confirm"]["zh"].startswith("已幫你填好：") and "已記下" not in comp["confirm"]["zh"]
        assert "直接講就好" in comp["missing"]["zh"] and "表單" not in comp["missing"]["zh"]
        res = taigi.check(comp["greeting_nan"])
        assert res is None or res == ([], [])


# ---------------------------------------------------------------- 不變條件 C8
def _spec_home():
    sp = copy.deepcopy(SPEC)
    return sp, next(c for c in sp["pages"][0]["components"] if c.get("type") == "chat_home")


def _c8(sp, fix=False, acs=()):
    res = inv.run(sp, list(acs), fix=fix)
    return [x["msg"] for x in res["left"] if x["code"] == "C8"], [f for f in res["fixed"] if f[0] == "C8"]


def test_c8_catches_the_live_case_and_fixes_it():
    sp, _ = _spec_home()
    left, _ = _c8(copy.deepcopy(sp))
    assert any("6 個必填沒有預設值" in m for m in left) and any("手動新增" in m for m in left)
    left, fixed = _c8(sp, fix=True)
    home = next(c for c in sp["pages"][0]["components"] if c.get("type") == "chat_home")
    assert left == [] and fixed and home["auto_save"] is True and "直接講就會記下來" in home["greeting"]
    assert not any(w in s for s in _strings({k: home[k] for k in ("greeting", "placeholder", "confirm")}) for w in MANUAL_WORDS)
    assert _c8(sp, fix=True) == ([], [])                                           # 補一次就穩定


@pytest.mark.parametrize("key,text", [
    ("confirm", {"zh": "已記下：項目名稱「{title}」。", "nan": "已經記起來矣：項目名稱「{title}」。"}),     # 還沒存就說已記下
    ("confirm", {"zh": "已幫你設定{title}", "nan": "已經共你設好{title}喔"}),
    ("missing", {"zh": "還差{label}，請在表單填寫。", "nan": "猶欠{label}。"}),
    ("missing", {"zh": "還差{label}，請按「手動新增」。", "nan": "猶欠{label}。"}),
])
def test_c8_texts_on_the_missing_path_are_honest(key, text):
    sp, home = _spec_home()
    inv.run(sp, [a["description"] for a in ACS], fix=True)
    home[key] = text
    left, _ = _c8(copy.deepcopy(sp))
    assert any(key in m for m in left), left
    left, fixed = _c8(sp, fix=True)
    assert left == [] and fixed
    assert home["confirm"]["zh"].startswith("已幫你填好：") and home["missing"]["zh"] == "還差「{label}」，直接講就好。"


def test_c8_points_the_entry_at_the_form_collection():
    sp, home = _spec_home()
    home["collection"] = "nope"
    left, _ = _c8(copy.deepcopy(sp))
    assert any("沒有對到要存的表單" in m for m in left)
    _c8(sp, fix=True)
    assert home["collection"] == "records"


def test_c8_reports_what_it_cannot_fix():
    sp, home = _spec_home()
    form = next(c for c in sp["pages"][0]["components"] if c.get("type") == "form")
    form["fields"] += [_f("p", "電話", "tel"), _f("e", "信箱", "email")]
    acs = ["電話、信箱、金額、項目名稱沒填時顯示「必填」"]
    left, _ = _c8(sp, fix=True, acs=acs)
    assert any("必填沒有預設值" in m for m in left)


def test_c8_skips_entries_that_only_fill():
    sp, home = _spec_home()
    home["auto_save"] = False
    left, _ = _c8(sp)
    assert left == []


# ---------------------------------------------------------------- 整條流程（LLM_MOCK）＋ prompt
def test_mock_voice_idea_publishes_an_auto_saving_entry(mock):
    st = copy.deepcopy(TEXTBOOK)
    st["idea_brief"]["constraints"] = list(st["idea_brief"].get("constraints") or []) + ["POC 以模擬方式呈現：語音輸入：用說的刊登二手書"]
    st["task"] = "design"
    agent.run(st)
    spec = st["design_spec"]
    home = next(c for p in spec["pages"] if p["route"] == "/" for c in p["components"] if c.get("type") == "chat_home")
    route = home.get("form_route") or "/"
    form = next(c for p in spec["pages"] if p["route"] == route for c in p["components"] if c.get("type") == "form")
    assert home["auto_save"] is True and home["collection"] == form["collection"] and form["collection"] in spec["data_model"]
    assert len(ve.must_say(form["fields"])) <= ve.MAX_SAY
    assert "直接講就會記下來" in home["greeting"] and not any("手動" in s for s in _strings(home))
    assert not [w for w in spec["warnings"] if w.get("detail", "").startswith("（自我檢查沒過）") and "C8" in w.get("detail", "")]


def test_prompt_tells_the_model_one_sentence_saves():
    sys_ = prompts.SYSTEM
    assert "直接講就會記下來" in sys_ and "手動新增" in sys_ and '"default"' in sys_ and "today" in sys_
