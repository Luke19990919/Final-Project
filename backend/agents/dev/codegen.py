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
                 "export_download", "copy_button", "ai_result", "tag_editor", "action_button"}:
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
    return js([{"field": x["field"], "label": x.get("label", ""), "prefix": x.get("prefix", "")} for x in m or []])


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
                f'cta={{{cta}}} secondaryCta={{{cta2}}} />')
    if t == "custom":
        return f'<CustomPlaceholder name={js(c.get("name", ""))} description={js(c.get("description", ""))} />'
    if t == "voice_input":
        return (f'<VoiceInput target={js(c.get("target", ""))} sampleText={js(c.get("sample_text", ""))} '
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
    if t == "copy_button":
        return (f'<CopyButton label={js(c.get("label") or "複製")} text={at(c.get("text"))} collection={at(c.get("collection"))} field={at(c.get("field"))} '
                f'target={at(c.get("target"))} successText={js(c.get("success_text") or "已複製")} failText={js(c.get("fail_text") or "無法自動複製，請手動選取下方內容")} />')
    if t == "ai_result":
        return (f'<AiResult label={js(c.get("label") or "輸入內容")} placeholder={js(c.get("placeholder") or "")} buttonLabel={js(c.get("button_label") or "產生 AI 回覆")} '
                f'samples={{{js(c.get("samples") or [])}}} replies={{{js(c.get("replies") or [])}}} defaultReply={js(c.get("default_reply") or "（示範回覆）")} defaultReplyNan={at(c.get("default_reply_nan"))} '
                f'saveTo={at(c.get("save_to"))} saveLabel={js(c.get("save_label") or "存起來")} saveFields={{{js(c.get("save_fields") or {"input": "input", "output": "result"})}}} initial={js(c.get("initial") or "")} '
                f'voice={{{js(c.get("voice") or None)}}} speak={{{js(c.get("speak") or None)}}} chat={{{js(bool(c.get("chat")))}}} mode={at(c.get("mode"))} />')
    if t == "tag_editor":
        return (f'<TagEditor collection={js(col)} titleField={js(c.get("title_field", "title"))} tagsField={js(c.get("tags_field", "tags"))} '
                f'subtitleField={at(c.get("subtitle_field"))} filter={{{js(c.get("filter", True) is not False)}}} addLabel={js(c.get("add_label") or "新增標籤")} emptyText={{{empty}}} />')
    if t == "button":
        return f'<LinkButton label={js(c.get("label", "前往"))} to={js(c.get("to", "/"))} variant={js(c.get("variant", "primary"))} />'
    if t == "search":
        return f'<SearchBar placeholder={js(c.get("placeholder", "搜尋…"))} />'
    if t == "filter":
        field = c.get("field", "category")
        fcol = c.get("collection") or _collection_with(spec, field) or col
        rows = (spec.get("data_model", {}).get(fcol) or {}).get("rows", [])
        opts = [str(o) for o in (c.get("options") or [])] or _distinct(rows, field)
        return f'<FilterBar field={js(field)} label={js(c.get("label", ""))} options={{{js(opts)}}} collection={js(fcol)} />'
    if t in ("card_grid", "list"):
        comp = "CardGrid" if t == "card_grid" else "ListView"
        props = (f'collection={js(col)} titleField={js(c.get("title_field", "title"))} '
                 f'subtitleField={at(c.get("subtitle_field"))} metaFields={{{_meta(c.get("meta"))}}} '
                 f'to={at(c.get("to"))} emptyText={{{empty}}} rowActions={{{js(c.get("row_actions") or [])}}}')
        if t == "card_grid":
            props += f' badgeField={at(c.get("badge_field"))} imageField={at(c.get("image_field"))}'
        out = f'<{comp} {props} />'
        if c.get("section"):
            out = f'<Section title={js(c["section"])}>{out}</Section>'
        return out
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
                f'refCollection={at(c.get("ref_collection"))} refLabel={at(c.get("ref_label"))} derive={{{js(c.get("derive") or {})}}} />')
    return f'<Text text={js(c.get("text", ""))} />'


def gen_page(i: int, page: dict, spec: dict, warnings: list[str], gaps: list | None = None) -> tuple[str, str, str]:
    """Return (component_name, filename, source)."""
    name = f"Page{i}"
    slug = slugify(page.get("route", "").strip("/").replace(":id", "") or "home", i)
    comps = [normalize_component(c, spec, warnings, gaps, page.get("name", "")) for c in page.get("components", [])]
    body = []
    for n, c in enumerate(comps):
        if c["type"] == "navbar":
            continue                      # navbar rendered once in App shell
        jsx = render_component(c, spec, page.get("copy") or {}, f"{slug}-{n}", {})
        body.append(f'      <div data-testid="{slug}-{c["type"]}-{n}" data-component="{c["type"]}">{jsx}</div>')
    src = f'''import React from 'react'
import {{ Page, Hero, LinkButton, Cart, CustomPlaceholder, VoiceInput, PhotoCapture, ExportDownload, ActionButton, CopyButton, AiResult, TagEditor, Text, SearchBar, FilterBar, CardGrid, ListView, Detail, FormView, Section }} from '../../lib/ui.jsx'

export default function {name}() {{
  return (
    <Page title={js(page.get("name", name))} purpose={js(page.get("purpose", ""))} feature={js(page.get("maps_to_feature", ""))} copy={{{js(page.get("copy") or {})}}}>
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


def generate_full(spec: dict):
    """Like generate() plus a 4th item: vocabulary_gaps [{page, kind, name, description, acceptance_ids}]."""
    warnings: list[str] = []
    gaps: list[dict] = []
    pages = spec.get("pages") or []
    if not pages:
        raise ValueError("DesignSpec.pages is empty")
    files: dict[str, str] = {}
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
    nav = spec.get("nav") or [{"label": p["name"], "to": p.get("route") or "/"} for p in pages if ":" not in (p.get("route") or "")]
    files["src/generated/App.jsx"] = f'''import React from 'react'
import {{ Routes, Route, Navigate }} from 'react-router-dom'
import {{ Navbar, LangProvider }} from '../lib/ui.jsx'
{chr(10).join(imports)}

export const BRAND = {js(spec.get("app_name", "POC"))}
export const NAV = {js(nav)}
export const BARS = {js(bars)}
export const LANG = {js(lang_on)}   // navbar lang_switch:true -> 國語／台語 gate + switch

export default function App() {{
  return (
    <LangProvider enabled={{LANG}} brand={{BRAND}}>
      <Navbar brand={{BRAND}} links={{NAV}} bars={{BARS}} />
      <Routes>
{chr(10).join(routes)}
        <Route path="*" element={{<Navigate to="/" replace />}} />
      </Routes>
    </LangProvider>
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
    files["src/generated/theme.css"] = css
    return files, features, warnings, gaps
