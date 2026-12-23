"""#2 的 AI 對話、一鍵動作、修改必須有效（離線，不呼叫模型）。

回歸來源：12/19 使用者第 4 次真模型實測 test5.db prj_145f3f7bde（獨居長輩 AI 陪伴）——
語音輸入頁（form＋voice_input）和 AI 結果頁（ai_result）拆成兩頁，講的話送不到 AI，使用者抱怨 3 次；
AC-4「點『發送緊急求助』後成功、列表新增一筆」被做成必填表單；revise v4 只調元件順序。
fixtures/t5_v2＝原設計、t5_v3、t5_v4＝該專案的修改版（要被抓）；t5_fixed＝用 Dev B 12/19 的 ai_result（mode chat／voice／speak）
與 action_button 修好的版本（要 0 問題）。
"""
import copy
import json

import pytest

from backend.agents.common import llm
from backend.agents.uiux import agent
from backend.agents.uiux.agent import COMPONENT_TYPES, design_problems, needs_ai_talk, needs_photo, needs_voice
from backend.agents.uiux.prompts import COMPONENT_VOCAB, SYSTEM, revise_messages
from backend.agents.uiux.tests.test_ac_coverage import CASES, _ac, _design, _fixture, _hits

FB2 = "AI陪伴語音輸入辨識成功，但是沒有把辨識到的文字輸出在關懷長北分析的欄位裡，沒辦法發送給AI去演算，也沒有AI輸出的語音"
FB3 = "語音辨識的麥克風按鍵不見了，我是想要按著麥克風的按鍵可以把講的話直接輸入在欄位裡"


def _state(case: str = "eldercare", fb: str = "") -> dict:
    st = json.loads((CASES / f"{case}.json").read_text())["state"]
    return dict(st, feedback_for={"user_note": fb} if fb else {})


def _check(sp: dict, st: dict | None = None, before: dict | None = None, fb: str = "") -> list[str]:
    st = st or _state(fb=fb)
    b = st["idea_brief"]
    acs = b.get("acceptance_criteria") or []
    return design_problems(_design(sp), None, [c["id"] for c in acs], [c["description"] for c in acs],
                           needs_voice(b), needs_photo(b), ai_talk=needs_ai_talk(st), before=before, feedback=fb)


def _page(name, route, *comps):
    return {"name": name, "route": route, "components": list(comps)}


def _spec(*pages, data=None):
    data = data or {"logs": {"rows": [{"id": 1, "title": "早安問候", "content": "今天天氣好"}, {"id": 2, "title": "午餐提醒", "content": "記得吃藥"}]}}
    pages = [_page("首頁", "/", {"type": "list", "collection": "logs", "title_field": "title"})] + list(pages)
    return {"nav": [{"label": p["name"], "to": p["route"]} for p in pages], "data_model": data, "pages": pages}


AI = {"type": "ai_result", "samples": ["今天身體好一點"], "replies": [{"keywords": ["身體"], "text": "聽到您好一點真開心"}]}


# ---------------------------------------------------------------- test5 要抓到、修好版要過
def test_t5_specs_are_caught():
    for v in ("t5_v3", "t5_v4"):
        ps = _check(_fixture(v))
        talk = _hits(ps, "需求或回饋要跟 AI 對話")
        assert talk and "voice" in talk[0] and "speak" in talk[0] and "不要拆頁" in talk[0], v
        assert "表單頁" not in talk[0]                                                  # 填姓名電話的麥克風不算講給 AI
        assert _hits(ps, "驗收條件 AC-4 只要點「發送緊急求助」就要成功") and _hits(ps, "action_button"), v
        assert _hits(ps, "驗收條件 AC-4 要新增一筆「已發送求助」，但假資料 emergencies 一開始就有"), v


def test_t5_revise_that_only_reorders_is_caught():
    ps = _check(_fixture("t5_v4"), before=_fixture("t5_v3"), fb=FB3)
    hit = _hits(ps, "修改前後完全一樣（只調元件順序不算修改）")
    assert hit and "「語音輸入頁」" in hit[0]
    # v3 對 v2 有改（success_to、關鍵字），不算「等於沒改」；但 AI 對話規則照樣抓
    assert not _hits(_check(_fixture("t5_v3"), before=_fixture("t5_v2"), fb=FB2), "修改前後")


def _with_nan(sp: dict) -> dict:
    """回饋 12/20 第 4 點：會唸的回覆都要有台語版。舊 fixture 是規則改之前的設計，補上道地台語版再檢查其他規則。"""
    for p in sp["pages"]:
        for c in p["components"]:
            if isinstance(c, dict) and c.get("type") == "ai_result":
                for r in c.get("replies") or []:
                    r.setdefault("text_nan", "我佇遮陪你")
                c.setdefault("default_reply_nan", "我佇遮陪你")
    return sp


def test_t5_fixed_spec_passes():
    sp = _fixture("t5_fixed")
    assert [x for x in _check(copy.deepcopy(sp)) if '要加 "text_nan"' not in x] == []        # 會唸卻沒有台語版：只差這一項
    assert any('要加 "text_nan"' in x for x in _check(copy.deepcopy(sp)))
    sp = _with_nan(sp)
    assert _check(sp) == []
    assert _check(sp, before=_fixture("t5_v4"), fb=FB3) == []
    ai = [c for p in sp["pages"] for c in p["components"] if c.get("type") == "ai_result" and c.get("mode") == "chat"]
    assert ai and ai[0]["voice"] and ai[0]["speak"]


# ---------------------------------------------------------------- 規則細節
def test_needs_ai_talk_only_with_ai_context():
    talk = needs_ai_talk(_state())
    assert talk["voice"] and talk["speak"]
    for case in ("textbook", "coffee", "petsitting", "medvoice", "medphoto", "readcards"):
        assert needs_ai_talk(_state(case)) == {}, case                                 # petsitting 有「站內聊天」但不是 AI
    st = _state("readcards", fb="AI 分析完要能用說的念給我聽")
    assert needs_ai_talk(st).get("speak")                                               # 只出現在回饋也算


def test_ai_talk_needs_one_component_with_voice_and_speak():
    need = {"voice": True, "speak": True, "why": "陪伴"}
    split = _spec(_page("語音輸入", "/voice", {"type": "form", "collection": "logs", "fields": [{"name": "title"}], "success_to": "/ai"},
                        {"type": "voice_input", "target": "title", "sample_text": "早安"}), _page("AI", "/ai", AI))
    assert _hits(agent._ai_talk_problems(_design(split), need), "不要拆頁")
    only_voice = _spec(_page("AI", "/ai", dict(AI, voice=True)))
    assert _hits(agent._ai_talk_problems(_design(only_voice), need), "speak")
    good = _spec(_page("AI", "/ai", dict(AI, mode="chat", voice={"sample_text": "今天身體好一點"}, speak=True)))
    assert agent._ai_talk_problems(_design(good), need) == []
    assert agent._ai_talk_problems(_design(split), {}) == []


def test_ai_result_voice_counts_as_microphone():
    sp = _spec(_page("AI", "/ai", dict(AI, voice={"sample_text": "我今天有吃藥"}, speak=True)))
    ps = design_problems(_design(sp), None, ["AC-1"], ["在 AI 頁點擊麥克風後，輸入框被填入「我今天有吃藥」"], True, False)
    assert not _hits(ps, "沒有 voice_input") and not _hits(ps, "AC-1"), ps            # 麥克風＝ai_result.voice、帶入值＝voice.sample_text


def test_one_click_ac_cannot_hit_required_fields():
    form = _page("求助", "/sos", {"type": "form", "collection": "logs", "submit_label": "發送求助", "default_status": "已送出",
                                   "fields": [{"name": "title", "label": "主旨", "required": True}]})
    ac = _ac("AC-4", "在求助頁點擊「發送求助」按鈕後，出現成功提示")
    assert _hits(design_problems(_design(_spec(form)), None, ["AC-4"], [ac["acceptance_criteria"][0]["description"]]), "必填欄位 ['主旨']")
    typed = "在求助頁填入主旨「跌倒」並點擊「發送求助」按鈕後，出現成功提示"           # 有要填 → 不是一鍵
    assert not _hits(design_problems(_design(_spec(form)), None, ["AC-4"], [typed]), "必填欄位")
    btn = _page("求助", "/sos", {"type": "action_button", "label": "發送求助", "create": {"collection": "logs", "values": {"title": "求助", "content": "{now}"}},
                                  "success_text": "已送出"}, {"type": "list", "collection": "logs", "title_field": "title"})
    assert not _hits(design_problems(_design(_spec(btn)), None, ["AC-4"], [ac["acceptance_criteria"][0]["description"]]), "AC-4")


def test_one_click_ai_result_puts_the_hitting_sample_in_initial():
    """PM 12/23（C13）：框空白按送出只提示、不偷用範例；條件只按鈕就要看到回覆 → 會命中的範例句放進 initial（看得到、可改），不請模型重寫。"""
    from backend.agents.uiux import invariants as inv
    ac = "在 AI 頁點擊「生成摘要」按鈕後，顯示「聽到您好一點真開心」"
    bad = _spec(_page("AI", "/ai", dict(AI, button_label="生成摘要", samples=["隨便聊聊", "今天身體好一點"])))
    assert not _hits(design_problems(_design(bad), None, ["AC-3"], [ac]), "AC-3")
    c = bad["pages"][1]["components"][-1]
    assert inv.ai_empty_reply(c) == ""                           # 沒有 initial：空白按鈕沒有回覆
    inv.run(bad, [ac], fix=True, strict=True)
    assert c["initial"] == "今天身體好一點" and inv.ai_empty_reply(c) == "聽到您好一點真開心"


def test_unchanged_revise_rules():
    before = _spec(_page("語音聊天", "/talk", dict(AI, label="說說話"), {"type": "text", "text": "跟 AI 聊聊"}))
    fb = "語音聊天沒有麥克風"
    swapped = json.loads(json.dumps(before))
    swapped["pages"][1]["components"].reverse()
    assert _hits(agent._unchanged_problems(_design(swapped), before, fb), "修改前後完全一樣")
    fixed = json.loads(json.dumps(before))
    fixed["pages"][1]["components"][0]["voice"] = True
    assert agent._unchanged_problems(_design(fixed), before, fb) == []                  # 真的改了
    gap = json.loads(json.dumps(swapped))
    gap["pages"][1]["components"].append({"type": "custom", "name": "台語辨識", "description": "…", "acceptance_ids": []})
    assert agent._unchanged_problems(_design(gap), before, fb) == []                    # 做不到就標缺口
    assert agent._unchanged_problems(_design(swapped), before, "") == []                # 沒有使用者回饋不檢查
    assert agent._unchanged_problems(_design(swapped), before, "搜尋框的字太小，按鈕顏色跟背景分不太出來") == []   # 只講外觀


def test_action_button_format_and_coverage():
    bad = _spec(_page("求助", "/sos", {"type": "action_button", "label": "求助", "create": {"collection": "nope", "values": {"a": 1}}}))
    ps = design_problems(_design(bad), None, [], [])
    assert _hits(ps, "要有 label（按鈕文字）和 success_text") and _hits(ps, "create.collection='nope' 不在 data_model")
    wrong = _spec(_page("求助", "/sos", {"type": "action_button", "label": "求助", "success_text": "好", "create": {"collection": "logs", "values": {"nope": 1}}}))
    assert _hits(design_problems(_design(wrong), None, [], []), "create.values 欄位 ['nope']")
    good = _spec(_page("求助", "/sos", {"type": "action_button", "label": "發送求助", "success_text": "求助已送出",
                                         "create": {"collection": "logs", "values": {"title": "緊急求助", "content": "{now}"}}},
                       {"type": "list", "collection": "logs", "title_field": "title"}))
    ac = "在求助頁點擊「發送求助」後，顯示「求助已送出」且列表新增一筆「緊急求助」"
    assert not _hits(design_problems(_design(good), None, ["AC-4"], [ac]), "AC-4")


def test_vocab_prompt_and_revise_instruction():
    assert "action_button" in COMPONENT_TYPES and '"type":"action_button"' in COMPONENT_VOCAB
    assert '"mode":"chat"' in COMPONENT_VOCAB and '"speak":true' in COMPONENT_VOCAB
    assert "不要拆成「語音輸入頁" in SYSTEM
    msgs = revise_messages(_state(fb=FB3), _fixture("t5_v4"), [])
    assert "只調元件順序不算修改" in msgs[-1]["content"] and FB3 in msgs[-1]["content"]


def test_revise_runs_all_checks_with_before_spec_and_feedback(monkeypatch):
    """PM：覆蓋檢查要抓到 revise 的結果——revise 走同一個 _call，檢查拿得到驗收條件、修改前的規格和使用者回饋。"""
    seen = {}

    def fake(_llm, messages, model, retries, state):
        seen.update(ac=model._ac_texts, before=model._before, feedback=model._feedback, talk=model._ai_talk)
        raise llm.LLMError("stop")

    monkeypatch.setattr(agent, "_complete_lite", fake)
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    st = _state()
    st.update(task="revise", design_spec=_fixture("t5_v3"),
              feedback_for={"issues": [{"criterion_id": "USER-FB", "status": "fail", "owner": "uiux", "note": FB3}], "user_note": FB3})
    with pytest.raises(llm.LLMError):
        agent._revise(st)
    assert any("今天身體感覺好一點了嗎" in a for a in seen["ac"])                     # AC-1 的引號字會被覆蓋檢查
    assert seen["before"]["pages"] == _fixture("t5_v3")["pages"] and FB3 in seen["feedback"]
    assert seen["talk"].get("voice") and seen["talk"].get("speak")



def test_pm_simulated_ai_dialogue_constraint_triggers_voice_and_speak():
    """#0（AI 工程師 12/19）點子提到陪…說話／和 AI 聊天時，constraints 會寫「POC 以模擬方式呈現：AI 對話（可說可聽）…」。"""
    line = ("POC 以模擬方式呈現：AI 對話（可說可聽）：可以用說的和 AI 聊天（允許麥克風時真的辨識，否則填入示範內容），"
            "AI 的回覆會顯示並念出來（瀏覽器能發聲時），但回覆內容是預先寫好的示範，不是真的 AI")
    talk = needs_ai_talk({"idea": "幫長輩記帳", "idea_brief": {"constraints": [line]}})
    assert talk["voice"] and talk["speak"]


def test_typed_test_value_must_not_be_printed_in_fixed_text():
    """test5 AC-6：說明文字寫「請填寫長輩姓名王大明…」，驗收分不出是輸入的還是本來就印著。"""
    ps = _check(_fixture("t5_v4"))
    assert _hits(ps, "驗收條件 AC-6 要使用者自己輸入的「王大明」被寫進頁面「表單頁」的固定文字")
    assert not _hits(_check(_fixture("t5_fixed")), "固定文字")

    # PM mock AC-1「在刊登頁填入書名、科系、書況並按「刊登」後…」：刊登是按鈕，不是輸入值（slow e2e 回歸）
    sp = _spec(_page("刊登書籍", "/post", {"type": "section_title", "text": "刊登書籍"},
                     {"type": "form", "collection": "logs", "submit_label": "刊登", "default_status": "上架", "fields": [{"name": "title"}]}))
    ac = "在刊登頁填入書名、科系、書況並按「刊登」後，出現「刊登成功」提示"
    assert not _hits(design_problems(_design(sp), None, ["AC-1"], [ac]), "固定文字")



def test_ai_result_voice_never_auto_sends():
    """PM 12/23（C13）：講完先留在框裡、看得到能改再按送出；就算條件寫「點麥克風後顯示回覆」也不要求 auto_send，已經有的拿掉。"""
    from backend.agents.uiux import invariants as inv
    sp = _fixture("t5_fixed")
    assert not _hits(_check(sp), "auto_send")
    inv.run(sp, [], fix=True, strict=True)
    voices = [c["voice"] for p in sp["pages"] for c in p["components"] if c.get("type") == "ai_result" and isinstance(c.get("voice"), dict)]
    assert voices and all("auto_send" not in v for v in voices)
    ac = "在 AI 頁點擊麥克風填入「今天身體好一點」後按「送出」，顯示 AI 回覆"
    sp2 = _spec(_page("AI", "/ai", dict(AI, button_label="送出", voice={"sample_text": "今天身體好一點"})))
    assert not _hits(design_problems(_design(sp2), None, ["AC-1"], [ac]), "auto_send")
