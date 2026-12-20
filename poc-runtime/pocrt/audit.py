"""Feature audit of a built POC: operate every interactive element of every page and report what it really does.

    audit_poc(url, routes=None, source=None, time_limit=60, max_controls=80) -> dict
    CLI: python -m pocrt.audit <preview url> [<poc source dir>]

On failure/timeout it RETURNS {..., "error": "<reason>"} (never raises); treat a result with "error" as "no audit".
A control without readable text gets a fallback label like 「第 2 個按鈕（頁面標題）」 (or its img alt / title).
Result: {usable, total, skipped, fake_feature_pages:[route], pages:[{route, visit, ok, issues:[str]}],
         controls:[{route, label, kind(link|button|field), testid, scope, outcome, detail, to_route}],
         elapsed_sec, truncated}
Control outcomes: works | no_effect | error | dead_link | nav_only_action | skipped   (field controls: works | error).
`usable`/`total` count action controls (links and buttons) that were actually checked; fields and skipped ones are not counted.
Page issues start with a code: fake_feature_page (a navigation link led here for an action the page does not offer; reported once per page), route_redirected, blank_page, placeholder_text, horizontal_overflow, console_error, not_audited.
"""
from __future__ import annotations
import json, re, subprocess, sys
from pathlib import Path

_DIR = Path(__file__).resolve().parents[1] / "screenshot"
_ROUTE = re.compile(r'<Route\s+path=(?:"|\')([^"\']+)(?:"|\')')


def routes_from_source(source: Path | str) -> list[dict]:
    """[{pattern, visit}] from <Route path=...> in src/generated/App.jsx; ':id' filled with the first record id of mock.json."""
    src = Path(source)
    app = (src / "src/generated/App.jsx").read_text(encoding="utf-8")
    ids = []
    mock = src / "src/generated/mock.json"
    if mock.exists():
        try:
            ids = [r["id"] for rows in json.loads(mock.read_text(encoding="utf-8")).values() for r in rows if isinstance(r, dict) and "id" in r][:1]
        except Exception:
            ids = []
    one = str(ids[0]) if ids else "1"
    out, seen = [], set()
    for p in _ROUTE.findall(app):
        if p == "*" or p in seen:
            continue
        seen.add(p)
        out.append({"pattern": p, "visit": re.sub(r":\w+", one, p)})
    return out


def routes_from_spec(spec: dict) -> list[dict]:
    dm = spec.get("data_model") or {}
    first = next((r["id"] for body in dm.values() for r in (body or {}).get("rows", []) if "id" in r), 1)
    out = []
    for i, p in enumerate(spec.get("pages") or []):
        route = p.get("route") or ("/" if i == 0 else f"/page{i}")
        out.append({"pattern": route, "visit": re.sub(r":\w+", str(first), route)})
    return out


def audit_poc(url: str, routes: list[dict] | None = None, source: Path | str | None = None, spec: dict | None = None,
              time_limit: float = 60, max_controls: int = 80, default_lang: str | None = "zh") -> dict:
    def failed(msg: str) -> dict:   # never raise: callers treat a result with "error" as "no audit was done"
        return {"usable": 0, "total": 0, "skipped": 0, "pages": [], "controls": [], "elapsed_sec": 0, "truncated": False, "fake_feature_pages": [], "error": msg}
    try:
        if routes is None:
            routes = routes_from_spec(spec) if spec else routes_from_source(source) if source else [{"pattern": "/", "visit": "/"}]
        payload = {"url": url, "routes": routes, "time_limit_ms": int(time_limit * 1000), "max_controls": max_controls, "no_default_lang": default_lang is None}
        p = subprocess.run(["node", str(_DIR / "audit.mjs")], input=json.dumps(payload), capture_output=True, text=True,
                           timeout=time_limit + 60, cwd=_DIR)
        if p.returncode != 0:
            return failed((p.stderr or p.stdout)[-1500:] or f"audit.mjs exit {p.returncode}")
        return json.loads(p.stdout)
    except subprocess.TimeoutExpired:
        return failed(f"audit timed out after {time_limit + 60:.0f}s")
    except Exception as e:                  # missing node, unreadable source, bad JSON, ...
        return failed(f"{type(e).__name__}: {e}"[:500])


def summarize(res: dict) -> str:
    lines = [f"可用 {res['usable']}/{res['total']}（略過 {res.get('skipped', 0)}），耗時 {res.get('elapsed_sec')} 秒" + ("，已因上限截斷" if res.get("truncated") else "")]
    for pg in res["pages"]:
        if not pg["ok"]:
            lines.append(f"頁面 {pg['route']}：" + "；".join(pg["issues"] or ["有控制項不可用"]))
    for c in res["controls"]:
        if c["outcome"] not in ("works", "skipped"):
            lines.append(f"  [{c['outcome']}] {c['route']}「{c['label']}」{c['detail']}")
    return "\n".join(lines)


if __name__ == "__main__":
    url = sys.argv[1]
    res = audit_poc(url, source=sys.argv[2] if len(sys.argv) > 2 else None)
    print(summarize(res)); print(json.dumps(res, ensure_ascii=False)[:0])


AUDIT_KEYS = ("route", "label", "to_route", "outcome", "kind", "testid", "detail")


def save_audit(store, project_id: str, version: str, result: dict) -> bool:
    """Keep the controls of an audit next to the version (poc_meta.json -> `audit_controls`, plus `audit_summary`) so later steps
    (trial card, step 9 'what can I click here') read facts instead of re-running the audit. Returns False (and writes nothing)
    when the audit failed (result has "error") or the version does not exist. Never raises."""
    try:
        if not isinstance(result, dict) or result.get("error"):
            return False
        info = store.get(project_id, version)
        if not (info.path / "poc_meta.json").exists():
            return False
        meta = store.read_meta(info)
        meta["audit_controls"] = [{k: c.get(k) for k in AUDIT_KEYS} for c in result.get("controls", [])]
        meta["audit_summary"] = {"usable": result.get("usable"), "total": result.get("total"), "skipped": result.get("skipped"),
                                 "truncated": bool(result.get("truncated")), "fake_feature_pages": result.get("fake_feature_pages", [])}
        store.write_meta(info, meta)
        return True
    except Exception:  # noqa: BLE001
        return False
