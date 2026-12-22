"""Who has to fix a failed acceptance criterion (PM rule, 2026-12-19):
  the element / text that failed does NOT exist in the DesignSpec → owner = "uiux" (the developer cannot build what the spec lacks);
  it exists in the spec but does not work                           → owner = "dev".

  failing_items(...)  → what failed: expected texts / input values of failed assertions, targets that were never found,
                        quoted strings and UI elements (返回鍵, 頁面標題…) named in the judge's note
  in_spec(item, ...)  → whether the DesignSpec contains it (texts anywhere incl. mock data; input values only as a real value
                        source such as voice_input.sample_text — a placeholder is NOT a value; elements per component options)
  decide(...)         → (owner, note suffix) or None to keep the judge's owner
  typed_values(...)   → what the acceptance run typed itself (plan fill steps, 「輸入…「X」」 in the criterion): such a value is
                        never a spec gap — saved and not shown is the developer's (PM rule 2026-12-21, prj_2d3fbf124a AC-3);
                        lines the run SAID (speak steps) count the same
  mic_in_spec(spec)   → a chat_home / voice_input (or ai_result with voice) anywhere in the spec has the mic: 「麥克風」 is then
                        never 「設計規格沒有」 (PM 2026-12-21, prj_e99542537a AC-2)
"""
from __future__ import annotations

import re
from typing import Any, Optional

from ..common.amounts import amount_parts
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
    ("麥克風按鈕", re.compile(r"麥克風"), lambda nav, comps: any(has_mic(c) for c in comps)),
    ("拍照按鈕", re.compile(r"拍照按鈕|拍攝按鈕|相機按鈕"),
     lambda nav, comps: any(c.get("type") == "photo_capture" or any(re.search(r"拍", t) for t in _texts(c)) for c in comps)),
]


MIC_TYPES = ("voice_input", "chat_home")       # components that always render a mic (Dev B's template: aria-label starts with 麥克風)
_MIC_WORDS = re.compile(r"麥克風|錄音|按住說話|^語音(?:輸入)?(?:按鈕|按鍵|鈕|鍵)?$|(?<![a-z])mic|voice-btn")


def has_mic(c: dict) -> bool:
    """chat_home / voice_input, or an ai_result with voice on."""
    return c.get("type") in MIC_TYPES or (c.get("type") == "ai_result" and bool(c.get("voice")))


def mic_in_spec(spec: Optional[dict]) -> bool:
    """PM 2026-12-21 (prj_e99542537a AC-2 was sent to UIUX as 「設計規格沒有：麥克風按鈕」 while 「/」 had chat_home): a spec with a
    chat_home or voice_input anywhere HAS the mic; failing to press or hear through it is the POC's."""
    return any(isinstance(c, dict) and has_mic(c) for p in (spec or {}).get("pages") or [] if isinstance(p, dict)
               for c in p.get("components") or [])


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
    # 「午餐 120 元」: the item and the amount (the spec may write it 120 / NT$ 120 in its own column); else the words as written
    parts = amount_parts(text) or [x for x in re.split(r"[\s，。、,：:]+", str(text or "")) if x]
    return bool(parts) and all(_norm(x) in blob for x in parts)


def element_in_spec(name: str, spec: Optional[dict], route: str, navbar_scope: bool) -> bool:
    pat_fn = next((fn for n, _, fn in ELEMENTS if n == name), None)
    if pat_fn is None:
        return True
    if name == "麥克風按鈕" and not navbar_scope:
        return mic_in_spec(spec)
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


def typed_values(description: str, plan: dict) -> set[str]:
    """Normalised values the run types itself: every plan fill step's value and every 「輸入／填入…「X」」 in the criterion.
    (A select / option is not here: an option the spec never defines is a real spec gap.)"""
    from .coverage import ac_actions
    out = {_norm(st.get("value")) for st in plan.get("steps") or []
           if isinstance(st, dict) and st.get("action") in ("fill", "speak") and str(st.get("value") or "").strip()}
    out |= {_norm(a["target"]) for a in ac_actions(description) if a["kind"] == "fill" and a.get("target")}
    return {v for v in out if v}


def is_typed(item: str, typed: set[str]) -> bool:
    """The expected text is (part of) a value the run typed itself, or contains one (「今天食慾很好」 typed → 「今天食慾很好」 /
    「食慾很好」 / 「今天食慾很好 2026-06-01」 expected)."""
    p = _norm(item)
    return bool(p) and any(p == v or (len(p) >= 2 and p in v) or (len(v) >= 2 and v in p) for v in typed)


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
        elif a == "speak":                             # the simulated-speech entry found no voice component on the page
            items.append(("element", "麥克風按鈕"))
    said = f"{verdict.get('note') or ''} {verdict.get('design_mismatch') or ''}"
    for name, pat, _ in ELEMENTS:
        if pat.search(said) and pat.search(description or ""):
            items.append(("element", name))
    for q in _QUOTED.findall(said):
        if q in (description or "") and ("text", q) not in items and ("value", q) not in items:
            items.append(("text", q))
    return items


# Fixed messages of Dev B's shared components (poc-runtime/template/src/lib/ui.jsx). When the failure IS one of them, the component
# behaved as designed: dev may not edit src/lib, so the spec / criterion combination is what cannot work (prj_145f3f7bde AC-3).
_FIXED = [
    ("請先輸入或選取一段文字", "AI 元件沒有輸入時固定顯示「請先輸入或選取一段文字」（共用元件的行為，開發不能改）："
                       "規格要預先填好輸入內容（initial）或讓條件包含輸入步驟"),
    ("目前沒有資料可匯出", "匯出元件的資料集合是空的，固定顯示「目前沒有資料可匯出」：規格的假資料要有內容"),
    ("沒有內容可複製", "複製元件沒有指定內容，固定顯示「沒有內容可複製」：規格要給 text／collection／target"),
    ("此功能尚未實作", "規格把這個功能標成缺口（custom），畫面固定顯示「此功能尚未實作」：要由 UIUX 換成能做到的元件"),
]
_REQUIRED_MSG = re.compile(r"請填寫([^\s，。、]{1,16})")


def _run_texts(res: dict, plan_steps: list[dict]) -> tuple[str, str]:
    """(visible text before the first interaction, visible text from the first interaction on)."""
    rs = res.get("steps") or []
    off = 0 if (plan_steps and plan_steps[0].get("action") == "goto") else 1
    first = next((i for i, st in enumerate(plan_steps) if st.get("action") in ("click", "fill", "select")), None)
    if first is None:
        return "", ""
    k = first + off
    before = (rs[k - 1].get("visible_text") or "") if 0 < k <= len(rs) else ""
    return before, "\n".join(st.get("visible_text") or "" for st in rs[k:])


_AC_PAGE = re.compile(r"首頁|在([\u4e00-\u9fffA-Za-z]{2,10}?)頁")     # same reading as UIUX C10 (uiux/invariants._ac_pages)
_SET_VALUE = re.compile(r"填入|填寫|輸入|選擇|勾選|填好|寫下|說出|拍|改成|改為|設成|設為|設定為|調成|調整為|調高|調低")


def _ac_pages(spec: Optional[dict], description: str, route: str) -> list[dict]:
    """The pages the criterion is about: the page it names (「首頁…」「在設定頁…」, read as UIUX C10 does); when it names none
    (or no page matches the name), the page the run was on (route). Empty when neither is found."""
    pages = [p for p in (spec or {}).get("pages") or [] if isinstance(p, dict)]
    out = []
    m = _AC_PAGE.search(description or "")
    if m:
        out = ([p for p in pages if p.get("route") == "/"] if m.group(0) == "首頁" else
               [p for p in pages if m.group(1) in str(p.get("name") or "")
                or (len(str(p.get("name") or "")) >= 2 and str(p.get("name")) in m.group(1))])
    if out:
        return out                                     # the named page wins over a run that went to the wrong page
    path = (route or "").split("?")[0]
    if path:
        for p in pages:
            pat = "^" + re.sub(r":\w+", r"[^/]+", (p.get("route") or "/").rstrip("/") or "/") + "/?$"
            if re.match(pat, path) and p not in out:
                out.append(p)
    return out


def _named_in(field: dict, description: str) -> bool:
    """The criterion names this field (its label without the bracketed part, or its name), so it is filled in, not skipped."""
    d = re.sub(r"\s", "", description or "")
    label = re.sub(r"[（(][^）)]*[)）]", "", str(field.get("label") or "")).strip()
    name = str(field.get("name") or "")
    return (len(label) >= 2 and label in d) or (len(name) >= 3 and name in d)


def one_click_vs_form(description: str, spec: Optional[dict], route: str) -> Optional[str]:
    """「點擊「X」後…」 with nothing to fill, but the spec made X the submit of a form with required fields that have no default:
    pressing it can only show 「請填寫…」 (prj_145f3f7bde AC-4 「發送緊急求助」 → form with required 「求助主旨」).
    The form is looked for on the criterion's own page first (the page it names, and the page the run was on); a form on another
    page with the same submit label counts only when that page has none (PM 12/22, claude1 prj_31867994e3 AC-6/7: the settings
    page's 「儲存」 form has one optional field, but the home page's 「儲存」 form with required 「項目」「金額」 was blamed)."""
    from .coverage import ac_actions
    acts = ac_actions(description)
    clicks = [a["target"] for a in acts if a["kind"] == "click"]
    fills = [a for a in acts if a["kind"] == "fill"]
    action_part = re.split(r"後[，,、]?", description or "", maxsplit=1)[0]
    if re.search(r"漏填|未填|沒填|不填|空白|錯誤提示|必填|驗證|防呆", description or ""):
        return None                                   # the criterion tests the validation itself
    if not clicks or fills or _SET_VALUE.search(action_part):
        return None                                   # the criterion does involve filling something in (quoted or not, 「改成「100」」 too)

    def pressed(pages: list[dict]) -> list[dict]:
        return [c for p in pages for c in p.get("components") or []
                if isinstance(c, dict) and c.get("type") == "form" and c.get("submit_label")
                and any(k in str(c["submit_label"]) or str(c["submit_label"]) in k for k in clicks)]

    all_pages = [p for p in (spec or {}).get("pages") or [] if isinstance(p, dict)]
    for f in pressed(_ac_pages(spec, description, route)) or pressed(all_pages):
        req = [fd.get("label") or fd.get("name") for fd in f.get("fields") or []
               if isinstance(fd, dict) and fd.get("required") and fd.get("default") in (None, "") and not _named_in(fd, description)]
        if req:
            return (f"條件是按「{f['submit_label']}」一鍵完成，但規格把它做成表單、{'、'.join('「' + str(r) + '」' for r in req[:3])}必填，"
                    f"沒填就送不出去：UIUX 要改成一鍵動作元件（action_button），或把欄位改成非必填並給預設值")
    return None


def component_behaviour(description: str, plan_steps: list[dict], res: dict, spec: Optional[dict], route: str) -> Optional[str]:
    """Why a failure is the spec's, when the screen after the action shows a shared component's fixed message (or a required-field
    message the criterion never asked to fill). None when the plan simply skipped an input the criterion does ask for."""
    from .coverage import ac_actions
    before, after = _run_texts(res, plan_steps)
    fills = [a["target"] for a in ac_actions(description) if a["kind"] == "fill"]
    for msg, why in _FIXED:
        if msg in after and msg not in before:
            if msg == "請先輸入或選取一段文字" and fills:
                return None                            # the criterion does give an input: the plan should have typed it
            return why
    if re.search(r"漏填|未填|沒填|不填|空白|錯誤提示|必填|驗證|防呆", description or ""):
        return None                                   # the criterion is about validation / empty-input messages themselves
    for m in _REQUIRED_MSG.finditer(after):
        if m.group(0) in before:
            continue
        if not fills:
            return one_click_vs_form(description, spec, route) or (
                f"送出時顯示「{m.group(0)}」，但條件沒有要填任何欄位：規格的表單必填欄位跟條件不符，UIUX 要調整")
    return None


def _mic_comp(spec: Optional[dict]) -> str:
    for p in (spec or {}).get("pages") or []:
        for c in (p or {}).get("components") or []:
            if isinstance(c, dict) and has_mic(c):
                return f"規格「{p.get('name') or p.get('route')}」頁的 {c.get('type')} "
    return ""


def decide(description: str, plan: dict, res: dict, verdict: dict, spec: Optional[dict], route: str,
           missing: Optional[list[str]] = None) -> Optional[tuple[str, str]]:
    """New owner + note suffix for a failed criterion, or None (keep the judge's).
    missing: actions the plan could not perform (coverage.missing_actions) — a target the spec lacks is a spec gap too."""
    if not spec:
        return None
    contra = data_contradiction(description, spec)
    if contra:
        return "uiux", "｜" + contra + "（程式判定歸屬）"
    comp = component_behaviour(description, plan.get("steps") or [], res, spec, route) or one_click_vs_form(description, spec, route)
    if comp:
        return "uiux", "｜" + comp + "（程式判定歸屬）"
    blob = spec_text_blob(spec)
    values = spec_values(spec)
    typed = typed_values(description, plan)
    navbar_scope = bool(re.search(r"導覽列|導航列|頂部列|nav", description or "", re.I))
    gaps, present, own = [], [], []
    for kind, item in failing_items(description, plan, res, verdict):
        if kind in ("text", "value", "target") and is_typed(item, typed):
            own.append(f"「{item}」")                # typed by the run itself: the spec never has to contain it
        elif kind == "value":
            ok = _norm(item) in values
            (present if ok else gaps).append(f"「{item}」（輸入框的值；placeholder 不算）" if not ok else f"「{item}」")
        elif kind == "element":
            (present if element_in_spec(item, spec, route, navbar_scope) else gaps).append(item + ("（導覽列）" if navbar_scope else ""))
        elif kind == "target" and _MIC_WORDS.search(_norm(item)) and mic_in_spec(spec):
            present.append(f"「{item}」（{_mic_comp(spec)}的麥克風）")
        else:
            (present if text_in_spec(item, spec, blob) else gaps).append(f"「{item}」")
    for act in missing or []:                       # e.g. 點擊「新增標籤」 when no spec component offers it
        m = re.match(r"(點擊|選擇)「(.+)」$", act)
        if m and _MIC_WORDS.search(_norm(m.group(2))) and mic_in_spec(spec):
            continue                                  # the spec's chat_home / voice_input has it (PM 2026-12-21)
        if m and not text_in_spec(m.group(2), spec, blob) and not is_typed(m.group(2), typed):
            gaps.append(f"「{m.group(2)}」（要{m.group(1)}的元件）")
    gaps = list(dict.fromkeys(gaps))
    if gaps:
        return "uiux", "｜設計規格沒有：" + "、".join(gaps[:4]) + " → 先由 UIUX 補進 DesignSpec（程式判定歸屬）"
    if own:
        return "dev", ("｜" + "、".join(dict.fromkeys(own[:4])) + " 是驗收時自己輸入的值，不需要寫在設計規格裡；"
                       "輸入並儲存後沒有出現 → 由開發修正（程式判定歸屬）")
    if present and verdict.get("owner") == "uiux":
        return "dev", "｜設計規格有：" + "、".join(dict.fromkeys(present[:4])) + "，但 POC 沒做到 → 由開發修正（程式判定歸屬）"
    return None
