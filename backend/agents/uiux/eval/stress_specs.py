"""給 Dev B 壓力矩陣的合成 spec 集（PM 12/20）：7 種 archetype × 4 種 nav × 3 套風格＝84 份，放 design/poc_skeletons/stress/。

每份都放滿 #2 會用到的所有元件型別，加上極端內容：60 字長標題、空集合（空白狀態）、30 筆資料、缺選填欄位、大數字、emoji、中英混排。
同一份基底依 archetype 走 #2 真的骨架規則（skeleton.apply）、副標規則、不變條件（invariants.run 修補）；不呼叫模型。
每份 invariants 修補後剩下的違反必須是 0，否則這支程式直接失敗（不交出有問題的樣本）。

用法（repo 根目錄）：backend/.venv/bin/python -m backend.agents.uiux.eval.stress_specs [--out design/poc_skeletons/stress]
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

from backend.agents.uiux import agent, invariants, layout as layouts, skeleton, styles
from backend.agents.uiux import chat_home as chat_homes

ROOT = Path(__file__).resolve().parents[4]
LONG = "這是一個刻意寫到六十個字的超長標題用來測試換行截斷與版面會不會被撐破 Long Title Overflow Test 2027 版本"[:60]
NAMES = ["王小明", "陳大華", "林美美", "張志明", "李小華"]
CATS = ["餐飲", "交通", "薪資", "購物", "娛樂"]
EMOJI = {"餐飲": "🍱", "交通": "🚇", "薪資": "💰", "購物": "🛍️", "娛樂": "🎬"}
PLACES = ["大安區", "信義區", "中山區", "板橋區", "西屯區"]


def _records() -> list[dict]:
    rows = []
    for i in range(1, 31):
        cat = CATS[i % 5]
        r = {"id": i, "title": f"第 {i} 筆 {cat}紀錄 iPhone 15 Pro 🍱" if i % 7 else f"{cat}：午餐便當", "amount": [120, 85, 35000, 1450, 999][i % 5] * (1 + i % 3),
             "type": "收入" if cat == "薪資" else "支出", "category": cat, "emoji": EMOJI[cat], "date": f"2027-01-{(i % 28) + 1:02d}",
             "place": PLACES[i % 5], "author": NAMES[i % 5], "content": f"第 {i} 則內容，混合 English words 與中文、表情 😀。", "status": ["已記錄", "待確認"][i % 2],
             "tags": [["日常"], ["工作", "通勤"], []][i % 3]}
        if i % 4 == 0:
            r["note"] = "選填備註（有些列沒有這一欄）"
        rows.append(r)
    rows[0]["title"] = LONG                                         # 60 字長標題
    rows[1]["amount"] = 123456789                                   # 大數字
    rows[2]["title"] = "🎉🎉🎉 全是表情的標題 🎉🎉🎉"
    return rows


def base_spec() -> dict:
    """所有元件型別的基底 spec（dict，跟 _build_spec 的輸出同形狀）。"""
    rec_form = {"type": "form", "collection": "records", "submit_label": "確認新增", "success_message": "已新增一筆", "default_status": "已記錄",
                "fields": [{"name": "title", "label": "項目", "type": "text", "required": True, "placeholder": "例如：午餐"},
                           {"name": "amount", "label": "金額", "type": "number", "required": True},
                           {"name": "type", "label": "收支類型", "type": "select", "options": ["支出", "收入"], "required": True},
                           {"name": "category", "label": "類別", "type": "select", "options": CATS, "required": True},
                           {"name": "date", "label": "日期", "type": "date"},
                           {"name": "note", "label": "備註", "type": "textarea"}]}
    data = {
        "records": {"rows": _records()},
        "budgets": {"rows": [{"id": 1, "title": "一月預算", "amount": 20000}, {"id": 2, "title": "二月預算", "amount": 18000},
                             {"id": 3, "title": "三月預算", "amount": 999999999}]},
        "chats": {"rows": []},                                      # 空集合：空白狀態
        "products": {"rows": [{"id": i, "title": t, "price": p, "category": c, "emoji": e, "ref_price": "", "description": d}
                              for i, (t, p, c, e, d) in enumerate([("手作拿鐵 Latte", 120, "咖啡", "emoji:☕", "濃縮加牛奶"),
                                                                  ("可頌 Croissant", 75, "輕食", "emoji:🥐", "奶油香"),
                                                                  ("超長品名" + "測" * 40, 9999999, "咖啡", "color:#0E7D7F|長", "名稱很長"),
                                                                  ("抹茶 Matcha", 135, "茶飲", "emoji:🍵", "")], 1)]},
        "orders": {"rows": [{"id": 1, "title": "手作拿鐵×1", "items_text": "手作拿鐵（少冰）×1", "total": 120, "pickup": "10 分鐘後", "status": "製作中"},
                            {"id": 2, "title": "可頌×2", "items_text": "可頌×2", "total": 150, "pickup": "20 分鐘後", "status": "已完成"},
                            {"id": 3, "title": "抹茶×1、可頌×1", "items_text": "抹茶（正常冰）×1、可頌×1", "total": 210, "pickup": "10 分鐘後", "status": "已完成"}]},
        "logs": {"rows": [{"id": i, "title": t, "time": tm, "status": "已完成"} for i, (t, tm) in
                          enumerate([("早上散步", "07:30"), ("喝水 500 毫升", "10:00"), ("Yoga 瑜伽", "19:00")], 1)]},
        "notes": {"rows": [{"id": i, "title": t, "tags": tg, "content": "內容"} for i, (t, tg) in
                           enumerate([("讀書筆記", ["學習", "閱讀"]), ("旅行清單 Travel", ["旅遊"]), ("採買", []), ("Ideas 點子", ["工作", "靈感", "🔥"])], 1)]},
    }
    rows = data["records"]["rows"]
    chat = chat_homes.build(rec_form, rows, form_route="/", voice=True)
    chat["voice"] = True
    nav_pages = [("首頁", "/"), ("統計", "/stats"), ("語音", "/voice"), ("AI 助理", "/ai"), ("筆記", "/notes"), ("工具", "/tools"),
                 ("新增商品", "/products/new"), ("商品", "/menu"), ("購物車", "/cart"), ("訂單", "/orders")]
    empty = {"empty": "目前沒有資料", "loading": "載入中…", "error": "載入失敗，請再試一次"}
    pages = [
        {"name": "首頁", "route": "/", "purpose": "壓力測試首頁", "copy": dict(empty), "components": [
            {"type": "navbar", "lang_switch": True},
            {"type": "hero", "title": LONG, "subtitle": "記帳、統計、AI 助理都在這裡", "cta": {"label": "看統計", "to": "/stats"}},
            chat, copy.deepcopy(rec_form),
            {"type": "search", "placeholder": "搜尋紀錄…"},
            {"type": "filter", "field": "category", "label": "類別"},
            {"type": "card_grid", "collection": "records", "title_field": "title", "subtitle_field": "date", "badge_field": "category",
             "meta": [{"field": "amount", "label": "金額", "prefix": "NT$ "}, {"field": "note", "label": "備註"}], "to": "/records/:id",
             "tone": {"field": "type", "map": {"收入": "success", "支出": "danger"}}, "icon": {"field": "emoji"},
             "row_actions": [{"label": "標為已確認", "kind": "set_field", "field": "status", "value": "已記錄", "message": "已更新"},
                             {"label": "刪除", "kind": "delete", "confirm": "確定要刪除嗎？", "message": "已刪除"}]},
            {"type": "threshold_alert", "label": "支出合計", "collection": "records", "sum": "amount", "where": {"type": "支出"},
             "limit": {"collection": "budgets", "field": "amount"}, "over_text": "已超過預算（超過 {over} 元）", "under_text": "還剩 {left} 元"},
        ] + [{"type": "button", "label": n, "to": r, "variant": "secondary"} for n, r in nav_pages[1:]]},
        {"name": "紀錄詳情", "route": "/records/:id", "purpose": "看一筆", "copy": dict(empty), "components": [
            {"type": "navbar", "back": True},
            {"type": "detail", "collection": "records", "title_field": "title",
             "fields": [{"field": "amount", "label": "金額", "prefix": "NT$ "}, {"field": "category", "label": "類別"},
                        {"field": "place", "label": "地點"}, {"field": "note", "label": "備註"}],
             "actions": [{"label": "回首頁", "to": "/"}]}]},
        {"name": "統計", "route": "/stats", "purpose": "看數字", "copy": dict(empty), "components": [
            {"type": "navbar"},
            {"type": "kpi", "items": [{"label": "支出合計", "collection": "records", "agg": "sum", "field": "amount", "where": {"type": "支出"}, "prefix": "NT$ ", "tone": "danger"},
                                      {"label": "收入合計", "collection": "records", "agg": "sum", "field": "amount", "where": {"type": "收入"}, "prefix": "NT$ ", "tone": "success"},
                                      {"label": "結餘", "collection": "records", "agg": "net", "field": "amount", "by": "type", "plus": ["收入"], "minus": ["支出"], "prefix": "NT$ "},
                                      {"label": "筆數", "collection": "records", "agg": "count"}]},
            {"type": "chart", "kind": "donut", "title": "各類別支出", "collection": "records", "group_by": "category", "agg": "sum", "field": "amount", "where": {"type": "支出"}},
            {"type": "chart", "kind": "bar", "title": "每日支出", "collection": "records", "group_by": "date", "agg": "sum", "field": "amount", "where": {"type": "支出"}},
            {"type": "chart", "kind": "line", "title": "每日筆數", "collection": "records", "group_by": "date", "agg": "count"},
            {"type": "list", "collection": "records", "title_field": "title", "subtitle_field": "date", "to": "/records/:id"}]},
        {"name": "語音", "route": "/voice", "purpose": "說話記錄", "copy": dict(empty), "components": [
            {"type": "navbar"},
            {"type": "voice_input", "target": "title", "sample_text": "早上散步三十分鐘", "label": "按住說話", "lang": "zh-TW",
             "retry_label": "重新講一次", "retry_status": "請再說一次", "success_text": "模擬語音辨識成功"},
            {"type": "form", "collection": "logs", "submit_label": "記下來", "success_message": "已記下", "default_status": "已完成",
             "fields": [{"name": "title", "label": "做了什麼", "type": "text", "required": True}, {"name": "time", "label": "時間", "type": "time"}]},
            {"type": "list", "collection": "logs", "title_field": "title", "subtitle_field": "time", "section": "今天的紀錄"}]},
        {"name": "AI 助理", "route": "/ai", "purpose": "跟 AI 聊", "copy": {**empty, "empty": "還沒有對話紀錄"}, "components": [
            {"type": "navbar"},
            {"type": "ai_result", "mode": "chat", "label": "想問什麼", "placeholder": "輸入問題…", "button_label": "送出",
             "samples": ["這個月花最多的是什麼？", "推薦省錢的方法"], "voice": {"label": "按住說話", "sample_text": "這個月花最多的是什麼"},
             "speak": True, "replies": [{"keywords": ["花最多"], "text": "這個月花最多的是餐飲。", "text_nan": "這個月開上濟的是食的。"},
                                        {"keywords": ["省錢"], "text": "可以先訂預算，每週看一次。", "text_nan": "會使先訂預算，逐禮拜看一擺。"}],
             "default_reply": "我在這裡，慢慢說。", "default_reply_nan": "我佇遮，慢慢仔講。", "save_to": "chats", "save_label": "存起來",
             "save_fields": {"input": "title", "output": "answer"}},
            {"type": "list", "collection": "chats", "title_field": "title", "subtitle_field": "answer", "section": "存下來的對話"}]},
        {"name": "筆記", "route": "/notes", "purpose": "標籤", "copy": dict(empty), "components": [
            {"type": "navbar"}, {"type": "search", "placeholder": "搜尋筆記或標籤…"},
            {"type": "tag_editor", "collection": "notes", "title_field": "title", "tags_field": "tags", "subtitle_field": "content", "filter": True, "add_label": "新增標籤"}]},
        {"name": LONG, "route": "/tools", "purpose": "匯出、複製、一鍵動作", "copy": dict(empty), "components": [
            {"type": "navbar"},
            {"type": "export_download", "collection": "records", "format": "csv", "filename": "紀錄.csv", "label": "匯出 CSV",
             "fields": [{"field": "title", "label": "項目"}, {"field": "amount", "label": "金額"}, {"field": "date", "label": "日期"}]},
            {"type": "copy_button", "label": "複製所有項目", "collection": "records", "field": "title"},
            {"type": "action_button", "label": "一鍵記錄喝水", "create": {"collection": "logs", "values": {"title": "喝水", "time": "{now}"}},
             "success_text": "已記錄喝水"},
            {"type": "custom", "name": "月曆選日期", "description": "壓力測試用的缺口占位", "acceptance_ids": []},
            {"type": "list", "collection": "logs", "title_field": "title", "subtitle_field": "time"}]},
        {"name": "新增商品", "route": "/products/new", "purpose": "拍照加查價", "copy": dict(empty), "components": [
            {"type": "navbar"},
            {"type": "photo_capture", "label": "拍照辨識", "fills": {"title": "手作拿鐵 Latte", "price": "120"}, "success_text": "辨識完成"},
            {"type": "form", "collection": "products", "submit_label": "上架", "success_message": "已上架", "default_status": "上架中", "success_to": "/menu",
             "fields": [{"name": "title", "label": "品名", "type": "text", "required": True},
                        {"name": "price", "label": "售價", "type": "number", "required": True},
                        {"name": "category", "label": "分類", "type": "select", "options": ["咖啡", "輕食", "茶飲"]},
                        {"name": "ref_price", "label": "參考價格", "type": "textarea", "placeholder": "按「AI 查詢」自動填入"}]},
            {"type": "ai_lookup", "plan_id": "lk1", "collection": "products", "name_field": "title", "label": "AI 查詢參考價格"}]},
        {"name": "商品", "route": "/menu", "purpose": "目錄", "copy": dict(empty), "components": [
            {"type": "navbar"},
            {"type": "card_grid", "collection": "products", "title_field": "title", "badge_field": "category", "image_field": "emoji",
             "meta": [{"field": "price", "label": "價格", "prefix": "$"}], "to": "/menu/:id"}]},
        {"name": "商品詳情", "route": "/menu/:id", "purpose": "加入購物車", "copy": dict(empty), "components": [
            {"type": "navbar", "back": True},
            {"type": "detail", "collection": "products", "title_field": "title", "image_field": "emoji",
             "fields": [{"field": "price", "label": "價格", "prefix": "$"}, {"field": "description", "label": "說明"}],
             "options": [{"name": "ice", "label": "冰量", "choices": ["正常冰", "少冰", "去冰"], "when": {"field": "category", "equals": ["咖啡", "茶飲"]}}],
             "quantity": True, "actions": [{"label": "加入購物車", "kind": "add_to_cart", "target": "cart", "price_field": "price", "to": "/cart"}]}]},
        {"name": "購物車", "route": "/cart", "purpose": "結帳", "copy": {**empty, "empty": "購物車是空的"}, "components": [
            {"type": "navbar"},
            {"type": "cart", "collection": "cart", "pickup": {"label": "取餐時間", "options": ["10 分鐘後", "20 分鐘後"]},
             "checkout": {"collection": "orders", "submit_label": "送出訂單", "success_message": "訂單已送出", "success_to": "/orders", "default_status": "製作中"}}]},
        {"name": "訂單", "route": "/orders", "purpose": "看訂單", "copy": dict(empty), "components": [
            {"type": "navbar"}, {"type": "hero", "title": "我的訂單", "subtitle": "首頁的 hero 被骨架拿掉時，這裡還有一個", "variant": "minimal"},
            {"type": "section_title", "text": "我的訂單"}, {"type": "text", "text": "訂單狀態會在這裡更新。"},
            {"type": "button", "label": "繼續點餐", "to": "/menu", "variant": "secondary"},
            {"type": "list", "collection": "orders", "title_field": "title", "subtitle_field": "items_text", "badge_field": "status",
             "meta": [{"field": "total", "label": "金額", "prefix": "$"}, {"field": "pickup", "label": "取餐"}]}]},
    ]
    notes = {"clean": "資訊密集、一眼看清數字。", "young": "活潑、適合年輕使用者。", "warm": "親切、有生活感。"}
    return {"app_name": "壓力測試生活管家 Stress Test", "user_flow": "flowchart LR\n  A[首頁] --> B[統計]", "nav": [{"label": n, "to": r} for n, r in nav_pages],
            "data_model": data, "pages": pages, "style_options": agent._style_options(notes, "clean"), "chosen_style": None,
            "lookup_plan": [{"id": "lk1", "domain": "price", "subject_field": "title", "subjects": [r["title"] for r in data["products"]["rows"][:2]] + ["抹茶 Matcha"],
                             "topics": [{"key": "ref_price", "label": "參考價格"}]}]}


NAV_KEEP = {"top": 7, "bottom_tabs": 5, "sidebar": 99, "none": 0}


def make(arch: str, nav: str, style: str, base: dict | None = None, check: bool = True) -> tuple[dict, dict]:
    spec = copy.deepcopy(base or base_spec())
    spec["nav"] = spec["nav"][:NAV_KEEP[nav]]
    home = next(p for p in spec["pages"] if p["route"] == "/")
    types = {c["type"] for c in home["components"]}
    has_date = True
    spec["layout"] = {"archetype": arch, "nav": nav, "variants": layouts._variants(arch, types, "", has_date),
                      "why": f"壓力測試：{layouts.NAME[arch]}＋{layouts.NAV_NAME[nav]}"}
    skeleton.apply(spec["pages"], spec["data_model"], spec["nav"], spec["layout"], [])
    skeleton.subtitles(spec["pages"], [])
    spec["chosen_style"] = copy.deepcopy(next(o for o in spec["style_options"] if o["id"] == style))
    res = invariants.run(spec, [], fix=True) if check else {"fixed": [], "left": []}
    spec["source"] = f"合成壓力測試 spec：{arch}／{nav}／{style}（#2 規則產生，沒有呼叫模型）"
    return spec, res


def main(argv: list[str]) -> None:
    out = ROOT / (argv[argv.index("--out") + 1] if "--out" in argv else "design/poc_skeletons/stress")
    out.mkdir(parents=True, exist_ok=True)
    base = base_spec()
    manifest, bad = [], []
    for arch in layouts.ARCHETYPES:
        for nav in layouts.NAVS:
            for style in styles.STYLE_IDS:
                spec, res = make(arch, nav, style, base)
                name = f"{arch}__{nav}__{style}.design_spec.json"
                (out / name).write_text(json.dumps(spec, ensure_ascii=False, indent=1), encoding="utf-8")
                types = sorted({c["type"] for p in spec["pages"] for c in p["components"]})
                manifest.append({"file": name, "archetype": arch, "nav": nav, "style": style, "pages": len(spec["pages"]),
                                 "component_types": types, "fixed": [list(x) for x in res["fixed"]], "left": res["left"]})
                if res["left"]:
                    bad.append((name, res["left"]))
    (out / "manifest.json").write_text(json.dumps({"count": len(manifest), "specs": manifest}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(manifest)} 份 → {out}")
    if bad:
        for n, left in bad[:10]:
            print("不變條件沒過：", n, [x["code"] + " " + x["msg"] for x in left][:5])
        raise SystemExit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
