"""Canned responses for LLM_MOCK=1 (Demo topic: a second-hand textbook exchange platform for university students), so the flow can run offline."""

DECIDE_BY_ROUND = {
    1: {
        "ready": False,
        "known": "想做大學生二手教科書交換平台",
        "missing": ["目標客群範圍", "交易方式", "必要功能"],
        "questions": [
            {"text": "主要想服務哪些學生？", "field": "target_users", "multi": False,      # a scope: pick one
             "options": [{"label": "同一所學校的學生", "desc": "先做單校，面交最方便"}, {"label": "同一城市的大學生", "desc": "跨校，但還能約面交"},
                         {"label": "全台大學生", "desc": "範圍最大，要考慮寄送"}]},
            {"text": "書要怎麼交換？", "field": "must_have", "multi": True,
             "options": [{"label": "面交", "desc": "約時間地點當面交書"}, {"label": "用書換書", "desc": "不用錢，拿自己的書換"},
                         {"label": "賣錢＋面交", "desc": "談好價格再約面交"}]},
            {"text": "最想先解決哪個問題？", "field": "pain_points", "multi": True,
             "options": [{"label": "找不到要的書", "desc": "社團貼文太多，搜不到"}, {"label": "舊書賣不掉", "desc": "學期結束書都堆著"},
                         {"label": "價格不透明", "desc": "不知道開多少才合理"}]},
        ],
        "draft": {
            "pain_points": {"value": ["二手教科書不好找", "新課本太貴，只用一學期"], "source": "user"},   # 2nd item: AI added → ai_items
            "target_users": {"value": "大學生", "source": "user"},
            "alternative": {"value": "臉書社團買賣二手書", "source": "ai_guess"},
            "demand": {"value": None, "source": None}, "business": {"value": None, "source": None},
            "research_method": {"value": None, "source": None}, "decision_rule": {"value": None, "source": None},
            "must_have": {"value": "交換二手教科書", "source": "user"},
            "constraints": {"value": "POC 只做網頁前端＋假資料", "source": "ai_guess"},
        },
    },
    2: {
        "ready": False,
        "known": "同校學生、賣錢＋面交、找不到要的書",
        "missing": ["必要功能", "平台"],
        "questions": [
            {"text": "找書時最常用什麼條件？", "field": "must_have", "multi": True,
             "options": [{"label": "課名／課號", "desc": "照選課系統的名稱找"}, {"label": "書名／ISBN", "desc": "照課本封面找"},
                         {"label": "授課老師", "desc": "同一位老師用同一本"}]},
            {"text": "買賣雙方怎麼聯絡？", "field": "constraints", "multi": True,
             "options": [{"label": "站內訊息", "desc": "不用交換個人帳號"}, {"label": "留 LINE", "desc": "大家都習慣用"},
                         {"label": "直接約面交地點", "desc": "在 App 上選時間地點"}]},
        ],
        "draft": {
            "pain_points": {"value": "找不到要的書", "source": "user"},
            "target_users": {"value": ["同一所學校的學生", "想出清舊課本的高年級學生"], "source": "user"},   # 2nd: AI added
            "alternative": {"value": "臉書社團買賣二手書", "source": "ai_guess"},
            "demand": {"value": "每學期都要買課本的學生想省錢", "source": "ai_guess"}, "business": {"value": None, "source": None},
            "research_method": {"value": None, "source": None}, "decision_rule": {"value": None, "source": None},
            "must_have": {"value": "賣錢＋面交", "source": "user"},
            "constraints": {"value": "POC 只做網頁前端＋假資料", "source": "ai_guess"},
        },
    },
    3: {"ready": True, "known": "資訊足夠", "missing": [], "questions": []},
}

# must_have uses the 4 shared Demo feature names (same as backend/app/fakes and the UIUX mock), so every agent's mock output fits together
F_POST, F_SEARCH, F_MEET, F_SWAP = "刊登書籍", "依課程／書名搜尋", "預約面交", "以書換書配對"

BRIEF = {
    "title": "課本循環站",
    "one_liner": "讓同校大學生用課名快速找到二手教科書，以買賣或以書換書並約面交",
    "target_users": ["同一所大學、每學期要買課本的學生", "想出清舊課本的高年級學生"],
    "pain_points": [
        "新課本很貴，一學期好幾千元",
        "臉書社團貼文太多，很難用課名找到要的書",
        "面交時間地點難約，常被放鳥",
    ],
    "must_have": [F_POST, F_SEARCH, F_MEET, F_SWAP],
    "nice_to_have": ["書況評分", "收藏清單", "到貨提醒"],
    "constraints": ["POC 只做網頁前端＋假資料", "假設：只做單一學校", "假設：不處理金流，一律面交"],
    "open_questions": ["是否需要學生信箱驗證"],
    "field_sources": {"target_users": "user", "pain_points": "user", "must_have": "user", "constraints": "ai_guess"},
    "assumptions": [
        {"id": "AS-1", "kind": "alternative", "text": "現在多半在臉書社團或系上群組買賣二手課本", "source": "ai_guess"},
        {"id": "AS-2", "kind": "demand", "text": "每學期都要買課本的學生願意先在平台上找書", "source": "ai_guess"},
        {"id": "AS-3", "kind": "research_method", "text": "找 5 位同校學生試用原型並訪談", "source": "ai_guess"},
        {"id": "AS-4", "kind": "decision_rule", "text": "5 位試用者裡至少 3 位找得到要的書並願意約面交", "source": "ai_guess"},
    ],
    "acceptance_criteria": [
        {"id": "AC-1", "type": "functional", "maps_to_feature": F_POST,
         "description": "在刊登頁填入書名、科系、書況並按「刊登」後，出現「刊登成功」提示並可在找書列表看到這本書"},
        {"id": "AC-2", "type": "functional", "maps_to_feature": F_SEARCH,
         "description": "在找書頁搜尋框輸入「微積分」後，列表只顯示書名包含「微積分」的書"},
        {"id": "AC-3", "type": "functional", "maps_to_feature": F_SEARCH,
         "description": "搜尋一個不存在的書名後，畫面顯示找不到書籍的空白狀態提示文字"},
        {"id": "AC-4", "type": "functional", "maps_to_feature": F_MEET,
         "description": "在書籍詳情頁按預約面交相關按鈕後，畫面出現成功提示，並可在「我的交換」頁看到這筆紀錄"},
        {"id": "AC-5", "type": "functional", "maps_to_feature": F_SWAP,
         "description": "在書籍詳情頁可看到「想換的書」資訊，並能從該頁發起以書換書的申請"},
        {"id": "AC-6", "type": "visual", "maps_to_feature": F_SEARCH,
         "description": "找書頁上方有搜尋框，下方以多欄卡片呈現書籍，每張卡片顯示書名、科系、書況 3 個欄位"},
        {"id": "AC-7", "type": "visual", "maps_to_feature": F_POST,
         "description": "刊登頁漏填書名就按「刊登」時，書名欄位附近出現錯誤提示文字"},
        {"id": "AC-8", "type": "visual", "maps_to_feature": None,
         "description": "每一頁頂部都有導覽列，包含「首頁」「找書」「刊登書籍」「我的交換」4 個入口"},
    ],
}


def brief_for(idea: str) -> dict:
    """PM 2026-12-20 (12-idea batch, minimal): the offline brief carries the user's idea in its title, one-liner, first target-user
    line and first pain point, labelled 「離線示範」; everything else is BRIEF unchanged. No idea → BRIEF as it is."""
    import copy
    import re
    b = copy.deepcopy(BRIEF)
    idea = re.sub(r"\s+", " ", str(idea or "")).strip()
    if not idea:
        return b
    short = re.split(r"[，。！？；,.!?;\n]", idea)[0].strip()[:16] or idea[:16]
    b["title"] = short
    b["one_liner"] = f"（離線示範）{idea[:60]}"
    b["target_users"] = [f"想用「{short}」的人（離線示範）"] + b["target_users"][1:]
    b["pain_points"] = [f"（離線示範）{short}：現在的做法不方便"] + b["pain_points"][1:]
    return b

