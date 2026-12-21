"""#0 trial-feedback triage (PM 2026-12-20): asking for something the POC cannot do while it runs (going online, crawling, live
data) is never a fix handed to Dev — it is new_capability: web_lookup (looked up before the build, with sources) or unsupported."""
import json

import pytest

from backend.agents.pm import triage as T

FB = "新增紀錄時填入的操作，內建 AI 應該去網路爬相關資料，不是讓使用者手動輸入；使用者不一定知道有哪些注意事項"
SPEC = {"pages": [{"name": "新增紀錄", "route": "/add", "components": [{"type": "form", "label": "新增紀錄"}]},
                  {"name": "首頁", "route": "/", "components": [{"type": "list", "label": "紀錄列表"}]}]}


@pytest.mark.parametrize("fb,want", [
    (FB, "web_lookup"), ("希望 AI 可以自動查最新的天氣", "unsupported"), ("App 自己去找二手價格行情", "web_lookup"),
    ("可以自動抓食物的營養資料嗎", "web_lookup"), ("能不能查即時的空教室", "unsupported"), ("上網查這家店的營業時間", "web_lookup"),
    ("叫號要即時推播到手機", None), ("網路不穩的時候畫面會卡住", None), ("我在網路上看到別人說這個按鈕沒反應", None),
    ("語音輸入頁沒有麥克風的按鈕", None), ("金額要自動帶出上次的", None), ("即時顯示總金額", None),
    ("希望系統搜尋功能可以找到同學的貼文", None), ("書的介紹要自己上網抓", "web_lookup"),
    ("拍照估價的價格要參考網路上的行情", "web_lookup"),
])
def test_capability_words(fb, want):
    assert T.capability_of(fb) == want


def _state(fb=FB):
    return {"user_feedback": fb, "design_spec": SPEC, "selected_mvp": [{"title": "新增紀錄"}]}


def test_mock_says_new_capability_and_where_it_belongs():
    t = T.run(_state())["feedback_triage"]
    assert t["kind"] == "new_capability" and t["targets"] == []
    assert t["items"][0]["capability"] == "web_lookup" and t["items"][0]["maps_to"] == "/add"
    assert t["capabilities"] == [{"capability": "web_lookup", "quote": FB, "summary": T.CAP_SUMMARY["web_lookup"], "maps_to": "/add"}]


def test_a_model_fix_that_asks_to_go_online_is_overruled(monkeypatch):
    raw = {"items": [{"kind": "fix", "targets": ["dev"], "quote": "內建 AI 應該去網路爬相關資料", "maps_to": "/add", "summary": "表單要能自動填"},
                     {"kind": "fix", "targets": ["uiux", "dev"], "quote": "首頁的紀錄列表字太小", "maps_to": "/", "summary": "字太小"}],
           "summary": "都是現有功能的修正"}
    monkeypatch.setattr(T, "complete_json", lambda *a, **k: raw)
    monkeypatch.setattr(T, "is_mock", lambda: False)
    t = T.run(_state("內建 AI 應該去網路爬相關資料，還有首頁的紀錄列表字太小"))["feedback_triage"]
    assert [i["kind"] for i in t["items"]] == ["new_capability", "fix"]
    assert t["items"][0]["summary"] == T.CAP_SUMMARY["web_lookup"] and t["items"][0]["targets"] == []
    assert t["kind"] == "fix" and t["targets"] == ["uiux", "dev"] and len(t["capabilities"]) == 1    # the real fix still goes ahead


def test_the_models_own_capability_verdict_is_kept_and_checked(monkeypatch):
    raw = {"items": [{"kind": "new_capability", "capability": "bogus", "quote": "希望可以幫我比對外面的資料", "maps_to": "不存在", "summary": ""}],
           "summary": "需要連網"}
    monkeypatch.setattr(T, "complete_json", lambda *a, **k: raw)
    monkeypatch.setattr(T, "is_mock", lambda: False)
    t = T.run(_state("希望可以幫我比對外面的資料"))["feedback_triage"]
    it = t["items"][0]
    assert t["kind"] == "new_capability" and it["capability"] == "unsupported" and it["maps_to"] is None
    assert it["summary"] == T.CAP_SUMMARY["unsupported"] and t["summary"] == "需要連網"


def test_prompt_names_no_particular_idea():
    for w in ("藥", "記帳", "教科書", "/voice-input"):
        assert w not in T.SYSTEM, w


def test_no_prompt_of_mine_names_a_particular_idea():
    """PM 2026-12-20: prompts must work for any idea; only test data may name one. Placeholders are 〈…〉 / 項目A."""
    from backend.agents.pm import mvp, prompts, scope
    from backend.agents.research import acceptance, lookup, prompts as rprompts, zero_to_one
    texts = {n: v for m in (prompts, rprompts, acceptance, mvp, zero_to_one, lookup, T) for n, v in vars(m).items()
             if isinstance(v, str) and len(v) > 80 and n.isupper()}
    import inspect
    texts["scope.feature_name_issues"] = inspect.getsource(scope.feature_name_issues)
    bad = r"藥|記帳|教科書|課本|二手書|寵物|長輩|血壓|單字|志工|讀書會|小吃|健身|家具|空教室|午餐|書籍|書況"
    import re
    assert {n: re.findall(bad, v) for n, v in texts.items() if re.search(bad, v)} == {}


def test_the_architects_contract_accepts_the_new_kind():
    from backend.app import contracts
    st = T.run(_state())
    contracts.validate("pm_triage", "triage", st, [], 0)                       # raises ContractError when invalid
    st = T.run(_state("內建 AI 應該去網路爬相關資料，還有新增紀錄頁的按鈕按了沒反應"))
    contracts.validate("pm_triage", "triage", st, [], 0)
