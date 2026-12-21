"""PM 2026-12-20 (12-idea batch): outside systems are named and replaced by demo data; AI-made numbers are labelled 「AI 模擬」;
two devices / live sync become two screens of one browser — in #0's rules and #1's planner."""
import json

import pytest

from backend.agents.pm import mock as pm_mock, prompts, simulated as S
from backend.agents.pm.quality import COPY_TAG, ac_shape_issues
from backend.agents.research import acceptance as A
from shared.schemas import IdeaBrief


def _names(text):
    return {n: h for n, h in S.detect(text)}


@pytest.mark.parametrize("text,systems", [
    ("查詢學校課表裡現在沒課的教室", ["學校課表"]), ("店家的庫存不足時停售", ["店家庫存"]),
    ("用政府開放資料顯示到站時間", ["政府開放資料"]), ("醫院系統的掛號紀錄", ["醫院系統"]),
])
def test_outside_systems_are_named(text, systems):
    how = _names(text)["外部系統資料"]
    assert S.systems(text) == systems and how == f"外部系統資料：不會真的連到{systems[0]}，以示範資料代替{systems[0]}"


@pytest.mark.parametrize("text", ["到校園面交", "社團活動報名點名", "讀書會心得牆，大家可以評分", "我要記下每天的資料"])
def test_no_outside_system_or_ai_number_where_there_is_none(text):
    assert not {"外部系統資料", "AI 產生的數值"} & set(_names(text))


@pytest.mark.parametrize("text", ["二手家具拍照估價", "顯示建議售價", "AI 自動評分作文", "預測下週的花費", "推薦分數最高的排前面"])
def test_ai_made_numbers_are_labelled(text):
    assert "「AI 模擬」" in _names(text)["AI 產生的數值"]


def test_annotate_writes_the_line_once():
    c, added = S.annotate([], "查詢學校課表", "學校課表要即時")
    assert added == ["外部系統資料"] and c == [f"{S.PREFIX}外部系統資料：不會真的連到學校課表，以示範資料代替學校課表"]
    assert S.annotate(c, "查詢學校課表")[1] == []


def _brief(desc):
    b = json.loads(json.dumps(pm_mock.BRIEF))
    b["acceptance_criteria"][0]["description"] = desc
    return IdeaBrief.model_validate(b)


@pytest.mark.parametrize("desc", ["店家按下叫號後，客人的另一支手機顯示「請取餐」", "老師按開始後，學生的平板即時同步顯示題目",
                                  "手機和電腦同步顯示同一份清單"])
def test_two_devices_become_two_screens(desc):
    issues = [i for i in ac_shape_issues(_brief(desc)) if "AC-1" in i]
    assert len(issues) == 1 and issues[0].startswith(COPY_TAG) and "同一個瀏覽器的兩個畫面" in issues[0]


def test_one_browser_two_screens_passes():
    assert not [i for i in ac_shape_issues(_brief("在店家頁點擊「叫號」後，切到顧客頁，出現「請取餐」")) if "AC-1" in i]


def test_both_prompts_carry_the_rules():
    assert "同一個瀏覽器的兩個畫面" in prompts.BRIEF_SYSTEM if hasattr(prompts, "BRIEF_SYSTEM") else True
    texts = " ".join(v for v in vars(prompts).values() if isinstance(v, str))
    assert "同一個瀏覽器的兩個畫面模擬" in texts and "以示範資料代替〈系統〉" in texts and "AI 模擬" in texts
    assert "同一個瀏覽器的兩個畫面驗證" in A.PLAN_SYSTEM
