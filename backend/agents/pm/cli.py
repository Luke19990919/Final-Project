"""Test #0 from the command line.

Usage (from the repo root):
  python -m backend.agents.pm.cli "大學生二手教科書交換平台"                # you answer the questions
  python -m backend.agents.pm.cli "大學生二手教科書交換平台" --auto first   # always pick the first option
  python -m backend.agents.pm.cli "大學生二手教科書交換平台" --auto persona # a cheap model plays the user
  LLM_MOCK=1 python -m backend.agents.pm.cli "…" --auto first              # offline
Options: --out brief.json  writes the IdeaBrief to a file
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid

from ..common import complete_json, project_cost
from . import prompts
from .agent import run

PERSONA = "國立大學大二學生，常在臉書社團買二手課本，覺得找書很花時間；希望先做同校版本，面交就好，用手機瀏覽。"


def _labels(q: dict) -> list[str]:
    """Option texts: options are {label, desc} (or plain strings in old data)."""
    return [o.get("label", "") if isinstance(o, dict) else str(o) for o in q.get("options") or []]


def _ask_human(questions: list[dict]) -> dict:
    answers = {}
    for q in questions:
        print(f"\n{q['text']}")
        for i, o in enumerate(q.get("options") or [], 1):
            print(f"  {i}. {_labels(q)[i - 1]}" + (f"（{o['desc']}）" if isinstance(o, dict) and o.get("desc") else ""))
        raw = input("Enter a number, or type your own answer (s = skip): ").strip()
        labels = _labels(q)
        answers[q["id"]] = "__skip__" if raw.lower() == "s" else labels[int(raw) - 1] if raw.isdigit() and 1 <= int(raw) <= len(labels) else raw
    return answers


def _ask_persona(state: dict, questions: list[dict], persona: str = PERSONA) -> dict:
    sys_msg = prompts.PERSONA_SYSTEM.format(idea=state["idea"], persona=persona)
    qs = json.dumps([{"id": q["id"], "text": q["text"], "options": _labels(q)} for q in questions], ensure_ascii=False)
    out = complete_json([{"role": "system", "content": sys_msg}, {"role": "user", "content": qs}],
                        tier="cheap", agent="pm-sim-user", state=state, max_tokens=800,
                        mock_response={"answers": {q["id"]: _labels(q)[0] for q in questions}})
    return out.get("answers", {})


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("idea")
    ap.add_argument("--auto", choices=["first", "persona"])
    ap.add_argument("--out")
    args = ap.parse_args(argv)

    state: dict = {"project_id": f"cli-{uuid.uuid4().hex[:6]}", "idea": args.idea}
    turns = 0
    while True:
        turns += 1
        state = run(state)
        if not state.get("awaiting_user"):
            break
        qs = state["pm"]["pending_questions"]
        print(f"\n===== #0 round {state['pm']['round']} questions ({len(qs)}) =====")
        if args.auto == "first":
            answers = {q["id"]: _labels(q)[0] for q in qs}
        elif args.auto == "persona":
            answers = _ask_persona(state, qs)
        else:
            answers = _ask_human(qs)
        for q in qs:
            print(f"  Q: {q['text']}  →  A: {answers.get(q['id'], '')}")
        state["pm"]["answers"] = answers

    brief = state["idea_brief"]
    print(f"\n===== IdeaBrief (produced on #0 turn {turns}) =====")
    print(json.dumps(brief, ensure_ascii=False, indent=2))
    issues = state["pm"].get("brief_issues") or []
    print(f"\nQuality check: {'qualified' if not issues else 'issues remain'}")
    for i in issues:
        print(f"  - {i}")
    calls = state.get("llm_usage", [])
    print(f"LLM calls: {len(calls)}, tokens in/out "
          f"{sum(c['prompt_tokens'] for c in calls)}/{sum(c['completion_tokens'] for c in calls)}, "
          f"cost ${project_cost(state['project_id']):.4f}, "
          f"time {sum(c['latency_ms'] for c in calls) / 1000:.1f}s")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(brief, f, ensure_ascii=False, indent=2)
        print(f"Wrote {args.out}")
    return 0 if not issues else 1


if __name__ == "__main__":
    sys.exit(main())
