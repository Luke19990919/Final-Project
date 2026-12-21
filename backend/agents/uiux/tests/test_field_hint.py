"""語音入口欄位的 hint（field_hint.py）＋歡迎詞示範句＋不變條件 C9（PM 12/21）。

問題類別：POC 的 AI（/api/poc/fill，Dev B aifill.js 送 {id,label,type,options,unit,required,hint}）不知道一句話要怎麼拆進欄位——
欄位沒有白話說明、單位跟名稱矛盾（id=amount、名稱「數量」卻是「元」）、這筆記的是什麼（藥名）被給了假資料的預設值
（什麼都沒講到也會存一筆）、歡迎詞沒示範一句完整的話。
實測案例：fixtures/voice_med_hint.json（test8.db prj_2445a4c8ad，使用者講「幫我登記心臟病要一天要吃四次三餐飯後跟睡前要吃」什麼都沒填到）。
"""
import copy
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.agents.common import taigi
from backend.agents.uiux import agent, guard, prompts
from backend.agents.uiux import chat_home as ch
from backend.agents.uiux import field_hint as fh
from backend.agents.uiux import invariants as inv
from backend.agents.uiux import voice_entry as ve
from backend.agents.uiux.agent import design_problems, needs_voice
from backend.agents.uiux.eval.stress_specs import base_spec, make

from .test_ac_coverage import _design
from .test_voice_entry import _vi_design

HERE = Path(__file__).resolve().parent
EXTRACT = HERE.parents[3] / "poc-runtime/template/src/lib/extract.js"
MED = json.loads((HERE / "fixtures" / "voice_med_hint.json").read_text())
LEDGER = json.loads((HERE / "fixtures" / "voice_autosave.json").read_text())
NODE = pytest.mark.skipif(not shutil.which("node") or not EXTRACT.exists(), reason="需要 node 和 Dev B 的 extract.js")


def _f(fid, label, typ="text", required=True, **kw):
    return {"id": fid, "label": label, "type": typ, "required": required, **kw}


def _entries(spec):
    for p in spec.get("pages") or []:
        for c in p.get("components") or []:
            if isinstance(c, dict) and c.get("type") in ("chat_home", "voice_input") and c.get("fields"):
                yield p, c


def _run(fx):
    guard.start()
    acs = fx["brief"]["acceptance_criteria"]
    d = _design(copy.deepcopy(fx["spec"]))
    ps = design_problems(d, None, [a["id"] for a in acs], [a["description"] for a in acs], needs_voice(fx["brief"]), False)
    return d, ps


def _home(d):
    return next(c for c in d.pages[0].components if c.get("type") == "chat_home")


def _form(d, route="/"):
    return next(c for p in d.pages if p.route == route for c in p.components if c.get("type") == "form")


def _extract(cases):
    """Dev B 的規則抽取（AI 用不了時的退路）：[(fields, 句子)] → [(values, 還缺的必填 id)]。"""
    js = (f"import {{ extract }} from {json.dumps(EXTRACT.as_uri())};"
          f"const C = {json.dumps(cases, ensure_ascii=False)};"
          "console.log(JSON.stringify(C.map(([F, s]) => { const r = extract(s, F); return [r.values, r.required_missing.map((f) => f.id ?? f.name)] })))")
    r = subprocess.run(["node", "--input-type=module", "-e", js], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


# ---------------------------------------------------------------- 類別 1：每種欄位都有一句白話＋例子＋格式
FLOW = _f("type", "收支類型", "select", options=["收入", "支出"], keywords={"支出": ["花了"], "收入": ["薪水"]})


@pytest.mark.parametrize("field,siblings,want", [
    (_f("amount", "金額", "number", examples=["58000"]), [FLOW], "花了或收到多少錢，只填數字，例如 58000"),      # PM 的例子
    (_f("price", "參考價", "number", examples=["350"]), [], "參考價是多少錢，只填數字，例如 350"),
    (_f("amount", "數量", "number", examples=["1"], unit="顆"), [], "數量是多少顆，只填數字，例如 1"),      # id=amount 但名稱是數量：不是錢
    (_f("n", "次數", "number"), [], "次數是多少，只填數字，例如 1"),
    (_f("title", "藥名", examples=["降血壓藥", "維他命C", "阿斯匹靈"]), [], "這筆紀錄的藥名，例如「降血壓藥」「維他命C」"),
    (_f("note", "備註", "textarea", required=False), [], "這筆紀錄的備註，可以是一段話；沒講就留空"),
    (_f("t", "時間", "time", examples=["09:00"]), [], "時間是幾點，填成 09:00 這種格式，例如講「早上九點」就填 09:00"),
    (_f("t", "提醒時間", "time", examples=["早上八點", "08:00"], default="now"), [],
     "提醒時間是幾點，填成 08:00 這種格式，例如講「早上八點」就填 08:00；沒講就留空，會記成現在"),
    (_f("d", "日期", "date", examples=["2027-05-01"], default="today"), [],
     "日期是哪一天，填成 2027-05-01 這種格式，例如講「明天」就填明天的日期；沒講就留空，會記成今天"),
    (_f("d", "預約日", "date"), [], "預約日是哪一天，填成 2026-12-25 這種格式，例如講「明天」就填明天的日期"),
    (FLOW, [], "收支類型，從「收入」「支出」選一個，要一字不差，例如講到「薪水」就選「收入」、講到「花了」就選「支出」"),
    (_f("c", "類別", "select", options=["餐飲", "交通", "其他"], item_keywords={"餐飲": ["午餐"]}, default="其他"), [],
     "類別，從「餐飲」「交通」「其他」選一個，要一字不差，例如講到「午餐」就選「餐飲」；沒講就留空，會用「其他」"),
    (_f("s", "書況", "select", options=["全新", "九成新"]), [], "書況，從「全新」「九成新」選一個，要一字不差，例如「全新」"),
    (_f("p", "電話", "tel"), [], "電話，只填數字，例如 0912345678"),
    (_f("e", "信箱", "email", required=False), [], "信箱，例如 me@example.com；沒講就留空"),
    (_f("ok", "已付款", "checkbox", required=False), [], "已付款，填「是」或「否」，例如「是」；沒講就留空"),
])
def test_every_kind_of_field_gets_meaning_format_example_and_what_if_unsaid(field, siblings, want):
    assert fh.hint(field, [field] + siblings) == want


def test_derived_field_says_which_field_decides_it():
    cat = _f("category", "類別", "select", options=["餐飲", "其他"])
    typ = dict(FLOW, derive={"from": "category", "map": {"餐飲": "支出"}})
    assert fh.hint(typ, [cat, typ]).endswith("；沒講就留空，會依「類別」判斷")


def test_hint_never_promises_several_values_in_one_field():
    """Dev B 12/21：一個欄位只存一個值（多筆由 AI 回 records）→ 不寫「可以講多個」。"""
    for f in (_f("t", "服藥時間", "time"), _f("x", "標籤"), _f("n", "數量", "number")):
        assert not re.search(r"多個|多次|好幾", fh.hint(f, [f]))


def test_unit_comes_from_the_chinese_label_not_the_english_id():
    assert ch._unit({"name": "amount", "label": "數量"}) == "個"
    assert ch._unit({"name": "amount", "label": "金額"}) == "元/塊"
    assert ch._unit({"name": "amount", "label": "amount"}) == "元/塊"            # 沒有中文名稱才看 id
    fields = [_f("amount", "數量", "number", unit="元/塊")]                        # 舊 spec 的錯單位 → 照名稱改
    fh.apply(fields)
    assert fields[0]["unit"] == "個" and "錢" not in fields[0]["hint"]


@pytest.mark.parametrize("v,want", [("08:00", "早上八點"), ("12:30", "中午十二點半"), ("13:05", "下午一點五分"),
                                    ("21:15", "晚上九點十五分"), ("00:00", "半夜十二點"), ("早上八點", "早上八點"), ("25:00", "25:00")])
def test_spoken_time(v, want):
    assert fh.spoken_time(v) == want


@NODE
def test_spoken_time_reads_back_to_the_same_time_in_dev_b_rules():
    """hint 說「講「早上八點」就填 08:00」：Dev B 的規則也要讀成同一個時間（不然 AI 和規則對不上）。"""
    times = ["06:00", "08:00", "11:00", "12:00", "12:30", "13:05", "18:00", "21:15", "23:00"]
    f = [_f("t", "時間", "time")]
    out = _extract([(f, fh.spoken_time(t)) for t in times])
    assert [v.get("t") for v, _ in out] == times


@pytest.mark.parametrize("field", [
    {"id": ["x"], "label": None, "type": None}, {"id": "a", "label": ["數量"], "type": "number", "unit": 3},
    {"id": "a", "type": "select", "options": "甲乙", "keywords": ["花了"], "item_keywords": {"甲": "午餐"}},
    {"id": "a", "type": "select", "options": [None, {"x": 1}, 3, True]}, {"id": "a", "examples": 5, "values": {"x": 1}},
    {"id": "a", "default": ["x"], "derive": {"from": ["c"]}}, {"name": "a", "type": ["time"], "examples": [None]}, {},
])
def test_odd_fields_never_crash(field):
    fields = [field, "not a field", None]
    fh.apply(fields)
    assert isinstance(field.get("hint"), str) and fh.stale(fields) == []
    assert isinstance(ch.demo(fields, [{"a": 1}, "x"]), str) and isinstance(ch.clean_fields(fields), list)


def test_logic_has_no_idea_specific_words():
    """規則只看欄位型別、名稱、選項、例子；不寫任何點子的字（藥、帳、書…）。"""
    src = (HERE.parent / "field_hint.py").read_text()
    code = "\n".join(line.split("#")[0] for line in src.split('"""')[-1].splitlines())        # 只看模組說明之後的程式
    for w in ("藥", "帳", "書", "餐", "咖啡", "血壓", "早餐", "午餐", "心臟"):
        assert w not in code, w


# ---------------------------------------------------------------- 類別 2：這筆記的是什麼不能有預設值
@pytest.mark.parametrize("fields,subject", [
    ([_f("title", "藥名", default="阿斯匹靈"), _f("n", "數量", "number", default="1")], "title"),
    ([_f("c", "類別", default="其他"), _f("i", "圖示", default="🧾"), _f("item", "項目", default="早餐")], "item"),
    ([_f("t", "時間", default="08:00"), _f("name", "名稱", default="甲")], "name"),
    ([_f("x", "名稱", default="甲", derive={"from": "c"}), _f("y", "地點", default="乙")], "y"),
    ([_f("x", "名稱", required=False, default="甲")], None),                          # 選填：沒講就空著，不會存假的
])
def test_the_thing_being_recorded_never_has_a_fixed_default(fields, subject):
    got = ve.subject(fields)
    assert (got["id"] if got else None) == subject
    form = {"collection": "x", "fields": copy.deepcopy(fields)}
    notes = ve.fit(form, [])
    if subject:
        f = next(x for x in form["fields"] if x["id"] == subject)
        assert "default" not in f and any("拿掉預設值" in n for n in notes) and ve.fake_default(form["fields"]) is None


def test_sync_drops_a_default_the_form_no_longer_has():
    form = {"collection": "x", "fields": [_f("title", "藥名"), _f("n", "數量", "number", default="1")]}
    comp = {"type": "voice_input", "fields": [_f("title", "藥名", default="阿斯匹靈"), _f("n", "數量", "number", default="1")]}
    ve.sync(comp, form, [])
    assert "default" not in comp["fields"][0] and comp["fields"][1]["default"] == "1"
    assert all(f["hint"] for f in comp["fields"]) and "阿斯匹靈" not in comp["fields"][0]["hint"].split("例如")[0]


# ---------------------------------------------------------------- 實測案例：用藥（心臟病一天四次）
def test_live_med_case_entry_fields_all_have_hints():
    raw = next(c for _, c in _entries(MED["spec"]) if c["type"] == "chat_home")
    assert not any(f.get("hint") for f in raw["fields"])                                   # 修正前：沒有 hint
    assert ve.fake_default(next(c for p in MED["spec"]["pages"] if p["route"] == "/" for c in p["components"] if c["type"] == "form")["fields"])
    d, _ = _run(MED)
    home = _home(d)
    by = {f["id"]: f for f in home["fields"]}
    assert set(by) == {"title", "amount", "time"} and all(f["hint"] and "例如" in f["hint"] for f in by.values())
    assert by["title"]["hint"].startswith("這筆紀錄的藥名，例如「") and "default" not in by["title"]
    assert by["amount"]["unit"] == "個" and "錢" not in by["amount"]["hint"]                 # 數量不是錢
    assert by["time"]["hint"].startswith("時間是幾點，填成 08:00 這種格式")
    assert [f["name"] for f in ve.must_say(_form(d)["fields"])] == ["title"]                  # 藥名一定要講
    assert home["auto_save"] is True and fh.stale(home["fields"]) == []


def test_live_med_case_greeting_shows_one_full_sentence():
    d, _ = _run(MED)
    home = _home(d)
    m = re.search(r"例如：「([^」]+)」$", home["greeting"])
    assert m and "直接講就會記下來" in home["greeting"] and "手動" not in home["greeting"]
    said = m.group(1)
    assert "點" in said and any(v in said for v in ("阿斯匹靈", "降血壓藥", "維他命C"))      # 一句講好幾格：時間＋藥名
    res = taigi.check(home["greeting_nan"])
    assert res is None or res == ([], [])


@NODE
def test_live_med_case_greeting_sentence_saves_with_rules_too():
    """AI 用不了時退回 Dev B 的規則：照歡迎詞講也要存得到（不缺必填）。"""
    d, _ = _run(MED)
    home = _home(d)
    said = re.search(r"例如：「([^」]+)」$", home["greeting"]).group(1)
    (vals, miss), = _extract([(home["fields"], said)])
    assert miss == [] and vals.get("title") and re.fullmatch(r"\d{2}:\d{2}", vals.get("time", "")), (said, vals)


def test_live_med_case_is_stable():
    d, _ = _run(MED)
    spec = inv.view(d)
    res = inv.run(spec, [a["description"] for a in MED["brief"]["acceptance_criteria"]], fix=True)
    assert [f for f in res["fixed"] if f[0] in ("C8", "C9")] == [] and not [x for x in res["left"] if x["code"] in ("C8", "C9")]


def test_ledger_case_keeps_its_natural_sentence_and_gets_hints():
    d, _ = _run(LEDGER)
    home = _home(d)
    assert home["greeting"].endswith("例如：「早餐花了100元」")
    by = {f["id"]: f for f in home["fields"]}
    assert by["amount"]["hint"] == "花了或收到多少錢，只填數字，例如 100"                     # 旁邊有收支選項
    assert by["date"]["hint"].endswith("沒講就留空，會記成今天")
    assert by["category"]["hint"].endswith("會用「其他」") and "講到「" in by["category"]["hint"]


# ---------------------------------------------------------------- 類別 3：所有語音入口（壓力矩陣、合併的 voice_input）
STRESS = [make(a, n, s, base_spec())[0] for a, n, s in (("dashboard", "top", "clean"), ("chat_first", "bottom_tabs", "young"),
                                                         ("feed", "sidebar", "warm"), ("wizard", "none", "clean"))]


def test_stress_specs_every_entry_field_has_a_fresh_hint():
    seen = 0
    for sp in STRESS:
        for _, c in _entries(sp):
            assert fh.stale(c["fields"]) == [], [f.get("id") for f in fh.stale(c["fields"])]
            seen += len(c["fields"])
            if c["type"] == "chat_home" and c.get("auto_save"):
                assert "例如：「" in c["greeting"]
    assert seen


def test_committed_stress_skeletons_have_hints():
    files = sorted((HERE.parents[3] / "design/poc_skeletons/stress").glob("*.design_spec.json"))
    assert len(files) == 84
    for p in files:
        for _, c in _entries(json.loads(p.read_text())):
            assert all(isinstance(f.get("hint"), str) and "例如" in f["hint"] for f in c["fields"]), p.name


@NODE
def test_every_auto_save_greeting_sentence_saves_with_rules():
    cases = []
    for sp in STRESS + [inv.view(_run(MED)[0]), inv.view(_run(LEDGER)[0])]:
        for _, c in _entries(sp):
            m = re.search(r"例如：「([^」]+)」$", str(c.get("greeting") or ""))
            if c["type"] == "chat_home" and c.get("auto_save") and m:
                cases.append((c["fields"], m.group(1)))
    assert len(cases) >= 3
    for (vals, miss), (_, said) in zip(_extract(cases), cases):
        assert miss == [], (said, vals, miss)


def test_merged_voice_input_fields_get_hints():
    d = _vi_design([_f("n", "姓名"), _f("p", "電話", "tel"), _f("d", "日期", "date")], ["n", "p"])
    agent._merge_voice_inputs(d)
    vi = next(c for p in d.pages for c in p.components if c.get("type") == "voice_input")
    assert [f["hint"] for f in vi["fields"]] == ["這筆紀錄的姓名，例如「甲」", "電話，只填數字，例如 0912345678"]


def test_entry_without_a_collection_still_gets_hints():
    comp = {"type": "voice_input", "fields": [ch._field(_f("n", "姓名"), [])]}
    comp["fields"][0].pop("hint")
    ve.attach(comp, {"fields": []}, None)
    assert comp["auto_save"] is False and comp["fields"][0]["hint"]


# ---------------------------------------------------------------- 不變條件 C9
def _c9(sp, fix=False):
    """→ (C9 沒補好的, C8／C9 補了的)：入口欄位跟表單對不上時 C8 先整個重建（hint 一起更新），C9 補剩下的。"""
    res = inv.run(sp, [], fix=fix)
    return [x["msg"] for x in res["left"] if x["code"] == "C9"], [f for f in res["fixed"] if f[0] in ("C8", "C9")]


@pytest.mark.parametrize("break_it", [
    lambda fs: fs[0].pop("hint"),                                                     # 沒有
    lambda fs: fs[0].__setitem__("hint", "  "),                                       # 空的
    lambda fs: fs[0].__setitem__("label", fs[0]["label"] + "名稱"),                  # 名稱改了、說明沒跟上
    lambda fs: next(f for f in fs if f.get("options")).__setitem__("options", ["甲", "乙"]),   # 選項改了
    lambda fs: next(f for f in fs if f["type"] == "number").__setitem__("default", "0"),      # 預設值改了
])
def test_c9_catches_missing_or_stale_hints_and_fixes_them(break_it):
    sp = copy.deepcopy(STRESS[0])
    _, c = next(_entries(sp))
    break_it(c["fields"])
    left, _ = _c9(copy.deepcopy(sp))
    assert left and "hint" in left[0]
    left, fixed = _c9(sp, fix=True)
    assert left == [] and fixed and fh.stale(c["fields"]) == []
    assert _c9(sp, fix=True) == ([], [])                                              # 補一次就穩定


def test_c9_fixes_a_unit_that_contradicts_the_label():
    sp = copy.deepcopy(STRESS[0])
    _, c = next(_entries(sp))
    c["fields"].append(fh.apply([_f("qty", "數量", "number")])[0])
    c["fields"][-1]["unit"] = "元/塊"
    left, _ = _c9(copy.deepcopy(sp))
    assert left
    _c9(sp, fix=True)
    assert c["fields"][-1]["unit"] == "個"


def test_c9_ignores_single_target_voice_input():
    sp = copy.deepcopy(STRESS[0])
    sp["pages"][0]["components"].append({"type": "voice_input", "target": "x", "label": "說"})
    assert _c9(sp) == ([], [])


def test_c8_reports_and_fixes_a_fixed_default_on_the_thing_being_recorded():
    sp = copy.deepcopy(MED["spec"])
    left = [x["msg"] for x in inv.run(copy.deepcopy(sp), [], fix=False)["left"] if x["code"] == "C8"]
    assert any("固定預設值「阿斯匹靈」" in m for m in left) and any("示範" in m for m in left)
    res = inv.run(sp, [], fix=True)
    assert not [x for x in res["left"] if x["code"] in ("C8", "C9")]
    form = next(c for p in sp["pages"] if p["route"] == "/" for c in p["components"] if c["type"] == "form")
    home = next(c for _, c in _entries(sp) if c["type"] == "chat_home")
    assert "default" not in form["fields"][0] and "default" not in home["fields"][0] and "例如：「" in home["greeting"]


def test_prompt_tells_the_model_not_to_default_the_thing_being_recorded():
    assert "名稱、項目" in prompts.SYSTEM and "不要給預設值" in prompts.SYSTEM
