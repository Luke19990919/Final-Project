"""Offline fixtures for #1 (LLM_MOCK=1 or RESEARCH_OFFLINE=1).

⚠️ This data is made up for offline pipeline testing. Every URL is example.com so it can never be mistaken for a real source.
"""
from __future__ import annotations

import re

from .sources.base import Document

EXPAND = {
    "keywords": ["二手課本", "二手教科書", "課本交換", "大學用書"],
    "pain_queries": ["二手課本 很難找 site:dcard.tw", "大學 課本 太貴 心得", "二手書 社團 買賣 缺點 site:dcard.tw"],
    "ptt_boards": ["Textbook", "NTU"],
    "ptt_queries": ["二手課本", "收課本"],
    "app_terms": ["二手書", "二手拍賣"],
    "competitor_queries": ["二手教科書 買賣 平台 推薦"],
}

_PAIN = [
    ("https://example.com/mock/dcard-1", "dcard", "搜尋", "課本好貴",
     "大一的時候光課本就花了快五千，很多只用一學期就再也沒翻過，真的很浪費。"),
    ("https://example.com/mock/ptt-1", "ptt", "爬蟲", "[問題] 去哪找二手課本",
     "臉書社團貼文一大堆，用課名搜根本搜不到，只能一篇一篇往下滑。\n【推文】\n社團真的很難找\n同意，還常常已經賣掉了沒改標題"),
    ("https://example.com/mock/app-1", "appstore", "爬蟲", "某拍賣 App 評論",
     "[2★] 太雜：搜課本會跑出一堆不相關的東西，還要自己跟賣家約面交時間很麻煩\n[1★] 被放鳥：約好面交結果對方沒出現"),
]

APPS = [
    {"id": 1, "name": "示範拍賣 App", "url": "https://example.com/mock/app-1", "price": "免費", "rating": 4.5,
     "rating_count": 1000, "description": "什麼都能賣的二手拍賣平台"},
    {"id": 2, "name": "示範二手書店", "url": "https://example.com/mock/app-2", "price": "免費", "rating": 4.8,
     "rating_count": 500, "description": "二手書收購與販售"},
]

_COMP = [
    ("https://example.com/mock/web-1", "大學二手書交換社團", "各校都有臉書二手書社團，免費刊登但資訊零散。"),
]


def pain_docs() -> list[Document]:
    return [Document(url=u, title=t, text=x, platform=p, source_type=s) for u, p, s, t, x in _PAIN]


def competitor_docs() -> list[Document]:
    return [Document(url=u, title=t, text=x, platform="web", source_type="搜尋") for u, t, x in _COMP]


_EXTRACT = {
    0: [{"doc": 0, "quote": "光課本就花了快五千", "complaint": "新課本太貴"},
        {"doc": 0, "quote": "很多只用一學期就再也沒翻過", "complaint": "課本只用一學期很浪費"}],
    1: [{"doc": 1, "quote": "用課名搜根本搜不到", "complaint": "社團無法依課名找書"},
        {"doc": 1, "quote": "常常已經賣掉了沒改標題", "complaint": "書已售出資訊沒更新"},
        {"doc": 1, "quote": "這句是模型捏造的不在原文裡", "complaint": "（應被程式擋掉）"}],
    2: [{"doc": 2, "quote": "搜課本會跑出一堆不相關的東西", "complaint": "綜合拍賣平台搜尋結果太雜"},
        {"doc": 2, "quote": "約好面交結果對方沒出現", "complaint": "面交被放鳥"}],
}


def extract_for(indices: list[int]) -> dict:
    return {"items": [x for i in indices for x in _EXTRACT.get(i, [])]}


CLUSTER = {
    "clusters": [
        {"summary": "找不到特定課程的二手書", "members": [3, 5]},
        {"summary": "新課本太貴、只用一學期很浪費", "members": [1, 2]},
        {"summary": "書況與是否已售出的資訊不即時", "members": [4]},
        {"summary": "面交約時間麻煩、容易被放鳥", "members": [6]},
    ],
    "ai_inferred": [{"summary": "不確定二手價合理範圍", "reason": "二手書沒有公開行情，買賣雙方常需來回議價"}],
}

COMPETITORS = {
    "competitors": [
        {"name": "示範拍賣 App", "url": "https://example.com/mock/app-1", "features": ["綜合商品拍賣", "聊天議價"],
         "pricing": "免費", "strengths": ["使用者多"], "weaknesses": ["非專為課本設計"],
         "user_complaints": ["搜尋結果太雜", "面交被放鳥"]},
        {"name": "示範二手書店", "url": "https://example.com/mock/app-2", "features": ["線上買二手書"], "pricing": "免費",
         "strengths": ["書況有把關"], "weaknesses": ["教科書少"], "user_complaints": []},
        {"name": "臉書二手書社團", "url": "https://example.com/mock/web-1", "features": ["免費刊登"], "pricing": "免費",
         "strengths": ["同校同學多"], "weaknesses": ["無法依課名搜尋"], "user_complaints": ["用課名搜不到"]},
        {"name": "蝦皮", "url": None, "features": ["綜合電商"], "pricing": "抽成（推測）", "strengths": ["金流物流完整"],
         "weaknesses": ["運費讓便宜課本不划算"], "user_complaints": []},
    ]
}

SYNTH = {
    # differentiators quote the mock competitors' own lines (COMPETITORS above); 蝦皮 has no url, so it is never evidence
    "differentiators": [
        {"id": "diff-1", "feature": "說出課名就找到要用的書", "what_competitors_lack": "社團和拍賣都不能用課名找書",
         "which_competitors": ["臉書二手書社團", "示範拍賣 App"], "ai_automation": "輸入或說出課名，AI 自動對應這門課的指定用書並列出在賣的",
         "evidence": [{"competitor": "臉書二手書社團", "text": "無法依課名搜尋"}, {"competitor": "示範拍賣 App", "text": "搜尋結果太雜"}],
         "pain_refs": ["pain-1"], "demo": {"how": "type", "input": "微積分", "where": "搜尋", "expect": ["指定用書", "微積分（第 8 版）"]}},
        {"id": "diff-2", "feature": "刊登時自動整理書的資料", "what_competitors_lack": "刊登都要自己打書名、版次和書況",
         "which_competitors": ["蝦皮"], "ai_automation": "貼上書名或拍封面，AI 自動填好書名、版次和建議的書況描述",
         "evidence": [{"competitor": "蝦皮", "text": "綜合電商"}], "pain_refs": ["pain-3"],
         "demo": {"how": "say", "input": "我要賣微積分第八版，有一點畫線", "expect": ["第 8 版", "書況：少量畫線"]}},
        {"id": "diff-3", "feature": "面交前自動提醒與備案", "what_competitors_lack": "約好面交被放鳥沒有任何補救",
         "which_competitors": ["示範拍賣 App"], "ai_automation": "面交前 AI 自動提醒雙方，對方沒回應就列出同一本書的其他賣家",
         "evidence": [{"competitor": "示範拍賣 App", "text": "面交被放鳥"}], "pain_refs": ["pain-4"],
         "demo": {"how": "click", "where": "面交提醒", "expect": ["已提醒雙方", "其他賣家"]}},
    ],
    "opportunities": ["社團與拍賣都不能依課名找書 → 說出課名，AI 自動對應指定用書",
                      "書已售出資訊不同步 → 刊登狀態一鍵切換「已售出」"],
    "mvp_suggestions": [  # same as the 4 must_have in pm/mock.py BRIEF (shared Demo feature names); each differentiator is linked
        {"id": "mvp-1", "title": "依課程／書名搜尋", "rationale": "最多來源提到找不到特定課程的書", "priority": "must", "pain_refs": ["pain-1"],
         "diff": "diff-1"},
        {"id": "mvp-2", "title": "刊登書籍", "rationale": "供給端基本功能", "priority": "must", "pain_refs": ["pain-2", "pain-3"], "diff": "diff-2"},
        {"id": "mvp-3", "title": "預約面交", "rationale": "面交難約、被放鳥是常見抱怨", "priority": "must", "pain_refs": ["pain-4"], "diff": "diff-3"},
        {"id": "mvp-4", "title": "以書換書配對", "rationale": "差異化：不用花錢也能拿到課本", "priority": "should", "pain_refs": ["pain-2"]},
    ],
}


# ---------------------------------------------------------------- 0→1 steps 4–6 (zero_to_one.py); still made-up, textbook topic
def _turns(rows):
    return [{"round": r, "persona_id": p, "stance": s, "text": t} for r, p, s, t in rows]


DEBATE = {
    "personas": [
        {"id": "P1", "name": "小芸", "role": "大一新生", "age": 18, "background": "第一次買大學用書，不知道去哪找二手",
         "grounded_in": [{"pain_index": 2, "quote": "光課本就花了快五千"}]},
        {"id": "P2", "name": "阿哲", "role": "大三賣書的人", "age": 21, "background": "每學期在臉書社團賣舊課本",
         "grounded_in": [{"pain_index": 3, "quote": "常常已經賣掉了沒改標題"}]},
        {"id": "P3", "name": "佩君", "role": "系學會幹部", "age": 20, "background": "幫系上整理學長姐的用書清單",
         "grounded_in": [{"pain_index": 1, "quote": "用課名搜根本搜不到"}]},
        {"id": "P4", "name": "志明", "role": "拍賣 App 老用戶", "age": 22, "background": "習慣在綜合拍賣買二手東西",
         "grounded_in": [{"pain_index": 4, "quote": "約好面交結果對方沒出現"}]},
        {"id": "P5", "name": "雅婷", "role": "研究生助教", "age": 25, "background": "知道哪些課每年換版本",
         "grounded_in": [{"pain_index": 1, "quote": "這句是模型捏造的不在原文裡"}]},     # must be dropped by code
        {"id": "P6", "name": "怡安", "role": "存疑的學生", "age": 19, "background": "覺得電子書和影印就夠了", "grounded_in": []},
    ],
    "questions": [{
        "id": "D1", "text": "要不要只開放同校學生面交，不做寄送？", "pro_label": "只做同校面交", "con_label": "也要能寄送",
        "turns": _turns([
            (1, "P1", "pro", "同校面交最省錢，運費對一本二手課本來說太貴了。"),
            (1, "P2", "con", "我畢業後就不在學校了，不能寄的話書就賣不掉。"),
            (1, "P3", "pro", "同校的書單最準，系學會也可以幫忙集中面交。"),
            (1, "P4", "con", "面交常被放鳥，寄送反而比較確定。"),
            (1, "P5", "neutral", "要看課程，有些書全台都在用，有些只有本校。"),
            (1, "P6", "con", "如果只限同校，可能根本找不到想要的書。"),
            (2, "P1", "pro", "被放鳥的問題可以用預約和提醒改善，不一定要寄送。"),
            (2, "P2", "neutral", "如果有固定面交點，我可以回學校一次賣完。"),
            (2, "P3", "pro", "可以在系館設面交時段，大家一起來。"),
            (2, "P4", "con", "預約也擋不住臨時不來的人，還是需要寄送當備案。"),
            (2, "P5", "pro", "先做同校，資料少的課再開放跨校比較穩。"),
            (2, "P6", "neutral", "如果同校找不到時會提醒我其他管道，我可以接受。"),
            (3, "P1", "pro", "第一版先做同校面交，把預約做好。"),
            (3, "P2", "pro", "有固定時段的話，我願意只做面交。"),
            (3, "P3", "pro", "同意，先證明同校有足夠的書。"),
            (3, "P4", "neutral", "可以先試，但要看放鳥的情況有沒有改善。"),
            (3, "P5", "pro", "先同校，之後再評估寄送。"),
            (3, "P6", "con", "我還是擔心冷門課的書太少。"),
        ]),
        "stance_before": {"P1": 60, "P2": -50, "P3": 55, "P4": -60, "P5": 0, "P6": -40},
        "stance_after": {"P1": 70, "P2": 30, "P3": 65, "P4": -10, "P5": 40, "P6": -30},
        "common_ground": ["面交要有預約和提醒", "冷門課的書可能不夠，要另外處理"],
    }],
    "hypotheses": [
        {"text": "同校學生願意為了省錢改用面交，不需要寄送", "from_persona_id": "P1", "question_id": "D1", "needs": "interview"},
        {"text": "固定面交時段能減少被放鳥", "from_persona_id": "P4", "question_id": "D1", "needs": "interview"},
        {"text": "同校的二手書數量足夠覆蓋大部分必修課", "from_persona_id": "P6", "question_id": "D1", "needs": "evidence"},
        {"text": "賣家畢業後仍願意回學校面交", "from_persona_id": "P2", "question_id": "D1", "needs": "questionnaire"},
    ],
}

GAPS = {
    "cells": [  # features = pm mock must_have: 1 刊登書籍, 2 依課程／書名搜尋, 3 預約面交, 4 以書換書配對
        {"feature_index": 2, "competitor_index": 1, "value": "partial", "basis": "搜尋結果太雜"},
        {"feature_index": 2, "competitor_index": 3, "value": "none", "basis": "無法依課名搜尋"},
        {"feature_index": 1, "competitor_index": 3, "value": "has", "basis": "免費刊登"},
        {"feature_index": 3, "competitor_index": 1, "value": "partial", "basis": "面交被放鳥"},
        {"feature_index": 4, "competitor_index": 2, "value": "none", "basis": "這句不在研究資料裡"},     # must stay unknown
    ],
    "gaps": [
        {"question": "學生買二手課本時最在意價格、書況還是方便？", "kind": "info_gap", "reason": "社群只說貴，沒說取捨", "hypothesis_id": "H1"},
        {"question": "固定面交時段真的能減少放鳥嗎？", "kind": "ai_only", "reason": "目前只有模擬辯論的說法", "hypothesis_id": "H2"},
        {"question": "依課名找不到書是不是主要痛點？", "kind": "evidence_sufficient", "reason": "已有多則社群引用", "hypothesis_id": None},
        {"question": "賣家畢業後還願意回學校賣書嗎？", "kind": "info_gap", "reason": "研究沒有賣家的資料", "hypothesis_id": "H4"},
    ],
    "questions": [
        {"gap_id": "G1", "text": "上學期你怎麼買課本？最後為什麼選那個管道？", "helps_with": "了解價格和方便的取捨"},
        {"gap_id": "G2", "text": "你曾經面交被放鳥嗎？當時是怎麼約的？", "helps_with": "確認放鳥的原因"},
        {"gap_id": "G3", "text": "這題不該出現（證據已足夠）", "helps_with": "（應被程式擋掉）"},
        {"gap_id": "G4", "text": "畢業後你會怎麼處理用過的課本？", "helps_with": "了解賣家畢業後的做法"},
    ],
    "to_verify": [{"opportunity_index": 1, "pain_index": 1, "text": "學生是否習慣用課名或課號找書"},
                  {"opportunity_index": 2, "pain_index": 3, "text": "賣家會不會記得把書標成已售出"}],
}

SAMPLE_TRANSCRIPT = """（模擬逐字稿，Demo 用，不是真人資料）
訪談者：上學期你怎麼買課本？
受訪者A：我先去臉書社團找，可是用課名搜不到，最後還是買新的。
受訪者A：如果同校就能面交，我會比較願意買二手。
訪談者：你曾經面交被放鳥嗎？
受訪者B：有，約好在圖書館前面，對方一直沒出現。
受訪者B：要是有固定的面交時間，我覺得會好很多。
訪談者：畢業後你會怎麼處理用過的課本？
受訪者C：應該會直接丟掉或送學弟妹，回學校賣太麻煩了。
受訪者C：除非價錢真的很便宜，不然我會用影印的。
"""


_DOUBT = ("不會", "不想", "麻煩", "不划算", "丟掉", "除非", "只要", "很少", "影印")


def evidence_for(text: str) -> dict:
    """Mock extraction in the two-list shape that only quotes real respondent lines of the given text (so the code's substring
    check keeps them). Lines with a doubt word go to refute_or_reserved (除非／只要 = reserved), the rest to support."""
    refute, support = [], []
    head = re.search(r"受訪者[：:]\s*([^｜|\n]{1,20}?)\s*(?:[｜|]|$)", text.split("\n", 1)[0]) if text.startswith("訪談逐字稿") else None
    for line in text.splitlines():
        who, sep, said = line.partition("：")
        who = who.strip()
        if who.startswith("受訪者答"):          # interview page format: 「受訪者答（…）：回答」 is the respondent named in the header
            who = head.group(1).strip() if head else "受訪者"
        if not sep or not said.strip() or who.startswith(("訪談者", "訪問者", "主持人", "訪談逐字稿")) or len(who) > 8:
            continue
        hid = "H4" if "畢業" in said or "丟掉" in said else "H2" if any(w in said for w in ("放鳥", "時間", "沒出現")) else "H1"
        item = {"quote": said.strip()[:60], "respondent_label": who.strip(), "hypothesis_ids": [hid]}
        if any(w in said for w in _DOUBT):
            refute.append({**item, "kind": "reserved" if any(w in said for w in ("除非", "只要")) else "refute"})
        else:
            support.append(item)
    refs = [(f"R{i}", t) for i, t in enumerate(refute, 1)] + [(f"S{i}", t) for i, t in enumerate(support, 1)]
    finds = []
    for hid, statement in (("H1", "同校面交能讓學生願意買二手"), ("H2", "固定面交時間可能減少放鳥"), ("H4", "賣家畢業後不太會回學校賣書")):
        mine = [(r, t) for r, t in refs if hid in t["hypothesis_ids"]]
        if mine:
            sides = {"support" if r.startswith("S") else "refute" for r, _ in mine}
            finds.append({"statement": statement, "stance": sides.pop() if len(sides) == 1 else "mixed", "refs": [r for r, _ in mine]})
    return {"refute_or_reserved": refute, "support": support, "findings": finds}
