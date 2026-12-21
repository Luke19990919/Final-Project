"""#2 依使用者情境調整（PM 12/20 P2，使用者要求「之後每個 POC 都依使用者的情境調整」）：
1. 首頁就是核心功能：點子核心是跟 AI 對話／陪伴 → "/" 就是對話頁（ai_result chat＋voice＋speak 放最上面），不是 hero＋一排按鈕
2. 長輩或台語情境 → 首頁 navbar lang_switch:true（POC 先選國語／台語；Dev B 的元件），ai_result 回覆加 text_nan／default_reply_nan
3. 長輩、視障、雙手不方便 → ai_result speak:{"auto":true}
2、3 是本地直接補（不用模型、不會失敗）；text_nan 與「首頁是一排按鈕」只在本來就要重寫時順便提。
"""
import copy

from backend.agents.common import llm
from backend.agents.uiux import agent
from backend.agents.uiux import chat_home as chat_homes
from backend.agents.uiux.agent import _ac_pages, core_home, design_problems, user_context
from backend.agents.uiux.prompts import COMPONENT_VOCAB, SYSTEM
from backend.agents.uiux.tests.test_ac_coverage import _design
from backend.agents.uiux.tests.test_ai_talk import _page, _spec, _state

CHAT = {"type": "ai_result", "mode": "chat", "voice": {"label": "按住說話", "sample_text": "今天身體好一點"}, "speak": True,
        "samples": ["今天身體好一點"], "replies": [{"keywords": ["身體"], "text": "聽到您好一點真開心"}], "default_reply": "我在這裡陪您"}


def _brief(users, one="", must=(), extra=()):
    return {"idea_brief": {"target_users": list(users), "one_liner": one, "must_have": list(must), "constraints": list(extra)}}


def test_who_counts_as_elder_and_other_contexts():
    assert user_context(_brief(["家中長輩（接收吃藥提醒與大字顯示）"]))["lang"] == "目標使用者「家中長輩（接收吃藥提醒與大字顯示）」"
    assert user_context(_brief(["獨居長輩", "忙碌的家屬"])).keys() >= {"lang", "auto_speak"}
    assert user_context(_brief(["照顧長者的家屬"])) == {}                                   # 用的人是家屬
    assert user_context(_brief(["照顧長輩的家屬與外籍看護"])) == {}
    assert user_context(_brief(["上班族"], one="用台語跟 AI 聊天練口說"))["lang"] == "需求提到「台語」"
    assert user_context(_brief(["外送員"], one="騎車時用說的記帳")) == {"auto_speak": "需求提到「騎車」"}
    assert user_context(_brief(["視障朋友"], one="幫視力不好的人讀信件")) == {"auto_speak": "需求提到「視力不好」"}
    assert user_context(_brief(["大學生"], one="二手教科書交換")) == {}


def test_core_talk_only_from_the_core_scope():
    st = _state("eldercare")                                                               # test5：陪他們說說話的 AI Agent
    assert user_context(st)["core_talk"] and core_home(st)["core"] and core_home(st)["voice"] and core_home(st)["speak"]
    assert core_home(_brief(["一般大眾"], one="AI 幫你摘要文章重點")) == {}                  # AI 分析不是對話
    assert core_home(_brief(["長輩"], one="吃藥提醒", extra=["以模擬方式呈現：AI 對話"])) == {}   # 不是核心就不改首頁


def test_lang_switch_and_auto_speak_are_filled_in_locally():
    sp = _spec(_page("AI 陪伴", "/ai", copy.deepcopy(CHAT)))
    sp["pages"][0]["components"].append({"type": "button", "label": "前往 AI 陪伴", "to": "/ai"})
    sp["pages"][1]["components"].append({"type": "ai_result", "samples": ["頭痛"], "replies": [{"keywords": ["頭痛"], "text": "多休息"}],
                                         "speak": {"replay_label": "再聽一次"}})
    d = _design(sp)
    ps = design_problems(d, None, [], [], ctx={"lang": "目標使用者「長輩」", "auto_speak": "目標使用者「長輩」"}, lenient=True)
    assert ps == []                                                                         # 不會因此失敗
    home = next(p for p in d.pages if p.route == "/")
    assert home.components[0] == {"type": "navbar", "lang_switch": True}                    # 首頁沒有 navbar → 補一個
    ais = [c for p in d.pages for c in p.components if c.get("type") == "ai_result"]
    assert [c["speak"] for c in ais] == [{"auto": True}, {"replay_label": "再聽一次", "auto": True}]


def test_text_nan_is_asked_twice_then_kept_and_only_for_taigi_contexts():
    sp = _spec(_page("AI 陪伴", "/ai", copy.deepcopy(CHAT)))
    sp["pages"][0]["components"].append({"type": "button", "label": "前往 AI 陪伴", "to": "/ai"})
    ctx = {"lang": "目標使用者「長輩」"}
    ps = design_problems(_design(copy.deepcopy(sp)), None, [], [], ctx=ctx)
    assert len(ps) == 1 and '要加 "text_nan"' in ps[0] and "「AI 陪伴」" in ps[0]           # 前 2 次請模型補
    assert design_problems(_design(copy.deepcopy(sp)), None, [], [], ctx=ctx, lenient=True) == []   # 最後一次保留原樣
    ps = design_problems(_design(copy.deepcopy(sp)), None, [], [], ctx={"auto_speak": "視障"})   # 會唸（回饋 12/20 第 4 點）：也要求
    assert len(ps) == 1 and "AI 回覆會唸出來" in ps[0]
    quiet = copy.deepcopy(sp)
    quiet["pages"][1]["components"][0].pop("speak", None)
    assert design_problems(_design(quiet), None, [], []) == []                                     # 不會唸、不是長輩：不要求
    ai = sp["pages"][1]["components"][0]
    ai["replies"][0]["text_nan"], ai["default_reply_nan"] = "聽著你較好矣，我真歡喜", "我佇遮陪你"
    assert design_problems(_design(copy.deepcopy(sp)), None, [], [], ctx=ctx) == []


def _menu_spec(voice: bool = True) -> dict:
    """選單式首頁：hero＋3 顆按鈕、沒有功能元件（test7 v3 那種）。voice＝新增頁有 voice_input（→ 首頁會改成 chat_home）。"""
    form = {"type": "form", "collection": "logs", "fields": [{"name": "title", "label": "藥名", "required": True}], "submit_label": "新增"}
    mic = [{"type": "voice_input", "target": "title", "sample_text": "降血壓藥"}] if voice else []
    sp = _spec(_page("語音新增藥品", "/add", *mic, form),
               _page("吃藥紀錄", "/logs", {"type": "list", "collection": "logs", "title_field": "title"}))
    sp["pages"][0]["components"] = [{"type": "navbar"}, {"type": "hero", "title": "歡迎"}] + \
        [{"type": "button", "label": f"前往{x}", "to": r} for x, r in (("新增", "/add"), ("紀錄", "/logs"), ("首頁說明", "/logs"))]
    sp["pages"][1]["maps_to_feature"], sp["pages"][2]["maps_to_feature"] = "用語音新增藥品", "檢視吃藥紀錄"
    return sp


def _menu_design(sp):
    d = _design(sp)
    for pg, f in zip(d.pages, [p.get("maps_to_feature", "x") for p in sp["pages"]]):
        pg.maps_to_feature = f
    return d


def test_menu_home_is_a_problem_and_the_last_attempt_copies_the_first_feature():
    feats = ["用語音新增藥品", "檢視吃藥紀錄"]
    ps = [x for x in design_problems(_menu_design(_menu_spec(voice=False)), None, [], []) if "首頁是選單" in x]
    assert len(ps) == 1 and "頁面「語音新增藥品」的 form" in ps[0]
    d = _menu_design(_menu_spec(voice=False))
    assert not [x for x in design_problems(d, feats, [], [], lenient=True) if "首頁是選單" in x]
    home = next(p for p in d.pages if p.route == "/")
    assert [c["type"] for c in home.components] == ["navbar", "form", "hero", "button", "button", "button"]
    assert [c["type"] for c in next(p for p in d.pages if p.route == "/add").components] == ["form"]   # 原頁保留
    feats.reverse()                                                                         # 第一項功能是紀錄 → 複製 list
    d = _menu_design(_menu_spec(voice=False))
    design_problems(d, feats, [], [], lenient=True)
    assert [c["type"] for c in next(p for p in d.pages if p.route == "/").components][:2] == ["navbar", "list"]


def test_voice_menu_home_becomes_chat_home():
    """有語音輸入（回饋 12/20 第 3 點）：選單式首頁改成 chat_home，自動填新增頁的表單；hero 拿掉、按鈕留著。"""
    d = _menu_design(_menu_spec())
    assert not [x for x in design_problems(d, None, [], []) if "首頁是選單" in x]
    home = next(p for p in d.pages if p.route == "/")
    assert [c["type"] for c in home.components] == ["navbar", "chat_home", "button", "button", "button"]
    ch = home.components[1]
    assert ch["form_route"] == "/add" and ch["collection"] == "logs" and [f["id"] for f in ch["fields"]] == ["title"]
    assert ch["voice"] is True and chat_homes.uncovered(ch) == []


def test_menu_home_with_content_or_core_talk_is_left_to_other_rules():
    sp = _menu_spec()
    sp["pages"][0]["components"].insert(2, {"type": "card_grid", "collection": "logs", "title_field": "title"})   # 今天的提醒
    assert not [x for x in design_problems(_menu_design(sp), None, [], []) if "首頁是選單" in x]
    talk = core_home(_state("eldercare"))
    assert not [x for x in design_problems(_menu_design(_menu_spec()), None, [], [], home=talk) if "首頁是選單" in x]


def test_core_talk_home_must_be_the_chat_at_the_top():
    home = core_home(_state("eldercare"))
    menu = _spec(_page("AI 陪伴", "/ai", copy.deepcopy(CHAT)))
    menu["pages"][0]["components"] += [{"type": "hero", "title": "歡迎", "cta": {"label": "開始聊天", "to": "/ai"}}]
    ps = [x for x in design_problems(_design(copy.deepcopy(menu)), None, [], [], home=home) if "就是對話頁" in x]
    assert len(ps) == 1 and '"mode":"chat"' in ps[0] and "AI 陪伴" in ps[0]

    below = copy.deepcopy(menu)                                                             # 對話放首頁但在 hero 下面
    below["pages"][0]["components"].append(copy.deepcopy(CHAT))
    d = _design(below)                    # 回饋 12/20 第 3 點：首頁改成 chat_home，對話直接搬到它下面，不用再請模型重寫
    assert not [x for x in design_problems(d, None, [], [], home=home) if "就是對話頁" in x]
    comps = next(p for p in d.pages if p.route == "/").components
    assert [c["type"] for c in comps] == ["navbar", "chat_home", "ai_result", "list", "button"]
    assert comps[0]["lang_switch"] is True                                       # 會唸 → 國語／台語（回饋 12/20 第 4 點）
    assert comps[4] == {"type": "button", "label": "開始聊天", "to": "/ai", "variant": "primary"}   # hero 拿掉，連結留著

    top = copy.deepcopy(below)
    top["pages"][0]["components"].insert(0, top["pages"][0]["components"].pop())
    assert not [x for x in design_problems(_design(top), None, [], [], home=home) if "就是對話頁" in x]


def test_ac_about_the_chat_page_follows_the_home():
    sp = _spec()
    sp["pages"][0]["components"].insert(0, copy.deepcopy(CHAT))
    d = _design(sp)
    assert [p.route for p in _ac_pages(d, "在AI對話頁點擊麥克風後顯示回覆")] == ["/"]
    assert _ac_pages(d, "在設定頁點擊儲存") == []


def test_text_nan_also_avoids_english():
    sp = _spec(_page("AI 陪伴", "/ai", dict(copy.deepcopy(CHAT), default_reply_nan="有啥物問題 OK 問我")))
    sp["pages"][0]["components"].append({"type": "button", "label": "前往 AI 陪伴", "to": "/ai"})
    d = _design(sp)
    design_problems(d, None, [], [])
    assert next(c for p in d.pages for c in p.components if c.get("type") == "ai_result")["default_reply_nan"] == "有啥物問題好問我"


def test_call_wires_context_and_core_home(monkeypatch):
    seen = {}
    monkeypatch.setattr(llm, "is_mock", lambda: False)
    monkeypatch.setattr(agent, "_complete_lite", lambda llm_, msgs, model, retries, state: seen.update(home=model._home, ctx=model._ctx))
    agent._call([], _state("eldercare"))
    assert seen["home"]["core"] and seen["ctx"].keys() >= {"lang", "auto_speak", "core_talk"}
    monkeypatch.setattr(llm, "is_mock", lambda: True)
    agent._call([], _state("eldercare"))
    assert seen["home"] == {} and seen["ctx"]                                               # 情境的本地補在 mock 也做


def test_prompt_rules():
    assert "首頁就是使用者最常做的那件事" in SYSTEM and "hero＋一排按鈕" in SYSTEM
    assert '"lang_switch":true' in SYSTEM and '"text_nan"' in SYSTEM and '"speak":{"auto":true}' in SYSTEM
    assert '"lang_switch":true' in COMPONENT_VOCAB and '"text_nan"' in COMPONENT_VOCAB and '"speak":{"auto":true}' in COMPONENT_VOCAB
