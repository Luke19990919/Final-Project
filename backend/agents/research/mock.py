"""Offline fixtures for #1 (LLM_MOCK=1 or RESEARCH_OFFLINE=1).

⚠️ This data is made up for offline pipeline testing. Every URL is example.com so it can never be mistaken for a real source.
"""
from __future__ import annotations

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
    "opportunities": ["社團與拍賣都不能依課名找書 → 以課名／課號為核心的搜尋",
                      "書已售出資訊不同步 → 刊登狀態一鍵切換「已售出」"],
    "mvp_suggestions": [  # same as the 4 must_have in pm/mock.py BRIEF (shared Demo feature names)
        {"id": "mvp-1", "title": "依課程／書名搜尋", "rationale": "最多來源提到找不到特定課程的書", "priority": "must", "pain_refs": ["pain-1"]},
        {"id": "mvp-2", "title": "刊登書籍", "rationale": "供給端基本功能", "priority": "must", "pain_refs": ["pain-2", "pain-3"]},
        {"id": "mvp-3", "title": "預約面交", "rationale": "面交難約、被放鳥是常見抱怨", "priority": "must", "pain_refs": ["pain-4"]},
        {"id": "mvp-4", "title": "以書換書配對", "rationale": "差異化：不用花錢也能拿到課本", "priority": "should", "pain_refs": ["pain-2"]},
    ],
}
