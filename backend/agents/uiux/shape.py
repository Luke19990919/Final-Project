"""spec／state 的型別整形（PM 12/21「永遠不崩潰」）：檢查和後處理之前先把結構整理成預期的型別，規則就不用每一行都防。
類別：輸入結構型別錯（pages 是 None、元件缺 type、fields 是字串、collections 是 list、數字欄是字串…）。
- 該是清單的不是清單 → 空清單；清單裡不是 dict 的項目拿掉；
- 該是 dict 的不是 dict → 拿掉那個鍵（或空 dict）；
- 識別用的鍵（collection、field、*_field、to…）不是字串 → 拿掉；顯示用的字（label、text…）是數字 → 轉字串；
- 元件沒有字串 type → 拿掉。
對合法的 spec 不改任何東西（tests/test_fuzz.py 用 84 份合成＋8 份真實 spec 驗證）。回傳改了哪些地方。
"""
from __future__ import annotations

_LIST_OF_DICT = {"fields", "meta", "items", "actions", "row_actions"}
_LIST = {"options", "samples", "replies", "acceptance_ids", "collections", "subjects", "topics", "states"}
_DICT = {"where", "create", "checkout", "cta", "secondary_cta", "derive", "when", "map", "missing", "save_fields", "fills", "pickup",
         "result", "speak_lang"}
# 同一個鍵在不同元件型別不同（kpi 項目的 tone 是 "danger"、卡片的 tone 是 {field,map}；row_actions 的 confirm 是字、chat_home 的是物件…）
_CONTAINER = {"values", "tone", "icon", "confirm", "keywords"}
_BOOL_OR_DICT = {"voice", "speak"}
_ID = {"type", "collection", "field", "group_by", "by", "sum", "plan_id", "to", "route", "kind", "agg", "variant", "placement",
       "target", "success_to", "default_status", "format", "mode", "lang", "name_field", "subject_field", "save_to", "ref_collection"}
_TEXT = {"label", "title", "text", "name", "description", "placeholder", "subtitle", "submit_label", "button_label", "apply_label",
         "demo_label", "success_message", "success_text", "message", "prefix", "drawer_label", "section", "filename"}
_PAGE_TEXT = {"name", "route", "purpose", "maps_to_feature"}


def _is_scalar(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _obj(d: dict, where: str, out: list) -> None:
    """一個元件／欄位／動作 dict：依鍵名整形（只往下一層：fields、items… 裡的 dict）。"""
    for k in list(d):
        v = d[k]
        if k in _LIST_OF_DICT:
            if not isinstance(v, list):
                d.pop(k)
                out.append(f"{where}.{k} 不是清單")
                continue
            keep = [x for x in v if isinstance(x, dict)]
            if len(keep) != len(v):
                d[k] = keep
                out.append(f"{where}.{k} 有不是物件的項目")
            for i, x in enumerate(keep):
                _obj(x, f"{where}.{k}[{i}]", out)
        elif k in _LIST and not isinstance(v, list):
            d.pop(k)
            out.append(f"{where}.{k} 不是清單")
        elif k in _CONTAINER and not isinstance(v, (dict, list, str)):
            d.pop(k)
            out.append(f"{where}.{k} 型別不對")
        elif k in _DICT and not isinstance(v, dict):
            d.pop(k)
            out.append(f"{where}.{k} 不是物件")
        elif k in _BOOL_OR_DICT and not isinstance(v, (bool, dict)):
            d.pop(k)
            out.append(f"{where}.{k} 不是 true／false 或物件")
        elif (k in _ID or k.endswith("_field")) and v is not None and not isinstance(v, str):
            d.pop(k)
            out.append(f"{where}.{k} 不是字串")
        elif k in _TEXT and v is not None and not isinstance(v, str):
            if _is_scalar(v):
                d[k] = str(v)
            else:
                d.pop(k)
            out.append(f"{where}.{k} 不是文字")
    for k in ("cta", "secondary_cta", "checkout", "pickup", "create", "limit", "tone", "icon", "when"):
        if isinstance(d.get(k), dict):
            _obj(d[k], f"{where}.{k}", out)


def spec(s: dict) -> list[str]:
    """就地整形一份 spec（dict），回傳改了什麼；合法的 spec 回傳 []。"""
    out: list[str] = []
    if not isinstance(s, dict):
        return ["spec 不是物件"]
    pages = s.get("pages")
    if not isinstance(pages, list):
        s["pages"] = []
        out.append("pages 不是清單")
    else:
        keep = [p for p in pages if isinstance(p, dict)]
        if len(keep) != len(pages):
            s["pages"] = keep
            out.append("pages 有不是物件的項目")
    for i, pg in enumerate(s["pages"]):
        where = f"pages[{i}]"
        for k in _PAGE_TEXT:
            if k in pg and pg[k] is not None and not isinstance(pg[k], str):
                pg[k] = str(pg[k]) if _is_scalar(pg[k]) else ""
                out.append(f"{where}.{k} 不是文字")
        if not isinstance(pg.get("copy", {}), dict):
            pg["copy"] = {}
            out.append(f"{where}.copy 不是物件")
        if isinstance(pg.get("copy"), dict):
            for k, v in list(pg["copy"].items()):
                if v is not None and not isinstance(v, str):
                    pg["copy"][k] = str(v) if _is_scalar(v) else ""
                    out.append(f"{where}.copy.{k} 不是文字")
        if "states" in pg and not isinstance(pg["states"], list):
            pg["states"] = []
            out.append(f"{where}.states 不是清單")
        comps = pg.get("components")
        if not isinstance(comps, list):
            pg["components"] = []
            out.append(f"{where}.components 不是清單")
            continue
        keep = [c for c in comps if isinstance(c, dict) and isinstance(c.get("type"), str)]
        if len(keep) != len(comps):
            pg["components"] = keep
            out.append(f"{where}.components 有不是元件（沒有 type）的項目")
        for j, c in enumerate(pg["components"]):
            _obj(c, f"{where}.components[{j}]", out)
    nav = s.get("nav")
    if "nav" in s and not isinstance(nav, list):
        s["nav"] = []
        out.append("nav 不是清單")
    elif isinstance(nav, list):
        keep = [n for n in nav if isinstance(n, dict)]
        if len(keep) != len(nav):
            s["nav"] = keep
            out.append("nav 有不是物件的項目")
        for i, n in enumerate(s["nav"]):
            _obj(n, f"nav[{i}]", out)
    dm = s.get("data_model")
    if "data_model" in s and not isinstance(dm, dict):
        s["data_model"] = {}
        out.append("data_model 不是物件")
    for name, col in list((s.get("data_model") or {}).items()):
        if not isinstance(col, dict):
            s["data_model"][name] = {"rows": []}
            out.append(f"data_model.{name} 不是物件")
            continue
        rows = col.get("rows")
        if not isinstance(rows, list):
            col["rows"] = []
            out.append(f"data_model.{name}.rows 不是清單")
        elif any(not isinstance(r, dict) for r in rows):
            col["rows"] = [r for r in rows if isinstance(r, dict)]
            out.append(f"data_model.{name}.rows 有不是物件的項目")
    for k, typ in (("layout", dict), ("style_options", list), ("lookup_plan", list), ("known_limitations", list), ("warnings", list)):
        if k in s and s[k] is not None and not isinstance(s[k], typ):
            s[k] = typ()
            out.append(f"{k} 型別不對")
    if isinstance(s.get("layout"), dict):
        lay = s["layout"]
        for k in ("archetype", "nav", "why"):
            if k in lay and not isinstance(lay[k], str):
                lay.pop(k)
                out.append(f"layout.{k} 不是文字")
        if "variants" in lay and not isinstance(lay["variants"], dict):
            lay["variants"] = {}
            out.append("layout.variants 不是物件")
        for k, v in list((lay.get("variants") or {}).items()):
            if not isinstance(v, str):
                lay["variants"].pop(k)
                out.append(f"layout.variants.{k} 不是文字")
    for k in ("style_options", "lookup_plan"):
        if isinstance(s.get(k), list) and any(not isinstance(x, dict) for x in s[k]):
            s[k] = [x for x in s[k] if isinstance(x, dict)]
            out.append(f"{k} 有不是物件的項目")
    for o in s.get("style_options") or []:
        if "tokens" in o and not isinstance(o["tokens"], dict):
            o["tokens"] = {}
            out.append("style_options.tokens 不是物件")
        for k in ("id", "name", "rationale", "audience"):
            if k in o and o[k] is not None and not isinstance(o[k], str):
                o.pop(k)
                out.append(f"style_options.{k} 不是文字")
    if "chosen_style" in s and s["chosen_style"] is not None and not isinstance(s["chosen_style"], dict):
        s["chosen_style"] = None
        out.append("chosen_style 不是物件")
    if isinstance(s.get("chosen_style"), dict):
        ch = s["chosen_style"]
        if "tokens" in ch and not isinstance(ch["tokens"], dict):
            ch["tokens"] = {}
            out.append("chosen_style.tokens 不是物件")
        for k in ("id", "name", "rationale", "audience"):
            if k in ch and ch[k] is not None and not isinstance(ch[k], str):
                ch.pop(k)
                out.append(f"chosen_style.{k} 不是文字")
    for p in s.get("lookup_plan") or []:
        for k in ("subjects", "topics"):
            if k in p and not isinstance(p[k], list):
                p[k] = []
                out.append(f"lookup_plan.{k} 不是清單")
        p["topics"] = [t for t in p.get("topics") or [] if isinstance(t, dict)]
        for k in ("id", "domain", "subject_field"):
            if k in p and p[k] is not None and not isinstance(p[k], str):
                p.pop(k)
                out.append(f"lookup_plan.{k} 不是文字")
        for t in p["topics"]:
            for k in ("key", "label"):
                if k in t and not isinstance(t[k], str):
                    t[k] = str(t[k]) if _is_scalar(t[k]) else ""
                    out.append(f"lookup_plan.topics.{k} 不是文字")
    return out


_BRIEF_LISTS = ("target_users", "pain_points", "must_have", "nice_to_have", "constraints", "success_metrics")


def state(st) -> dict:
    """給判斷情境的函式用（_scope、elder_reason、known_limitations…）：回傳整形過的副本（不改原本的 state）。"""
    st = st if isinstance(st, dict) else {}
    b = st.get("idea_brief") if isinstance(st.get("idea_brief"), dict) else {}
    clean = {k: (v if isinstance(v, str) else str(v) if _is_scalar(v) else "") for k, v in b.items() if k in ("title", "one_liner")}
    for k in _BRIEF_LISTS:
        v = b.get(k)
        v = [v] if isinstance(v, str) else v if isinstance(v, list) else []
        clean[k] = [x if isinstance(x, str) else str(x) for x in v if isinstance(x, (str, int, float)) and not isinstance(x, bool)]
    acs = b.get("acceptance_criteria") if isinstance(b.get("acceptance_criteria"), list) else []
    clean["acceptance_criteria"] = [a for a in acs if isinstance(a, dict)]
    idea = st.get("idea")
    out = dict(st, idea=idea if isinstance(idea, str) else "", idea_brief={**b, **clean})
    if not isinstance(st.get("selected_mvp"), list):
        out["selected_mvp"] = []
    return out
