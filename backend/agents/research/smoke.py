"""Feature audit → acceptance results (PM 12/19, POC quality item 1).

Every acceptance round, Dev B's audit (poc-runtime/pocrt/audit.py) operates every link / button / field of the built POC. Each audited
control becomes one synthetic CriterionResult (no schema change; agreed with the architect):
  criterion_id  SMOKE-1, SMOKE-2…   (page order, then control order)
  note          「<outcome>｜<on-screen name>｜<explanation>」   (backend/app/trial_notes.py parses this)
  status/owner  works → pass; no_effect / error / dead_link → fail + dev;
                nav_only_action → fail + uiux when the DesignSpec has no component that can do the promised action, else fail + dev.
One entry per checked control INCLUDING works, so 「可用功能 N/M」 = works / control entries (= the audit's usable / total; a field
only gets an entry when it errors). Skipped controls get none. Plus one page-level entry per fake feature page (pages[].issues
fake_feature_page): 「fake_page｜<promised action>｜<explanation>」, fail, uiux (spec page lacks the component) or dev; not in N/M.
The page's DOM overrules the audit's wording-based guess (test7 /remind): when the page really has a component that can do the
promised action (pages[].comps = its data-component values, or the testids of controls the audit operated there, see dom_components),
a fake_feature_page gets no entry and a nav_only_action to it counts as works; both are listed in summary["dismissed"].
Audit result with an "error" key → no audit happened → no SMOKE entries, the report is unchanged.
A field "error" that is the audit tool's own locator reaching something that is not an input (PM 2026-12-21, club project SMOKE-1
「搜尋」: 「Node is not an <input>, <textarea> or <select> element」) says nothing about the POC: no entry, listed in
summary["skipped_fields"] with the reason instead (only input / textarea / select — or role searchbox / textbox — count as fields).
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Callable, Optional

from shared.schemas import CriterionResult

from ..pm.scope import components_for

Auditor = Callable[..., dict]
BAD = ("no_effect", "error", "dead_link")
_WHY = {"no_effect": "按了畫面沒有任何變化", "error": "操作時出錯", "dead_link": "連到不存在或空白的頁面",
        "nav_only_action": "按鈕承諾的動作沒有做，只是換頁"}


def default_auditor() -> Optional[Auditor]:
    root = os.getenv("POC_RUNTIME_DIR") or str(Path(__file__).resolve().parents[3] / "poc-runtime")
    if root not in sys.path:
        sys.path.insert(0, root)
    try:
        from pocrt.audit import audit_poc            # type: ignore
        return audit_poc
    except Exception:
        return None


def _route_re(pattern: str) -> re.Pattern:
    return re.compile("^" + re.sub(r":\w+", r"[^/]+", re.escape(pattern).replace(r"\:", ":")) + r"/?$")


def _page(spec: Optional[dict], route: str) -> Optional[dict]:
    path = (route or "/").split("?")[0].split("#")[-1] or "/"
    for p in (spec or {}).get("pages") or []:
        if _route_re(p.get("route") or "/").match(path):
            return p
    return None


# the audit's promise groups (audit.mjs GROUPS, named in the detail as 承諾「…」) → DesignSpec components that really do it
_DOERS = [
    (re.compile(r"匯出|下載"), {"export_download"}),
    (re.compile(r"複製|分享"), {"copy_button", "export_download"}),
    (re.compile(r"分析|生成|產生|摘要|翻譯|對話|聊天"), {"ai_result"}),
    (re.compile(r"辨識|拍照|掃描|上傳"), {"photo_capture"}),
    (re.compile(r"語音"), {"voice_input"}),
    (re.compile(r"儲存|新增|送出|設定|建立|刊登|發送|求助"), {"form", "ai_result", "tag_editor", "photo_capture", "voice_input", "action_button"}),
    (re.compile(r"標籤"), {"tag_editor"}),
    (re.compile(r"刪除"), {"row_actions"}),
    (re.compile(r"提醒"), {"reminder"}),
]
_ACTION_TYPES = {"export_download", "copy_button", "ai_result", "photo_capture", "voice_input", "form", "tag_editor", "cart", "action_button",
                 "reminder"}


def _doers(label: str, detail: str) -> set[str]:
    m = re.search(r"承諾「([^」]+)」", detail or "")
    promise = m.group(1) if m else label
    want = set().union(*[types for pat, types in _DOERS if pat.search(promise)] or [set()])
    return want or (set(components_for(label)) & _ACTION_TYPES)


def spec_offers(label: str, route: str, to_route: str, spec: Optional[dict], detail: str = "") -> Optional[str]:
    """The DesignSpec component (on the button's page or its destination) that can do what the button promises, or None."""
    want = _doers(label, detail)
    for r in (route, to_route):
        p = _page(spec, r or "")
        for c in (p or {}).get("components") or []:
            if not isinstance(c, dict):
                continue
            t = "row_actions" if any(isinstance(a, dict) and a.get("kind") == "delete" for a in c.get("row_actions") or []) else c.get("type")
            if t in want:
                return t
    return None


# inner testids of the action components (template ui.jsx) → component type: a control the audit operated with one of these
# testids/scopes proves that component is really on that page (fallback when the audit does not report pages[].comps)
_INNER = [("ai-", "ai_result"), ("photo-", "photo_capture"), ("voice-", "voice_input"), ("export-", "export_download"),
          ("copy-", "copy_button"), ("tag-", "tag_editor"), ("action-", "action_button"), ("row-actions", "row_actions"),
          ("confirm-dialog", "row_actions"), ("cart", "cart"), ("form-", "form"), ("reminder", "reminder")]


def dom_components(audit: dict, route: str) -> Optional[set[str]]:
    """The component types really on the page at `route` (a pattern or a visited path): the audit's pages[].comps
    (data-component values in the DOM) when reported, plus those proven by the controls it operated there; None = unknown."""
    path = (route or "/").split("?")[0].split("#")[-1] or "/"
    found: set[str] = set()
    known = False
    for p in audit.get("pages") or []:
        pat = p.get("route") or "/"
        if pat == path or _route_re(pat).match(path):
            if isinstance(p.get("comps"), list):
                known = True
                found |= {str(x) for x in p["comps"]}
            path = pat
    for c in audit.get("controls") or []:
        if (c.get("route") or "/") != path:
            continue
        for tid in (c.get("testid"), c.get("scope")):
            t = str(tid or "")
            m = re.match(r"^.*-([a-z]+(?:_[a-z]+)*)-\d+$", t)   # the page's wrapper testid <route slug>-<type>-<n> (remind-ai_result-1);
            if m:                                               # never read by prefix: route /export → export-hero-1 is no export_download
                found.add(m.group(1))
            else:
                found |= {comp for pre, comp in _INNER if t.startswith(pre)}
    return found if (found or known) else None


# the tool's locator landed on a non-input / a node that went away: not evidence against the POC
_TOOL_MISS = re.compile(r"is not an? <input>|not an <input>, <textarea>|is not an? (?:input|textarea|select)\b"
                        r"|Element is not attached to the DOM|element was detached", re.I)


def tool_miss(c: dict) -> bool:
    return c.get("kind") == "field" and c.get("outcome") == "error" and bool(_TOOL_MISS.search(str(c.get("detail") or "")))


def _clip(t: str, n: int) -> str:
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def to_results(audit: dict, spec: Optional[dict]) -> tuple[list[CriterionResult], dict]:
    """(SMOKE results, summary {usable, total, issues:[str], page_issues:[str], truncated})."""
    out: list[CriterionResult] = []
    issues: list[str] = []
    dismissed: list[str] = []                         # audit flags overruled because the page's DOM really has the component
    skipped_fields: list[str] = []                    # the tool could not reach a real input: skipped with the reason, not a fail
    for c in audit.get("controls") or []:
        if not isinstance(c, dict):
            continue
        outcome = c.get("outcome")
        kind = c.get("kind")
        if tool_miss(c):
            skipped_fields.append(f"{c.get('route') or '/'}「{_clip(c.get('label') or c.get('testid') or '欄位', 20)}」："
                                  "巡檢工具定位到的不是輸入框（只認 input／textarea／select），這一格略過，不算 POC 的錯")
            continue
        if outcome == "skipped" or outcome not in ("works",) + BAD + ("nav_only_action",):
            continue
        if kind == "field" and outcome != "error":
            continue                                  # fields only count when broken (the audit's usable/total skips fields)
        label = _clip(c.get("label") or c.get("testid") or "（沒有名稱的控制項）", 30)
        route = c.get("route") or "/"
        detail = _clip(c.get("detail") or _WHY.get(outcome, ""), 90)
        where = f"（{route}）"
        status, owner = "pass", None
        if outcome in BAD:
            status, owner = "fail", "dev"
        elif outcome == "nav_only_action":
            on_dest = (dom_components(audit, c.get("to_route") or "") or set()) & _doers(label, c.get("detail") or "")
            if on_dest:                                   # the destination really has the component: it is offered there
                outcome = "works"
                detail = f"換到 {c.get('to_route')}，該頁有 {sorted(on_dest)[0]} 元件可以做到"
                dismissed.append(f"{route}「{label}」")
            else:
                has = spec_offers(label, route, c.get("to_route") or "", spec, c.get("detail") or "")
                status, owner = "fail", ("dev" if has else "uiux")
                detail += (f"；規格有 {has} 元件，按鈕沒有接上它" if has else "；設計規格沒有能做到這個動作的元件")
        note = f"{outcome}｜{label}｜{detail}{where}"
        out.append(CriterionResult(criterion_id=f"SMOKE-{len(out) + 1}", status=status, owner=owner, note=note[:300]))
        if status == "fail":
            issues.append(note)
    controls = list(out)
    # a page only reached through navigation links but presented as a feature (「前往筆記匯出」 → a text-only /export): the links
    # themselves "work", the page is the fake — one page-level entry per fake page: 「fake_page｜<promised action>｜<explanation>」,
    # listed as not implemented on the trial screen but NOT part of 可用功能 N/M (controls only, = the audit's usable/total)
    for p in audit.get("pages") or []:
        for i in p.get("issues") or []:
            if not str(i).startswith("fake_feature_page"):
                continue
            m = re.search(r"「([^」]+)」功能的入口(?:（例如「([^」]+)」）)?", i)
            promise, example = (m.group(1), m.group(2) or "") if m else ("", "")
            route = p.get("route") or "/"
            sp = _page(spec, route)
            name = _clip((sp or {}).get("name") or route, 20)
            promise = promise or "功能"
            want = _doers(example, f"承諾「{promise}」")
            dom = dom_components(audit, route)
            if dom and dom & want:                    # the component is in the DOM (test7 /remind had ai_result): not a fake page
                dismissed.append(f"{route}「{promise}」")
                continue
            has = next((c.get("type") for c in (sp or {}).get("components") or [] if isinstance(c, dict) and c.get("type") in want), None)
            # "not built" only when the audit listed the page's data-components; otherwise say what was actually observed
            missing = "畫面沒有做出來" if isinstance(p.get("comps"), list) else "巡檢在這頁沒有找到它"
            detail = (f"「{name}」頁被當成「{promise}」功能的入口" + (f"（例如「{example}」）" if example else "") + "，頁面上卻沒有能做到的元件"
                      + (f"；規格有 {has} 元件，{missing}" if has else "；設計規格這頁也沒有對應元件"))
            note = f"fake_page｜{promise}｜{detail}（{route}）"
            out.append(CriterionResult(criterion_id=f"SMOKE-{len(out) + 1}", status="fail", owner="dev" if has else "uiux", note=note[:300]))
            issues.append(note)
    usable = sum(r.status == "pass" for r in controls)
    page_issues = [f"{p.get('route')}：{i}" for p in audit.get("pages") or [] for i in p.get("issues") or []
                   if not str(i).startswith("fake_feature_page")]
    return out, {"usable": usable, "total": len(controls), "fake_pages": len(out) - len(controls), "issues": issues, "page_issues": page_issues,
                 "dismissed": dismissed, "skipped_fields": skipped_fields, "truncated": bool(audit.get("truncated")),
                 "elapsed_sec": audit.get("elapsed_sec")}


def run_audit(preview_url: str, spec: Optional[dict], source: Optional[str], auditor: Auditor,
              time_limit: float = 60) -> Optional[dict]:
    try:
        res = auditor(preview_url, spec=spec, time_limit=time_limit) if spec else \
            auditor(preview_url, source=source, time_limit=time_limit)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    return res if isinstance(res, dict) else None
