"""只重跑 #2 的規則（不呼叫模型）：拿資料庫裡真的 design_spec（模型當時的輸出）＋idea_brief，重新走 design_problems 的本地修正
＋_build_spec（版面、首頁骨架、欄位規則、風格個性），輸出新的 spec。資料庫只讀。

用法（repo 根目錄）：
  backend/.venv/bin/python -m backend.agents.uiux.eval.rerun_specs data/test8.db:prj_e5b6691fd9 … [--out design/poc_skeletons/samples]
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

from backend.agents.uiux import agent

ROOT = Path(__file__).resolve().parents[4]


def _load(db: str, pid: str) -> tuple[dict, dict]:
    con = sqlite3.connect(f"file:{ROOT / 'backend' / db if not Path(db).is_absolute() else db}?mode=ro", uri=True)
    q = lambda t: next((json.loads(r[0]) for r in con.execute(
        "select data from artifacts where project_id=? and type=? order by version desc limit 1", (pid, t))), None)
    idea = next((r[0] for r in con.execute("select idea from projects where id=?", (pid,))), "")
    spec, brief = q("design_spec"), q("idea_brief") or {}
    if spec is None:
        raise SystemExit(f"{db}:{pid} 沒有 design_spec")
    return spec, {"idea": idea, "idea_brief": brief, "project_id": pid}


def rerun(db: str, pid: str) -> dict:
    spec, state = _load(db, pid)
    out = rerun_spec(spec, state)
    out["source"] = f"{db}:{pid}（只重跑 #2 規則，沒有呼叫模型）"
    return out


def rerun_spec(spec: dict, state: dict) -> dict:
    """spec＝資料庫裡的 design_spec；state 至少要有 idea、idea_brief。"""
    notes = {o["id"]: str(o.get("rationale") or "").removeprefix("⭐ 建議｜") for o in spec.get("style_options") or []}
    rec = next((o["id"] for o in spec.get("style_options") or [] if agent.is_recommended(o)), "clean")
    d = agent.LLMDesign.model_construct(
        app_name=spec.get("app_name", ""), user_flow=spec.get("user_flow") or "flowchart LR", nav=spec.get("nav") or [],
        style_notes=notes, recommended_style=rec, summary="", changes=[],
        data_model={k: agent._Collection.model_validate(v) for k, v in (spec.get("data_model") or {}).items()},
        pages=[agent._Page.model_validate({k: v for k, v in p.items() if k in agent._Page.model_fields}) for p in spec["pages"]])
    b = state["idea_brief"]
    acs = b.get("acceptance_criteria") or []
    agent.design_problems(d, None, [c["id"] for c in acs], [c["description"] for c in acs],
                          agent.needs_voice(b), agent.needs_photo(b), lenient=True, ctx=agent.user_context(state))
    out = agent._build_spec(d, None, state)
    out["chosen_style"] = next((o for o in out["style_options"] if o["id"] == rec), out["style_options"][0])
    return out


def main(argv: list[str]) -> None:
    out_dir = None
    if "--out" in argv:
        i = argv.index("--out")
        out_dir = ROOT / argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    for arg in argv:
        db, pid = arg.split(":")
        sp = rerun(db, pid)
        root = sp["pages"][0]
        print(f"{pid}｜{sp['app_name']}｜{sp['layout']['archetype']}／{sp['layout']['nav']}｜{sp['chosen_style']['name']}")
        print("   首頁：", [c["type"] + ("*" if c.get("lead") else "") + ("⇣" if c.get("placement") == "drawer" else "") for c in root["components"]])
        if out_dir:
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / f"{pid}.design_spec.json").write_text(json.dumps(sp, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1:])
