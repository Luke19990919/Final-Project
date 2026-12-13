"""Canned responses for LLM_MOCK=1 (Demo topic: a second-hand textbook exchange platform for university students), so the flow can run offline."""

DECIDE_BY_ROUND = {
    1: {
        "ready": False,
        "known": "想做大學生二手教科書交換平台",
        "missing": ["目標客群範圍", "交易方式", "必要功能"],
        "questions": [
            {"text": "主要想服務哪些學生？", "options": ["同一所學校的學生", "同一城市的大學生", "全台大學生"]},
            {"text": "書要怎麼交換？", "options": ["面交", "用書換書", "賣錢＋面交"]},
            {"text": "最想先解決哪個問題？", "options": ["找不到要的書", "舊書賣不掉", "價格不透明"]},
        ],
    },
    2: {
        "ready": False,
        "known": "同校學生、賣錢＋面交、找不到要的書",
        "missing": ["必要功能", "平台"],
        "questions": [
            {"text": "找書時最常用什麼條件？", "options": ["課名／課號", "書名／ISBN", "授課老師"]},
            {"text": "買賣雙方怎麼聯絡？", "options": ["站內訊息", "留 LINE", "直接約面交地點"]},
        ],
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
