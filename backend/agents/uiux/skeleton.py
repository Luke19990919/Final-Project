"""#2 首頁骨架（PM 12/20：使用者第二次說「POC 的介面還是跟之前一樣，沒有客製化的效果」；合約見 design/poc_skeletons/SPEC.md）。

layout.archetype 只改外框不夠：每種骨架的首頁要長得不一樣。這裡直接改寫 "/" 的元件順序與鍵（規則式，不呼叫模型）：
  chat_first  chat_home full:true（整頁對話串）；表單收進抽屜；最近紀錄 compact limit 3 放下面
  dashboard   kpi（依假資料算）→ chart → threshold_alert；表單收進抽屜；最近紀錄 compact limit 5
  feed        主集合 card_grid variant feed（頭像貼文串）置頂；表單收進抽屜
  calendar    主集合 list variant calendar（月曆格）置頂；表單收進抽屜
  map_list    主集合 variant map（示意地圖＋清單）置頂；表單收進抽屜
  wizard      主要表單 variant stepped 整頁；我的紀錄放下面
  catalog     不動（＝原本的樣子；教科書 Demo）
驗收要看的表單（AC 寫了它的送出鍵或欄位名＋輸入／填寫）不收進抽屜，放在主角下面。
"""
from __future__ import annotations

import copy
import re

from . import field_rules as fr

_DRAWER = {"chat_first", "dashboard", "feed", "calendar", "map_list"}
_GO = re.compile(r"^(前往|查看|去|看|進入|打開)")
_AVATAR = re.compile(r"^(author|owner|user|username|nickname|poster|seller|sitter|host|name)$|作者|發文|賣家|保母|姓名|暱稱|會員|使用者", re.I)
_BODY = re.compile(r"^(content|body|text|description|desc|note|memo|message|summary)$|內容|內文|描述|說明|心得|備註|摘要", re.I)
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}")
_PLACE = re.compile(r"^(place|address|area|location|district|city|spot)$|地點|地址|區域|社區|位置|縣市", re.I)
_TYPED = re.compile(r"(?<!語音)(?:輸入|填寫|填入)|選擇|選取|勾選")
_VOICE = re.compile(r"語音|說出|麥克風|用說的|講出")


def _rows(data: dict, col: str) -> list[dict]:
    return [r for r in ((data.get(col) or {}).get("rows") or []) if isinstance(r, dict)]


def _keys(rows: list[dict]) -> list[str]:
    return list(dict.fromkeys(k for r in rows for k in r if k != "id"))


def _date_key(rows: list[dict]) -> str:
    return next((k for k in _keys(rows) if any(isinstance(r.get(k), str) and _DATE.match(r[k]) for r in rows)), "")


def _isnum(v) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool)) or (isinstance(v, str) and bool(re.fullmatch(r"\d+(?:\.\d+)?", v.strip())))


def _num_key(rows: list[dict]) -> str:
    """數字欄（字串數字 "500" 也算：Dev B 會轉成數字）；有金額語意的優先。"""
    nums = [k for k in _keys(rows) if k != "id" and all(_isnum(r.get(k)) for r in rows if r.get(k) not in (None, ""))
            and any(r.get(k) not in (None, "") for r in rows)]
    money = [k for k in nums if fr._MONEY.search(k) or re.search(r"amount|price|cost|total|fee", k, re.I)]
    return (money or nums or [""])[0]


def _group_key(rows: list[dict], skip: set) -> str:
    """分組用的欄位：值重複、種類 2～8 個的短字串欄（類別、狀態）。"""
    for k in _keys(rows):
        if k in skip:
            continue
        vals = [r.get(k) for r in rows if isinstance(r.get(k), str) and r.get(k).strip()]
        kinds = set(vals)
        if vals and 2 <= len(kinds) <= 8 and len(kinds) < len(vals) and all(len(v) <= 8 for v in kinds) and not _DATE.match(vals[0]):
            return k
    return ""


def _main(root: dict, pages: list[dict], data: dict) -> tuple[str, dict | None]:
    """主集合＝首頁第一個 card_grid／list 的集合；首頁沒有就用筆數最多、別頁有清單的集合（複製那個清單元件到首頁）。"""
    c = next((c for c in root["components"] if c.get("type") in ("card_grid", "list") and c.get("collection")), None)
    if c is not None:
        return c["collection"], c
    best = max(((col, len(_rows(data, col))) for col in data), key=lambda x: x[1], default=("", 0))[0]
    src = next((c for pg in pages for c in pg["components"] if c.get("type") in ("card_grid", "list") and c.get("collection") == best), None)
    if src is None:
        return best, None
    c = copy.deepcopy(src)
    root["components"].append(c)
    return best, c


def _needed_by_ac(form: dict, ac_texts: list[str], others: list[str] | None = None) -> bool:
    """驗收要直接操作這張表單（寫了送出鍵、或「輸入／填寫」＋欄位名）→ 不收進抽屜。講的是別頁（「在預算設定區域輸入…」）不算。"""
    sub = str(form.get("submit_label") or "")
    labels = [str(f.get("label") or "") for f in form.get("fields") or [] if isinstance(f, dict)]
    for t in ac_texts:
        if any(o and o in t for o in others or []) and "首頁" not in t:
            continue
        if sub and f"「{sub}」" in t and not re.search(r"語音|說出|麥克風|用說的", t):
            return True
        if _TYPED.search(t) and not _VOICE.search(t) and any(lb and len(lb) >= 2 and lb in t for lb in labels):
            return True                                  # 用說的由 chat_home 填，抽屜會自動打開
    return False


_UNIT_IN = re.compile(r"^(.*?)\s*[（(]([^）)]+)[）)]\s*$")


def _names(pages: list[dict], col: str) -> dict:
    """集合各欄位在表單上的名稱（含單位，例「熱量（大卡）」）：kpi／chart 的字要說得出是什麼數字（PM 12/21）。"""
    return {f.get("name"): f.get("label") for pg in pages for c in pg.get("components") or []
            if isinstance(c, dict) and c.get("type") == "form" and c.get("collection") == col
            for f in c.get("fields") or [] if isinstance(f, dict) and isinstance(f.get("label"), str) and f.get("name")}


def _num_name(key: str, names: dict) -> tuple[str, str]:
    """→ (名稱, 「（單位）」或空字串)；沒有表單名稱、欄位名也不是中文 → ("", "")。"""
    label = names.get(key) or _FIELD_ZH.get(key) or (key if re.search(r"[\u4e00-\u9fff]", key) else "")
    m = _UNIT_IN.match(label)
    return (m.group(1), f"（{m.group(2)}）") if m else (label, "")


def _kpi_chart(col: str, rows: list[dict], names: dict | None = None) -> list[dict]:
    """依假資料規則產生 kpi＋chart（SPEC 1.3）。names＝欄位在表單上的名稱（kpi 的字要寫出是什麼數字、單位）。"""
    if not rows:
        return []
    num = _num_key(rows)
    vf = fr._value_field(rows)
    date = _date_key(rows)
    money = bool(num and (fr._MONEY.search(num) or re.search(r"amount|price|cost|total|fee", num, re.I)))
    pre = {"prefix": "NT$ "} if money else {}
    group = _group_key(rows, {vf[0]} if vf else set())
    out: list[dict] = []
    if vf and num:
        k, pos, neg = vf
        items = [{"label": f"{neg[0]}合計", "collection": col, "agg": "sum", "field": num, "where": {k: neg[0]}, **pre, "tone": "danger"},
                 {"label": f"{pos[0]}合計", "collection": col, "agg": "sum", "field": num, "where": {k: pos[0]}, **pre, "tone": "success"},
                 {"label": "結餘" if money else "差額", "collection": col, "agg": "net", "field": num, "by": k, "plus": pos, "minus": neg, **pre},
                 {"label": "筆數", "collection": col, "agg": "count"}]
        out.append({"type": "kpi", "items": items})
        if group:
            out.append({"type": "chart", "kind": "donut", "title": f"各{_label(group)}{neg[0]}", "collection": col, "group_by": group,
                        "agg": "sum", "field": num, "where": {k: neg[0]}})
        if date:
            out.append({"type": "chart", "kind": "bar", "title": f"每日{neg[0]}", "collection": col, "group_by": date,
                        "agg": "sum", "field": num, "where": {k: neg[0]}})
    elif num:
        nm, unit = _num_name(num, names or {})
        out.append({"type": "kpi", "items": [{"label": f"{nm}合計{unit}", "collection": col, "agg": "sum", "field": num, **pre},
                                             {"label": f"平均每筆{nm}{unit}", "collection": col, "agg": "avg", "field": num, **pre},
                                             {"label": "筆數", "collection": col, "agg": "count"}]})
        if group:
            out.append({"type": "chart", "kind": "donut", "title": f"各{_label(group)}{nm or '合計'}", "collection": col, "group_by": group,
                        "agg": "sum", "field": num})
        if date:
            out.append({"type": "chart", "kind": "bar", "title": f"每日{nm or '合計'}", "collection": col, "group_by": date, "agg": "sum",
                        "field": num})
    else:
        items = [{"label": "筆數", "collection": col, "agg": "count"}]
        if group:
            for v in list(dict.fromkeys(r.get(group) for r in rows if r.get(group)))[:3]:
                items.append({"label": str(v), "collection": col, "agg": "count", "where": {group: v}})
            out.append({"type": "kpi", "items": items})
            out.append({"type": "chart", "kind": "donut", "title": f"各{_label(group)}筆數", "collection": col, "group_by": group, "agg": "count"})
        else:
            out.append({"type": "kpi", "items": items})
    return out


_FIELD_ZH = {"category": "類別", "type": "類型", "status": "狀態", "kind": "種類", "tag": "標籤", "course": "課程", "condition": "書況"}


def _label(key: str) -> str:
    return _FIELD_ZH.get(key, key if re.search(r"[\u4e00-\u9fff]", key) else "類別")


# ---------------------------------------------------------------- 頁面副標（PM 12/20：purpose 是給開發者的說明，不要顯示給使用者）
_DEV_WORDS = re.compile(r"頁面|此頁|本頁|功能|提供|支援|展示|顯示|入口|元件|使用者|用戶|總覽|介面|點擊|點選|按鈕|欄位|列表|"
                        r"導覽|驗收|測試|範例|示範|假資料|mock|CRUD|API|AC-?\d", re.I)
SUBTITLE_MAX = 24


def subtitle_ok(text: str, ac_texts: list[str] | None = None) -> bool:
    """給使用者看的副標：短、口語、不是功能說明、不帶驗收測試值。"""
    t = str(text or "").strip()
    if not t or len(t) > SUBTITLE_MAX or _DEV_WORDS.search(t) or re.search(r"\d{3,}", t):
        return False
    data_q = [q for a in ac_texts or [] for q in re.findall(r"「([^「」]+)」", a) if re.search(r"\d", q)]
    return not any(q in t for q in data_q)


def subtitles(pages: list[dict], ac_texts: list[str] | None = None) -> None:
    """copy.subtitle：模型寫的要過 subtitle_ok，不過就拿掉（不放副標）；頁面有 hero 就不放（hero 已經有標題和副標）。purpose 不動。"""
    for pg in pages:
        cp = pg.get("copy")
        if not isinstance(cp, dict) or "subtitle" not in cp:
            continue
        has_hero = any(isinstance(c, dict) and c.get("type") == "hero" for c in pg.get("components") or [])
        if has_hero or not subtitle_ok(cp["subtitle"], ac_texts):
            cp.pop("subtitle")


def _declutter(comps: list[dict], nav: list[dict], acs: list[str], notes: list[str], copy_: dict | None = None) -> list[dict]:
    """主角已經佔首頁：hero 拿掉（驗收引用它的字就留），nav 已經有的「前往」按鈕拿掉，沒有東西的小標題拿掉。"""
    in_nav = {str(n.get("to") or "").split("?")[0] for n in nav or []} - {"/"}
    quotes = [q for t in acs for q in re.findall(r"「([^「」]+)」", t) if re.search(r"[\u4e00-\u9fffA-Za-z]", q) and len(q) >= 2]
    said = lambda c: any(q in json_str(c) for q in quotes)          # 純數字（「1200」）不算引用這個元件
    out: list[dict] = []
    for c in comps:
        if c.get("type") == "hero" and not said(c):
            sub = str(c.get("subtitle") or "")                 # hero 的副標本來就是寫給使用者的：移到頁面副標
            if copy_ is not None and not copy_.get("subtitle") and subtitle_ok(sub, acs):
                copy_["subtitle"] = sub
            out += [{"type": "button", "label": a["label"], "to": a["to"], "variant": "secondary"}
                    for k in ("cta", "secondary_cta") for a in [c.get(k)]
                    if isinstance(a, dict) and a.get("label") and a.get("to") and a["to"].split("?")[0] not in in_nav]
            notes.append("拿掉 hero")
            continue
        if c.get("type") == "button" and str(c.get("to") or "").split("?")[0] in in_nav and not said(c):
            continue
        out.append(c)
    if len(out) < len(comps):
        notes.append(f"首頁少了 {len(comps) - len(out)} 個重複入口（nav 已有）")
    return out


def _no_empty_titles(comps: list[dict]) -> list[dict]:
    """小標題後面緊接著另一個小標題或結尾＝空的，拿掉（排好順序之後才看）。"""
    keep = []
    for i, c in enumerate(comps):
        nxt = comps[i + 1] if i + 1 < len(comps) else None
        if c.get("type") == "section_title" and (nxt is None or nxt.get("type") == "section_title"):
            continue
        keep.append(c)
    return keep


def json_str(c: dict) -> str:
    import json
    return json.dumps(c, ensure_ascii=False)


def _catalog(root: dict, pages: list[dict], data: dict) -> list[str]:
    """catalog＝搜尋＋卡片牆：首頁沒有清單就把主集合的卡片牆（和搜尋框）放上來；已經有就不動（教科書 Demo 不變）。"""
    comps = root["components"]
    if any(c.get("type") in ("card_grid", "list") for c in comps):
        return []
    col, main = _main(root, pages, data)
    if main is None:
        return []
    comps.remove(main)
    if main.get("type") == "list":
        main["type"] = "card_grid"
    main.pop("variant", None)
    at = next((i + 1 for i, c in enumerate(comps) if c.get("type") == "hero"), None)
    if at is None:
        at = next((i + 1 for i, c in enumerate(comps) if c.get("type") == "navbar"), 0)
    add = ([] if any(c.get("type") == "search" for c in comps) else [{"type": "search", "placeholder": "搜尋…"}]) + [main]
    root["components"] = comps[:at] + add + comps[at:]
    return [f"首頁補上搜尋＋卡片牆（{col}）"]


def apply(pages: list[dict], data: dict, nav: list[dict], layout: dict, ac_texts: list[str] | None = None) -> list[str]:
    """改寫 "/"（pages 是 spec 的 dict 頁面）。回傳做了什麼（給 why／測試看）。重跑不會再改（idempotent）。"""
    arch = (layout or {}).get("archetype") or "catalog"
    root = next((pg for pg in pages if pg.get("route") == "/"), None)
    if root is None:
        return []
    if arch == "catalog":
        return _catalog(root, pages, data)
    acs = [str(t) for t in ac_texts or []]
    comps = root["components"]
    navs = [c for c in comps if c.get("type") == "navbar"]
    col, main = _main(root, pages, data)
    rows = _rows(data, col)
    notes: list[str] = []
    lead: list[dict] = []
    tucked: list[dict] = []
    if arch == "chat_first":
        chat = next((c for c in comps if c.get("type") == "chat_home"), None)
        if chat is not None:
            chat.update(full=True, lead=True)
            lead.append(chat)                       # 同頁的 AI 對話緊接在後（接 chat_home 抓不到欄位的話；Dev B 12/20）
            lead += [c for c in comps if c.get("type") == "ai_result" and (c.get("mode") == "chat" or c.get("chat") is True)]
        if main is not None:
            main.update(variant="compact", limit=3)
            main.setdefault("section", "最近紀錄")
    elif arch == "dashboard":
        made = [c for c in comps if c.get("type") in ("kpi", "chart")] or _kpi_chart(col, rows, _names(pages, col))
        if made:
            made[0]["lead"] = True
        lead += made + [c for c in comps if c.get("type") == "threshold_alert"]
        if main is not None:
            main.update(variant="compact", limit=5)
            main["section"] = "最近紀錄"
        notes.append(f"儀表板：{len([c for c in made if c['type'] == 'kpi'])} 排數字卡、{len([c for c in made if c['type'] == 'chart'])} 張圖表")
    elif arch == "feed" and main is not None:
        if main.get("type") == "list":
            main["type"] = "card_grid"
        main.update(variant="feed", lead=True)
        keys = _keys(rows)
        for key, pat in (("avatar_field", _AVATAR), ("body_field", _BODY)):
            k = next((k for k in keys if pat.search(k) and k != main.get("title_field")), "")
            if k:
                main.setdefault(key, k)
        if _date_key(rows):
            main.setdefault("time_field", _date_key(rows))
        lead += [c for c in comps if c.get("type") in ("search", "filter")] + [main]
    elif arch == "calendar" and main is not None:
        if main.get("type") == "card_grid":
            main["type"] = "list"
            main.pop("badge_field", None)
        d = _date_key(rows)
        main.update(variant="calendar" if d else "timeline", lead=True)
        if d:
            main["date_field"] = d
        lead += [c for c in comps if c.get("type") in ("search", "filter")] + [main]     # 篩選列在月曆上方
    elif arch == "map_list" and main is not None:
        main.update(variant="map", lead=True)
        p = next((k for k in _keys(rows) if _PLACE.search(k)), "")
        if p:
            main.setdefault("place_field", p)
        lead += [c for c in comps if c.get("type") in ("search", "filter")] + [main]     # 搜尋在地圖上方
    elif arch == "wizard":
        form = next((c for c in comps if c.get("type") == "form"), None)
        if form is not None:
            form.update(variant="stepped", lead=True)
            lead.append(form)
        if main is not None:
            main.update(variant="compact")
    if arch in _DRAWER:
        others = [re.sub(r"(頁面|頁)$", "", str(pg.get("name") or "")) for pg in pages if pg is not root]
        others = [o for o in others if len(o) >= 2]
        for c in comps:
            if c.get("type") == "form" and c not in lead and not _needed_by_ac(c, acs, others):
                sub = str(c.get("submit_label") or "").strip()
                c["placement"] = "drawer"
                c.setdefault("drawer_label", "手動填寫" if arch == "chat_first" else f"＋ {re.sub(r'^確認', '', sub) or '新增'}")
                tucked.append(c)
        for c in tucked:                                  # 表單的小標題跟著收起來（不然畫面上留一個空標題）
            i = next(i for i, x in enumerate(comps) if x is c)
            if i and comps[i - 1].get("type") == "section_title":
                c.setdefault("section", comps[i - 1].get("text"))
                comps = comps[:i - 1] + comps[i:]
        if arch != "chat_first":
            comps = _declutter(comps, nav, acs, notes, root.setdefault("copy", {}))
    if not lead:
        return notes
    seen = {id(c) for c in navs + lead}
    rest = [c for c in comps if id(c) not in seen]
    if main is not None and main not in lead and main in rest:          # 最近紀錄緊接在主角後面
        rest.remove(main)
        rest.insert(0, main)
    root["components"] = _no_empty_titles(navs + lead + rest)
    notes.insert(0, f"首頁骨架：{arch}（主角 {lead[0]['type']}；收進抽屜 {len(tucked)} 個表單）")
    return notes
