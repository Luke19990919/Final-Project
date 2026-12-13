"""Summarize vocabulary gaps recorded in builds (custom-component phase 0).
    python3 -m pocrt.gaps [versions_dir]     -> counts of the needs that exceeded the component vocabulary"""
from __future__ import annotations
import json, sys
from collections import Counter
from pathlib import Path
from .paths import VERSIONS_DIR


def collect(root: Path | None = None) -> list[dict]:
    out = []
    for meta in sorted(Path(root or VERSIONS_DIR).glob("*/v*/poc_meta.json")):
        try:
            m = json.loads(meta.read_text(encoding="utf-8"))
        except Exception:
            continue
        for g in m.get("vocabulary_gaps") or []:
            out.append({**g, "project_id": meta.parent.parent.name, "version": meta.parent.name})
    return out


def summarize(gaps: list[dict]) -> list[tuple[str, int]]:
    """Latest version per project only, so re-builds do not inflate counts."""
    latest: dict[str, str] = {}
    for g in gaps:
        if int(g["version"][1:]) > int(latest.get(g["project_id"], "v0")[1:]):
            latest[g["project_id"]] = g["version"]
    c = Counter(f"{g['kind']}｜{g['name']}" for g in gaps if latest[g["project_id"]] == g["version"])
    return c.most_common()


if __name__ == "__main__":
    gs = collect(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    for name, n in summarize(gs) or [("（沒有缺口紀錄）", 0)]:
        print(f"{n:3d}  {name}")
