"""#2 UIUX Agent 評估：跑 cases/*.json → 自動評分（rubric.md 的 60 分）→ 寫報告。

    backend/.venv/bin/python -m backend.agents.uiux.eval.run_eval [case_id ...]
"""
from __future__ import annotations

import copy
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

from backend.agents.uiux import agent, prompts
from backend.agents.uiux.agent import LLMDesign, design_problems

HERE = Path(__file__).resolve().parent
CASES = HERE / "cases"
RESULTS = HERE / "results"
DEFAULT_MOCK = {"textbook": HERE.parent / "examples" / "demo_llm_output.json"}

PLACEHOLDER = re.compile(r"lorem|ipsum|todo|tbd|xxx|按鈕\s*\d|文字\s*\d|標題\s*\d|範例文字|placeholder", re.I)
# 只放「繁簡不同」的常用簡體字
SIMPLIFIED = set("这们说书页购选择时间个来对发车门东买卖单点费欢从为过还网络钱认证录际们级块颜设计订预约")


def _strings(x) -> list[str]:
    """只取字串「值」（不含 key），避免把欄位名 placeholder 當成占位字。"""
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for v in x.values() for s in _strings(v)]
    if isinstance(x, list):
        return [s for v in x for s in _strings(v)]
    return []


def _is_mock() -> bool:
    return os.getenv("LLM_MOCK", "").strip().lower() in {"1", "true", "yes"}


def _links(c: dict) -> list[str]:
    out = [c.get("to"), (c.get("cta") or {}).get("to"), (c.get("secondary_cta") or {}).get("to"), c.get("success_to")]
    out += [a.get("to") for a in c.get("actions") or []]
    out += [ra.get("to") for ra in c.get("row_actions") or [] if ra.get("kind") == "navigate"]
    out.append((c.get("checkout") or {}).get("success_to"))  # cart 送出後導向
    return [x for x in out if x]


def _match(route: str, to: str) -> bool:
    to = to.split("?")[0]  # /book?ref=:id → /book
    return route == to or bool(re.fullmatch(re.sub(r":\w+", r"[^/]+", route), to))


def _reachable(pages: list[dict]) -> int:
    routes = [p["route"] for p in pages]
    seen, todo = {"/"}, ["/"]
    while todo:
        r = todo.pop()
        page = next((p for p in pages if p["route"] == r), None)
        for c in (page or {}).get("components", []):
            if not isinstance(c, dict):
                continue
            for to in _links(c):
                for rt in routes:
                    if _match(rt, to) and rt not in seen:
                        seen.add(rt)
                        todo.append(rt)
    return len(seen & set(routes))


def score(spec: dict, state: dict, n_calls: int) -> dict:
    feats = prompts.features(state)
    pages = spec["pages"]
    d = LLMDesign.model_construct(**{**spec, "pages": [agent._Page(**p) for p in pages],
                                     "data_model": {k: agent._Collection(**v) for k, v in spec.get("data_model", {}).items()},
                                     "style_notes": {o["id"]: o.get("rationale", "") for o in spec.get("style_options", [])},
                                     "recommended_style": next((o["id"] for o in spec.get("style_options", []) if agent.is_recommended(o)), "clean")})
    acs = (state.get("idea_brief") or {}).get("acceptance_criteria") or []
    problems = design_problems(d, feats, [c["id"] for c in acs], [c["description"] for c in acs],
                               agent.needs_voice(state.get("idea_brief")), agent.needs_photo(state.get("idea_brief")),
                               ai_talk=agent.needs_ai_talk(state))
    covered = {p.get("maps_to_feature") for p in pages}
    states_ok = sum(1 for p in pages
                    if all(any(s.startswith(z) for s in p.get("states", [])) for z in ("空白", "載入中", "錯誤"))
                    and all(p.get("copy", {}).get(k) for k in ("empty", "loading", "error")))
    text = "\n".join(_strings({k: spec.get(k) for k in ("app_name", "pages", "nav")}))
    dirty = len(PLACEHOLDER.findall(text)) + sum(text.count(ch) for ch in SIMPLIFIED)
    try:
        from backend.agents.dev import codegen
        _, _, warns = codegen.generate(spec)
    except Exception as e:  # noqa: BLE001
        warns = [f"codegen 失敗：{e}"]
    reach = _reachable(pages)
    s = {
        "A1": max(0, 10 - 2 * len(problems)),
        "A2": {1: 5, 2: 3}.get(n_calls, 0),
        "B1": round(10 * len([f for f in feats if f in covered]) / max(1, len(feats)), 1),
        "B2": round(5 * sum(1 for p in pages if p.get("maps_to_feature") in feats) / max(1, len(pages)), 1),
        "C1": round(10 * states_ok / max(1, len(pages)), 1),
        "D1": round(10 * reach / max(1, len(pages)), 1),
        "E1": max(0, 5 - dirty),
        "E2": max(0, 5 - len(warns)),
    }
    return {"scores": s, "total": round(sum(s.values()), 1), "problems": problems, "warnings": warns,
            "pages": len(pages), "reachable": reach, "features": feats, "dirty": dirty}


def run_case(path: Path) -> dict:
    case = json.loads(path.read_text(encoding="utf-8"))
    cid = case["id"]
    mock_file = path.with_suffix(".mock.json") if path.with_suffix(".mock.json").exists() else DEFAULT_MOCK.get(cid)
    if _is_mock():
        if not mock_file:
            return {"id": cid, "title": case["title"], "skipped": "LLM_MOCK 下沒有這題的 mock 輸出，需要真模型"}
        os.environ["UIUX_MOCK_FILE"] = str(mock_file)
    state = copy.deepcopy(case["state"])
    t0 = time.time()
    try:
        state = agent.run(state)
    except Exception as e:  # noqa: BLE001
        return {"id": cid, "title": case["title"], "error": f"{type(e).__name__}: {e}"[:3000], "total": 0}
    finally:
        os.environ.pop("UIUX_MOCK_FILE", None)
    secs = time.time() - t0
    usage = [u for u in state.get("llm_usage", []) if u.get("agent") == "uiux"]
    spec = state["design_spec"]
    try:
        from shared.schemas.models import DesignSpec
        DesignSpec.model_validate(spec)
    except Exception as e:  # noqa: BLE001
        return {"id": cid, "title": case["title"], "error": f"schema 不通過：{e}"[:800], "total": 0}
    rec = next((o for o in spec["style_options"] if agent.is_recommended(o)), spec["style_options"][0])
    state.update(task="finalize", chosen_style=rec)
    final = agent.run(state)["design_spec"]
    r = score(final, case["state"], len(usage))
    models = [str(u.get("model") or "") for u in usage]
    lat = sorted((u.get("latency_ms") or 0) / 1000 for u in usage)
    upgraded = [m for m in models if "lite" not in m.lower()] if any("lite" in m.lower() for m in models) else []
    upgraded += [m for u, m in zip(usage, models) if "escalat" in str(u.get("tag") or "") and m not in upgraded]
    r.update(models=sorted(set(models)), upgraded=("是（" + ", ".join(sorted(set(upgraded))) + "）") if upgraded else "否",
             lat_p50=round(lat[len(lat) // 2], 1) if lat else 0, lat_max=round(lat[-1], 1) if lat else 0,
             retries=sum(int(u.get("retries") or 0) for u in usage))
    r.update(id=cid, title=case["title"], seconds=round(secs, 1), calls=len(usage),
             cost=round(sum(u.get("cost_usd", 0) for u in usage), 4), recommended=rec["name"], spec=final)
    return r


def report(results: list[dict], mode: str) -> str:
    keys = ["A1", "A2", "B1", "B2", "C1", "D1", "E1", "E2"]
    lines = [f"# #2 UIUX 評估報告（{mode}）", "", f"時間：{datetime.now():%Y-%m-%d %H:%M}", "",
             "## 自動評分（滿分 60）", "",
             "| 題目 | 總分 | " + " | ".join(keys) + " | 頁數 | LLM 次數 | 升級 Flash | 單次延遲 p50／最壞 秒 | 429 重試 | 總秒 | 成本 USD | 推薦風格 |",
             "|" + "---|" * (len(keys) + 10)]
    for r in results:
        if "skipped" in r or "error" in r:
            lines.append(f"| {r['title']} | {'略過' if 'skipped' in r else '0（失敗）'} | " + " | ".join("—" for _ in keys)
                         + f" | — | — | — | — | — | — | — | {' '.join(str(r.get('skipped') or r.get('error')).split())[:300]} |")
            continue
        s = r["scores"]
        lines.append(f"| {r['title']} | **{r['total']}** | " + " | ".join(str(s[k]) for k in keys)
                     + f" | {r['pages']} | {r['calls']} | {r['upgraded']} | {r['lat_p50']}／{r['lat_max']} | {r['retries']}"
                     + f" | {r['seconds']} | {r['cost']} | {r['recommended']} |")
    lines += ["", "## 自動檢查細節", ""]
    for r in results:
        if "error" in r:  # 失敗時保留完整問題清單（表格裡只放前 300 字）
            lines += [f"### {r['title']}（失敗）", "", "```", str(r["error"]), "```", ""]
        if "scores" not in r:
            continue
        lines.append(f"### {r['title']}")
        lines.append(f"- 自我檢查問題：{r['problems'] or '無'}")
        lines.append(f"- codegen warnings：{r['warnings'] or '無'}")
        lines.append(f"- 首頁可到達頁數：{r['reachable']}/{r['pages']}；占位字／簡體字：{r['dirty']} 處")
        lines.append("")
    lines += ["## 人工評分（8 項 × 每項 1～5，滿分 40）", "",
              "| 題目 | H1 流程 | H2 文案 | H3 假資料 | H4 風格理由 | H5 AC 可找 | H6 範圍 | H7 資訊架構 | H8 可交 #3 | 人工分 | 總分 |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        if "scores" in r:
            lines.append(f"| {r['title']} |  |  |  |  |  |  |  |  |  | {r['total']} + |")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> None:
    paths = sorted(p for p in CASES.glob("*.json") if not p.name.endswith(".mock.json"))
    if argv:
        paths = [p for p in paths if p.stem in argv]
    mode = "mock" if _is_mock() else "live"
    results = []
    for p in paths:
        print(f"→ {p.stem} …", flush=True)
        results.append(run_case(p))
    RESULTS.mkdir(exist_ok=True)
    stamp = f"{datetime.now():%Y%m%d-%H%M}-{mode}"
    for r in results:
        if "spec" in r:
            (RESULTS / f"{stamp}-{r['id']}.design_spec.json").write_text(json.dumps(r.pop("spec"), ensure_ascii=False, indent=2), encoding="utf-8")
    md = report(results, mode)
    (RESULTS / f"{stamp}.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"報告：{RESULTS / (stamp + '.md')}")


if __name__ == "__main__":
    main(sys.argv[1:])
