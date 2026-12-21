"""Selector hygiene for #1 acceptance: plans must target what the REAL page shows, not what the spec or the planner imagines.

  syntax_error(sel)      → why a selector cannot work with Dev B's screenshot tool (None = fine)
  normalize(sel)         → deterministic rewrite of common planner mistakes (CSS mixed with role=/text=, [data-testid=x] alone…)
  page_inventory(...)    → one tool run over every spec route: visible text, inputs (+ controls when the tool reports them)
  inventory_txt(inv)     → the "real page" block for the planner prompt
  repair(...)            → after a run: for steps whose selector found nothing, probe candidate selectors at the same page state
                           (prefix of the plan + assert_count, which does not wait) and patch the first one that exists

Selector grammar of poc-runtime/screenshot/shot.mjs: "testid=x" | "data-testid=x" | "role=R[name=N]" | anything else → page.locator(),
i.e. CSS, "text=…", or a Playwright chain "css >> text=…". Optional "@N" suffix = N-th match.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Callable, Optional

ROLE_RE = re.compile(r"^role=(\w+)(?:\[name=(.+)\])?$", re.S)
NTH_RE = re.compile(r"@(\d+)$")
SELECTOR_ACTIONS = {"click", "fill", "select", "assert_value", "assert_visible", "assert_count", "upload"}
# errors that mean "the selector found nothing / could not be parsed" (as opposed to "found it, but the value/text is wrong")
LOCATE_ERR = re.compile(r"Timeout \d+ms exceeded|not visible:|parsing css selector|Unexpected token|is not a valid selector|"
                        r"strict mode violation|needs a selector|count 0 does not satisfy", re.I)


# ------------------------------------------------------------------ syntax
def _strip_brackets(s: str) -> str:
    out, depth, q = [], 0, None
    for ch in s:
        if q:
            q = None if ch == q else q
            continue
        if ch in "\"'" and depth:
            q = ch
            continue
        if ch == "[":
            depth += 1
        elif ch == "]":
            depth = max(0, depth - 1)
        elif depth == 0:
            out.append(ch)
    return "".join(out)


def syntax_error(sel: Any) -> Optional[str]:
    if not isinstance(sel, str) or not sel.strip():
        return "沒有選取器"
    s = NTH_RE.sub("", sel.strip())
    if s.startswith(("testid=", "data-testid=")):
        return None if re.fullmatch(r"(data-)?testid=[\w\-:.]+", s) else "testid= 後面只能接一個 id，不能再接其他選取器"
    if s.startswith("role="):
        m = ROLE_RE.match(s)
        if not m or (m.group(2) is not None and re.search(r"\]\s*\S", m.group(2))):
            return "role= 的格式是 role=button[name=文字]，後面不能再接其他選取器"
        return None
    if s.startswith("text="):
        return None if " >> " not in s else "text= 後面不能再串接選取器"
    if s.count("[") != s.count("]") or s.count("(") != s.count(")") or s.count('"') % 2 or s.count("'") % 2:
        return "括號或引號沒有成對"
    parts = [p.strip() for p in s.split(">>")]
    for i, p in enumerate(parts):
        if not p:
            return "「>>」前後不能是空的"
        if i and re.match(r"^(text|role|testid|data-testid)=", p):
            continue                                    # chained engine part is fine: "css >> text=X"
        bare = _strip_brackets(p)
        if re.search(r"(?<![\w-])(role|text|testid)=", bare):
            return "CSS 不能和 role=／text=／testid= 混在同一段（要限定範圍請用 CSS 後代選取器，例如 [data-testid=\"x\"] a）"
        if "=" in bare:
            return "CSS 的 = 只能出現在 [屬性=值] 裡"
    return None


_ROLE_ANY = re.compile(r"^role=(\w+)(?:\[\s*name\s*([*^~$|]?)=\s*[\"']?(.+?)[\"']?\s*\])?$", re.S)
_CONTROL_TAG = {"link": "a", "button": "button"}


def _scope_css(scope: str) -> str:
    m = re.fullmatch(r"(?:data-)?testid=([\w\-:.]+)", scope.strip()) or re.fullmatch(r"\[\s*data-testid\s*=\s*[\"']?([\w\-:.]+)[\"']?\s*\]", scope.strip())
    return f'[data-testid="{m.group(1)}"]' if m else scope.strip()


def _inner(scope_css: str, inner: str) -> Optional[str]:
    """A selector for `inner` searched only inside `scope_css`, in a form Dev B's tool resolves (checked on a real POC):
    css descendants and "css >> text=X" / "css >> role=R" work; "css >> role=R[name=X]" does NOT (exact accessible name)."""
    inner = inner.strip()
    m = _ROLE_ANY.match(inner)
    if m:
        role, name = m.group(1), (m.group(3) or "").strip()
        if not name:
            return f"{scope_css} >> role={role}"
        if role in _CONTROL_TAG:                          # planners mix up link / button: accept either inside the scope
            return f'{scope_css} a:has-text("{name}"), {scope_css} button:has-text("{name}")'
        if role in ("textbox", "searchbox", "combobox", "spinbutton"):
            return f"{scope_css} >> role={role}"          # scope kept; the name is redundant inside a single component
        return f"{scope_css} >> text={name}"
    m = re.fullmatch(r"text=([\"']?)(.+?)\1", inner)
    if m:
        return f"{scope_css} >> text={m.group(2)}"
    if not syntax_error(inner) and not inner.startswith(("testid=", "data-testid=")):
        return f"{scope_css} {inner}"
    return None


def normalize(sel: Any) -> tuple[Optional[str], Optional[str]]:
    """Return (selector to use, reason it was rewritten or None). (None, reason) = cannot be fixed WITHOUT losing what it pointed at
    (its name or its scope): the criterion must then be judged unknown, never retried with a generic role=link / role=textbox."""
    if not isinstance(sel, str) or not sel.strip():
        return None, "沒有選取器"
    s = sel.strip()
    nth = NTH_RE.search(s)
    suffix = nth.group(0) if nth else ""
    core = NTH_RE.sub("", s).strip()
    m = re.fullmatch(r"\[\s*data-testid\s*=\s*[\"']?([\w\-:.]+)[\"']?\s*\]", core)
    if m:                                               # [data-testid=x] → testid=x
        return f"testid={m.group(1)}{suffix}", None
    m = _ROLE_ANY.match(core)
    if m and m.group(3) and (m.group(2) or re.search(r"\]\s*\S", m.group(3)) is None and core != f"role={m.group(1)}[name={m.group(3)}]"):
        new = f"role={m.group(1)}[name={m.group(3).strip()}]"   # name*= / name^= / quoted → name= (getByRole matches a substring)
        if not syntax_error(new):
            return new + suffix, (f"「{core}」改寫成「{new}」（保留名稱）" if m.group(2) else None)
    # scoped forms: "testid=X >> R", "<css> >> R", "<css> role=…", "<css> text=…"
    m = re.fullmatch(r"(?:data-)?testid=([\w\-:.]+)\s*>>\s*(.+)", core) or re.fullmatch(r"(.+?)\s*>>\s*((?:role|text)=.+)", core) \
        or re.fullmatch(r"(\[[^\]]+\](?:[^\s>]*)?|[\w.#\-]+\[[^\]]+\])\s+((?:role|text)=.+)", core)
    if m:
        scope = m.group(1) if not core.startswith(("testid=", "data-testid=")) else f"testid={m.group(1)}"
        new = _inner(_scope_css(scope), m.group(2))
        if new and not syntax_error(new):
            if new == core:
                return core + suffix, None
            return new + suffix, f"「{core}」改寫成「{new}」（保留範圍與名稱）"
        return None, f"選取器「{core}」無法在保留範圍的情況下修正"
    if not syntax_error(core):
        return core + suffix, None
    # other broken forms: only rewrites that keep a NAME are allowed
    m = re.search(r"role=(\w+)\[\s*name\s*[*^~$|]?=\s*[\"']?([^\"'\]]+)", core)
    if m:
        new = f"role={m.group(1)}[name={m.group(2).strip()}]"
        return new + suffix, f"選取器語法錯誤（{syntax_error(core)}），改用「{new}」（保留名稱）"
    m = re.search(r"text=([\"']?)([^\"'\]]+)\1", core)
    if m:
        new = f'text="{m.group(2).strip()}"'
        return new + suffix, f"選取器語法錯誤（{syntax_error(core)}），改用「{new}」"
    m = re.fullmatch(r"(?:data-)?testid\s*=\s*[\"']?([\w\-:.]+)[\"']?\s*", core)
    if m:
        return f"testid={m.group(1)}{suffix}", None
    return None, f"選取器語法錯誤且無法安全修正：{syntax_error(core)}"


# clicking a component's wrapper <div data-testid="page-type-n"> lands on its centre, often blank space: click the control inside
_WRAPPER = re.compile(r"^testid=([\w\-]+)-(button|hero|card_grid|list|voice_input|photo_capture|form)-(\d+)$")
_INNER_CONTROL = {"button": 'a, {w} button', "hero": "a", "card_grid": "a", "list": "a",
                  "voice_input": '[data-testid="voice-btn"]', "photo_capture": '[data-testid="photo-btn"]', "form": 'button[type=submit], {w} button'}


def wrapper_click(sel: str) -> Optional[str]:
    m = _WRAPPER.match(NTH_RE.sub("", str(sel or "")))
    if not m:
        return None
    w = f'[data-testid="{m.group(1)}-{m.group(2)}-{m.group(3)}"]'
    return f"{w} " + _INNER_CONTROL[m.group(2)].replace("{w}", w)


def label_of(sel: Any) -> str:
    """The human-visible name a selector looks for (role name, text=, aria-label, has-text)."""
    s = NTH_RE.sub("", str(sel or "").strip())
    for pat in (r"role=\w+\[name=[\"']?(.+?)[\"']?\]$", r"^role=\w+\[name\*?=[\"']?([^\"'\]]+)", r"text=[\"']?([^\"'\]]+?)[\"']?\s*$",
                r"has-text\(\s*[\"']([^\"']+)", r"aria-label\*?=[\"']?([^\"'\]]+)"):
        m = re.search(pat, s)
        if m:
            return m.group(1).strip()
    return ""


# ------------------------------------------------------------------ spec helpers
def _slug(route: str, i: int) -> str:
    try:
        from ..dev.codegen import slugify                 # the exact slug the generated page uses for data-testid
        return slugify((route or "").strip("/").replace(":id", "") or "home", i)
    except Exception:
        return re.sub(r"[^a-z0-9]+", "-", (route or "").strip("/").replace(":id", "").lower()).strip("-") or f"page{i}"


def spec_page(spec: Optional[dict], route: str) -> tuple[int, Optional[dict]]:
    want = "/" + (route or "").strip("/")
    for i, p in enumerate((spec or {}).get("pages") or []):
        r = "/" + (p.get("route") or "").strip("/")
        if r == want or re.fullmatch(re.sub(r":\w+", "[^/]+", r), want):
            return i, p
    return -1, None


def wrapper_testid(spec: Optional[dict], route: str, n: int) -> Optional[str]:
    i, p = spec_page(spec, route)
    if p is None or n >= len(p.get("components") or []):
        return None
    return f"{_slug(p.get('route', ''), i)}-{p['components'][n]['type']}-{n}"


def _comp_texts(c: dict) -> list[str]:
    out = []
    for k in ("label", "title", "text", "submit_label", "retry_label", "success_text"):
        if isinstance(c.get(k), str):
            out.append(c[k])
    for k in ("cta", "secondary_cta"):
        if isinstance(c.get(k), dict) and c[k].get("label"):
            out.append(c[k]["label"])
    for f in c.get("fields") or []:
        if isinstance(f, dict) and f.get("label"):
            out.append(f["label"])
    return out


def _norm(t: str) -> str:
    return re.sub(r"\s+", "", t or "").lower()


# ------------------------------------------------------------------ inventory
def _example_route(route: str) -> str:
    return re.sub(r":\w+", "1", route or "/")


def page_inventory(tool: Callable, url: str, spec: Optional[dict], out_dir: Path) -> dict[str, dict]:
    """Visit every spec route once (one tool run) and record what is really on screen. Never raises."""
    routes = []
    for p in (spec or {}).get("pages") or []:
        r = "/" + (p.get("route") or "").strip("/")
        if r not in routes:
            routes.append(r)
    if not routes:
        return {}
    steps = [{"action": "goto", "value": "#" + _example_route(r), "note": f"inventory {r}"} for r in routes[:14]]
    try:
        res = tool(url, steps, str(out_dir / "_inventory"))
    except Exception:
        return {}
    inv: dict[str, dict] = {}
    for r, st in zip(routes, res.get("steps") or []):
        if not st.get("ok", True):
            continue
        inv[r] = {"text": (st.get("visible_text") or "")[:800],
                  "inputs": [{k: i.get(k) for k in ("testid", "label", "placeholder", "type") if i.get(k)} for i in (st.get("inputs") or [])][:12],
                  "controls": st.get("controls"),
                  "landed": "/" + ((st.get("url") or "").split("#", 1)[-1].split("?", 1)[0].strip("/")) if "#" in (st.get("url") or "") else r}
    return inv


def inventory_txt(inv: dict[str, dict], limit: int = 7000) -> str:
    if not inv:
        return "（沒有探測到實際畫面）"
    out = []
    for r, x in inv.items():
        lines = [f"### {r}" + (f"（實際導到 {x['landed']}，這頁可能不存在）" if x.get("landed") and x["landed"] != r and ":" not in r else "")]
        if x.get("controls"):
            ctl = [f"{c.get('role')}「{re.sub(r'\s+', ' ', str(c.get('name') or ''))[:40]}」" + (f" testid={c['testid']}" if c.get("testid") else "")
                   + (f"（在 {c['scope']} 內）" if c.get("scope") else "") for c in x["controls"][:25] if c.get("name") or c.get("testid")]
            lines.append("可點的元素：" + "；".join(ctl))
        if x.get("inputs"):
            lines.append("輸入框：" + "；".join(f"「{i.get('label') or ''}」" + (f" placeholder={i['placeholder']}" if i.get("placeholder") else "")
                                             + (f" testid={i['testid']}" if i.get("testid") else "") for i in x["inputs"]))
        lines.append("畫面文字：" + re.sub(r"\s*\n\s*", "｜", x.get("text") or "")[:400])
        out.append("\n".join(lines))
    return "\n".join(out)[:limit]


def resolve_with_inventory(step: dict, inv_route: Optional[dict]) -> Optional[tuple[str, str]]:
    """Upfront fix when the tool reported controls: a click whose role/name is not on the page but a matching control is."""
    if not inv_route or not inv_route.get("controls") or step.get("action") != "click":
        return None
    sel = str(step.get("selector") or "")
    m = ROLE_RE.match(NTH_RE.sub("", sel))
    if not m or not m.group(2):
        return None
    role, name = m.group(1), m.group(2).strip("\"'")
    ctl = inv_route["controls"]
    if any(c.get("role") == role and name.lower() in str(c.get("name") or "").lower() for c in ctl):
        return None
    other = next((c for c in ctl if name.lower() in str(c.get("name") or "").lower()), None)
    if other:
        new = f"role={other.get('role')}[name={name}]"
        return new, f"實際畫面上「{name}」是 {other.get('role')}，改用 {new}"
    return None


# ------------------------------------------------------------------ 國語／台語 gate (Dev B 12/20)
# The tool presets localStorage poc.lang=zh so every run lands on the home page; only a run that operates the gate itself
# (testid lang-gate / lang-option-zh / lang-option-nan, shown on the first visit of a POC whose navbar has lang_switch) must start
# without it: run_steps(..., default_lang=None).
_LANG_GATE = re.compile(r"lang-option-|lang-gate")


def needs_lang_gate(steps: list[dict]) -> bool:
    return any(_LANG_GATE.search(str(st.get("selector") or "")) for st in steps or [] if isinstance(st, dict))


# ------------------------------------------------------------------ repair
def _route_at(steps: list[dict], i: int) -> str:
    for st in reversed(steps[:i]):
        if st.get("action") == "goto":
            v = str(st.get("value") or "")
            return "/" + v.split("#", 1)[-1].split("?", 1)[0].strip("/") if v else "/"
    return "/"


_VOICE = re.compile(r"麥克風|語音|說話|說出|錄音|🎤|🎙", re.I)
_CAMERA = re.compile(r"拍照|拍攝|相機|掃描|照片", re.I)


def candidates(step: dict, spec: Optional[dict], route: str) -> list[str]:
    """Alternative selectors for a step whose selector found nothing, most specific first. All pass syntax_error()."""
    sel = str(step.get("selector") or "")
    act = step.get("action")
    label = label_of(sel)
    q = label.replace('"', "")
    out: list[str] = []
    _, page = spec_page(spec, route)
    comps = list(enumerate((page or {}).get("components") or []))
    inputish = act in ("fill", "select", "assert_value", "upload") or re.search(r"role=(textbox|combobox|searchbox)", sel)
    if inputish:
        if q:
            # only real inputs (PM 2026-12-21, SMOKE 「搜尋」 hit a non-input): never a bare [aria-label] that may be a button
            out += [f"role=textbox[name={q}]", f"role=searchbox[name={q}]", f"role=combobox[name={q}]", f'input[aria-label*="{q}"]',
                    f'textarea[aria-label*="{q}"]', f'select[aria-label*="{q}"]', f'input[placeholder*="{q}"]', f'textarea[placeholder*="{q}"]']
        for n, c in comps:
            for f in c.get("fields") or []:
                if isinstance(f, dict) and f.get("name") and q and (q in str(f.get("label") or "") or str(f.get("label") or "") in q):
                    w = wrapper_testid(spec, route, n)
                    tag = "select" if f.get("type") == "select" else "textarea" if f.get("type") == "textarea" else "input"
                    out += [f'[data-testid="{w}"] {tag}[name="{f["name"]}"]', f'{tag}[name="{f["name"]}"]']
    else:
        if q:
            out += [f"role=button[name={q}]", f"role=link[name={q}]", f'text="{q}"', f'[aria-label*="{q}"]']
        for n, c in comps:
            w = wrapper_testid(spec, route, n)
            if c.get("type") == "navbar":
                back = c.get("back") if isinstance(c.get("back"), dict) else {}
                if q and (q in str(back.get("label") or "返回") or re.search(r"返回|上一頁|back", q, re.I)):
                    out.append("testid=nav-back")
                continue
            if c.get("type") == "voice_input" and q and c.get("retry_label") and (q in c["retry_label"] or c["retry_label"] in q):
                out += [f'[data-testid="{w}"] [data-testid="voice-retry"]', "testid=voice-retry"]
                continue
            if c.get("type") == "voice_input" and (_VOICE.search(q or sel) or (q and q in str(c.get("label") or ""))):
                out += [f'[data-testid="{w}"] [data-testid="voice-btn"]', "testid=voice-btn"]
            if c.get("type") == "photo_capture" and (_CAMERA.search(q or sel) or (q and q in str(c.get("label") or ""))):
                out += [f'[data-testid="{w}"] [data-testid="photo-btn"]', "testid=photo-btn"]
            texts = _comp_texts(c)
            hit = bool(q) and any(q and (q in t or t in q) for t in texts if t)
            voice = c.get("type") == "voice_input" and (_VOICE.search(q or sel) or hit)
            camera = c.get("type") == "photo_capture" and (_CAMERA.search(q or sel) or hit)
            if not (hit or voice or camera):
                continue
            if not w:
                continue
            if c.get("type") in ("hero", "card_grid", "list") and q:
                out += [f'[data-testid="{w}"] >> text={q}']
            out += [f'[data-testid="{w}"] button', f'[data-testid="{w}"] a']
        if q:
            out += [f"text={q}"]
    seen, uniq = {NTH_RE.sub("", sel)}, []
    for c in out:
        if c not in seen and not syntax_error(c):
            seen.add(c)
            uniq.append(c)
    return uniq[:10]


def repair(steps: list[dict], res: dict, spec: Optional[dict], tool: Callable, url: str, out_dir: Path,
           rounds: int = 2) -> tuple[list[dict], dict, list[dict]]:
    """Fix selectors that found nothing on the real page; rerun after each fix. Returns (steps, result, fixes)."""
    fixes: list[dict] = []
    off = 0 if (steps and steps[0].get("action") == "goto") else 1
    for k in range(rounds):
        rs = res.get("steps") or []
        bad = next((i for i, st in enumerate(steps) if st.get("action") in SELECTOR_ACTIONS
                    and i + off < len(rs) and not rs[i + off].get("ok") and LOCATE_ERR.search(str(rs[i + off].get("error") or ""))), None)
        if bad is None:
            break
        cands = candidates(steps[bad], spec, _route_at(steps, bad))
        if not cands:
            break
        probe = [dict(st) for st in steps[:bad]] + [{"action": "assert_count", "selector": c, "value": ">=1", "note": "repair"} for c in cands]
        try:
            pr = tool(url, probe, str(out_dir / f"repair{k}"))
        except Exception:
            break
        poff = 0 if (probe and probe[0].get("action") == "goto") else 1
        prs = pr.get("steps") or []
        pick = None
        for j, c in enumerate(cands):
            r = prs[bad + poff + j] if bad + poff + j < len(prs) else {}
            if r.get("ok") and (steps[bad].get("action") != "click" or any(b.get("visible") for b in (r.get("boxes") or [{"visible": True}]))):
                pick = c
                break
        if not pick:
            break
        fixes.append({"step": bad, "from": steps[bad].get("selector"), "to": pick, "why": "實際畫面上找不到原本的選取器"})
        steps = [dict(st) for st in steps]
        steps[bad]["selector"] = pick
        try:
            res = tool(url, steps, str(out_dir / f"rerun{k}"))
        except Exception:
            break
    return steps, res, fixes


def prepare(steps: list[dict], inv: dict[str, dict]) -> tuple[list[dict], list[dict]]:
    """Before running: normalise every selector (syntax) without losing its target, click the control inside a component wrapper,
    and use the inventory when it reports controls. A step whose selector cannot be fixed safely gets st["unusable"] = reason."""
    out, fixes = [], []
    for i, st in enumerate(steps):
        st = dict(st)
        if st.get("action") in SELECTOR_ACTIONS or (st.get("action") == "wait" and st.get("selector")):
            new, why = normalize(st.get("selector"))
            if why:
                fixes.append({"step": i, "from": st.get("selector"), "to": new, "why": why})
            if new:
                st["selector"] = new
            else:
                st["unusable"] = why
            if new and st.get("action") == "click":
                inner = wrapper_click(new)
                if inner:
                    fixes.append({"step": i, "from": new, "to": inner, "why": "testid 是元件外層的 div，改點裡面的按鈕／連結"})
                    st["selector"] = inner
            r = resolve_with_inventory(st, inv.get(_route_at(steps, i))) if new else None
            if r:
                fixes.append({"step": i, "from": st["selector"], "to": r[0], "why": r[1]})
                st["selector"] = r[0]
        if st.get("action") == "assert_order" and isinstance(st.get("value"), list):
            st["value"] = [normalize(v)[0] or v for v in st["value"]]
        out.append(st)
    return out, fixes


def _strings(o: Any) -> list[str]:
    if isinstance(o, dict):
        return [x for v in o.values() for x in _strings(v)]
    if isinstance(o, list):
        return [x for v in o for x in _strings(v)]
    return [str(o)] if isinstance(o, (str, int, float)) and not isinstance(o, bool) else []


def page_collections(spec: Optional[dict], page: Optional[dict]) -> dict:
    """The data_model collections a spec page shows or changes (any string in the page that names a collection)."""
    dm = (spec or {}).get("data_model")
    if not isinstance(dm, dict) or not page:
        return {}
    used = set(_strings(page)) & set(dm)
    return {k: dm[k] for k in sorted(used)}


def plan_key(c_type: str, description: str, spec: Optional[dict], steps: list[dict]) -> str:
    """Fingerprint of what a plan depends on: the criterion text, the spec pages it visits (+ app_name / nav) and the mock data
    those pages show (test6 AC-3: UIUX replaced 「Machine Learning」 in the history data, the page structure stayed the same,
    and the reused plan still asserted the old title)."""
    routes = sorted({_route_at(steps, i + 1) for i, st in enumerate(steps) if st.get("action") == "goto"} or {"/"})
    pages = [spec_page(spec, r)[1] for r in routes]
    data = [page_collections(spec, p) for p in pages]
    blob = json.dumps([c_type, description, routes, pages, data, (spec or {}).get("app_name"), (spec or {}).get("nav")],
                      ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha1(blob.encode()).hexdigest()[:16]


def spec_values(spec: Optional[dict]) -> str:
    """Every string the spec holds (pages, nav, mock data, copy), one per line, for "is this value still in the spec" checks."""
    sp = spec or {}
    return "\n".join(_strings([sp.get("app_name"), sp.get("nav"), sp.get("pages"), sp.get("data_model")]))


def plan_values(steps: list[dict]) -> list[str]:
    """The concrete texts a plan relies on: typed / selected / asserted values and the names it clicks."""
    out = []
    for st in steps:
        a = st.get("action")
        if st.get("auto_confirm"):                      # added by the program, not taken from the spec
            continue
        if a in ("fill", "select", "assert_text", "assert_value") and isinstance(st.get("value"), (str, int, float)):
            out.append(str(st["value"]).strip())
        if a in ("click", "assert_visible", "assert_count", "fill", "select") and st.get("selector"):
            out.append(label_of(st["selector"]))
    return list(dict.fromkeys(v for v in out if len(v) >= 2))


def plan_anchors(steps: list[dict], spec: Optional[dict]) -> list[str]:
    """Plan values that come from the spec (mock data, labels). If one of them later disappears from the spec, the plan is stale."""
    blob = spec_values(spec)
    return [v for v in plan_values(steps) if v in blob]


def stale_values(anchors: list[str], spec: Optional[dict]) -> list[str]:
    blob = spec_values(spec)
    return [v for v in anchors or [] if v not in blob]


# ------------------------------------------------------------------ confirmation dialogs
CONFIRM_SEL = '[data-testid=confirm-dialog] button:has-text("確定")'     # poc-runtime RowActions: role=dialog, buttons 返回／確定
_CONFIRM_OK = re.compile(r"^(確定|確認|是|好|OK|Yes|確定刪除|確認刪除|確定移除|確認送出|確定送出)[！!。]?$", re.I)
_CONFIRM_NO = re.compile(r"^(返回|取消|否|不要|不用了|Cancel|No|關閉)$", re.I)


def confirm_actions(spec: Optional[dict], route: str) -> dict[str, str]:
    """{label: question} of the row actions on a spec page that ask before running (row_actions[].confirm)."""
    out: dict[str, str] = {}

    def walk(o: Any) -> None:
        if isinstance(o, dict):
            for a in o.get("row_actions") or []:
                if isinstance(a, dict) and a.get("confirm") and a.get("kind") != "navigate" and a.get("label"):
                    out[str(a["label"]).strip()] = str(a["confirm"])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(spec_page(spec, route)[1] or {})
    return out


def _confirms(st: Optional[dict]) -> bool:
    sel = str((st or {}).get("selector") or "")
    return (st or {}).get("action") == "click" and ("confirm-dialog" in sel or bool(_CONFIRM_OK.match(label_of(sel))))


def add_confirm_steps(steps: list[dict], spec: Optional[dict]) -> tuple[list[dict], list[str]]:
    """A click on a row action that asks first (spec row_actions[].confirm) only opens the dialog: add the click on 「確定」 the
    plan left out (test6 AC-7: 「點刪除後紀錄移除」 stopped at 「確定要刪除這筆紀錄嗎？」 for three rounds)."""
    out, added = [], []
    for i, st in enumerate(steps):
        out.append(st)
        if st.get("action") != "click" or _confirms(st) or _confirms(steps[i + 1] if i + 1 < len(steps) else None):
            continue
        acts = confirm_actions(spec, _route_at(steps, i))
        q = acts.get(label_of(st.get("selector")))
        if q:
            out.append({"action": "click", "selector": CONFIRM_SEL, "expect_change": True, "auto_confirm": True,
                        "note": f"auto: 按確認框的「確定」（{q[:30]}）"})
            added.append(q)
    return out, added


def confirm_after_run(steps: list[dict], res: dict) -> list[tuple[int, str]]:
    """Seen on the page instead of the spec: right after a click, a confirm button and a cancel button appeared together (a dialog)
    and the plan does not press it next. Returns [(index of the click in steps, selector of the confirm button)]."""
    rs = res.get("steps") or []
    off = 0 if steps and steps[0].get("action") == "goto" else 1
    out = []
    for i, st in enumerate(steps):
        nxt = steps[i + 1] if i + 1 < len(steps) else None
        if st.get("action") != "click" or st.get("auto_confirm") or _confirms(st) or _confirms(nxt) \
                or (nxt or {}).get("action") in ("fill", "select", "upload"):
            continue
        after = rs[i + off] if 0 <= i + off < len(rs) else None
        before = rs[i + off - 1] if 0 <= i + off - 1 < len(rs) else {}
        if not after or not after.get("ok"):
            continue
        seen = {(c.get("name"), c.get("scope")) for c in before.get("controls") or []}
        new = [c for c in after.get("controls") or [] if (c.get("name"), c.get("scope")) not in seen]
        ok = next((c for c in new if _CONFIRM_OK.match(str(c.get("name") or "").strip())), None)
        if not ok or not any(_CONFIRM_NO.match(str(c.get("name") or "").strip()) for c in new):
            continue
        name, scope = str(ok["name"]).strip(), ok.get("scope")
        out.append((i, f'[data-testid={scope}] button:has-text("{name}")' if scope else f'role=button[name="{name}"]'))
    return out
