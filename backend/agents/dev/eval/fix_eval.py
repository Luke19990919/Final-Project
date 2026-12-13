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
from pocrt.screenshot import run_steps as _run_steps           # noqa: E402

STEP_TIMEOUT_MS = None        # mock/offline runs shorten how long a failing selector waits; live keeps the tool default


def run_steps(*a, **k):
    return _run_steps(*a, step_timeout_ms=STEP_TIMEOUT_MS, **k)

SOURCE_SPEC = json.loads(bp.SPEC.read_text(encoding="utf-8"))   # what the broken POC's source was originally built from
SPEC = bp.design_spec()                                          # + AC-7's requirement (in memory only; codegen cannot produce it)
BOOKS = SPEC["data_model"]["books"]["rows"]
RIGHT_PRIMARY = SPEC["chosen_style"]["tokens"]["primary"]
ROUTES = ["#/", "#/browse", "#/book/1", "#/post", "#/my-exchanges"]

def n_for(query: str) -> int:
    """Expected "共 N 筆" for a search query — same matching as the template (any field contains the text)."""
    q = query.strip().lower()
    return len([r for r in BOOKS if not q or any(q in str(v).lower() for v in r.values())])


QUERIES = ["", "微積分", "學"]
COUNTS = [n_for(q) for q in QUERIES]
assert len(set(COUNTS)) == len(COUNTS), f"count check must use distinct N so a hard-coded number cannot pass: {COUNTS}"

# What #1 would report for the planted defects (style follows research/acceptance.py notes). AC-2/3/6 passed, so they
# are not part of feedback_for.issues.
ISSUES = [
    {"criterion_id": "AC-1", "status": "fail", "owner": "dev", "evidence_screenshot": None,
     "note": "/post｜F4 刊登書籍｜頁面「刊登書籍」應實作「F4 刊登書籍」｜導覽列沒有「刊登書籍」，直接開 #/post 會回到首頁，無法刊登書籍"},
    {"criterion_id": "AC-4", "status": "fail", "owner": "dev", "evidence_screenshot": None,
     "note": "每一頁頂部導覽列只有「首頁」「找書」「我的交換」3 個連結，缺少「刊登書籍」"},
    {"criterion_id": "AC-5", "status": "fail", "owner": "dev", "evidence_screenshot": None,
     "note": f"主色與選定風格不一致：--c-primary={bp.WRONG_PRIMARY}，tokens.primary={RIGHT_PRIMARY}"},
    {"criterion_id": "AC-7", "status": "fail", "owner": "dev", "evidence_screenshot": None,
     "note": "/browse｜F1 瀏覽書籍／F2 搜尋篩選｜頁面「找書」應實作「搜尋結果列表上方顯示『共 N 筆』」｜找書頁列表上方沒有顯示筆數，輸入「微積分」後也沒有「共 1 筆」"},
]


def ensure_source() -> None:
    """broken_poc copies demo-textbook/v2; build it when this machine does not have it yet."""
    store = VersionStore()
    while "v2" not in store.list_versions("demo-textbook"):
        agent.build_poc(SOURCE_SPEC, project_id="demo-textbook", store=store, serve=False)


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

    steps = [{"action": "goto", "value": "#/browse"},
             {"action": "assert_visible", "selector": f"text=共 {COUNTS[0]} 筆", "note": "c0"},
             {"action": "assert_visible", "selector": "[data-testid=card]", "note": "card"}]
    for q, n in zip(QUERIES[1:], COUNTS[1:]):
        steps += [{"action": "fill", "selector": "role=textbox[name=搜尋]", "value": q},
                  {"action": "assert_visible", "selector": f"text=共 {n} 筆", "note": f"c:{q}"}]
    res = run_steps(base_url, steps, shots / "count")
    by = {s_["note"]: s_ for s_ in res["steps"] if s_["note"]}
    above = bool(by["c0"].get("boxes") and by["card"].get("boxes")) and by["c0"]["boxes"][0]["y"] < by["card"]["boxes"][0]["y"]
    out["D3 找書頁卡片上方顯示「共 N 筆」且 N 隨搜尋變動（AC-7）"] = _ok(res, {"c0", "card"} | {f"c:{q}" for q in QUERIES[1:]}) and above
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


MAX_TOKENS = 16384        # dev/llm.complete default; completion_tokens at the cap means the reply was probably cut off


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
def _round(name: str, store: VersionStore, srv: PreviewServer, tmp: Path, no_llm: bool, issues: list, base_ver: str) -> dict:
    state = {"project_id": "fix-eval", "task": "fix"}
    old = os.environ.get("DEV_AGENT_NO_LLM")
    if no_llm:
        os.environ["DEV_AGENT_NO_LLM"] = "1"
    t0 = time.perf_counter()
    try:
        b = agent.build_poc(SPEC, project_id=bp.PID, store=store, base_version=base_ver, acceptance_feedback=issues, serve=False, state=state)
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
           "patch_files": [], "llm_reply": "",
           "calls": [{"model": u["model"], "latency_s": round(u["latency_ms"] / 1000, 1), "prompt_tokens": u["prompt_tokens"],
                      "completion_tokens": u["completion_tokens"], "cost_usd": round(u["cost_usd"], 5), "ok": u["ok"], "error": u["error"][:200],
                      "maybe_truncated": u["completion_tokens"] >= MAX_TOKENS - 8} for u in usage]}
    meta = json.loads((store.get(bp.PID, b["version"]).path / "poc_meta.json").read_text(encoding="utf-8"))
    res["patch_files"], res["llm_reply"] = meta.get("fix_patch_files", []), meta.get("fix_llm_reply", "")
    res["attempts"], res["escalated"] = meta.get("fix_attempts", []), bool(meta.get("fix_escalated"))
    if b["status"] == "success":
        base = store.get(bp.PID, bp.VER); new = store.get(bp.PID, b["version"])   # diff is always vs the original broken v1
        res["diff"] = src_diff(base.path, new.path)
        res["checks"] = run_checks(f"http://127.0.0.1:{srv.port}/preview/{bp.PID}/{b['version']}/", new.path, tmp / "shots" / name)
    return res


CHECK_TO_CRITERIA = {"D1a": ("AC-1", "AC-4"), "D1b": ("AC-1", "AC-4"), "D2": ("AC-5",), "D3": ("AC-7",)}


def next_round_issues(checks: dict) -> list:
    """Simulate #1's re-verification: every defect check still failing becomes an owner=dev note for round 2."""
    failed = [k for k, v in checks.items() if k[0] == "D" and not v]
    ids = {c for k in failed for c in CHECK_TO_CRITERIA.get(k.split(" ")[0], ())}
    names = "；".join(failed)
    return [dict(i, note=i["note"] + f"｜第 1 輪修正後重新驗收仍未通過：{names}") for i in ISSUES if i["criterion_id"] in ids]


def run_arm(name: str, store: VersionStore, srv: PreviewServer, tmp: Path, no_llm: bool, max_rounds: int = 1) -> dict:
    """llm arm: up to max_rounds fix rounds (round 2 gets the still-failing checks as acceptance notes, like the real loop)."""
    r1 = _round(name, store, srv, tmp, no_llm, ISSUES, bp.VER)
    r1["round1_fixed"] = sum(1 for k, v in r1.get("checks", {}).items() if k[0] == "D" and v)
    if max_rounds < 2 or r1["status"] != "success" or all(v for k, v in r1["checks"].items() if k[0] == "D"):
        r1["rounds"] = 1
        return r1
    r2 = _round(name, store, srv, tmp, no_llm, next_round_issues(r1["checks"]), r1["version"])
    for k in ("llm_calls", "tokens", "seconds"):
        r2[k] += r1[k]
    r2["cost_usd"] = round(r2["cost_usd"] + r1["cost_usd"], 4)
    r2["calls"] = r1["calls"] + r2["calls"]
    r2["attempts"] = [dict(a, round=1) for a in r1["attempts"]] + [dict(a, round=2) for a in r2["attempts"]]
    r2["escalated"] = r1["escalated"] or r2["escalated"]
    r2.update(rounds=2, round1_fixed=r1["round1_fixed"], round1_checks=r1["checks"], round1_version=r1["version"])
    return r2


GOLDEN_COUNT = '''    <>
      <p data-testid="result-count" className="text-sm text-muted">共 {rows.length} 筆</p>
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" data-collection={collection}>'''


def run_golden(store: VersionStore, srv: PreviewServer, tmp: Path) -> dict:
    """Hand-written reference fix (restore App.jsx + theme.css from the unplanted source, add the count line).
    Proves every check CAN pass, so a model failing them is really failing, not hitting an unsatisfiable check."""
    base = store.get(bp.PID, bp.VER)
    info = store.create(bp.PID, copy_from=bp.VER)
    for rel in ("src/generated/App.jsx", "src/generated/theme.css"):
        shutil.copyfile(bp.SRC / rel, info.path / rel)
    ui = info.path / "src/lib/ui.jsx"
    t = ui.read_text(encoding="utf-8")
    head = '  return (\n    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3" data-collection={collection}>'
    assert head in t, "template CardGrid changed shape; update the golden patch"
    t = t.replace(head, "  return (\n" + GOLDEN_COUNT, 1)
    tail = "      })}\n    </div>\n  )\n}\n\nexport function ListView"
    assert tail in t, "template CardGrid changed shape; update the golden patch"
    ui.write_text(t.replace(tail, "      })}\n    </div>\n    </>\n  )\n}\n\nexport function ListView", 1), encoding="utf-8")
    from pocrt import build_workspace
    res = build_workspace(info)
    out = {"arm": "golden", "status": "success" if res.ok else "failed", "version": info.version, "diff": src_diff(base.path, info.path)}
    if res.ok:
        out["checks"] = run_checks(f"http://127.0.0.1:{srv.port}/preview/{bp.PID}/{info.version}/", info.path, tmp / "shots" / "golden")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default=str(Path(__file__).resolve().parent / "results"))
    ap.add_argument("--max-rounds", type=int, default=2, help="fix rounds for the llm arm (offline test uses 1 to save time)")
    args = ap.parse_args(argv)
    ensure_source()
    src_dir = bp.build()                                         # AI engineer's broken v1 (their cache, read only here)
    mode = "mock" if llm._mock() else ("live" if llm.real_available() else "no-llm")
    global STEP_TIMEOUT_MS
    STEP_TIMEOUT_MS = 700 if mode == "mock" else None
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
            arms = [run_arm("llm", store, srv, tmp, no_llm=False, max_rounds=args.max_rounds), run_arm("regenerate", store, srv, tmp, no_llm=True)]
            golden = run_golden(store, srv, tmp)
        finally:
            srv.stop()

    bd, br = split(base_checks)
    control_ok = (not any(bd.values())) and all(br.values())
    regen = next(a for a in arms if a["arm"] == "regenerate")
    d3 = next(k for k in base_checks if k.startswith("D3"))
    discriminating = bool(regen.get("checks")) and not regen["checks"][d3]      # codegen cannot make the count -> baseline must fail D3
    golden_ok = bool(golden.get("checks")) and all(golden["checks"].values())
    out = {"mode": mode, "control_ok": control_ok, "discriminating": discriminating, "golden_ok": golden_ok, "golden": golden, "baseline_checks": base_checks, "arms": arms}
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    od = Path(args.out_dir); od.mkdir(parents=True, exist_ok=True)
    (od / f"{stamp}-{mode}.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    def mark(v): return "✅" if v else "❌"
    keys = sorted(base_checks)
    md = [f"# task=fix 評估（{mode}，{stamp}）", ""]
    if mode != "live":
        md += [f"> ⚠️ 模式 **{mode}**：{'LLM_MOCK 只回罐頭 patch（只寫 FIXLOG.md），這份結果只能證明流程與檢查可用，**不代表改碼品質**' if mode == 'mock' else '沒有 LLM 可用，llm 欄＝重新產碼'}。", ""]
    md += [f"- 缺陷：{len(bd)} 個（D1a/D1b＝刊登書籍路由與導覽、D2＝主色、D3＝詞彙表做不到的「共 N 筆」）；原本正常、不可改壞：{len(br)} 項（R1–R4）",
           f"- **鑑別力**：重新產碼基準在 D3 {'失敗（符合預期，D3 只能靠 LLM 改碼修好）' if discriminating else '竟然通過 → D3 沒有鑑別力，需檢查 fixture'}",
           f"- **可通過性**：手寫參考解（golden）{'4/4 修好且 0 回歸 → 每個檢查都能通過' if golden_ok else '沒有全部通過 → 有檢查本身無法通過或參考解有誤，下面結果不可信'}：" + "、".join(f"{k.split(' ')[0]}{mark(v)}" for k, v in golden.get("checks", {}).items()),
           "- 合格標準：llm 組 2 輪內缺陷修好 4/4 且改壞 0/4",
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
        if a.get("calls"):
            md += ["", f"**{a['arm']} 每次 LLM 呼叫**（上限 max_tokens={MAX_TOKENS}；completion 貼近上限＝可能被截斷）", "",
                   "| # | 模型 | 耗時(秒) | prompt tokens | completion tokens | 等值花費 USD | 截斷？ | 成功 |", "|---|---|---|---|---|---|---|---|"]
            md += [f"| {i} | {c['model']} | {c['latency_s']} | {c['prompt_tokens']} | {c['completion_tokens']} | {c['cost_usd']} | {'⚠️ 可能' if c['maybe_truncated'] else '否'} | {'✅' if c['ok'] else '❌ ' + c['error']} |" for i, c in enumerate(a["calls"], 1)]
    for a in arms:
        if a["arm"] == "llm":
            fixed = sum(1 for k, v in a.get("checks", {}).items() if k[0] == "D" and v)
            ntot = sum(1 for k in a.get("checks", {}) if k[0] == "D")
            md += ["", "**lite／strong 分開看（llm 組）**", "",
                   f"- 嘗試紀錄：{json.dumps(a.get('attempts', []), ensure_ascii=False)}",
                   f"- 是否升級 strong：{'是' if a.get('escalated') else '否'}",
                   f"- 第 1 輪修好：{a.get('round1_fixed', fixed)}/{ntot}；2 輪內修好：{fixed}/{ntot}（共 {a.get('rounds', 1)} 輪；第 2 輪只在第 1 輪後仍有缺陷時進行，並把失敗的檢查當成 #1 重驗的 note）",
                   (f"- 升級後缺陷修好：{fixed}/{ntot}（lite 本身沒有產出可用的 patch）" if a.get("escalated")
                    else f"- lite 單獨修好缺陷：{fixed}/{ntot}")]
    for a in arms:
        d = a.get("diff") or {}
        md += ["", f"**{a['arm']}**（{a['version']}）改動：changed {d.get('changed', [])}；added {d.get('added', [])}；removed {d.get('removed', [])}",
               f"備註：{a['notes'] or '無'}"]
    (od / f"{stamp}-{mode}.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    print(f"\nWrote {od / (stamp + '-' + mode + '.md')}")
    return 0 if (control_ok and golden_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
