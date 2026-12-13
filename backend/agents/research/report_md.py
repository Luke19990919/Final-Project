"""Render a ResearchReport as Markdown (for people to read / the PM to review)."""
from __future__ import annotations


def _cell(s: object) -> str:
    return str(s).replace("|", "／").replace("\n", " ")


def to_markdown(r: dict) -> str:
    out = [f"# Research report｜keywords: {'、'.join(r.get('keywords', []))}", "", "## Pain points", ""]
    for i, p in enumerate(r.get("pain_points", []), 1):
        tag = "（AI 推測）" if p["frequency"] == 0 else f"（{p['frequency']} sources）"
        out.append(f"### {i}. {p['summary']} {tag}")
        for e in p.get("evidence", []):
            src = f"[{e['source_type']}] {e['url']}" if e.get("url") else f"[{e['source_type']}]"
            out.append(f"> {e['quote']}\n>\n> — {src}\n")
    out += ["## Competitor comparison", "", "| Competitor | Features | Pricing | Strengths | Weaknesses | User complaints |", "|---|---|---|---|---|---|"]
    for c in r.get("competitors", []):
        name = f"[{_cell(c['name'])}]({c['url']})" if c.get("url") else _cell(c["name"])
        if c.get("ai_inferred"):
            name += "（AI 推測）"
        out.append(f"| {name} | {_cell('；'.join(c['features']))} | {_cell(c['pricing'])} | {_cell('；'.join(c['strengths']))} | "
                   f"{_cell('；'.join(c['weaknesses']))} | {_cell('；'.join(c['user_complaints'])) or '—'} |")
    out += ["", "## Opportunities", ""] + [f"- {o}" for o in r.get("opportunities", [])]
    out += ["", "## MVP suggestions", ""] + [f"- **{m['id']}｜{m['title']}**（{m['priority']}）：{m['rationale']}" for m in r.get("mvp_suggestions", [])]
    return "\n".join(out) + "\n"
