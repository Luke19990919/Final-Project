"""DesignSpec.known_limitations（架構師 12/20 加的欄位；Dev B 原文複製到試用卡）。
類別：點子需要、但 POC 做不到的事，要照實寫成使用者看得懂的一句話。目前一條：語言學習類→「外語單字不會念出來」（外語念讀延後到 12 點子批次之後）。
判斷用通用類別條件（學／背／練＋外語、單字卡、發音練習、檢定考試），不綁特定點子。"""
import copy
import json
from pathlib import Path

import pytest

from backend.agents.uiux import agent

FX = Path(__file__).resolve().parent / "fixtures"


def _st(idea="", **brief):
    return {"idea": idea, "idea_brief": brief}


@pytest.mark.parametrize("idea", [
    "通勤時背英文單字的 App",
    "幫小學生練習英語發音",
    "日文單字卡，每天複習 10 個",
    "準備多益考試的錯題本",
    "我想學韓文，想要有人陪我練會話",
    "Spanish vocabulary 練習",
    "跟外國人做語言交換的配對平台",
    "幼兒生字卡",
])
def test_language_learning_ideas_get_the_limit(idea):
    assert agent.known_limitations(_st(idea)) == [agent.FOREIGN_SPEECH_LIMIT]


def test_found_in_brief_fields_not_only_the_idea():
    assert agent.known_limitations(_st("通勤小幫手", must_have=["每天推播 5 個英文單字並附例句"])) == [agent.FOREIGN_SPEECH_LIMIT]
    assert agent.known_limitations(_st("查詞工具", target_users=["準備日檢的上班族"])) == [agent.FOREIGN_SPEECH_LIMIT]


@pytest.mark.parametrize("idea", [
    "大學生英文報告排版工具",                 # 學生≠學習
    "參考英文文獻的書目管理",                 # 參考≠考試
    "介面支援中英文切換的記帳 App",
    "背景音樂播放清單",                       # 背景≠背誦
    "社區長輩用台語提醒吃藥",
    "二手教科書交換平台",
    "同學之間交換二手英文課本",               # 同學≠學習
])
def test_other_ideas_have_no_limit(idea):
    assert agent.known_limitations(_st(idea)) == []


def test_real_briefs():
    hits = {f.name: agent.known_limitations({"idea": "", "idea_brief": json.loads(f.read_text())})
            for f in sorted(FX.glob("*brief*.json"))}
    assert hits.pop("t6_brief.json") == [agent.FOREIGN_SPEECH_LIMIT]          # 網頁文字 AI 查詞助手（英文單字）
    assert all(v == [] for v in hits.values()), hits                         # 記帳、用藥、家庭記帳都沒有


def test_written_into_spec_and_kept_by_conform():
    sp = json.loads((FX / "t6_design_spec.json").read_text())
    from backend.agents.uiux.eval.rerun_specs import rerun_spec
    out = rerun_spec(sp, {"idea": "", "idea_brief": json.loads((FX / "t6_brief.json").read_text()), "project_id": "p"})
    assert out["known_limitations"] == [agent.FOREIGN_SPEECH_LIMIT]
    assert agent.conform(copy.deepcopy(out))["known_limitations"] == [agent.FOREIGN_SPEECH_LIMIT]


def test_textbook_design_has_no_limits():
    from backend.agents.uiux.tests.test_mock_chat import TEXTBOOK
    st = copy.deepcopy(TEXTBOOK)
    st["task"] = "design"
    agent.run(st)
    assert st["design_spec"]["known_limitations"] == []
