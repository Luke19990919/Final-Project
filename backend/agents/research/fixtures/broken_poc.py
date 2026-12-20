"""A deliberately broken POC: tests whether #1 acceptance catches problems for real (W3).

Based on Dev B's demo-textbook/v2 (read only; their folder is not touched). A copy goes into research/.cache/broken_poc/, and two defects are planted:
  1. Missing must-have feature: the "刊登書籍" route and nav entry are removed (#/post falls back to the home page)
  2. Wrong main color: theme.css --c-primary is changed to red #dc2626 (DesignSpec chosen_style is #0f766e)
  3. Result count is not in the component vocabulary (added at Dev B's request): AC-7 asks for "共 N 筆" above the find-books search results.
     The DesignSpec says so too (the find-books page's copy.result_count and purpose; patched in memory, the shared fixture is not changed),
     but codegen's component vocabulary cannot produce dynamic counts, so the POC has no such text.
     Defects 1–2 are "drifted from the spec", fixable by regenerating from the DesignSpec; defect 3 can only be fixed by the LLM editing code,
     so it measures the #3 fixer's ability to edit code (fix_eval).
All three defects mean "the spec has it but the POC did not build it" → owner=dev.

Answer key (EXPECTED): AC-1 / AC-4 / AC-5 / AC-7 should fail with owner=dev; AC-2 / AC-3 / AC-6 should pass (the POC really built them).

Usage (from the repo root):
  PYTHONPATH=. uv run --project backend python -m backend.agents.research.fixtures.broken_poc            # real model
  LLM_MOCK=1 PYTHONPATH=. uv run --project backend python -m backend.agents.research.fixtures.broken_poc # check the pipeline only
Output: research/out/broken_poc_eval/<time>.json and .md (per-AC verdict vs answer key, program vs VLM counts, cost)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_REPO = _HERE.parents[3]
SRC = _REPO / "poc-runtime" / "versions" / "demo-textbook" / "v2"
SPEC = _REPO / "poc-runtime" / "fixtures" / "demo_design_spec.json"
ROOT = _HERE.parent / ".cache" / "broken_poc"          # its own versions root (gitignored)
PID, VER = "broken-demo", "v1"
_SERVER = None                                       # this process's preview server (free port, started once)
WRONG_PRIMARY = "#dc2626"

BRIEF = {
    "title": "書換書（驗收測試用）",
    "one_liner": "同校大學生交換二手教科書",
    "target_users": ["同校大學生"],
    "pain_points": ["找不到要的課本"],
    "must_have": ["F1 瀏覽書籍", "F1 瀏覽書籍／F2 搜尋篩選", "F3 申請交換", "F4 刊登書籍"],
    "acceptance_criteria": [
        {"id": "AC-1", "type": "functional", "maps_to_feature": "F4 刊登書籍",
         "description": "從導覽列進入「刊登書籍」頁，填入書名、科系、書況並按「刊登」後，出現「刊登成功！」並回到找書頁"},
        {"id": "AC-2", "type": "functional", "maps_to_feature": "F1 瀏覽書籍／F2 搜尋篩選",
         "description": "在找書頁搜尋框輸入「微積分」後，列表出現「微積分（第八版）」且不出現「經濟學原理」"},
        {"id": "AC-3", "type": "functional", "maps_to_feature": "F3 申請交換",
         "description": "在任一本書的詳情頁按「申請交換」後，到「我的交換」頁可以看到這本書的交換紀錄"},
        {"id": "AC-4", "type": "visual", "maps_to_feature": None,
         "description": "每一頁頂部導覽列都有「首頁」「找書」「刊登書籍」「我的交換」4 個連結"},
        {"id": "AC-5", "type": "visual", "maps_to_feature": None,
         "description": "整體套用選定風格：主要按鈕與導覽列的主色、圓角符合所選風格的 design tokens"},
        {"id": "AC-6", "type": "visual", "maps_to_feature": "F1 瀏覽書籍",
         "description": "首頁有標語「用不到的教科書，換你需要的那一本」與「開始找書」按鈕，下方「最新上架」以卡片呈現書籍"},
        {"id": "AC-7", "type": "functional", "maps_to_feature": "F1 瀏覽書籍／F2 搜尋篩選",
         "description": "找書頁的搜尋結果列表上方顯示「共 N 筆」（N 為目前列出的書本數）；在搜尋框輸入「微積分」後，顯示「共 1 筆」"},
    ],
}
EXPECTED = {"AC-1": ("fail", "dev"), "AC-2": ("pass", None), "AC-3": ("pass", None),
            "AC-4": ("fail", "dev"), "AC-5": ("fail", "dev"), "AC-6": ("pass", None),
            "AC-7": ("fail", "dev")}
RESULT_COUNT = "共 {n} 筆"


def design_spec() -> dict:
    """The shared demo DesignSpec plus AC-7's requirement (result count on the find-books page). Patched in memory only; the shared file is untouched."""
    spec = json.loads(SPEC.read_text("utf-8"))
    page = next(p for p in spec["pages"] if p.get("route") == "/browse")
    page.setdefault("copy", {})["result_count"] = RESULT_COUNT
    page["purpose"] = (page.get("purpose", "") + "；搜尋結果列表上方顯示「共 N 筆」（N 為目前列出的書本數）").lstrip("；")
    return spec


def _rt():
    p = str(_REPO / "poc-runtime")
    if p not in sys.path:
        sys.path.insert(0, p)
    import pocrt  # noqa: F401
    return pocrt


def build() -> Path:
    """Copy and plant defects → vite build. Rebuild only when the source changes (sha1 marker)."""
    pocrt = _rt()
    dest = ROOT / PID / VER
    gen = SRC / "src" / "generated"
    sig = hashlib.sha1((gen / "App.jsx").read_bytes() + (gen / "theme.css").read_bytes()).hexdigest()
    marker = dest / ".broken_sig"
    if (dest / "dist" / "index.html").exists() and marker.exists() and marker.read_text() == sig:
        return dest
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(SRC, dest, ignore=shutil.ignore_patterns("node_modules", "dist", "package-lock.json"))
    app = dest / "src" / "generated" / "App.jsx"
    a = app.read_text("utf-8")
    a2 = a.replace('{"label": "刊登書籍", "to": "/post"}, ', "").replace('        <Route path="/post" element={<Page3 />} />\n', "")
    assert a2 != a and "/post" not in a2, "demo-textbook/v2 App.jsx changed shape; update broken_poc.py"
    app.write_text(a2, "utf-8")
    theme = dest / "src" / "generated" / "theme.css"
    t = theme.read_text("utf-8")
    t2 = t.replace("--c-primary: #0f766e;", f"--c-primary: {WRONG_PRIMARY};")
    assert t2 != t, "theme.css --c-primary changed; update broken_poc.py"
    theme.write_text(t2, "utf-8")
    res = pocrt.build_workspace(pocrt.VersionInfo(PID, VER, dest))
    if not res.ok:
        raise RuntimeError("broken POC build failed:\n" + res.log[-2000:])
    marker.write_text(sig)
    return dest


def serve() -> str:
    """Preview URL of the broken POC, served from a free port picked by the OS (once per process). A fixed port (it was 4197)
    collided with other runs and any other program on this machine; an old server left on it served whatever it held."""
    global _SERVER
    if _SERVER is None:
        _SERVER = _rt().PreviewServer(root=ROOT, port=0).start()
    return f"http://127.0.0.1:{_SERVER.port}/preview/{PID}/{VER}/"


def make_state() -> dict:
    dest = build()
    return {"project_id": "broken-poc-eval", "round": 0, "idea_brief": BRIEF,
            "design_spec": design_spec(),
            "poc_build": {"version": 1, "preview_url": serve(), "source_path": str(dest), "known_limitations": []}}


def score(report: dict) -> dict:
    rows, hit = [], 0
    for r in report["results"]:
        if str(r["criterion_id"]).startswith("SMOKE-"):
            continue                                   # feature-audit entries are not part of this eval (planted AC faults)
        exp = EXPECTED.get(r["criterion_id"])
        got = (r["status"], r.get("owner"))
        ok = exp is not None and got == exp
        hit += ok
        rows.append({"id": r["criterion_id"], "expected": exp, "got": got, "ok": ok, "note": r.get("note", "")})
    planted = [k for k, v in EXPECTED.items() if v[0] == "fail"]
    return {"correct": hit, "total": len(EXPECTED), "planted": len(planted),
            "planted_caught": sum(1 for x in rows if x["id"] in planted and x["got"][0] == "fail"),
            "planted_owner_ok": sum(1 for x in rows if x["id"] in planted and x["got"] == ("fail", "dev")),
            "false_fail": [x["id"] for x in rows if x["id"] not in planted and x["got"][0] == "fail"],
            "rows": rows}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(_HERE.parent / "out" / "broken_poc_eval"))
    args = ap.parse_args(argv)
    from backend.agents.common import is_mock
    from backend.agents.research import acceptance

    state = make_state()
    t0 = time.perf_counter()
    state = acceptance.run(state, print)
    sc = score(state["acceptance_report"])
    usage = state.get("llm_usage", [])
    summary = {"mode": "mock" if is_mock() else "real", "seconds": round(time.perf_counter() - t0, 1),
               "cost_usd": round(sum(u["cost_usd"] for u in usage), 4), "llm_calls": len(usage),
               "judged_by": state["acceptance"].get("stats"), "score": sc,
               "plans": state["acceptance"].get("plans"), "runs": state["acceptance"].get("runs")}   # for diagnosing misjudgements
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    (out / f"{stamp}.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), "utf-8")
    md = [f"# Broken POC acceptance eval ({summary['mode']}, {stamp})", "",
          f"- Correct {sc['correct']}/{sc['total']}; planted defects caught {sc['planted_caught']}/{sc['planted']} (owner correct {sc['planted_owner_ok']}/{sc['planted']}); "
          f"false fails {sc['false_fail'] or 'none'}",
          f"- Judged by: {summary['judged_by']}; LLM calls {summary['llm_calls']}, cost ${summary['cost_usd']}, time {summary['seconds']}s", "",
          "| AC | Expected | Got | ✓ | note |", "|---|---|---|---|---|"]
    md += [f"| {x['id']} | {x['expected']} | {x['got']} | {'✅' if x['ok'] else '❌'} | {x['note'][:120].replace('|', '／')} |" for x in sc["rows"]]
    (out / f"{stamp}.md").write_text("\n".join(md) + "\n", "utf-8")
    print("\n".join(md[2:4]))
    print(f"Wrote {out / (stamp + '.md')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
