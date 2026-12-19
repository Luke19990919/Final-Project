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
Audit result with an "error" key → no audit happened → no SMOKE entries, the report is unchanged.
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
]
_ACTION_TYPES = {"export_download", "copy_button", "ai_result", "photo_capture", "voice_input", "form", "tag_editor", "cart", "action_button"}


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


def _clip(t: str, n: int) -> str:
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    return t if len(t) <= n else t[: n - 1] + "…"


def to_results(audit: dict, spec: Optional[dict]) -> tuple[list[CriterionResult], dict]:
    """(SMOKE results, summary {usable, total, issues:[str], page_issues:[str], truncated})."""
    out: list[CriterionResult] = []
    issues: list[str] = []
    for c in audit.get("controls") or []:
        outcome = c.get("outcome")
        kind = c.get("kind")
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
            has = next((c.get("type") for c in (sp or {}).get("components") or [] if isinstance(c, dict) and c.get("type") in want), None)
            detail = (f"「{name}」頁被當成「{promise}」功能的入口" + (f"（例如「{example}」）" if example else "") + "，頁面上卻沒有能做到的元件"
                      + (f"；規格有 {has} 元件，畫面沒有做出來" if has else "；設計規格這頁也沒有對應元件"))
            note = f"fake_page｜{promise}｜{detail}（{route}）"
            out.append(CriterionResult(criterion_id=f"SMOKE-{len(out) + 1}", status="fail", owner="dev" if has else "uiux", note=note[:300]))
            issues.append(note)
    usable = sum(r.status == "pass" for r in controls)
    page_issues = [f"{p.get('route')}：{i}" for p in audit.get("pages") or [] for i in p.get("issues") or []
                   if not str(i).startswith("fake_feature_page")]
    return out, {"usable": usable, "total": len(controls), "fake_pages": len(out) - len(controls), "issues": issues, "page_issues": page_issues,
                 "truncated": bool(audit.get("truncated")), "elapsed_sec": audit.get("elapsed_sec")}


def run_audit(preview_url: str, spec: Optional[dict], source: Optional[str], auditor: Auditor,
              time_limit: float = 60) -> Optional[dict]:
    try:
        res = auditor(preview_url, spec=spec, time_limit=time_limit) if spec else \
            auditor(preview_url, source=source, time_limit=time_limit)
    except Exception as e:
        return {"error": f"{type(e).__name__}: {e}"}
    return res if isinstance(res, dict) else None
