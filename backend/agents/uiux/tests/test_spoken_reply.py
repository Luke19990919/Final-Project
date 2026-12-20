"""#2：ai_result 的回覆會被念出來，不要有英文（PM 12/20：朗讀改用聯發科 Breeze2-VITS，只念中文字、英文字母整段跳過）。

本地檢查不讓規格失敗：常見英文就地改中文；改不了的只在本來就要重寫時順便請模型改。
保留：驗收條件引用的原文、上一輪已通過測試會找的值、revise 時上一版就有的回覆、語言學習／翻譯類、範例輸入是英文的元件。
"""
import copy

from backend.agents.uiux.agent import _say_zh, design_problems
from backend.agents.uiux.prompts import COMPONENT_VOCAB
from backend.agents.uiux.tests.test_ac_coverage import _design, _fixture
from backend.agents.uiux.tests.test_ai_talk import _page, _spec as _spec0


def _spec(*pages):
    sp = _spec0(*pages)
    sp["pages"][0]["components"].append({"type": "button", "label": "開始", "to": "/ai"})
    return sp


def _ai(**kw):
    c = {"type": "ai_result", "button_label": "請 AI 分析", "samples": ["今天喝水不夠"],
         "replies": [{"keywords": ["喝水"], "text": "打開 App 看 AI 建議，OK 的話每天喝 2000ml"}],
         "default_reply": "Hi，記得帶 MacBook 出門"}
    return dict(c, **kw)


def _run(sp, acs=(), **kw):
    d = _design(sp)
    ps = design_problems(d, None, [f"AC-{i + 1}" for i in range(len(acs))], list(acs), **kw)
    c = next(c for pg in d.pages for c in pg.components if c.get("type") == "ai_result")
    return ps, c


def test_common_english_is_rewritten_in_place_without_failing():
    ps, c = _run(_spec(_page("AI 分析", "/ai", _ai())))
    assert ps == []
    assert c["replies"][0]["text"] == "打開應用程式看人工智慧建議，好的話每天喝 2000毫升"
    assert c["default_reply"] == "嗨，記得帶筆電出門"
    assert c["button_label"] == "請 AI 分析" and c["samples"] == ["今天喝水不夠"]    # 只改會念出來的回覆


def test_rewrite_examples():
    assert _say_zh("記得帶 MacBook 出門", []) == "記得帶筆電出門"
    assert _say_zh("用 Google App 搜尋", []) == "用 Google 應用程式搜尋"                    # 前面是英文才留空白
    assert _say_zh("明天 9 AM 開會，晚上 8pm 提醒", []) == "明天 上午9點 開會，晚上 8點 提醒"
    assert _say_zh("Thai food 很好吃", []) == "Thai food 很好吃"                             # 字中間的 ai 不動
    assert _say_zh("費用 NT$ 300", []) == "費用 NT$ 300"                                    # Dev B 會念成「三百元」


def test_ac_quoted_text_and_passing_test_values_are_kept():
    ai = _ai(replies=[{"keywords": ["喝水"], "text": "AI 建議你多喝水，也可以用 App 記錄"}], default_reply="OK 收到")
    ac = "在 AI 分析頁點「請 AI 分析」後顯示「AI 建議你多喝水」"
    ps, c = _run(_spec(_page("AI 分析", "/ai", copy.deepcopy(ai))), [ac])
    assert c["replies"][0]["text"] == "AI 建議你多喝水，也可以用應用程式記錄" and c["default_reply"] == "好收到"
    ps, c = _run(_spec(_page("AI 分析", "/ai", copy.deepcopy(ai))),
                 keep=[{"id": "AC-9", "description": "x", "values": ["OK 收到"]}])
    assert c["default_reply"] == "OK 收到"


def test_leftover_english_only_rides_along_with_other_problems():
    ai = _ai(replies=[{"keywords": ["喝水"], "text": "用 LINE 通知家人喝水"}], default_reply="好的")
    ps, c = _run(_spec(_page("AI 分析", "/ai", ai)))
    assert ps == [] and c["replies"][0]["text"] == "用 LINE 通知家人喝水"                    # 不會因此失敗
    sp = _spec(_page("AI 分析", "/ai", copy.deepcopy(ai)))
    sp["nav"].append({"label": "壞連結", "to": "/nope"})
    ps, _ = _run(sp)
    note = [x for x in ps if "朗讀只會念中文字" in x]
    assert len(ps) == 2 and note and "「AI 分析」" in note[0] and "「LINE」" in note[0]
    assert ps[-1] == note[0]                                                               # 排在最後，不擠掉硬問題


def test_language_learning_and_english_inputs_are_left_alone():
    sp = _fixture("t6")                                                                    # test6 查詞助手：回覆本身就是英文
    before = copy.deepcopy(sp)
    d = _design(sp)
    design_problems(d, ["用AI查詢選取文字並翻譯"], ["AC-1"], ["側邊欄出現「Artificial Intelligence」的 AI 翻譯與解釋說明"])
    after = [c for pg in d.pages for c in pg.components if c.get("type") == "ai_result"]
    assert after and after[0]["replies"] == next(c for pg in before["pages"] for c in pg["components"]
                                                 if isinstance(c, dict) and c.get("type") == "ai_result")["replies"]
    ps, c = _run(_spec(_page("問答", "/ai", _ai(samples=["What is a budget?"]))))           # 範例輸入是英文：回覆會講到那些字
    assert c["replies"][0]["text"].startswith("打開 App")


def test_revise_keeps_replies_from_the_previous_version():
    old = _spec(_page("AI 分析", "/ai", _ai()))
    new = copy.deepcopy(old)
    ai = new["pages"][1]["components"][0]
    ai["replies"].append({"keywords": ["睡覺"], "text": "睡前別滑 App"})
    _, c = _run(new, before=old)
    assert c["replies"][0]["text"] == old["pages"][1]["components"][0]["replies"][0]["text"]   # 上一版就有：已測過，不動
    assert c["replies"][1]["text"] == "睡前別滑應用程式"


def test_prompt_tells_the_model():
    assert "回覆不要用英文單字和縮寫" in COMPONENT_VOCAB and "App→應用程式" in COMPONENT_VOCAB and "AI→人工智慧" in COMPONENT_VOCAB
