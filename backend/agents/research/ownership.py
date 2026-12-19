"""Who has to fix a failed acceptance criterion (PM rule, 2026-12-19):
  the element / text that failed does NOT exist in the DesignSpec → owner = "uiux" (the developer cannot build what the spec lacks);
  it exists in the spec but does not work                           → owner = "dev".

  failing_items(...)  → what failed: expected texts / input values of failed assertions, targets that were never found,
                        quoted strings and UI elements (返回鍵, 頁面標題…) named in the judge's note
  in_spec(item, ...)  → whether the DesignSpec contains it (texts anywhere incl. mock data; input values only as a real value
                        source such as voice_input.sample_text — a placeholder is NOT a value; elements per component options)
  decide(...)         → (owner, note suffix) or None to keep the judge's owner
"""
from __future__ import annotations

import re
from typing import Any, Optional

from .locators import label_of, spec_page

_QUOTED = re.compile(r"「([^「」]{1,40})」")
_SKIP_KEYS = {"placeholder", "to", "type", "collection", "route", "success_to", "variant", "image_field", "lang", "target", "id",
              "title_field", "subtitle_field", "badge_field", "field", "name", "default_status", "maps_to_feature"}

# UI elements an AC may name, and how the spec would provide them (component options / types / labels)
ELEMENTS: list[tuple[str, re.Pattern, Any]] = [
    ("返回鍵", re.compile(r"返回鍵|返回按鈕|返回鈕|上一頁"),
     lambda nav, comps: any(re.search(r"back|返回", k, re.I) and v for k, v in nav.items())
     or any(re.search(r"返回|上一頁", t) for c in comps for t in _texts(c))),
    ("頁面標題", re.compile(r"頁面標題|頁首標題|標題列"),
     lambda nav, comps: any(re.search(r"title|標題", k, re.I) and v for k, v in nav.items())
     or any(c.get("type") in ("section_title", "page_title", "hero") for c in comps)),
    ("搜尋框", re.compile(r"搜尋框|搜尋欄"), lambda nav, comps: any(c.get("type") == "search" for c in comps)),
    ("麥克風按鈕", re.compile(r"麥克風"), lambda nav, comps: any(c.get("type") == "voice_input" for c in comps)),
    ("拍照按鈕", re.compile(r"拍照按鈕|拍攝按鈕|相機按鈕"),
     lambda nav, comps: any(c.get("type") == "photo_capture" or any(re.search(r"拍", t) for t in _texts(c)) for c in comps)),
]


def _texts(c: dict) -> list[str]:
    out = []
    for k, v in c.items():
        if k in _SKIP_KEYS:
            continue
        if isinstance(v, str):
            out.append(v)
        elif isinstance(v, dict):
            out += _texts(v)
        elif isinstance(v, list):
            out += [t for x in v if isinstance(x, dict) for t in _texts(x)] + [x for x in v if isinstance(x, str)]
    return out


def _norm(t: str) -> str:
    return re.sub(r"[\s，。、,.：:！!？?「」]", "", str(t or "")).lower()


def spec_text_blob(spec: Optional[dict]) -> str:
    """Every visible string the spec defines: app_name, nav labels, component texts/labels/messages, copy, mock data rows."""
    if not spec:
        return ""
    parts = [str(spec.get("app_name") or "")] + [str(n.get("label") or "") for n in spec.get("nav") or [] if isinstance(n, dict)]
    for p in spec.get("pages") or []:
        parts.append(str(p.get("name") or ""))
        for c in p.get("components") or []:
            if isinstance(c, dict):
                parts += _texts(c)
        if isinstance(p.get("copy"), dict):
            parts += [str(v) for v in p["copy"].values() if isinstance(v, str)]
    for coll in ((spec.get("data_model") or {}).values() if isinstance(spec.get("data_model"), dict) else []):
        for row in (coll or {}).get("rows") or [] if isinstance(coll, dict) else []:
            parts += [str(v) for v in (row or {}).values() if isinstance(v, (str, int, float))]
    return "\n".join(_norm(x) for x in parts if x)


def spec_values(spec: Optional[dict]) -> set[str]:
    """Strings the spec makes appear INSIDE an input: voice_input.sample_text, photo_capture results, field default/value."""
    out: set[str] = set()
    for p in (spec or {}).get("pages") or []:
        for c in p.get("components") or []:
            if not isinstance(c, dict):
                continue
            if c.get("type") in ("voice_input", "photo_capture"):
                for k, v in c.items():
                    if k in ("sample_text", "result", "results", "sample_values", "fills", "values") or k.startswith("sample"):
                        if isinstance(v, str):
                            out.add(_norm(v))
                        elif isinstance(v, dict):
                            out |= {_norm(x) for x in v.values() if isinstance(x, str)}
                        elif isinstance(v, list):
                            out |= {_norm(x) for x in v if isinstance(x, str)}
            for f in c.get("fields") or []:
                if isinstance(f, dict):
                    for k in ("default", "value", "initial"):
                        if isinstance(f.get(k), str) and f[k]:
                            out.add(_norm(f[k]))
    return out


def text_in_spec(text: str, spec: Optional[dict], blob: Optional[str] = None) -> bool:
    blob = spec_text_blob(spec) if blob is None else blob
    parts = [x for x in re.split(r"[\s，。、,：:]+", str(text or "")) if x]
    return bool(parts) and all(_norm(x) in blob for x in parts)


def element_in_spec(name: str, spec: Optional[dict], route: str, navbar_scope: bool) -> bool:
    pat_fn = next((fn for n, _, fn in ELEMENTS if n == name), None)
    if pat_fn is None:
        return True
    _, page = spec_page(spec, route)
    comps = [c for c in ((page or {}).get("components") or []) if isinstance(c, dict)]
    nav = next((c for c in comps if c.get("type") == "navbar"), {}) or {}
    nav = {k: v for k, v in nav.items() if k != "type"}
    if navbar_scope:
        return bool(pat_fn(nav, []))
    return bool(pat_fn(nav, comps))


_EXCL = re.compile(r"(?:只|僅)(?:會)?(?:顯示|出現|剩下?|列出|看到|有|找到)[^「，。；]{0,6}((?:「[^「」]+」[、和與及,，]?)+)")
_TERM = re.compile(r"(?:搜尋|篩選|輸入|查詢|選擇|選取|點選)[^「，。；]{0,8}「([^「」]+)」")


def _row_title(row: dict) -> str:
    for k in ("title", "name", "label"):
        if isinstance(row.get(k), str):
            return row[k]
    return next((str(v) for v in row.values() if isinstance(v, str)), str(row.get("id", "")))


def data_contradiction(description: str, spec: Optional[dict]) -> Optional[str]:
    """「搜尋／篩選「T」…只顯示「X」」 but the spec's own mock data has OTHER rows matching T → the expected result can never hold
    with this data: a spec problem (uiux). Returns a note explaining the contradiction, or None."""
    d = description or ""
    m = _EXCL.search(d)
    if not m or not spec:
        return None
    expected = re.findall(r"「([^「」]+)」", m.group(1))
    terms = [t for t in _TERM.findall(d[:m.start()]) if t not in expected]
    if not expected or not terms:
        return None
    term = terms[-1]
    for name, coll in ((spec.get("data_model") or {}).items() if isinstance(spec.get("data_model"), dict) else []):
        rows = [r for r in ((coll or {}).get("rows") or []) if isinstance(r, dict)] if isinstance(coll, dict) else []
        if not any(any(e in str(v) for v in r.values()) for r in rows for e in expected):
            continue                                  # not the collection the criterion is about
        hits = []
        for r in rows:
            fields = [k for k, v in r.items() if isinstance(v, str) and term.lower() in v.lower()]
            if fields and not any(e in str(v) for v in r.values() for e in expected):
                hits.append(f"「{_row_title(r)}」（{fields[0]}={str(r[fields[0]])[:20]}）")
        if hits:
            return (f"條件要求「{term}」只顯示{'、'.join('「' + e + '」' for e in expected)}，但設計規格的假資料（{name}）裡 "
                    f"{'、'.join(hits[:3])} 也符合「{term}」，結果不可能只有這一筆 → UIUX 要調整假資料或條件")
    return None


def failing_items(description: str, plan: dict, res: dict, verdict: dict) -> list[tuple[str, str]]:
    """[(kind, item)]: kind ∈ text | value | target | element."""
    items: list[tuple[str, str]] = []
    steps = plan.get("steps") or []
    rs = res.get("steps") or []
    off = 0 if (steps and steps[0].get("action") == "goto") else 1
    for i, st in enumerate(steps):
        r = rs[i + off] if i + off < len(rs) else None
        if not r or r.get("ok"):
            continue
        a = st.get("action")
        if a == "assert_text" and st.get("value"):
            items.append(("text", str(st["value"])))
        elif a == "assert_value" and str(st.get("value") or "").strip():
            items.append(("value", str(st["value"])))
        elif a in ("click", "fill", "select", "assert_visible") and label_of(st.get("selector")):
            items.append(("target", label_of(st.get("selector"))))
    said = f"{verdict.get('note') or ''} {verdict.get('design_mismatch') or ''}"
    for name, pat, _ in ELEMENTS:
        if pat.search(said) and pat.search(description or ""):
            items.append(("element", name))
    for q in _QUOTED.findall(said):
        if q in (description or "") and ("text", q) not in items and ("value", q) not in items:
            items.append(("text", q))
    return items


def decide(description: str, plan: dict, res: dict, verdict: dict, spec: Optional[dict], route: str,
           missing: Optional[list[str]] = None) -> Optional[tuple[str, str]]:
    """New owner + note suffix for a failed criterion, or None (keep the judge's).
    missing: actions the plan could not perform (coverage.missing_actions) — a target the spec lacks is a spec gap too."""
    if not spec:
        return None
    contra = data_contradiction(description, spec)
    if contra:
        return "uiux", "｜" + contra + "（程式判定歸屬）"
    blob = spec_text_blob(spec)
    values = spec_values(spec)
    navbar_scope = bool(re.search(r"導覽列|導航列|頂部列|nav", description or "", re.I))
    gaps, present = [], []
    for kind, item in failing_items(description, plan, res, verdict):
        if kind == "value":
            ok = _norm(item) in values
            (present if ok else gaps).append(f"「{item}」（輸入框的值；placeholder 不算）" if not ok else f"「{item}」")
        elif kind == "element":
            (present if element_in_spec(item, spec, route, navbar_scope) else gaps).append(item + ("（導覽列）" if navbar_scope else ""))
        else:
            (present if text_in_spec(item, spec, blob) else gaps).append(f"「{item}」")
    for act in missing or []:                       # e.g. 點擊「新增標籤」 when no spec component offers it
        m = re.match(r"(點擊|選擇)「(.+)」$", act)
        if m and not text_in_spec(m.group(2), spec, blob):
            gaps.append(f"「{m.group(2)}」（要{m.group(1)}的元件）")
    gaps = list(dict.fromkeys(gaps))
    if gaps:
        return "uiux", "｜設計規格沒有：" + "、".join(gaps[:4]) + " → 先由 UIUX 補進 DesignSpec（程式判定歸屬）"
    if present and verdict.get("owner") == "uiux":
        return "dev", "｜設計規格有：" + "、".join(dict.fromkeys(present[:4])) + "，但 POC 沒做到 → 由開發修正（程式判定歸屬）"
    return None
