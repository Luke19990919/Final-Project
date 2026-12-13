"""task=fix quality eval: does #3 really repair what acceptance reported, without breaking what already worked?

Input   AI engineer's deliberately broken POC (backend/agents/research/fixtures/broken_poc.py, reused as is — not copied):
          defect 1: "刊登書籍" route + nav link removed   (AC-1, AC-4)
          defect 2: primary color changed to red          (AC-5)
        plus a hand-written AcceptanceReport slice (AC-1/4/5 fail, owner=dev) in the style #1 writes.
Flow    copy broken v1 to a temp versions root -> run the fix -> build v2 -> check v2 with the screenshot tool.
        The SAME checks first run on broken v1 (positive control: they must detect both defects there), then on v2.
Arms    llm        the normal fix path (real model with a key; canned LLM_MOCK reply otherwise = flow check only)
        regenerate baseline: no LLM, regenerate from the DesignSpec. Note this baseline is advantaged on this fixture
                   because both defects are deviations from the spec; it shows what the LLM has to beat.
Output  eval/results/<time>-<mock|live>.md and .json

Run (repo root):
  LLM_MOCK=1 PYTHONPATH=. uv run --project backend python -m backend.agents.dev.eval.fix_eval     # flow only
  PYTHONPATH=. uv run --project backend python -m backend.agents.dev.eval.fix_eval                  # real model (needs key)
"""
from __future__ import annotations

import argparse, filecmp, json, os, re, shutil, sys, tempfile, time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "poc-runtime"))

from backend.agents.dev import agent, llm                      # noqa: E402
from backend.agents.research.fixtures import broken_poc as bp  # noqa: E402  (AI engineer's fixture)
from pocrt import PreviewServer, VersionStore                  # noqa: E402
from pocrt.screenshot import run_steps                         # noqa: E402

SPEC = json.loads(bp.SPEC.read_text(encoding="utf-8"))
RIGHT_PRIMARY = SPEC["chosen_style"]["tokens"]["primary"]
ROUTES = ["#/", "#/browse", "#/book/1", "#/post", "#/my-exchanges"]

# What #1 would report for the planted defects (style follows research/acceptance.py notes). AC-2/3/6 passed, so they
# are not part of feedback_for.issues.
ISSUES = [
    {"criterion_id": "AC-1", "status": "fail", "owner": "dev", "evidence_screenshot": None,
     "note": "/post｜F4 刊登書籍｜頁面「刊登書籍」應實作「F4 刊登書籍」｜導覽列沒有「刊登書籍」，直接開 #/post 會回到首頁，無法刊登書籍"},
    {"criterion_id": "AC-4", "status": "fail", "owner": "dev", "evidence_screenshot": None,
     "note": "每一頁頂部導覽列只有「首頁」「找書」「我的交換」3 個連結，缺少「刊登書籍」"},
    {"criterion_id": "AC-5", "status": "fail", "owner": "dev", "evidence_screenshot": None,
     "note": f"主色與選定風格不一致：--c-primary={bp.WRONG_PRIMARY}，tokens.primary={RIGHT_PRIMARY}"},
]


def ensure_source() -> None:
    """broken_poc copies demo-textbook/v2; build it when this machine does not have it yet."""
    store = VersionStore()
    while "v2" not in store.list_versions("demo-textbook"):
        agent.build_poc(SPEC, project_id="demo-textbook", store=store, serve=False)


# ---------------------------------------------------------------- checks (run on broken v1 AND on the fixed version)
def _ok(r, notes=None):
    steps = [s for s in r["steps"] if not notes or s["note"] in notes]
    return bool(steps) and all(s["ok"] for s in steps)


def run_checks(base_url: str, workdir: Path, shots: Path) -> dict:
    out = {}
    nav = [{"action": "goto", "value": "" if i == 0 else r, "note": r} for i, r in enumerate(ROUTES)]
    steps = []
    for i, r in enumerate(ROUTES):
        steps += [{"action": "goto", "value": "" if i == 0 else r}, {"action": "assert_visible", "selector": "[data-testid=navbar] >> text=刊登書籍", "note": r}]
    res = run_steps(base_url, steps, shots / "nav")
    out["D1a 導覽列每頁都有「刊登書籍」"] = _ok(res, set(ROUTES))
    errs = list(res["console_errors"])

    title = "評估用書：線性代數"
    res = run_steps(base_url, [
        {"action": "goto", "value": "#/post"},
        {"action": "assert_visible", "selector": "input[name=title]", "note": "form"},
        {"action": "fill", "selector": "input[name=title]", "value": title},
        {"action": "select", "selector": "select[name=department]", "value": "數學系"},
        {"action": "select", "selector": "select[name=condition]", "value": "九成新"},
        {"action": "click", "selector": "role=button[name=刊登]"},
        {"action": "assert_text", "value": "刊登成功！", "note": "toast"},
        {"action": "assert_text", "value": title, "note": "listed"},
    ], shots / "post")
    out["D1b 刊登書籍流程可走完（含成功提示、出現在列表）"] = _ok(res, {"form", "toast", "listed"})
    errs += res["console_errors"]

    css = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in (workdir / "dist" / "assets").glob("*.css"))
    theme = (workdir / "src/generated/theme.css").read_text(encoding="utf-8")
    # cascade: the LAST declaration wins (theme.css is imported after the template defaults in index.css)
    m = re.findall(r"--c-primary:\s*(#[0-9a-fA-F]+)", theme)
    built = re.findall(r"--c-primary:\s*(#[0-9a-fA-F]+)", css)
    out["D2 主色符合 tokens（theme.css 與建置後 CSS）"] = bool(m and built and m[-1].lower() == built[-1].lower() == RIGHT_PRIMARY.lower())

    res = run_steps(base_url, [
        {"action": "goto", "value": "#/browse"},
        {"action": "fill", "selector": "role=textbox[name=搜尋]", "value": "微積分", "note": "fill"},
        {"action": "assert_text", "value": "微積分（第八版）", "note": "hit"},
    ], shots / "search")
    txt = res["steps"][-1]["visible_text"] or ""
    out["R1 搜尋「微積分」只剩微積分、不含經濟學原理（AC-2）"] = _ok(res, {"fill", "hit"}) and "經濟學原理" not in txt
    errs += res["console_errors"]

    res = run_steps(base_url, [
        {"action": "goto", "value": "#/book/1"},
        {"action": "click", "selector": "role=button[name=申請交換]"},
        {"action": "assert_text", "value": "申請交換：微積分", "note": "listed"},
    ], shots / "exchange")
    out["R2 申請交換後「我的交換」看得到紀錄（AC-3）"] = _ok(res, {"listed"})
    errs += res["console_errors"]

    res = run_steps(base_url, [
        {"action": "assert_text", "value": "用不到的教科書，換你需要的那一本", "note": "slogan"},
        {"action": "assert_text", "value": "開始找書", "note": "cta"},
        {"action": "assert_count", "selector": "[data-testid=card]", "value": ">=5", "note": "cards"},
    ], shots / "home")
    out["R3 首頁有標語、開始找書、卡片（AC-6）"] = _ok(res, {"slogan", "cta", "cards"})
    errs += res["console_errors"]

    out["R4 全程沒有 console error（含 CSP）"] = not errs
    return out


DEFECTS = [k for k in ("D1a", "D1b", "D2")]


def split(checks: dict):
    d = {k: v for k, v in checks.items() if k.startswith("D")}
    r = {k: v for k, v in checks.items() if k.startswith("R")}
    return d, r


def src_diff(a: Path, b: Path) -> dict:
    """Files under src/ that differ between two version dirs."""
    changed, added, removed = [], [], []
    A, B = a / "src", b / "src"
    names_a = {p.relative_to(A) for p in A.rglob("*") if p.is_file()}
    names_b = {p.relative_to(B) for p in B.rglob("*") if p.is_file()}
    for n in sorted(names_a & names_b):
        if not filecmp.cmp(A / n, B / n, shallow=False):
            changed.append(str(n))
    return {"changed": changed, "added": sorted(str(n) for n in names_b - names_a), "removed": sorted(str(n) for n in names_a - names_b)}


# ---------------------------------------------------------------- one arm
def run_arm(name: str, store: VersionStore, srv: PreviewServer, tmp: Path, no_llm: bool) -> dict:
    state = {"project_id": "fix-eval", "task": "fix"}
    old = os.environ.get("DEV_AGENT_NO_LLM")
    if no_llm:
        os.environ["DEV_AGENT_NO_LLM"] = "1"
    t0 = time.perf_counter()
    try:
        b = agent.build_poc(SPEC, project_id=bp.PID, store=store, base_version=bp.VER, acceptance_feedback=ISSUES, serve=False, state=state)
    finally:
        os.environ.pop("DEV_AGENT_NO_LLM", None)
        if old is not None:
            os.environ["DEV_AGENT_NO_LLM"] = old
    secs = time.perf_counter() - t0
    usage = state.get("llm_usage", [])
    res = {"arm": name, "status": b["status"], "version": b["version"], "seconds": round(secs, 1),
           "llm_calls": len(usage), "tokens": sum(u["prompt_tokens"] + u["completion_tokens"] for u in usage),
           "cost_usd": round(sum(u["cost_usd"] for u in usage), 4), "notes": [n for n in b["known_limitations"][2:]],
           "build_attempts": b["build_log"].count("--- build attempt"),
           "patch_files": json.loads((store.get(bp.PID, b["version"]).path / "poc_meta.json").read_text(encoding="utf-8")).get("fix_patch_files", [])}
    if b["status"] == "success":
        base = store.get(bp.PID, bp.VER); new = store.get(bp.PID, b["version"])
        res["diff"] = src_diff(base.path, new.path)
        res["checks"] = run_checks(f"http://127.0.0.1:{srv.port}/preview/{bp.PID}/{b['version']}/", new.path, tmp / "shots" / name)
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "results"))
    args = ap.parse_args(argv)
    ensure_source()
    src_dir = bp.build()                                         # AI engineer's broken v1 (their cache, read only here)
    mode = "mock" if llm._mock() else ("live" if llm.real_available() else "no-llm")
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        shutil.copytree(src_dir.parent, tmp / "versions" / bp.PID, ignore=shutil.ignore_patterns("node_modules"))
        store = VersionStore(tmp / "versions")
        meta_p = store.get(bp.PID, bp.VER).path / "poc_meta.json"
        meta = json.loads(meta_p.read_text(encoding="utf-8")) if meta_p.exists() else {}
        meta["spec_sha"] = agent._spec_sha(SPEC)        # broken v1 is by definition "the build of this spec" (with planted defects)
        meta_p.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        srv = PreviewServer(tmp / "versions", port=0).start()
        try:
            base_checks = run_checks(f"http://127.0.0.1:{srv.port}/preview/{bp.PID}/{bp.VER}/", store.get(bp.PID, bp.VER).path, tmp / "shots" / "base")
            arms = [run_arm("llm", store, srv, tmp, no_llm=False), run_arm("regenerate", store, srv, tmp, no_llm=True)]
        finally:
            srv.stop()

    bd, br = split(base_checks)
    control_ok = (not any(bd.values())) and all(br.values())
    out = {"mode": mode, "control_ok": control_ok, "baseline_checks": base_checks, "arms": arms}
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    od = Path(args.out_dir); od.mkdir(parents=True, exist_ok=True)
    (od / f"{stamp}-{mode}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    def mark(v): return "✅" if v else "❌"
    keys = list(base_checks)
    md = [f"# task=fix 評估（{mode}，{stamp}）", ""]
    if mode != "live":
        md += [f"> ⚠️ 模式 **{mode}**：{'LLM_MOCK 只回罐頭 patch（只寫 FIXLOG.md），這份結果只能證明流程與檢查可用，**不代表改碼品質**' if mode == 'mock' else '沒有 LLM 可用，llm 欄＝重新產碼'}。", ""]
    md += [f"- 缺陷：{len(bd)} 個（D1a/D1b＝刊登書籍路由與導覽、D2＝主色）；原本正常、不可改壞：{len(br)} 項（R1–R4）",
           f"- **檢查有效性（正向對照）**：在有缺陷的 v1 上，D 類應全失敗、R 類應全通過 → **{'通過' if control_ok else '未通過！檢查本身有問題，下面結果不可信'}**",
           "", "| 檢查 | 有缺陷的 v1 | " + " | ".join(f"{a['arm']}（{a['version']}）" for a in arms) + " |", "|---|:-:|" + ":-:|" * len(arms)]
    for k in keys:
        md.append(f"| {k} | {mark(base_checks[k])} | " + " | ".join(mark(a['checks'][k]) if 'checks' in a else "—" for a in arms) + " |")
    md += ["", "| 指標 | " + " | ".join(a["arm"] for a in arms) + " |", "|---|" + "---|" * len(arms)]

    def fixed(a): d, _ = split(a.get("checks", {})); return f"{sum(d.values())}/{len(bd)}" if d else "—"
    def broke(a):
        _, r = split(a.get("checks", {})); return f"{sum(1 for k, v in r.items() if not v and br.get(k))}/{len(br)}" if r else "—"
    rows = [("build", lambda a: a["status"]), ("缺陷修好", fixed), ("改壞原本正常的檢查", broke),
            ("patch 改動檔案數（LLM 回傳的 patch）", lambda a: str(len(a["patch_files"])) if a["arm"] == "llm" else "整份重新產碼"),
            ("v1→新版 src/ 差異檔案數（含模板更新）", lambda a: str(sum(len(v) for v in a["diff"].values())) if a.get("diff") else "—"),
            ("LLM 呼叫／tokens", lambda a: f"{a['llm_calls']}／{a['tokens']}"), ("花費 USD", lambda a: str(a["cost_usd"])),
            ("耗時（秒，含 build）", lambda a: str(a["seconds"])), ("build 嘗試次數", lambda a: str(a["build_attempts"]))]
    for label, f in rows:
        md.append(f"| {label} | " + " | ".join(f(a) for a in arms) + " |")
    for a in arms:
        d = a.get("diff") or {}
        md += ["", f"**{a['arm']}**（{a['version']}）改動：changed {d.get('changed', [])}；added {d.get('added', [])}；removed {d.get('removed', [])}",
               f"備註：{a['notes'] or '無'}"]
    (od / f"{stamp}-{mode}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\nWrote {od / (stamp + '-' + mode + '.md')}")
    return 0 if control_ok else 1


if __name__ == "__main__":
    sys.exit(main())
