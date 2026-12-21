from __future__ import annotations


def run(state: dict) -> dict:
    state["research_report"] = {
        "keywords": ["二手教科書", "大學 書籍交換", "課本 轉讓", "教科書 太貴"],
        "pain_points": [
            {"summary": "教科書太貴、只用一學期", "frequency": 42, "evidence": [
                {"url": "https://www.ptt.cc/bbs/studyinTaiwan/M.0000000001.A.html", "quote": "一本原文書快兩千，期末就沒用了", "source_type": "爬蟲"}]},
            {"summary": "臉書社團貼文雜亂，找不到指定課本", "frequency": 27, "evidence": [
                {"url": "https://www.dcard.tw/f/university/p/000000001", "quote": "社團每天幾百篇，根本搜不到我要的書", "source_type": "搜尋"}]},
            {"summary": "面交時間地點難協調", "frequency": 15, "evidence": [], "unsupported": True,
             "rationale": "AI 推測：學生課表不同，約面交容易放鳥"},
        ],
        "competitors": [
            {"name": "Facebook 二手書社團", "url": "https://facebook.com", "features": ["貼文刊登", "留言詢問"], "pricing": "免費",
             "strengths": ["使用者多"], "weaknesses": ["無搜尋分類", "容易被洗版"], "user_complaints": ["找書困難"]},
            {"name": "蝦皮購物", "url": "https://shopee.tw", "features": ["搜尋", "金流保障"], "pricing": "手續費", "strengths": ["完整交易流程"],
             "weaknesses": ["非校園情境", "運費高"], "user_complaints": ["手續費吃掉利潤"]},
            {"name": "Ruten 露天拍賣", "url": "https://www.ruten.com.tw", "features": ["競標", "搜尋"], "pricing": "手續費",
             "strengths": ["品項多"], "weaknesses": ["教科書不好找"], "user_complaints": ["介面老舊"]},
        ],
        "opportunities": ["以『課程』為單位的搜尋是現有平台缺的", "校內面交降低運費與風險"],
        "differentiators": [
            {"id": "diff-1", "feature": "以『課程』為單位搜尋教科書", "what_competitors_lack": "現有平台只能用書名或關鍵字搜，沒有課程對應",
             "which_competitors": ["Facebook 二手書社團", "蝦皮購物"], "ai_automation": "AI 依課程名稱自動配對常用教科書",
             "demo": {"how": "say", "input": "我要找線性代數的課本", "where": "", "button": "", "expect": ["線性代數", "Linear Algebra 第五版"]},
             "evidence": [{"url": "https://www.dcard.tw/f/university/p/000000001", "quote": "社團每天幾百篇，根本搜不到我要的書", "source_type": "搜尋"}]},
            {"id": "diff-2", "feature": "校內面交預約", "what_competitors_lack": "競品多靠寄送，沒有校內面交流程",
             "which_competitors": ["蝦皮購物", "Ruten 露天拍賣"], "ai_automation": "", "evidence": [], "unsupported": True},
        ],
        "mvp_suggestions": [
            {"id": "mvp-1", "title": "刊登書籍", "rationale": "供給端起點", "priority": "must"},
            {"id": "mvp-2", "title": "依課程／書名搜尋", "rationale": "解決找書痛點", "priority": "must", "source": "differentiator", "differentiator_ref": "diff-1"},
            {"id": "mvp-3", "title": "預約面交", "rationale": "完成交易閉環", "priority": "should"},
            {"id": "mvp-4", "title": "以書換書配對", "rationale": "差異化功能", "priority": "could"},
        ],
    }
    return state


def verify(state: dict) -> dict:
    """假驗收：前 options.fake_rejections 輪判 dev 功能不符，之後通過。"""
    rnd = state.get("round", 0) + 1
    rejections = (state.get("options") or {}).get("fake_rejections", 1) if state.get("acceptance_first_run", True) else 0
    build_v = (state.get("poc_build") or {}).get("version", 1)
    results = []
    for ac in state.get("idea_brief", {}).get("acceptance_criteria", []):
        failing = (rnd <= rejections or (state.get("options") or {}).get("fake_stuck")) and ac["id"] == "AC-2"
        results.append({
            "criterion_id": ac["id"], "status": "fail" if failing else "pass",
            "evidence_screenshot": f"screenshots/v{build_v}/{ac['id']}.png",
            "owner": "dev" if failing else None,
            "note": "搜尋輸入課程名稱後列表沒有過濾" if failing else "符合"})
    if (state.get("options") or {}).get("fake_smoke"):      # 展示用：功能巡檢條目（SMOKE-n）；有問題的標 unknown 以免觸發退回
        for i, (st, note) in enumerate([("pass", "works｜刊登按鈕｜"), ("pass", "works｜搜尋按鈕｜"), ("pass", "works｜預約面交按鈕｜"),
                                        ("unknown", "no_effect｜匯出清單按鈕｜按了沒有任何變化"), ("unknown", "dead_link｜查看評價連結｜連結沒有對應的頁面"),
                                        ("unknown", "error｜送出表單｜送出時發生錯誤"),
                                        ("unknown", "fake_page｜匯出 PDF｜「匯出」頁被當成「匯出 PDF」功能的入口，頁面上卻沒有能做到的元件（/export）")], 1):
            results.append({"criterion_id": f"SMOKE-{i}", "status": st, "evidence_screenshot": None, "owner": None, "note": note})
    fail = any(r["status"] == "fail" for r in results)
    unknown = any(r["status"] == "unknown" for r in results)
    state["acceptance_report"] = {"poc_version": build_v, "results": results,
                                  "verdict": "fail" if fail else "unknown" if unknown else "pass", "round": rnd}
    return state
