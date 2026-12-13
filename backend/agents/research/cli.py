"""Test #1 research from the command line.

From the repo root:
  python -m backend.agents.research.cli --brief brief.json      # use the IdeaBrief #0 produced
  python -m backend.agents.research.cli --demo                  # use the built-in Demo brief (second-hand textbook exchange)
  LLM_MOCK=1 python -m backend.agents.research.cli --demo       # fully offline
Output: --out-dir (default backend/agents/research/out/) gets research_report.json and research_report.md
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from pathlib import Path

from ..common import project_cost
from ..pm import mock as pm_mock
from .agent import run
from .report_md import to_markdown


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--brief")
    g.add_argument("--demo", action="store_true")
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "out"))
    args = ap.parse_args(argv)

    brief = pm_mock.BRIEF if args.demo else json.loads(Path(args.brief).read_text("utf-8"))
    state = {"project_id": f"cli-{uuid.uuid4().hex[:6]}", "idea_brief": brief}
    state = run(state, on_progress=print)

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "research_report.json").write_text(json.dumps(state["research_report"], ensure_ascii=False, indent=2), "utf-8")
    (out / "research_report.md").write_text(to_markdown(state["research_report"]), "utf-8")
    calls = state.get("llm_usage", [])
    print(f"\nStats: {json.dumps(state['research']['stats'], ensure_ascii=False)}")
    print(f"LLM calls: {len(calls)}, tokens in/out {sum(c['prompt_tokens'] for c in calls)}/"
          f"{sum(c['completion_tokens'] for c in calls)}, cost ${project_cost(state['project_id']):.4f}")
    print(f"Wrote {out / 'research_report.md'}")
    return 0 if not state["research"]["stats"]["issues"] else 1


if __name__ == "__main__":
    sys.exit(main())
