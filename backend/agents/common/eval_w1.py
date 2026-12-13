"""W1 completion check (real model): for each of the 3 eval cases, run #0 (a model plays the user) → #1 research once, and record the metrics.

W1 criteria: #0 produces a qualified IdeaBrief within 5 turns; the research report has ≥3 competitors and every pain point has a source (sourceless ones marked AI推測).

Usage (from the repo root; needs ANTHROPIC_API_KEY or GEMINI_API_KEY in the root .env):
  PYTHONPATH=. uv run --project backend python -m backend.agents.common.eval_w1                # all 3 cases
  PYTHONPATH=. uv run --project backend python -m backend.agents.common.eval_w1 --cases textbook
  LLM_MOCK=1 PYTHONPATH=. uv run --project backend python -m backend.agents.common.eval_w1 --mock   # check the script only
Output: backend/agents/common/eval_results/w1-<time>.json and .md

Cases come from backend/agents/uiux/eval/cases/*.json (read only): use its idea, and its handwritten idea_brief as the
"simulated user's" background (what they want), so the simulated user answers consistently; #0 never sees that brief.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

from ..pm import cli as pm_cli
from ..pm.agent import run as pm_run
from ..research.agent import run as research_run
from .llm import has_api_key, is_mock, model_for, provider

_HERE = Path(__file__).resolve().parent
CASES_DIR = _HERE.parents[0] / "uiux" / "eval" / "cases"
OUT_DIR = _HERE / "eval_results"


def _persona(case_brief: dict) -> str:
    u = (case_brief.get("target_users") or ["一般使用者"])[0]
    return (f"你是「{u}」。你心中想要的：痛點是 {('、'.join(case_brief.get('pain_points', [])[:3])) or '（沒特別想法）'}；"
            f"希望有的功能是 {('、'.join(case_brief.get('must_have', [])[:5])) or '（沒特別想法）'}；"
            f"限制是 {('、'.join(case_brief.get('constraints', [])[:3])) or '無'}。回答要符合這些想法，但用一般人的口吻。")


def _cost(usage: list[dict], since: int = 0) -> float:
    return round(sum(u["cost_usd"] for u in usage[since:]), 4)


def run_case(case: dict) -> dict:
    cs = case["state"]
    st: dict = {"project_id": f"w1-{case['id']}", "idea": cs["idea"]}
    persona = _persona(cs.get("idea_brief") or {})
    row: dict = {"id": case["id"], "title": case.get("title", "")}

    # ---- #0
    t0, turns = time.perf_counter(), 0
    try:
        while True:
            turns += 1
            tt = time.perf_counter()
            st = pm_run(st)
            row.setdefault("pm_turn_seconds", []).append(round(time.perf_counter() - tt, 1))   # what the user waits for each turn (persona time excluded)
            if not st.get("awaiting_user"):
                break
            qs = st["pm"]["pending_questions"]
            row.setdefault("questions_per_round", []).append(len(qs))
            st["pm"]["answers"] = pm_cli._ask_persona(st, qs, persona)
        b = st["idea_brief"]
        issues = st["pm"].get("brief_issues") or []
        acs = b["acceptance_criteria"]
        row["pm"] = {"turns": turns, "brief_ok": not issues, "issues": issues, "must_have": b["must_have"],
                     "ac_total": len(acs), "ac_functional": sum(a["type"] == "functional" for a in acs),
                     "ac_visual": sum(a["type"] == "visual" for a in acs),
                     "seconds": round(time.perf_counter() - t0, 1), "cost_usd": _cost(st.get("llm_usage", []))}
        brief = b
    except Exception as e:
        row["pm"] = {"error": f"{type(e).__name__}: {e}"[:300], "turns": turns, "seconds": round(time.perf_counter() - t0, 1)}
        brief = cs.get("idea_brief")          # #0 failed: use the case's brief so #1 can still be measured

    # ---- #1 research
    n0, t1 = len(st.get("llm_usage", [])), time.perf_counter()
    try:
        rs = research_run({"project_id": st["project_id"], "idea_brief": brief, "llm_usage": st.get("llm_usage", [])})
        r = rs["research_report"]
        pains = r["pain_points"]
        sourced = [p for p in pains if p["frequency"] > 0]
        row["research"] = {
            "competitors": len(r["competitors"]), "competitors_sourced": sum(1 for c in r["competitors"] if not c.get("ai_inferred")),
            "pain_points": len(pains), "pain_sourced": len(sourced),
            "pain_sourced_ratio": round(len(sourced) / len(pains), 2) if pains else 0.0,
            "evidence": sum(len(p["evidence"]) for p in sourced), "mvp": len(r["mvp_suggestions"]),
            "issues": rs["research"]["stats"].get("issues", []), "stats": rs["research"]["stats"],
            "seconds": round(time.perf_counter() - t1, 1), "cost_usd": _cost(rs.get("llm_usage", []), n0),
        }
        row["report"] = r
    except Exception as e:
        row["research"] = {"error": f"{type(e).__name__}: {e}"[:300], "seconds": round(time.perf_counter() - t1, 1)}

    # per-call latency (for latency strategy decisions): agent / tier / model / seconds / tokens
    row["calls"] = [{"agent": u["agent"], "tier": u["tier"], "model": u["model"], "s": round(u["latency_ms"] / 1000, 1),
                     "in": u["prompt_tokens"], "out": u["completion_tokens"], "retries": u.get("retries", 0),
                     "rl_ms": u.get("rate_limited_ms", 0), "ok": u["ok"]} for u in st.get("llm_usage", [])]
    p, rr = row["pm"], row["research"]
    row["w1_pass"] = {
        "pm": bool(p.get("brief_ok")) and p.get("turns", 99) <= 5,
        "research": "error" not in rr and rr["competitors"] >= 3 and not rr["issues"],
    }
    return row


def to_markdown(rows: list[dict], mode: str, stamp: str) -> str:
    md = [f"# W1 eval ({mode}, {stamp})", "",
          "| Case | #0 turns | brief qualified | AC (F/V) | #0 cost / time | Competitors (sourced) | Pain points sourced | #1 cost / time | W1 |",
          "|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        p, s = r["pm"], r["research"]
        pm_cell = f"❌ {p['error'][:40]}" if "error" in p else ("✅" if p["brief_ok"] else f"❌ {len(p['issues'])} issues")
        rs_cells = (["❌ " + s["error"][:40], "", ""] if "error" in s else
                    [f"{s['competitors']} ({s['competitors_sourced']})", f"{s['pain_sourced']}/{s['pain_points']} ({s['pain_sourced_ratio']:.0%})",
                     f"${s['cost_usd']} / {s['seconds']}s"])
        md.append(f"| {r['id']} | {p.get('turns', '—')} | {pm_cell} | {p.get('ac_functional', '—')}/{p.get('ac_visual', '—')} | "
                  f"${p.get('cost_usd', 0)} / {p.get('seconds')}s | {' | '.join(rs_cells)} | "
                  f"{'✅' if all(r['w1_pass'].values()) else '❌ ' + ','.join(k for k, v in r['w1_pass'].items() if not v)} |")
    total = sum(r["pm"].get("cost_usd", 0) + r["research"].get("cost_usd", 0) for r in rows)
    md += ["", f"Total cost ${total:.4f}"]
    for r in rows:
        issues = r["pm"].get("issues") or []
        if issues or r["research"].get("issues"):
            md += ["", f"## {r['id']} issues"] + [f"- #0: {i}" for i in issues] + [f"- #1: {i}" for i in r["research"].get("issues", [])]
    return "\n".join(md) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", nargs="*", help="case ids (default: all)")
    ap.add_argument("--mock", action="store_true", help="allow running in LLM_MOCK mode (checks the script only)")
    args = ap.parse_args(argv)
    if is_mock() and not args.mock:
        print("LLM_MOCK=1 is set; add --mock to confirm you only want to check the script.")
        return 2
    if not is_mock() and not has_api_key():
        print("No model API key (put ANTHROPIC_API_KEY or GEMINI_API_KEY in the repo-root .env). "
              "Use LLM_MOCK=1 ... --mock to check the script only.")
        return 2
    if not is_mock():
        print(f"provider={provider()}  cheap={model_for('cheap')}  default={model_for('default')}  vision={model_for('vision')}")
    cases = [json.loads(p.read_text("utf-8")) for p in sorted(CASES_DIR.glob("*.json"))]
    if args.cases:
        cases = [c for c in cases if c["id"] in args.cases]
    rows = []
    for c in cases:
        print(f"=== {c['id']}: {c.get('title', '')} ===", flush=True)
        rows.append(run_case(c))
        print(json.dumps({k: rows[-1][k] for k in ("pm", "research", "w1_pass")}, ensure_ascii=False, default=str)[:600])
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    mode = "mock" if is_mock() else "real"
    (OUT_DIR / f"w1-{mode}-{stamp}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2, default=str), "utf-8")
    md = to_markdown(rows, mode, stamp)
    (OUT_DIR / f"w1-{mode}-{stamp}.md").write_text(md, "utf-8")
    print(md)
    return 0 if all(all(r["w1_pass"].values()) for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
