"""#0 假資料（Demo：大學生二手教科書交換平台）。"""
from __future__ import annotations


def clarify(state: dict) -> dict:
    pm = state.setdefault("pm", {})
    rnd = 3 if pm.get("start_now") else pm.get("round", 0) + 1       # 「就照這樣開始」：不再追問，直接出需求書
    pm["round"] = rnd
    if rnd == 1:
        pm["pending_questions"] = [
            {"id": "q1", "text": "主要使用者是哪一群人？", "options": ["同校大學生", "跨校大學生", "不限身分"], "allow_free_text": True},
            {"id": "q2", "text": "書本要怎麼交換？", "options": ["以書換書", "二手買賣", "兩者都要"], "allow_free_text": True},
        ]
        state["awaiting_user"] = True
    elif rnd == 2:
        pm["pending_questions"] = [
            {"id": "q3", "text": "交易方式偏好？", "options": ["校內面交", "宅配", "兩者都要"], "allow_free_text": True}]
        state["awaiting_user"] = True
    else:
        pm["pending_questions"] = []
        state["awaiting_user"] = False
        state["idea_brief"] = {
            "title": "大學生二手教科書交換平台",
            "one_liner": "讓同校大學生用最低成本交換、買賣用不到的教科書。",
            "target_users": ["同校大學生（大一～大四）", "即將畢業想出清書的學生"],
            "pain_points": ["新書太貴、一學期只用一次", "社團／臉書社團找書雜亂、難比價", "面交時間地點難約"],
            "must_have": ["刊登書籍（ISBN／書名／價格／書況）", "依課程或書名搜尋", "站內訊息與預約面交", "以書換書配對"],
            "nice_to_have": ["校內信箱驗證", "書況照片", "評價系統"],
            "constraints": ["POC 僅前端＋假資料", "不做登入與金流"]
            + (["POC 以模擬方式呈現：語音輸入：在預覽畫面允許麥克風時會真的語音辨識，再由 AI 聽懂這句話填進欄位（AI 用不了時改用固定規則）；這個環境沒有麥克風（或拒絕使用）時，按麥克風會用示範句子代替你說話。必填的都講到就直接記下（幾秒內可復原），少講的會提示還差什麼",
                "POC 以模擬方式呈現：拍照／掃描辨識：會開啟相機實際拍照，辨識結果為示範資料"] if (state.get("options") or {}).get("fake_simulated") else []),
            "acceptance_criteria": [
                {"id": "AC-1", "description": "可以從首頁進入『刊登書籍』並填寫書名、價格、書況後送出，看到成功提示", "type": "functional", "maps_to_feature": "刊登書籍"},
                {"id": "AC-2", "description": "在搜尋框輸入課程名稱，列表只顯示相關書籍", "type": "functional", "maps_to_feature": "搜尋"},
                {"id": "AC-3", "description": "書籍詳情頁可點『預約面交』並選擇時間地點", "type": "functional", "maps_to_feature": "預約面交"},
                {"id": "AC-4", "description": "所有主要按鈕與標題風格一致，符合選定風格的主色與圓角", "type": "visual"},
            ],
            "open_questions": ["是否需要限制只有本校學生可使用？"],
        }
        state.setdefault("messages", []).append(
            {"role": "assistant", "agent": "pm", "content": "資訊夠了，我整理出需求摘要與驗收條件，請確認。"})
    return state


def mvp_options(state: dict) -> dict:
    rpt = state.get("research_report", {})
    state["mvp_candidates"] = [
        {"id": s["id"], "title": s["title"], "description": s.get("rationale", ""),
         "recommended": s.get("priority") == "must",
         "recommend_reason": "核心痛點，建議納入" if s.get("priority") == "must" else None,
         **{k: s[k] for k in ("source", "differentiator_ref") if s.get(k)}}      # 與真 pm/mvp.py 一樣帶著差異化來源
        for s in rpt.get("mvp_suggestions", [])]
    fb = state.get("user_feedback")
    news = [i for i in ((state.get("feedback_triage") or {}).get("items") or []) if i.get("kind") == "new_feature" and i.get("quote")]
    for k, i in enumerate(news[:3], 1):            # 與真 pm/mvp.py 的 _from_triage 同樣的 id 規則：mvp-new-N
        state["mvp_candidates"].append({"id": f"mvp-new-{k}", "title": f"「{i['quote'][:20]}」", "description": f"使用者回饋：「{i['quote']}」",
                                        "recommended": True, "recommend_reason": "你在試用時提出的需求"})
    msg = "研究完成，我整理了 MVP 功能建議，請勾選這次 POC 要做的範圍。"
    if fb:
        msg = f"收到你的回饋：「{fb}」。我已納入，請重新確認 MVP 範圍。"
    state.setdefault("messages", []).append({"role": "assistant", "agent": "pm", "content": msg})
    state["user_feedback"] = ""
    return state


def triage(state: dict) -> dict:
    """試用回饋分流（假資料）：options.fake_triage＝fix｜new_feature（預設 new_feature，維持舊行為）。
    fix 時 options.fake_triage_targets 可指定 ["uiux","dev"] 的子集（預設兩者）。"""
    opts = state.get("options") or {}
    kind = opts.get("fake_triage", "new_feature")
    fb = (state.get("user_feedback") or "").strip()
    state["feedback_triage"] = {
        "kind": kind,
        "targets": list(opts.get("fake_triage_targets") or ["uiux", "dev"]) if kind == "fix" else [],
        "summary": "（假資料）" + ("這是現有功能的問題，直接修正" if kind == "fix" else "這是需要上網查資料的新能力" if kind == "new_capability" else "這是超出目前 MVP 的新功能"),
        "quote": fb,
    }
    if kind == "new_capability":                    # options.fake_capability＝web_lookup｜unsupported（預設 web_lookup）
        cap = {"capability": opts.get("fake_capability", "web_lookup"), "quote": fb, "summary": "（假資料）要 AI 上網查資料", "maps_to": opts.get("fake_triage_page")}
        state["feedback_triage"]["capabilities"] = [cap]
        state["feedback_triage"]["items"] = [{"kind": "new_capability", "targets": [], **cap}]
    if kind == "new_feature" and fb:                # options.fake_triage_at＝["/"]：模擬使用者指定了位置
        state["feedback_triage"]["items"] = [{"kind": "new_feature", "targets": [], "quote": fb, "maps_to": None, "summary": "（假資料）新功能",
                                              "at": list(opts.get("fake_triage_at") or [])}]
    return state
