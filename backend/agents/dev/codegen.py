"""DesignSpec -> React source files (deterministic). Component vocabulary is documented in README.md.

Every rendered component is wrapped with data-testid="<page-slug>-<type>-<n>" so #1 acceptance can
target elements stably.
"""
from __future__ import annotations
import json, re

KEYWORDS = [  # (substring in a string-form component name, normalized type)
    (("導覽", "navbar", "nav", "選單"), "navbar"),
    (("hero", "橫幅", "主視覺", "banner"), "hero"),
    (("搜尋", "search"), "search"),
    (("篩選", "filter", "分類"), "filter"),
    (("表單", "form", "輸入"), "form"),
    (("詳情", "detail"), "detail"),
    (("卡片", "grid", "書籍列表", "商品列表", "card"), "card_grid"),
    (("列表", "list", "清單", "紀錄"), "list"),
]


def slugify(s: str, i: int) -> str:
    ascii_ = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return ascii_ or f"page{i}"


def js(v) -> str:
    """JS literal (JSON is valid JS)."""
    return json.dumps(v, ensure_ascii=False)


def at(v) -> str:
    """JSX attribute value: strings as literals; None -> {undefined}; numbers/bools/objects -> {json}
    (a bare number/null after '=' is invalid JSX)."""
    if v is None:
        return "{undefined}"
    return js(v) if isinstance(v, str) else "{" + js(v) + "}"


def normalize_component(c, spec: dict, warnings: list[str], gaps: list | None = None, page: str = "") -> dict:
    """Map a spec component onto the vocabulary. Anything outside it becomes a text placeholder and, when `gaps`
    is given, a structured vocabulary-gap record (phase 0 of the 'custom component' idea: collect evidence)."""
    def gap(kind: str, name: str, desc: str = "", ids=None):
        warnings.append(f"[詞彙表缺口] 頁面「{page}」{kind}「{name}」超出詞彙表，暫以文字占位呈現" + (f"：{desc[:80]}" if desc else ""))
        if gaps is not None:
            gaps.append({"page": page, "kind": kind, "name": name, "description": desc, "acceptance_ids": list(ids or [])})

    if isinstance(c, dict):
        t = c.get("type")
        if t == "custom":
            name = str(c.get("name") or "未命名")
            desc = str(c.get("description") or "")
            gap("自訂元件", name, desc, c.get("acceptance_ids"))
            return {"type": "custom", "name": name, "description": desc}
        if t in {"navbar", "hero", "search", "filter", "card_grid", "list", "detail", "form", "text", "section_title", "button", "cart", "voice_input", "photo_capture",
                 "export_download", "copy_button", "ai_result", "tag_editor", "action_button", "reminder", "chat_home", "threshold_alert", "kpi", "chart", "ai_lookup"}:
            if t in ("card_grid", "list") and isinstance(c.get("tone"), dict):
                good = {k: v for k, v in (c["tone"].get("map") or {}).items() if v in TONES}
                bad = sorted({str(v) for v in (c["tone"].get("map") or {}).values() if v not in TONES})
                if bad:
                    warnings.append(f"tone 只收主題語意色 {sorted(TONES)}，已忽略：{bad}")
                c = {**c, "tone": {**c["tone"], "map": good}}
            return c
        gap("未知元件類型", str(t), str(c.get("description") or c.get("name") or ""))
        return {"type": "custom", "name": str(c.get("name") or t), "description": str(c.get("description") or "")}
    s_ = str(c)
    low = s_.lower()
    for keys, t in KEYWORDS:
        if any(k in low for k in keys):
            warnings.append(f"元件「{s_}」依關鍵字對應為 {t}（規格未指定參數）")
            return {"type": t}
    gap("字串元件", s_)
    return {"type": "custom", "name": s_, "description": ""}


def navbar_bar(c: dict) -> dict | None:
    """Per-page navbar extras from a navbar component: {title?, back?:{label,to?}}. back: true | "標籤" | {label,to}
    (flat back_label/back_to also accepted). None when the component asks for neither."""
    bar: dict = {}
    if isinstance(c.get("title"), str) and c["title"].strip():
        bar["title"] = c["title"].strip()
    b = c.get("back")
    if b or c.get("back_label") or c.get("back_to"):
        b = b if isinstance(b, dict) else {"label": b} if isinstance(b, str) else {}
        back = {"label": str(b.get("label") or c.get("back_label") or "返回")}
        to = b.get("to") or c.get("back_to")
        if to:
            back["to"] = str(to)
        bar["back"] = back
    return bar or None


def _first_collection(spec: dict) -> str | None:
    dm = spec.get("data_model") or {}
    return next(iter(dm), None)


def _distinct(rows, field) -> list[str]:
    """Distinct display values of a field for filter options. Array fields (tags) are flattened; every value is stringified,
    so lists/dicts/numbers/None in the data can never crash codegen."""
    seen: dict[str, None] = {}
    for r in rows:
        if not isinstance(r, dict) or field not in r:
            continue
        v = r[field]
        for x in (v if isinstance(v, (list, tuple, set)) else [v]):
            if x is None or isinstance(x, (dict, list)):
                continue
            s = str(x).strip()
            if s:
                seen.setdefault(s, None)
    return sorted(seen)


def _collection_with(spec: dict, field: str) -> str | None:
    """The first collection whose rows have `field` (a filter without `collection` still has to know what to list)."""
    for name, body in (spec.get("data_model") or {}).items():
        if any(isinstance(r, dict) and field in r for r in (body or {}).get("rows", [])):
            return name
    return None


def _meta(m) -> str:
    out = []
    for x in m or []:
        if not isinstance(x, dict):
            continue
        item = {"field": x.get("field") or "", "label": x.get("label", ""), "prefix": x.get("prefix", "")}
        for k in ("count_of", "compare"):               # derived values (see README 「衍生欄位」)
            if isinstance(x.get(k), dict):
                item[k] = x[k]
        if item["field"] or "count_of" in item or "compare" in item:
            out.append(item)
    return js(out)


def _field_info(spec: dict) -> dict:
    """field name -> {label, unit} from every form field in the spec (a number on a card needs a name and a unit to mean anything)."""
    info: dict[str, dict] = {}
    for p in spec.get("pages") or []:
        for x in p.get("components") or []:
            if isinstance(x, dict) and x.get("type") == "form":
                for f in x.get("fields") or []:
                    if isinstance(f, dict) and f.get("name"):
                        d = info.setdefault(str(f["name"]), {})
                        if f.get("label"):
                            d.setdefault("label", str(f["label"]))
                        if f.get("unit"):
                            d.setdefault("unit", str(f["unit"]))
    return {k: v for k, v in info.items() if v}


def _chat_form(c: dict, spec: dict, page: dict | None) -> tuple[dict | None, str | None, bool]:
    """The form a chat_home / voice_input feeds: (form component, route of its page, True when it is on this very page)."""
    def forms(p):
        return [x for x in (p or {}).get("components") or [] if isinstance(x, dict) and x.get("type") == "form"]
    pages = spec.get("pages") or []
    if forms(page):
        return forms(page)[0], None, True
    want = c.get("form_route")
    cand = [p for p in pages if want and p.get("route") == want and forms(p)]
    cand = cand or [p for p in pages if c.get("collection") and any(f.get("collection") == c["collection"] for f in forms(p))]
    cand = cand or [p for p in pages if forms(p)]
    if cand:
        return forms(cand[0])[0], cand[0].get("route") or want, False
    return None, None, False


_AUTO_GREETING = ("你好！直接說或打字，講完就會幫你記下來。", "你好！直接講，講完就會幫你記起來。")


def _chat_save(c: dict, spec: dict, page: dict | None) -> dict | None:
    """Voice auto-save target: the collection and field list of the form the sentence feeds (None = nothing to save into / switched off)."""
    if c.get("auto_save") is False:
        return None
    form, _, _ = _chat_form(c, spec, page)
    if not form or form.get("ref_collection"):                       # a form about ANOTHER record (needs ?ref=) cannot be filled by one sentence
        return None
    flds = [{"name": f["name"], "label": f.get("label") or f["name"], "type": f.get("type") or "text", **({"required": True} if f.get("required") else {})}
            for f in form.get("fields") or [] if isinstance(f, dict) and f.get("name") and f.get("type") != "state"]
    col = form.get("collection") or c.get("collection") or _first_collection(spec)
    if not flds or not col:
        return None
    return {"collection": col, "fields": flds, "derive": form.get("derive") or {}, **({"defaultStatus": form["default_status"]} if form.get("default_status") else {})}


def _chat_fields(c: dict, spec: dict, page: dict | None) -> tuple[list[dict], str | None]:
    """chat_home slot definitions + the route of the form page when the form is NOT on this page.
    Base = the fields of the form it feeds (same page, else form_route, else the form of `collection`, else any form);
    spec fields (keyed by id|name) add/override keywords, unit, values, ...; text fields learn `values` from the demo rows."""
    form, route, here = _chat_form(c, spec, page)
    base = {}
    for f in (form or {}).get("fields") or []:
        if isinstance(f, dict) and f.get("name"):
            base[f["name"]] = {"id": f["name"], "label": f.get("label") or f["name"], "type": f.get("type") or "text",
                               **({"derive": f["derive"]} if isinstance(f.get("derive"), dict) else {}),
                               **({"options": [str(o) for o in f["options"]]} if f.get("options") else {}), **({"required": True} if f.get("required") else {})}
    for f in c.get("fields") or []:
        if not isinstance(f, dict):
            continue
        key = f.get("id") or f.get("name")
        if not key:
            continue
        d = base.setdefault(str(key), {"id": str(key), "label": f.get("label") or str(key), "type": f.get("type") or "text"})
        for k in ("label", "label_nan", "type", "unit", "required", "options", "values", "keywords", "item_keywords", "takes_rest", "derive", "default", "hint"):
            if f.get(k) not in (None, "", []):
                d[k] = f[k]
        if isinstance(f.get("synonyms"), dict):
            d["keywords"] = f["synonyms"]
        elif isinstance(f.get("synonyms"), list):
            d["synonyms"] = [str(x) for x in f["synonyms"]]
    col = (form or {}).get("collection") or c.get("collection") or _first_collection(spec)
    rows = ((spec.get("data_model") or {}).get(col) or {}).get("rows", []) if col else []
    for d in base.values():
        if d.get("type") in (None, "text", "textarea") and not d.get("values"):
            vals = [v for v in _distinct(rows, d["id"]) if 1 < len(v) <= 12][:20]
            if vals:
                d["values"] = vals
    return list(base.values()), (None if here else route or c.get("form_route"))


def render_component(c: dict, spec: dict, copy: dict, key: str, ctx: dict) -> str:
    t = c["type"]
    col = c.get("collection") or _first_collection(spec) or "items"
    empty = js(copy.get("empty")) if copy.get("empty") else "undefined"
    if t == "navbar":
        return f'<Navbar brand={{BRAND}} links={{NAV}} />'
    if t == "hero":
        cta = js(c["cta"]) if c.get("cta") else "undefined"
        cta2 = js(c["secondary_cta"]) if c.get("secondary_cta") else "undefined"
        return (f'<Hero title={js(c.get("title", spec.get("app_name", "")))} subtitle={js(c.get("subtitle", ""))} '
                f'cta={{{cta}}} secondaryCta={{{cta2}}} variant={at(c.get("variant"))} />')
    if t == "custom":
        return f'<CustomPlaceholder name={js(c.get("name", ""))} description={js(c.get("description", ""))} />'
    if t == "stat_cards":
        return (f'<StatCards collection={js(c["collection"])} labels={{{js(c.get("labels") or {})}}} categoryFields={{{js(c.get("category_fields") or [])}}} title={at(c.get("title"))} />')
    if t == "chat_home":
        flds, froute = _chat_fields(c, spec, ctx.get("page"))
        save = _chat_save(c, spec, ctx.get("page"))
        greet, greet_nan = c.get("greeting") or "今天想做什麼？", c.get("greeting_nan")
        if save:                                                      # speech saves the record itself: never tell people to press a manual button / fill by hand
            if "手動" in greet or "手动" in greet:
                greet, greet_nan = _AUTO_GREETING
            elif greet_nan and ("手動" in greet_nan or "欲手動" in greet_nan):
                greet_nan = _AUTO_GREETING[1]
        def bi(v):
            return js(v) if isinstance(v, (dict, str)) else "undefined"
        return (f'<ChatHome greeting={js(greet)} greetingNan={at(greet_nan)} save={{{js(save) if save else "undefined"}}} placeholder={js(c.get("placeholder") or "說說看，或直接打字…")} '
                f'samples={{{js([str(x) for x in c.get("samples") or []])}}} samplesNan={{{js([str(x) for x in c.get("samples_nan") or []])}}} fields={{{js(flds)}}} '
                f'formRoute={at(froute)} confirm={{{bi(c.get("confirm"))}}} missing={{{bi(c.get("missing"))}}} voice={{{js(c.get("voice") is not False)}}} '
                f'speak={{{js(c.get("speak") is not False)}}} sampleText={at(c.get("sample_text"))} full={{{js(c["full"]) if isinstance(c.get("full"), bool) else "undefined"}}} />')
    if t == "voice_input":
        page = ctx.get("page") or {}
        has_form = any(isinstance(x, dict) and x.get("type") == "form" for x in page.get("components") or [])
        vflds = _chat_fields({"fields": c.get("fields") or []}, spec, page)[0] if has_form else []        # a form on this page: the whole sentence fills every field it names
        return (f'<VoiceInput fields={{{js(vflds)}}} save={{{js(_chat_save({"fields": c.get("fields") or [], "auto_save": c.get("auto_save"), "collection": c.get("collection")}, spec, page)) if has_form and c.get("fields") else "undefined"}}} confirm={{{js(c.get("confirm")) if isinstance(c.get("confirm"), (dict, str)) else "undefined"}}} missing={{{js(c.get("missing")) if isinstance(c.get("missing"), (dict, str)) else "undefined"}}} '
                f'target={js(c.get("target", ""))} sampleText={js(c.get("sample_text", ""))} '
                f'label={js(c.get("label") or "按住說話")} lang={js(c.get("lang", "zh-TW"))} '
                f'retryLabel={at(c.get("retry_label"))} retryStatus={at(c.get("retry_status"))} successText={at(c.get("success_text"))} />')
    if t == "photo_capture":
        fills = c.get("fills") if isinstance(c.get("fills"), dict) else {}
        return (f'<PhotoCapture label={js(c.get("label") or "拍照辨識")} fills={{{js(fills)}}} successTo={at(c.get("success_to"))} '
                f'successText={at(c.get("success_text"))} fileLabel={js(c.get("file_label") or "從相簿或檔案選擇照片")} '
                f'shutterLabel={js(c.get("shutter_label") or "拍下照片")} retakeLabel={js(c.get("retake_label") or "重拍")} />')
    if t == "export_download":
        return (f'<ExportDownload collection={js(col)} fields={{{js(c.get("fields") or [])}}} format={js(c.get("format") or "md")} '
                f'filename={at(c.get("filename"))} label={js(c.get("label") or "匯出")} title={at(c.get("title"))} successText={at(c.get("success_text"))} />')
    if t == "action_button":
        cr = c.get("create") if isinstance(c.get("create"), dict) else {}
        return (f'<ActionButton label={js(c.get("label") or "送出")} collection={at(cr.get("collection"))} values={{{js(cr.get("values") or {})}}} '
                f'successText={js(c.get("success_text") or "已完成")} successTo={at(c.get("success_to"))} variant={js(c.get("variant") or "primary")} />')
    if t == "reminder":
        def obj(k, empty):
            return js(c.get(k) if isinstance(c.get(k), dict) else empty)
        return (f'<Reminder collection={js(c.get("collection") or "")} titleField={js(c.get("title_field") or "title")} timeField={js(c.get("time_field") or "time")} '
                f'when={{{obj("when", None)}}} testLabel={js(c.get("test_label") or "測試提醒")} question={at(c.get("question"))} questionNan={at(c.get("question_nan"))} '
                f'confirm={{{obj("confirm", {})}}} snooze={{{obj("snooze", {})}}} log={{{obj("log", None)}}} />')
    if t == "copy_button":
        return (f'<CopyButton label={js(c.get("label") or "複製")} text={at(c.get("text"))} collection={at(c.get("collection"))} field={at(c.get("field"))} '
                f'target={at(c.get("target"))} successText={js(c.get("success_text") or "已複製")} failText={js(c.get("fail_text") or "無法自動複製，請手動選取下方內容")} />')
    if t == "ai_result":
        return (f'<AiResult label={js(c.get("label") or "輸入內容")} placeholder={js(c.get("placeholder") or "")} buttonLabel={js(c.get("button_label") or "產生 AI 回覆")} '
                f'samples={{{js(c.get("samples") or [])}}} replies={{{js(c.get("replies") or [])}}} defaultReply={js(c.get("default_reply") or "（示範回覆）")} defaultReplyNan={at(c.get("default_reply_nan"))} '
                f'saveTo={at(c.get("save_to"))} saveLabel={js(c.get("save_label") or "存起來")} saveFields={{{js(c.get("save_fields") or {"input": "input", "output": "result"})}}} initial={js(c.get("initial") or "")} '
                f'voice={{{js(c.get("voice") or None)}}} speak={{{js(c.get("speak") or None)}}} chat={{{js(bool(c.get("chat")))}}} mode={at(c.get("mode"))} '
                f'initialNote={at(c.get("initial_note"))} initialNoteNan={at(c.get("initial_note_nan"))} searchNotice={{{js(c.get("search_notice") is True)}}} />')
    if t == "tag_editor":
        return (f'<TagEditor collection={js(col)} titleField={js(c.get("title_field", "title"))} tagsField={js(c.get("tags_field", "tags"))} '
                f'subtitleField={at(c.get("subtitle_field"))} filter={{{js(c.get("filter", True) is not False)}}} addLabel={js(c.get("add_label") or "新增標籤")} emptyText={{{empty}}} />')
    if t == "button":
        return f'<LinkButton label={js(c.get("label", "前往"))} to={js(c.get("to", "/"))} variant={js(c.get("variant", "primary"))} />'
    if t == "search":
        return f'<SearchBar placeholder={js(c.get("placeholder", "搜尋…"))} buttonLabel={at(c.get("button_label"))} />'
    if t == "filter":
        field = c.get("field", "category")
        fcol = c.get("collection") or _collection_with(spec, field) or col
        rows = (spec.get("data_model", {}).get(fcol) or {}).get("rows", [])
        opts = [str(o) for o in (c.get("options") or [])] or _distinct(rows, field)
        return f'<FilterBar field={js(field)} label={js(c.get("label", ""))} options={{{js(opts)}}} collection={js(fcol)} applyLabel={at(c.get("apply_label"))} />'
    if t in ("card_grid", "list"):
        comp = "CardGrid" if t == "card_grid" else "ListView"
        props = (f'collection={js(col)} titleField={js(c.get("title_field", "title"))} '
                 f'subtitleField={at(c.get("subtitle_field"))} metaFields={{{_meta(c.get("meta"))}}} info={{{js(_field_info(spec))}}} '
                 f'to={at(c.get("to"))} emptyText={{{empty}}} rowActions={{{js(c.get("row_actions") or [])}}} variant={at(c.get("variant"))}')
        if t == "card_grid":
            props += f' badgeField={at(c.get("badge_field"))} imageField={at(c.get("image_field"))}'
        for k in ("tone", "icon"):
            if isinstance(c.get(k), dict) and c[k].get("field"):
                props += f' {k}={{{js(c[k])}}}'
        if isinstance(c.get("limit"), int) and not isinstance(c.get("limit"), bool) and c["limit"] > 0:
            props += f' limit={{{c["limit"]}}}'
        for k, jk in (("date_field", "dateField"), ("place_field", "placeField"), ("avatar_field", "avatarField"), ("body_field", "bodyField"), ("time_field", "timeField")):
            if c.get(k) and (t == "card_grid" or k in ("date_field", "place_field")):
                props += f' {jk}={js(str(c[k]))}'
        out = f'<{comp} {props} />'
        if c.get("section"):
            out = f'<Section title={js(c["section"])}>{out}</Section>'
        return out
    if t == "ai_lookup":
        plan = next((p for p in spec.get("lookup_plan") or [] if isinstance(p, dict) and p.get("id") == c.get("plan_id")), None) or {}
        topics = [{"key": str(x["key"]), "label": str(x.get("label") or x["key"])} for x in plan.get("topics") or [] if isinstance(x, dict) and x.get("key")]
        page = ctx.get("page") or {}
        forms = [x for x in page.get("components") or [] if isinstance(x, dict) and x.get("type") == "form"]
        flds = [f for f in (forms[0].get("fields") if forms else []) or [] if isinstance(f, dict) and f.get("name")]
        topic_keys = {x["key"] for x in topics}
        pick = c.get("name_field") or plan.get("subject_field") or next((f["name"] for f in flds if f.get("required") and f.get("type", "text") in ("text", None) and f["name"] not in topic_keys), None) \
            or next((f["name"] for f in flds if f.get("type", "text") in ("text", None) and f["name"] not in topic_keys), None) or (flds[0]["name"] if flds else "name")
        label = next((f.get("label") for f in flds if f["name"] == pick), None) or "名稱"
        return (f'<AiLookup data={{LOOKUP}} planId={js(str(c.get("plan_id") or ""))} topics={{{js(topics)}}} nameField={js(pick)} nameLabel={js(label)} label={js(c.get("label") or "AI 查詢")} />')
    if t == "kpi":
        items = [x for x in (c.get("items") or []) if isinstance(x, dict) and x.get("label")]
        return f'<Kpi items={{{js(items)}}} title={at(c.get("title"))} demoLabel={at(c.get("demo_label") if isinstance(c.get("demo_label"), str) and c.get("demo_label").strip() else None)} />'
    if t == "chart":
        a = {k: c[k] for k in ("kind", "title", "collection", "group_by", "agg", "field", "where", "by", "plus", "minus") if c.get(k) not in (None, "")}
        if isinstance(c.get("demo_label"), str) and c["demo_label"].strip():
            a["demoLabel"] = c["demo_label"].strip()
        a.setdefault("collection", col)
        return "<Chart " + " ".join(f"{k}={{{js(v)}}}" for k, v in a.items()) + " />"
    if t == "threshold_alert":
        lim = c.get("limit")
        lim_js = js(lim) if isinstance(lim, (int, float, dict)) and not isinstance(lim, bool) else "undefined"
        return (f'<ThresholdAlert label={js(c.get("label") or "合計")} title={at(c.get("title"))} collection={js(col)} sum={js(c.get("sum") or "amount")} where={{{js(c.get("where") or {})}}} '
                f'limit={{{lim_js}}} overText={js(c.get("over_text") or "已超過 {over}")} underText={js(c.get("under_text") or "還剩 {left}")} '
                f'toneOver={js(c.get("tone_over") or "danger")} toneUnder={js(c.get("tone_under") or "success")} />')
    if t == "detail":
        return (f'<Detail collection={js(col)} titleField={js(c.get("title_field", "title"))} '
                f'fields={{{js(c.get("fields", []))}}} actions={{{js(c.get("actions", []))}}} '
                f'recordId={at(c.get("record_id"))} imageField={at(c.get("image_field"))} '
                f'options={{{js(c.get("options") or [])}}} quantity={{{js(bool(c.get("quantity")))}}} />')
    if t == "cart":
        return (f'<Cart collection={js(c.get("collection", "cart"))} pickup={{{js(c.get("pickup")) if c.get("pickup") else "undefined"}}} '
                f'checkout={{{js(c.get("checkout") or {})}}} emptyText={{{empty}}} />')
    if t == "form":
        return (f'<FormView collection={js(col)} fields={{{js(c.get("fields", []))}}} submitLabel={js(c.get("submit_label", "送出"))} '
                f'successMessage={js(c.get("success_message", "已送出"))} successTo={at(c.get("success_to"))} defaultStatus={at(c.get("default_status"))} '
                f'refCollection={at(c.get("ref_collection"))} refLabel={at(c.get("ref_label"))} derive={{{js(c.get("derive") or {})}}} variant={at(c.get("variant"))} />')
    return f'<Text text={js(c.get("text", ""))} />'


def _stat_cards(comps: list[dict], spec: dict, i: int) -> dict | None:
    """archetype dashboard + first page: the summary-number row for the first collection a card_grid/list on this page shows (None otherwise)."""
    if i != 0 or (spec.get("layout") or {}).get("archetype") != "dashboard":
        return None
    if any(x["type"] in ("kpi", "chart") for x in comps):                # the spec already has its own numbers and charts
        return None
    shown = [x for x in comps if x["type"] in ("card_grid", "list")]
    col = next((x.get("collection") for x in shown if x.get("collection")), None) or (_first_collection(spec) if shown else None)
    if not col or not (spec.get("data_model") or {}).get(col):
        return None
    labels: dict[str, str] = {}
    for x in shown:
        for m in x.get("meta") or []:
            if isinstance(m, dict) and m.get("field") and m.get("label"):
                labels.setdefault(m["field"], m["label"])
    for p in spec.get("pages") or []:                                # Chinese names for fields: forms (name -> label) and filters (field -> label)
        for x in p.get("components") or []:
            if isinstance(x, dict) and x.get("type") == "form":
                for f in x.get("fields") or []:
                    if isinstance(f, dict) and f.get("name") and f.get("label"):
                        labels.setdefault(f["name"], f["label"])
            if isinstance(x, dict) and x.get("type") == "filter" and x.get("field") and x.get("label"):
                labels.setdefault(x["field"], x["label"])
    cats = [x[k] for x in shown for k in ("badge_field",) if x.get(k)] + [x["field"] for x in comps if x["type"] == "filter" and x.get("field")]
    return {"type": "stat_cards", "collection": col, "labels": labels, "category_fields": cats}


_SHOWS = {"list", "card_grid", "chart", "kpi", "threshold_alert", "tag_editor"}


def records_pages(pages: list[dict]) -> list[dict]:
    """Pages that SHOW a collection (list / card_grid / chart / kpi ...), for 「看我的紀錄」 after an own-data answer: [{route, name, collection, words}].
    words = the collection name and the field labels shown there; the question is matched against them (first hit wins, else the first page)."""
    out, seen = [], set()
    for i, p in enumerate(pages):
        route = p.get("route") or ("/" if i == 0 else "")
        if not route or ":" in route:
            continue
        for c in p.get("components") or []:
            if not isinstance(c, dict) or c.get("type") not in _SHOWS or not c.get("collection") or (route, c["collection"]) in seen:
                continue
            seen.add((route, c["collection"]))
            words = [str(c["collection"])]
            for k in ("meta", "fields", "columns"):
                words += [str(x.get("label")) for x in (c.get(k) or []) if isinstance(x, dict) and x.get("label")]
            for k in ("label", "title"):
                if c.get(k):
                    words.append(str(c[k]))
            out.append({"route": route, "name": str(p.get("name") or "")[:20], "collection": str(c["collection"]), "words": [w for w in dict.fromkeys(words) if len(w) >= 2]})
    return out


def search_page(pages: list[dict]) -> str:
    """Name of the first page that has an ai_result with search_notice true (the box allowed to search the web); '' when none."""
    for p in pages:
        if any(isinstance(c, dict) and c.get("type") == "ai_result" and c.get("search_notice") is True for c in p.get("components") or []):
            return str(p.get("name") or "")[:20]
    return ""


def gen_page(i: int, page: dict, spec: dict, warnings: list[str], gaps: list | None = None) -> tuple[str, str, str]:
    """Return (component_name, filename, source)."""
    name = f"Page{i}"
    slug = slugify(page.get("route", "").strip("/").replace(":id", "") or "home", i)
    comps = [normalize_component(c, spec, warnings, gaps, page.get("name", "")) for c in page.get("components", [])]
    stats = _stat_cards(comps, spec, i)
    if stats:                                                    # dashboard home: a row of summary numbers computed from the demo data
        at_ = next((n + 1 for n, x in enumerate(comps) if x["type"] == "hero"), next((n + 1 for n, x in enumerate(comps) if x["type"] == "navbar"), 0))
        comps.insert(at_, stats)
    vis = [x for x in comps if x["type"] == "voice_input"]
    if len(vis) > 1 and not any(x["type"] == "chat_home" for x in comps):                # one microphone per page: several become one that fills many fields from one sentence
        first = vis[0]
        samples = [str(x.get("sample_text")).strip() for x in vis if str(x.get("sample_text") or "").strip()]
        first["sample_text"] = " ".join(dict.fromkeys(samples))
        if len({x.get("label") for x in vis}) > 1:
            first["label"] = "按住說話，一句話填多格"
        comps = [x for x in comps if x["type"] != "voice_input" or x is first]
        warnings.append(f"頁面「{page.get('name', '')}」有 {len(vis)} 個 voice_input，已合併成一個（同頁只放一支麥克風；一句話會填進表單的多個欄位）")
    body = []
    has_chat = any(x["type"] == "chat_home" for x in comps)
    arch = normalize_layout(spec, [])["archetype"] if spec.get("layout") else "catalog"
    views = [x for x in comps if x["type"] in ("card_grid", "list")]
    forms = [x for x in comps if x["type"] == "form"]
    explicit = any(x.get("placement") or x.get("lead") for x in comps)          # the spec already placed things: do not reorder
    if arch in ("feed", "calendar") and views and forms and not has_chat and not explicit:
        # feed / calendar homes are rebuilt, not just recoloured: the collection leads (posts / month grid) and the form folds into one button
        lab = "發一則…" if arch == "feed" else "＋ 新增"
        head = [x for x in comps if x["type"] in ("navbar", "hero")]
        composer = [{**x, "_composer": x.get("composer_label") or lab} for x in forms[:1]]
        rest = [x for x in comps if x not in head and x not in views and x not in forms[:1]]
        comps = head + composer + views + rest
    for n, c in enumerate(comps):
        if c["type"] == "navbar":
            continue                      # navbar rendered once in App shell
        if c["type"] == "voice_input" and has_chat:
            warnings.append(f"頁面「{page.get('name', '')}」已有 chat_home（內建麥克風），略過獨立的 voice_input，避免首頁出現兩個語音入口")
            continue
        jsx = render_component(c, spec, page.get("copy") or {}, f"{slug}-{n}", {"page": page})
        if c.get("_composer"):
            jsx = f'<Composer label={js(c["_composer"])}>{jsx}</Composer>'
        if c.get("placement") == "drawer":
            jsx = f'<Drawer label={js(c.get("drawer_label") or "＋ 新增")}>{jsx}</Drawer>'
        elif c.get("placement") not in (None, ""):
            warnings.append(f"placement 只收 drawer，收到 {c.get('placement')!r}，已略過")
        lead = ""
        if c.get("lead") is True:                                   # the skeleton's main component: placed first by #2, drawn without a card frame (data views keep their own cards)
            lead = ' data-lead="true"' + (' className="poc-lead"' if c["type"] in ("chat_home", "form", "hero", "ai_result", "voice_input") else "")
        body.append(f'      <div data-testid="{slug}-{c["type"]}-{n}" data-component="{c["type"]}"{lead}>{jsx}</div>')
    LOOKUP_IMPORT = "import LOOKUP from '../lookup_data.json'\n" if any(x["type"] == "ai_lookup" for x in comps) else ""
    src = f'''import React from 'react'
import ChatHome from '../../lib/chat.jsx'
{LOOKUP_IMPORT}import {{ StatCards }} from '../../lib/views.jsx'
import {{ Page, Hero, LinkButton, Cart, CustomPlaceholder, VoiceInput, PhotoCapture, ExportDownload, ActionButton, Reminder, CopyButton, AiResult, TagEditor, Text, SearchBar, FilterBar, CardGrid, ListView, Detail, FormView, Section, ThresholdAlert, Composer, Drawer, Kpi, Chart, AiLookup }} from '../../lib/ui.jsx'

export default function {name}() {{
  return (
    <Page bare={{{js(bool(comps and any(x["type"] == "chat_home" for x in comps[:2])))}}} title={js(page.get("name", name))} purpose={js(page.get("purpose", ""))} feature={js(page.get("maps_to_feature", ""))} copy={{{js(page.get("copy") or {})}}}>
{chr(10).join(body)}
    </Page>
  )
}}
'''
    return name, f"src/generated/pages/{name}.jsx", src


def gen_stub_page(i: int, page: dict) -> str:
    """Safe fallback page used when an LLM/codegen-produced page cannot build."""
    return f'''import React from 'react'
import {{ Page, Text }} from '../../lib/ui.jsx'
export default function Page{i}() {{
  return <Page title={js(page.get("name", f"Page{i}"))} purpose={js(page.get("purpose", ""))}><Text text="此頁面自動產生失敗，已用占位頁取代。" /></Page>
}}
'''


ROW_ACTION_KINDS = {"set_field", "navigate", "delete", "adjust"}


def _lint(spec: dict, dm: dict, warnings: list[str]) -> None:
    """Warn (never fail) about spec content the POC cannot honour; shows up in known_limitations."""
    for col, body in dm.items():
        for r in (body or {}).get("rows", []):
            for k, v in r.items():
                if isinstance(v, str) and re.match(r"https?://", v):
                    warnings.append(f"data_model.{col}.{k} 含外部網址，POC 禁止連外（CSP），圖片會以占位呈現")
                    break
            else:
                continue
            break
    for p in spec.get("pages") or []:
        for c in p.get("components") or []:
            if not isinstance(c, dict):
                continue
            for a in c.get("row_actions") or []:
                if a.get("kind") not in ROW_ACTION_KINDS:
                    warnings.append(f"頁面「{p.get('name')}」row_actions 的 kind={a.get('kind')!r} 不支援（可用 {sorted(ROW_ACTION_KINDS)}）")
            if c.get("type") == "filter" and not c.get("options"):
                f = c.get("field", "category")
                if not _distinct([r for b in dm.values() for r in (b or {}).get("rows", [])], f):
                    warnings.append(f"頁面「{p.get('name')}」篩選欄位「{f}」在 data_model 任何集合的資料裡都找不到值，篩選選項是空的、不會有作用")
            for a in c.get("actions") or []:
                if a.get("kind") == "add_to_cart" and not (c.get("options") or c.get("quantity")):
                    warnings.append(f"頁面「{p.get('name')}」add_to_cart 沒有 options／quantity，數量固定為 1、無選項")


def generate(spec: dict) -> tuple[dict[str, str], list[str], list[str]]:
    """Return ({relative_path: source}, features_implemented, warnings).  (stable 3-tuple; see generate_full)"""
    return generate_full(spec)[:3]


PERSONALITY = {
    # keyword tokens (chosen_style.tokens) that change the SHAPE of the page, not just its colours -> extra rules in theme.css
    "card_style": {
        "outline": "",
        "flat": ".poc-card{border-color:transparent !important;background:color-mix(in srgb,var(--c-primary) 6%,var(--c-surface)) !important;box-shadow:none !important}",
        "raised": ".poc-card{border-color:transparent !important;box-shadow:0 6px 18px -6px rgba(15,23,42,.28),0 2px 4px rgba(15,23,42,.08) !important}",
        "bold": ".poc-card{border:2px solid var(--c-ink) !important;box-shadow:4px 4px 0 var(--c-ink) !important}",
    },
    "density": {
        "cozy": "",
        "comfortable": "",          # UIUX's word for the default
        "compact": ".poc-card{padding:.625rem !important}main.px-4{padding-top:1rem !important}.arch-body.space-y-6>*+*{margin-top:.875rem !important}.poc-btn{padding:.3rem .8rem !important}",
        "roomy": ".poc-card{padding:1.5rem !important}main.px-4{padding-top:2.5rem !important}.arch-body.space-y-6>*+*{margin-top:2.25rem !important}.poc-btn{padding:.7rem 1.4rem !important}",
    },
    "header": {
        "bar": "",
        "solid": "nav[data-testid=navbar]:not([data-nav=sidebar]){background:var(--c-primary) !important;color:var(--c-primary-fg);border-color:transparent !important}nav[data-testid=navbar]:not([data-nav=sidebar]) a,nav[data-testid=navbar]:not([data-nav=sidebar]) a.text-primary,nav[data-testid=navbar]:not([data-nav=sidebar]) a.text-muted{color:var(--c-primary-fg) !important}nav[data-testid=navbar]:not([data-nav=sidebar]) a.font-semibold{text-decoration:underline;text-underline-offset:6px}nav[data-testid=navbar]:not([data-nav=sidebar]) button{color:var(--c-ink)}nav[data-testid=navbar]:not([data-nav=sidebar]) button[aria-pressed=true]{background:var(--c-primary-fg) !important;color:var(--c-primary) !important;border-color:var(--c-primary-fg) !important}",
        "glass": "nav[data-testid=navbar]:not([data-nav=sidebar]){background:color-mix(in srgb,var(--c-surface) 70%,transparent) !important;backdrop-filter:blur(12px)}",
        "minimal": "nav[data-testid=navbar]:not([data-nav=sidebar]){border-color:transparent !important;background:var(--c-bg) !important}",
        "centered": "nav[data-testid=navbar]:not([data-nav=sidebar]){border-color:transparent !important;background:var(--c-bg) !important;position:static !important}nav[data-testid=navbar]:not([data-nav=sidebar])>div:first-child{flex-wrap:wrap;justify-content:center;height:auto !important;padding-top:.9rem;padding-bottom:.6rem;row-gap:.25rem;position:relative}nav[data-testid=navbar]:not([data-nav=sidebar])>div:first-child>a:first-of-type{flex-basis:100%;text-align:center;font-size:1.5rem;line-height:1.3;font-family:var(--c-font-heading,inherit)}nav[data-testid=navbar]:not([data-nav=sidebar]) [data-testid=lang-switch]{margin-left:0;flex-basis:100%;justify-content:center}",
    },
    "button_shape": {
        "rounded": "",
        "pill": ".poc-btn{border-radius:9999px !important}",
        "square": ".poc-btn{border-radius:2px !important}",
    },
}


STYLE_NOTE = "風格色票"


def _rgb(h):
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", str(h).strip())
    if not m:
        return None
    x = m.group(1)
    x = "".join(c * 2 for c in x) if len(x) == 3 else x
    return tuple(int(x[k:k + 2], 16) for k in (0, 2, 4))


def _lum(c):
    f = lambda v: (v / 255 / 12.92) if v / 255 <= 0.03928 else (((v / 255) + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def _ratio(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _legible(color, backs, target=4.5):
    """`color` moved the SMALLEST step toward black or white (whichever the backgrounds allow) that reads >= target on every background.
    None = already fine: a colour that passes is never touched."""
    ok = lambda c: all(_ratio(c, b) >= target for b in backs)
    if ok(color):
        return None
    light_bg = sum(_lum(b) for b in backs) / len(backs) > 0.3
    end = (0, 0, 0) if light_bg else (255, 255, 255)
    mix = lambda t: tuple(round(color[i] + (end[i] - color[i]) * t) for i in range(3))
    if not ok(end):
        return end
    lo, hi = 0.0, 1.0
    for _ in range(14):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if ok(mix(mid)) else (mid, hi)
    return mix(hi)


def contrast_css(tok: dict, warnings: list[str]) -> str:
    """Whatever palette the style brings, text must stay readable (WCAG AA 4.5). The tokens themselves are written to theme.css untouched
    (#1 acceptance compares them); only the TEXT uses are re-pointed to a derived variable when a token would fail: text-primary, text-muted,
    text-success, text-danger, and the text on a primary-coloured button."""
    bg, sf = _rgb(tok.get("bg", "")), _rgb(tok.get("surface", ""))
    backs = [b for b in (bg, sf) if b]
    out, fixed = [], []
    if backs:
        for key, cls in (("primary", "text-primary"), ("muted", "text-muted"), ("success", "text-success"), ("danger", "text-danger")):
            c = _rgb(tok.get(key, ""))
            n = _legible(c, backs) if c else None
            if n:
                out.append(f".{cls}{{color:rgb({n[0]},{n[1]},{n[2]}) !important}}")
                fixed.append(key)
    pr, fg = _rgb(tok.get("primary", "")), _rgb(tok.get("primary_fg", ""))
    if pr:
        best = max(((255, 255, 255), (0, 0, 0)), key=lambda c: _ratio(pr, c))
        if not fg or _ratio(pr, fg) < 4.5:
            out.append(f".text-primary-fg{{color:rgb({best[0]},{best[1]},{best[2]}) !important}}")
            fixed.append("primary_fg")
    if fixed:
        warnings.append(STYLE_NOTE + "的文字對比不足 4.5，已改用較深或較淺的文字色（theme.css 的 token 沒有改）：" + "、".join(fixed))
    return "/* contrast */ " + "".join(out) + "\n" if out else ""


def personality_css(tok: dict, warnings: list[str]) -> str:
    out = []
    for key, table in PERSONALITY.items():
        v = str(tok.get(key) or "").strip()
        if not v:
            continue
        if v not in table:
            warnings.append(f"token {key} 只收 {sorted(table)}，收到 {v!r}，已略過")
            continue
        if table[v]:
            out.append(f"/* {key}={v} */ {table[v]}")
    # personality implied by tokens UIUX already writes (when the keyword token is absent): a drop shadow means "no hairline border",
    # a near-square radius means thick ink outlines and square buttons, a very round radius means pill buttons
    rm = re.fullmatch(r"(\d+(?:\.\d+)?)px", str(tok.get("radius") or "").strip())
    radius = float(rm.group(1)) if rm else None
    has_shadow = bool(str(tok.get("shadow") or "").strip()) and str(tok.get("shadow")).strip().lower() != "none"
    if not str(tok.get("card_style") or "").strip():
        if radius is not None and radius <= 4:
            out.append("/* sharp */ .poc-card{border-width:2px !important;border-color:var(--c-ink) !important}")
        elif has_shadow:
            out.append("/* soft */ .poc-card{border-color:transparent !important}")
    if not str(tok.get("button_shape") or "").strip() and radius is not None:
        if radius <= 4:
            out.append(".poc-btn{border-radius:2px !important;text-transform:none}")
        elif radius >= 18:
            out.append(".poc-btn{border-radius:9999px !important}")
    sh = str(tok.get("shadow") or "").strip()                      # a CSS box-shadow value (UIUX): cards and panels use it
    if sh and not str(tok.get("card_style") or "").strip() and not re.search(r"[;{}<>\\]|url\(|@import", sh):
        out.append(".poc-card{box-shadow:var(--c-shadow)}")
    fh = str(tok.get("font_heading") or "").strip()
    if fh and not re.search(r"[;{}<>\\]|url\(|@import", fh):
        out.append("h1,h2,h3,[data-testid=navbar] a.font-bold{font-family:var(--c-font-heading)}")
    return ("\n".join(out) + "\n") if out else ""


TONES = {"success", "danger", "warning", "primary", "accent", "muted"}
ARCHETYPES = ("catalog", "chat_first", "dashboard", "feed", "wizard", "map_list", "calendar")
NAVS = ("top", "bottom_tabs", "sidebar", "none")
VARIANTS = {"card_grid": ("grid", "list", "compact", "feed", "map", "calendar"), "list": ("plain", "timeline", "compact", "calendar", "map"),
            "hero": ("banner", "split", "minimal"), "form": ("card", "stepped")}


def normalize_layout(spec: dict, warnings: list[str]) -> dict:
    """design_spec.layout -> {archetype, nav, variants}. Unknown values fall back to today's look (catalog/top/no variants) with a warning."""
    lay = spec.get("layout")
    if not isinstance(lay, dict):
        return {"archetype": "catalog", "nav": "top", "variants": {}}
    arch = lay.get("archetype") or "catalog"
    nav = lay.get("nav") or "top"
    if arch not in ARCHETYPES:
        warnings.append(f"layout.archetype={arch!r} 不支援（可用 {list(ARCHETYPES)}），已用 catalog")
        arch = "catalog"
    if nav not in NAVS:
        warnings.append(f"layout.nav={nav!r} 不支援（可用 {list(NAVS)}），已用 top")
        nav = "top"
    variants = {}
    for t, v in (lay.get("variants") or {}).items() if isinstance(lay.get("variants"), dict) else []:
        if v in VARIANTS.get(t, ()):
            variants[t] = v
        else:
            warnings.append(f"layout.variants.{t}={v!r} 不支援（{t} 可用 {list(VARIANTS.get(t, ()))}），已忽略")
    return {"archetype": arch, "nav": nav, "variants": variants}


def sanitize_lookup(data, warnings: list[str]) -> dict:
    """lookup_data as it goes into the POC. A topic only counts as found with text AND at least one http(s) source link AND a date: anything else
    is turned into found:false (never trusted from the model), and the drop is reported. No data at all becomes an honest `off` record."""
    if not isinstance(data, dict):
        return {"status": "off", "searched_at": "", "items": [], "not_found": [], "disclaimer": "", "note": "這次建置沒有提供查詢資料"}
    items, dropped = [], 0
    for it in data.get("items") or []:
        if not isinstance(it, dict) or not it.get("subject"):
            continue
        topics = {}
        for k, t in (it.get("topics") or {}).items():
            t = t if isinstance(t, dict) else {}
            src = [x for x in (t.get("sources") or []) if isinstance(x, dict) and re.match(r"https?://", str(x.get("url") or "")) and str(x.get("retrieved_at") or "").strip()]
            ok = bool(t.get("found")) and bool(str(t.get("text") or "").strip()) and bool(src)
            if t.get("found") and not ok:
                dropped += 1
            topics[str(k)] = {"found": ok, "text": str(t.get("text") or "") if ok else "", "sources": [{"url": str(x["url"]), "title": str(x.get("title") or ""), "retrieved_at": str(x["retrieved_at"])} for x in src] if ok else []}
        items.append({"plan_id": str(it.get("plan_id") or ""), "subject": str(it["subject"]), "aliases": [str(a) for a in it.get("aliases") or []], "topics": topics})
    if dropped:
        warnings.append(f"查詢資料有 {dropped} 筆缺少出處連結或日期，已視為「沒查到」，不會填進欄位")
    return {"status": str(data.get("status") or "off"), "searched_at": str(data.get("searched_at") or ""), "items": items,
            "not_found": [str(x) for x in data.get("not_found") or []], "disclaimer": str(data.get("disclaimer") or ""), "note": str(data.get("note") or "")}


def generate_full(spec: dict, lookup_data=None):
    """Like generate() plus a 4th item: vocabulary_gaps [{page, kind, name, description, acceptance_ids}]."""
    warnings: list[str] = []
    gaps: list[dict] = []
    pages = spec.get("pages") or []
    if not pages:
        raise ValueError("DesignSpec.pages is empty")
    files: dict[str, str] = {}
    if any(isinstance(c, dict) and c.get("type") == "ai_lookup" for p in pages for c in p.get("components") or []):
        lk = json.dumps(sanitize_lookup(lookup_data, warnings), ensure_ascii=False, indent=1)
        files["src/generated/lookup_data.json"] = lk                 # what the component reads (bundled: no network at run time)
        files["public/data/lookup_data.json"] = lk                   # the same data, visible as a file of the POC
    imports, routes, features, bars, lang_on = [], [], [], {}, False
    for i, p in enumerate(pages):
        cname, path, src = gen_page(i, p, spec, warnings, gaps)
        files[path] = src
        route = p.get("route") or ("/" if i == 0 else f"/{slugify(p.get('name', ''), i)}")
        for c in p.get("components") or []:
            if isinstance(c, dict) and c.get("type") == "navbar" and c.get("lang_switch"):
                lang_on = True
            if isinstance(c, dict) and c.get("type") == "navbar" and (bar := navbar_bar(c)):
                bars[route] = bar
        imports.append(f"import {cname} from './pages/{cname}.jsx'")
        routes.append(f'        <Route path={js(route)} element={{<{cname} />}} />')
        feat = (p.get("maps_to_feature") or "").strip()      # kept verbatim: names may themselves contain "／"
        if feat and feat not in features:
            features.append(feat)
    layout = normalize_layout(spec, warnings)
    nav = spec.get("nav") or [{"label": p["name"], "to": p.get("route") or "/"} for p in pages if ":" not in (p.get("route") or "")]
    files["src/generated/App.jsx"] = f'''import React from 'react'
import {{ Routes, Route, Navigate }} from 'react-router-dom'
import {{ Navbar, LangProvider }} from '../lib/ui.jsx'
import {{ LayoutProvider, Shell }} from '../lib/layout.jsx'
{chr(10).join(imports)}

export const BRAND = {js(spec.get("app_name", "POC"))}
export const NAV = {js(nav)}
export const BARS = {js(bars)}
export const LAYOUT = {js(layout)}   // design_spec.layout: archetype / nav / variants (see README 版面客製化)
export const RECORDS = {js(records_pages(pages))}   // pages that show a collection: where 「看我的紀錄」 goes
export const SEARCH_PAGE = {js(search_page(pages))}   // where the question box that may search the web is
export const LANG = {js(lang_on)}   // navbar lang_switch:true -> 國語／台語 gate + switch

export default function App() {{
  return (
    <LayoutProvider layout={{LAYOUT}} links={{NAV}} records={{RECORDS}} searchPage={{SEARCH_PAGE}}>
    <LangProvider enabled={{LANG}} brand={{BRAND}}>
      <Navbar brand={{BRAND}} links={{NAV}} bars={{BARS}} />
      <Shell>
      <Routes>
{chr(10).join(routes)}
        <Route path="*" element={{<Navigate to="/" replace />}} />
      </Routes>
      </Shell>
    </LangProvider>
    </LayoutProvider>
  )
}}
'''
    dm = spec.get("data_model") or {}
    _lint(spec, dm, warnings)
    mock = {k: v.get("rows", []) for k, v in dm.items()}
    if not mock:
        warnings.append("DesignSpec 沒有 data_model，mock 資料為空")
    files["src/generated/mock.json"] = json.dumps(mock, ensure_ascii=False, indent=2)
    tok = (spec.get("chosen_style") or {}).get("tokens") or {}
    # Variable naming is a contract with #1 acceptance (V3 compares theme.css to chosen_style.tokens):
    #   radius -> --radius, font -> --font, every other key -> --c-<key with '_' replaced by '-'>
    #   (e.g. primary_fg -> --c-primary-fg, font_heading -> --c-font-heading).
    special = {"radius": "--radius", "font": "--font"}   # all other keys: --c-<key with _ -> ->
    decl_lines = []
    for k, v in tok.items():
        v = str(v).strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]+", str(k)):
            warnings.append(f"token 名稱 {k!r} 含不合法字元，已略過")
        elif k == "font_weight_heading" and not re.fullmatch(r"[1-9]00", v):
            warnings.append(f"token font_weight_heading 需為 100～900（整百），收到 {v!r}，已略過")
        elif k == "font_size" and not re.fullmatch(r"(1[4-9]|2[0-9]|3[0-2])(\.\d+)?px", v):
            warnings.append(f"token font_size 需為 14px～32px，收到 {v!r}，已略過")
        elif re.search(r"[;{}<>\\]|url\(|@import|expression\(", v) or not v:
            warnings.append(f"token {k} 的值不安全或為空，已略過")
        else:
            decl_lines.append(f"  {special.get(k, '--c-' + k.replace('_', '-'))}: {v};")
    decl = "\n".join(decl_lines)
    css = f":root {{\n{decl}\n}}\n"
    if "--c-font-weight-heading:" in decl:      # headings use it (utility classes such as font-bold would otherwise win)
        css += "h1, h2, h3 { font-weight: var(--c-font-weight-heading) !important; }\n"
    css += contrast_css(tok, warnings)
    css += personality_css(tok, warnings)
    files["src/generated/theme.css"] = css
    return files, features, warnings, gaps
