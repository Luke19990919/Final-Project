"""#2 自我檢查不要誤擋、能本地修的自己修（PM 12/20，第六次實測 test7.db prj_c19aad7072：使用者為了用字按 5 次重試）。

回歸來源（模型原始輸出沒存，依 events 的 problems 用 v1／v3 重建）：
- #1～#3 首頁「前往拍照辨識…」連到有 photo_capture 的 /photo，卻被當成承諾做不到 → 看全部頁面
- #4 image_field 值少了 emoji: 前綴（['💊','🍊']）→ 本地補上
- #5 假頁名「AI語音朗讀」＋只能靠導覽列到的頁 → 最後一次嘗試本地補救（頁名加「（示範）」、首頁加「前往…」）
- 回饋「首頁要像 ChatGPT／Claude，用語音跟長輩對話」卻新增 /remind、首頁沒動 → 首頁檢查（補救：把對話元件搬到首頁）
fixtures：t7_v1／t7_v3_design_spec（實測通過的兩版）、t7_brief、t7_mvp（兩次勾選的 MVP＋回饋原話）。
"""
import copy
import json

import pytest

from backend.agents.common import llm
from backend.agents.uiux import agent
from backend.agents.uiux.agent import design_problems, home_ask
from backend.agents.uiux.prompts import SYSTEM
from backend.agents.uiux.tests.test_ac_coverage import HERE, _design, _fixture

BRIEF = json.loads((HERE / "fixtures" / "t7_brief.json").read_text())
MVP = json.loads((HERE / "fixtures" / "t7_mvp.json").read_text())


def _llm_out(v: str) -> dict:
    """存下來的 DesignSpec → 模型輸出的格式。"""
    s = agent._expand(_fixture(v))
    pages = [{k: pg[k] for k in ("name", "route", "purpose", "maps_to_feature", "components", "states", "copy") if k in pg}
             for pg in s["pages"]]
    return {"app_name": s["app_name"], "summary": "設計說明", "user_flow": s["user_flow"], "nav": s["nav"], "data_model": s["data_model"],
            "pages": pages, "style_notes": {"clean": "a", "young": "b", "warm": "c"}, "recommended_style": "warm", "changes": []}


def _page(sp, route):
    return next(p for p in sp["pages"] if p["route"] == route)


def _state(mvp="round2", fb=""):
    return {"idea_brief": BRIEF, "selected_mvp": MVP[mvp], "project_id": "t7", **({"feedback_for": {"user_note": fb}} if fb else {})}


def _run(monkeypatch, sp, state):
    """真的走 _call：假模型每次都回同一份 JSON（3 次都沒過 → 最後一次本地補救）。"""
    calls = []
    monkeypatch.setattr(llm, "complete", lambda msgs, **kw: (calls.append(1), json.dumps(sp, ensure_ascii=False))[1])
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    return agent._call([{"role": "user", "content": "x"}], state), len(calls)


def _check(sp, state, lenient=False):
    acs = BRIEF["acceptance_criteria"]
    return design_problems(_design(sp), None, [c["id"] for c in acs], [c["description"] for c in acs], agent.needs_voice(BRIEF),
                           agent.needs_photo(BRIEF), ai_talk=agent.needs_ai_talk(state), home=home_ask(state), lenient=lenient)


# ---------------------------------------------------------------- a. 「前往拍照辨識」看全部頁面
@pytest.mark.parametrize("label", ["前往拍照辨識", "前往拍照辨識藥袋", "拍照辨識藥袋"])
def test_link_to_photo_page_is_not_an_overpromise(monkeypatch, label):
    sp = _llm_out("t7_v1")
    next(c for c in _page(sp, "/")["components"] if c.get("to") == "/photo")["label"] = label
    rows = sp["data_model"]["reports"]["rows"]                                     # t7_v1 的列表只有 1 筆（PM 12/21 起會請模型補）；
    rows.append({**rows[0], "id": max(r["id"] for r in rows) + 1})                 # 這裡只測「前往拍照辨識」，先補成 2 筆
    out, calls = _run(monkeypatch, sp, _state("round1"))
    assert calls == 1                                                              # 第一次就過，不用重寫
    assert any(c.get("label") == label for c in next(p for p in out.pages if p.route == "/").components)


def test_overpromise_still_caught_when_no_page_can_do_it():
    sp = _llm_out("t7_v1")
    sp["pages"] = [p for p in sp["pages"] if p["route"] != "/photo"]
    for p in sp["pages"]:
        p["components"] = [c for c in p["components"] if c.get("to") != "/photo"]
    _page(sp, "/")["components"].append({"type": "text", "text": "拍照就能辨識藥袋"})
    assert [x for x in _check(sp, _state("round1")) if "承諾了 POC 做不到的拍照／掃描辨識" in x]


# ---------------------------------------------------------------- b. emoji: 前綴本地補
def _with_icons() -> dict:
    sp = _llm_out("t7_v1")
    for route in ("/", "/inventory"):
        for c in _page(sp, route)["components"]:
            if c.get("type") == "card_grid":
                c["image_field"] = "icon"
    return sp


def test_image_values_get_their_prefix():
    sp = _with_icons()
    rows = sp["data_model"]["medicines"]["rows"]
    rows[0]["icon"], rows[1]["icon"], rows[2]["icon"] = "💊", "#FFAA00", "Emoji：🍊"
    d = _design(sp)
    ps = design_problems(d, None, [], [])
    assert not [x for x in ps if "image_field" in x]
    assert [r["icon"] for r in d.data_model["medicines"].rows][:3] == ["emoji:💊", "color:#FFAA00", "emoji:🍊"]


def test_unfixable_image_values_block_until_the_last_attempt():
    sp = _with_icons()
    sp["data_model"]["medicines"]["rows"][0]["icon"] = "藥丸圖"
    assert [x for x in design_problems(_design(sp), None, [], []) if "image_field 的值只能是" in x]
    d = _design(copy.deepcopy(sp))
    assert not [x for x in design_problems(d, None, [], [], lenient=True) if "image_field" in x]   # 圖示是裝飾：拿掉 image_field
    assert not any(c.get("image_field") for pg in d.pages for c in pg.components)


# ---------------------------------------------------------------- d. 回饋指定首頁
def test_home_ask_from_feedback_and_picked_feature():
    h = home_ask(_state("round2"))
    assert h["talk"] and h["voice"] and "首頁的地方見面要像一般的open AI" in h["why"]
    assert home_ask(_state("round2", MVP["feedback"]))["speak"]                     # 回饋原話有「語音唸出」
    assert home_ask(_state("round1")) == {}
    assert home_ask({"feedback_for": {"user_note": "存檔後要回到首頁，按鈕太小"}}) == {}


def test_t7_v3_new_page_with_untouched_home_is_caught_and_moving_it_passes():
    sp = _llm_out("t7_v3")
    ps = [x for x in _check(sp, _state("round2")) if "回饋／功能指定要改首頁" in x]
    assert len(ps) == 1 and '"mode":"chat"' in ps[0] and "吃藥提醒與AI語音對話" in ps[0]
    chat = next(c for c in _page(sp, "/remind")["components"] if c.get("type") == "ai_result")
    _page(sp, "/")["components"].insert(1, copy.deepcopy(chat))
    assert not [x for x in _check(sp, _state("round2")) if "回饋／功能指定要改首頁" in x]


def test_home_ask_is_off_for_mock(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, "is_mock", lambda: True)
    monkeypatch.setattr(agent, "_complete_lite", lambda llm_, msgs, model, retries, state: seen.setdefault("home", model._home))
    agent._call([], _state("round2"))
    assert seen["home"] == {}


# ---------------------------------------------------------------- c. 最後一次嘗試：文案類本地補救後放行
def _t7_fail5() -> dict:
    """#5：假頁名「AI語音朗讀」、只能靠導覽列到、首頁沒放對話。"""
    sp = _llm_out("t7_v3")
    _page(sp, "/")["components"] = [c for c in _page(sp, "/")["components"] if c.get("to") not in ("/speak",)]
    s = _page(sp, "/speak")
    s["name"] = "AI語音朗讀"
    s["components"] = [{"type": "navbar", "title": "AI語音朗讀"}, {"type": "text", "text": "AI 會把回覆唸給長輩聽"},
                       {"type": "button", "label": "回首頁", "to": "/"}]
    return sp


def test_t7_fail5_is_salvaged_on_the_last_attempt(monkeypatch):
    sp = _t7_fail5()
    first = _check(copy.deepcopy(sp), _state("round2"))
    assert [x for x in first if "AI語音朗讀" in x and "假頁面" in x] and [x for x in first if "只能靠導覽列到達" in x]
    out, calls = _run(monkeypatch, sp, _state("round2"))
    assert calls == 3                                                              # 照樣給模型 2 次重寫，最後才本地補救
    home = next(p for p in out.pages if p.route == "/")
    assert home.components[1]["type"] == "ai_result" and home.components[1]["mode"] == "chat" and home.components[1]["voice"]
    assert any(p.name == "AI語音朗讀（示範）" for p in out.pages)
    assert any(c.get("label") == "前往AI語音朗讀" and c.get("to") == "/speak" for c in home.components)


def test_salvage_fixes_fake_and_self_links_and_copy():
    sp = _llm_out("t7_v1")
    h = _page(sp, "/")
    h["components"] += [{"type": "button", "label": "立即匯出紀錄", "to": "/inventory"},       # 假按鈕 → 前往<目的頁>
                        {"type": "button", "label": "重新整理", "to": "/"}]                     # 指回自己 → 拿掉
    h["copy"]["hint"] = "收到後會自動推播通知家人"                                            # 文案承諾 → 加（示範）
    first = _check(copy.deepcopy(sp), _state("round1"))
    assert [x for x in first if "假按鈕" in x] and [x for x in first if "這一頁自己" in x] and [x for x in first if "推播" in x]
    d = _design(sp)
    acs = BRIEF["acceptance_criteria"]
    assert design_problems(d, None, [c["id"] for c in acs], [c["description"] for c in acs], lenient=True) == []
    home = next(p for p in d.pages if p.route == "/")
    labels = [c.get("label") for c in home.components]
    assert "前往藥品庫存列表" in labels and "重新整理" not in labels
    assert home.copy["hint"].endswith("（示範）")


def test_hard_problems_are_delivered_with_warnings(monkeypatch):
    """PM 12/21（第 1 批真實批次 3 個點子因此失敗）：自我檢查修不好不能讓專案失敗 → 照樣交出，剩下的問題進 spec.warnings。
    （以前的規則是「硬問題補救後還是失敗」；輸出根本解析不了、結構型別錯才失敗，見 test_no_escalate。）"""
    sp = _llm_out("t7_v1")
    _page(sp, "/")["components"].append({"type": "button", "label": "看說明", "to": "/nowhere"})
    agent.guard.start()
    d, n = _run(monkeypatch, sp, _state("round1"))
    assert n == 3 and d.pages
    assert any(w["kind"] == "unresolved" and w["detail"].startswith("（自我檢查沒過）") and "/nowhere" in w["detail"]
               for w in agent.guard.warnings())


def test_prompt_rules():
    assert "整個 POC 都沒有對應元件時" in SYSTEM and "前往拍照辨識" in SYSTEM
    assert "回饋或功能指定了首頁" in SYSTEM
