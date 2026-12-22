"""多點子批次跑測器：輸入一串點子，每個自動走完整流程（關卡選推薦、試用直接接受），收集結果，輸出總表＋首頁並排圖。

  uv run --project backend python -m backend.tests.real_ideas_batch --ideas ideas.json --out /tmp/batch      # 預設 LLM_MOCK=1
  uv run --project backend python -m backend.tests.real_ideas_batch --idea "點子一" --idea "點子二" --out /tmp/batch
  BATCH_REAL_APPROVED=1 uv run --project backend python -m backend.tests.real_ideas_batch --real --ideas ideas.json --out …

ideas.json：["點子", …] 或 [{"title": "…", "idea": "…"}, …]。

安全規則（寫死，不能用參數放寬）：
- 沒有 `--real` 一律 LLM_MOCK=1；`--real` 還要環境變數 BATCH_REAL_APPROVED=1（PM 核准後才設），不然直接拒絕。
- LLM_USE_RESERVE 一律 0（Flash 的保留額度不用）；有用到非 lite 的模型會在總表標「Flash!」。
- 預算護欄：每個點子最多 MAX_LITE_PER_IDEA（55）次 lite，超過就中止那個點子；當天 lite 剩餘不到 MIN_LITE_LEFT（預設 120，環境變數 BATCH_MIN_LITE_LEFT 可調）次就停（不再開始新點子）。
- 用獨立暫存 DB／版本資料夾／預覽埠（不佔 8000／5173／4173），結果放 --out。

每個點子收集：layout（archetype／nav）、選的風格、功能巡檢 N/M、驗收結果、誠實檢查是否擋下、lite 呼叫數、首頁＋兩個內頁的手機與桌面截圖。
「誠實檢查擋下」＝驗收有因為誠實／模擬／假資料／沒出處／沒有真的改變而判沒過，或需求書有 quality_warnings，或 feedback_guard 把回饋條件改成沒過。"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import sqlite3
import tempfile
import time
import traceback
from pathlib import Path

MAX_LITE_PER_IDEA = 55                     # 完整一輪實測是 41～46 次（PM 12/21）
MIN_LITE_LEFT = int(os.environ.get("BATCH_MIN_LITE_LEFT") or 120)    # 當天 lite 剩餘不到這個數就不開始新點子；可用 BATCH_MIN_LITE_LEFT 調整
LITE_MODEL = "gemini/gemini-3.5-flash-lite"
PHONE, DESKTOP = (390, 844), (1280, 800)
HONEST_RE = re.compile(r"誠實|模擬|編造|假資料|沒有出處|沒有真的|不算通過|說明文字|示範版|爬取")


class BudgetStop(RuntimeError):
    pass


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def load_ideas(path: str | None, ideas: list[str]) -> list[dict]:
    out = []
    if path:
        for x in json.loads(Path(path).read_text("utf-8")):
            out.append({"title": x.get("title") or x["idea"][:12], "idea": x["idea"], "category": x.get("category") or "", "group": x.get("group") or ""}
                       if isinstance(x, dict) else {"title": x[:12], "idea": x, "category": "", "group": ""})
    out += [{"title": i[:12], "idea": i} for i in ideas]
    if not out:
        raise SystemExit("請給點子：--ideas ideas.json 或 --idea \"…\"")
    return out


def git_meta() -> dict:
    """這份結果對應的版本：短 SHA、未 commit 的改動檔數（含未追蹤）、開跑時間。只讀 git，不寫。"""
    def g(*a):
        try:
            return subprocess.run(["git", *a], cwd=str(Path(__file__).resolve().parents[2]), capture_output=True, text=True, timeout=20).stdout
        except Exception:  # noqa: BLE001
            return ""
    sha = g("rev-parse", "--short", "HEAD").strip() or "unknown"
    dirty = len([ln for ln in g("status", "--porcelain").splitlines() if ln.strip()])
    return {"git_commit": sha, "uncommitted_files": dirty, "started_at": time.strftime("%Y-%m-%d %H:%M:%S")}


def count_calls(pid: str) -> dict:
    """這個專案的模型呼叫數（含失敗的嘗試）：lite 與非 lite。LLM_MOCK 沒有紀錄就是 0。
    poc_fill＝POC 語音／對話入口請後端 AI 填欄位的次數（/api/poc/fill 帶 project_id 時記在這個專案），已經算在 lite 裡（每點子上限 55 含它）。"""
    from backend.app import db
    rows = db.usage_summary(pid)["calls"]
    lite = sum(1 for r in rows if "lite" in (r.get("model") or ""))
    return {"lite": lite, "other": sum(1 for r in rows if r.get("model") and "lite" not in r["model"]),
            "poc_fill": sum(1 for r in rows if r.get("agent") == "poc_fill")}


def lite_left(real: bool) -> int | None:
    """今天 lite 還剩幾次（不含保留額度）；mock 或查不到回 None。"""
    if not real:
        return None
    try:
        from backend.agents.common import quota
        from backend.agents.common import llm
        return quota.remaining(llm.model_for("default"), include_reserve=False)
    except Exception:  # noqa: BLE001
        return None


def pick_routes(spec: dict | None, n: int = 2) -> list[str]:
    """首頁以外最多 n 個內頁（跳過帶參數的路由）；沒有 pages 時回 []。"""
    out = []
    for p in (spec or {}).get("pages") or []:
        r = str(p.get("route") or "")
        if r and r not in ("/", "") and ":" not in r and r not in out:
            out.append(r)
    return out[:n]


def shoot(preview_url: str, spec: dict | None, out_dir: Path, tag: str) -> dict:
    """首頁＋兩個內頁，手機與桌面各一張。回傳 {"home_phone": 路徑, "home_desktop": …, "p1_phone": …}；失敗的不放。"""
    rt = str(Path(__file__).resolve().parents[2] / "poc-runtime")
    if rt not in sys.path:
        sys.path.insert(0, rt)
    from pocrt.screenshot import run_steps  # type: ignore
    pages = [("home", "")] + [(f"p{i}", "#" + r) for i, r in enumerate(pick_routes(spec), 1)]
    shots: dict = {}
    for dev, vp in (("phone", PHONE), ("desktop", DESKTOP)):
        for name, route in pages:
            tmp = out_dir / "_tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            res = run_steps(preview_url, [{"action": "goto", "value": route}, {"action": "wait", "value": "600"}, {"action": "screenshot"}], str(tmp), viewport=vp)
            png = next((s["screenshot"] for s in reversed(res.get("steps") or []) if s.get("screenshot")), None)
            src = (tmp / png) if png and not Path(png).is_absolute() else Path(png) if png else None
            if src and src.is_file():
                dst = out_dir / f"{tag}_{name}_{dev}.png"
                shutil.copy(src, dst)
                shots[f"{name}_{dev}"] = dst.name
        shutil.rmtree(out_dir / "_tmp", ignore_errors=True)
    return shots


def preserve_failure(c, pid: str, out_dir: Path, tb: str | None = None) -> dict:
    """失敗的點子：把證據留在 out/failed/<pid>/（DB 副本、專案 failure、tasks、events 含 traceback、各 artifact 最新版、模型呼叫紀錄）。
    回傳 {"failure": …, "failed_dir": …}。這裡自己不能再失敗（包起來），因為它是失敗時才跑的。"""
    from backend.app import db
    d = out_dir / "failed" / pid
    info: dict = {"failure": None, "failed_dir": str(d)}
    try:
        d.mkdir(parents=True, exist_ok=True)
        snap = c.get(f"/api/projects/{pid}").json()
        info["failure"] = snap.get("failure") or {"message": (f"已交付，但驗收 verdict 不是 pass（{(db.get_artifact(pid, 'acceptance_report') or {}).get('verdict')}）" if snap.get("status") == "delivered" else f"狀態 {snap.get('status')}（不是 failed）"), "detail": snap.get("error"), "traceback": tb}
        if tb and not info["failure"].get("traceback"):
            info["failure"]["traceback"] = tb
        (d / "failure.json").write_text(json.dumps({"snapshot": snap, "failure": info["failure"], "runner_traceback": tb}, ensure_ascii=False, indent=2, default=str), "utf-8")
        (d / "tasks.json").write_text(json.dumps(db.list_tasks(pid), ensure_ascii=False, indent=2, default=str), "utf-8")
        (d / "events.json").write_text(json.dumps(db.events_after(pid, 0), ensure_ascii=False, indent=2, default=str), "utf-8")
        (d / "llm_calls.json").write_text(json.dumps(db.usage_summary(pid)["calls"], ensure_ascii=False, indent=2, default=str), "utf-8")
        raws = db.list_llm_raw(pid)
        if raws:                                  # 每次 LLM 呼叫的原始回覆（最後 20 筆、每筆 ≤2 萬字；已遮掉金鑰樣式；不含 headers／請求）
            rd = d / "llm_raw"
            rd.mkdir(exist_ok=True)
            for r in raws:
                (rd / f"{r['id']:03d}_{r['agent'] or 'agent'}_{(r['model'] or 'model').replace('/', '_')}_{'ok' if r['ok'] else 'FAILED'}.txt").write_text(
                    f"# agent={r['agent']} model={r['model']} ok={bool(r['ok'])} error={r['error'] or ''}\n\n{r['output']}", "utf-8")
        ig = shutil.ignore_patterns("node_modules", ".deps", "dist", ".cache", "*.log")
        for env, name, sub_ in (("POC_VERSIONS_DIR", "poc_versions", pid), ("ACCEPTANCE_OUT_DIR", "acceptance", pid)):   # POC 原始碼（各版）與驗收截圖
            src = Path(os.environ.get(env) or "") / sub_
            if os.environ.get(env) and src.is_dir():
                shutil.copytree(src, d / name, ignore=ig, dirs_exist_ok=True)
        arts = {}
        for t in db.ARTIFACT_TYPES if hasattr(db, "ARTIFACT_TYPES") else []:
            a = db.get_artifact(pid, t)
            if a:
                arts[t] = a
        if not arts:
            from shared.schemas import ARTIFACT_MODELS
            arts = {t: a for t in ARTIFACT_MODELS if (a := db.get_artifact(pid, t))}
        (d / "artifacts.json").write_text(json.dumps(arts, ensure_ascii=False, indent=2, default=str), "utf-8")
        for name, src in (("batch.db", db.db_path()), ("batch.db.langgraph", db.db_path() + ".langgraph")):
            if Path(src).is_file():
                s, t = sqlite3.connect(src), sqlite3.connect(d / name)
                s.backup(t)
                s.close()
                t.close()
        (d / "replay.txt").write_text(f"uv run --project backend python -m backend.tests.real_ideas_batch --replay '{d}'\n專案 id：{pid}\n", "utf-8")
    except Exception as e:  # noqa: BLE001
        info["preserve_error"] = f"{type(e).__name__}: {e}"
    return info


def collect(c, pid: str, state: dict, out_dir: Path, tag: str, with_shots: bool) -> dict:
    from backend.app import db, trial_notes
    spec = db.get_artifact(pid, "design_spec") or {}
    poc = db.get_artifact(pid, "poc_build") or {}
    brief = db.get_artifact(pid, "idea_brief") or {}
    acc = db.get_artifact(pid, "acceptance_report") or {}
    layout = spec.get("layout") or {}
    style = spec.get("chosen_style") or {}
    ctl, summ = trial_notes.meta_audit(pid, poc)
    results = [r for r in acc.get("results") or [] if not str(r.get("criterion_id", "")).startswith("SMOKE-")]
    fails = [r for r in results if r.get("status") == "fail"]
    honest = [r for r in fails if HONEST_RE.search(r.get("note") or "")]
    smoke = [r for r in acc.get("results") or [] if str(r.get("criterion_id", "")).startswith("SMOKE-")]
    works = sum(1 for r in smoke if (r.get("note") or "").startswith("works"))
    notes = trial_notes.for_state({"project_id": pid, "poc_build": poc, "idea_brief": brief, "design_spec": spec, "acceptance_report": acc,
                                   "lookup_data": db.get_artifact(pid, "lookup_data")})
    calls = count_calls(pid)
    return {
        "status": state.get("status"), "round": acc.get("round"), "verdict": acc.get("verdict"),
        "archetype": layout.get("archetype"), "nav": layout.get("nav"), "style": style.get("id"), "style_name": style.get("name"),
        "audit": (f"{summ['works']}/{summ['total']}" if summ and "works" in summ and "total" in summ else (f"{works}/{len(smoke)}" if smoke else None)),
        "audit_controls": len(ctl) if ctl else 0,
        "criteria": f"{len(results) - len(fails)}/{len(results)}", "failed": [r["criterion_id"] for r in fails],
        "unmet": [{"id": r.get("criterion_id"), "status": r.get("status"), "note": (r.get("note") or "")[:150]} for r in results if r.get("status") != "pass"],
        "honesty_blocked": bool(honest or brief.get("quality_warnings")), "honesty_notes": [r.get("note", "")[:100] for r in honest][:3],
        "quality_warnings": brief.get("quality_warnings") or [],
        "not_implemented": len(notes["not_implemented"]), "simulated": len(notes["simulated"]),
        "lite_calls": calls["lite"], "other_calls": calls["other"], "poc_fill_calls": calls.get("poc_fill", 0),
        "preview_url": poc.get("preview_url"), "version": poc.get("version"),
        "shots": shoot(poc["preview_url"], spec, out_dir, tag) if with_shots and poc.get("preview_url") else {},
    }


def run_one(c, idea: dict, tag: str, out_dir: Path, real: bool, say, with_shots: bool = True) -> dict:
    from backend.app import demo_record
    t0 = time.time()
    pid = c.post("/api/projects", json={"idea": idea["idea"], "title": idea["title"], "options": {"fake_rejections": 0}}).json()["id"]
    say(f"[{tag}] {idea['title']}  專案 {pid}")
    stopped = None
    tb = None

    def guard(msg):
        say(msg)
        n = count_calls(pid)["lite"]
        if real and n > MAX_LITE_PER_IDEA:             # 上限只管真模型；mock 的紀錄不是真呼叫
            raise BudgetStop(f"lite 呼叫 {n} 次，超過每個點子上限 {MAX_LITE_PER_IDEA}")
    try:
        s = demo_record.drive(c, pid, guard, deadline=25 * 60)
    except BudgetStop as e:
        stopped = str(e)
        s = c.get(f"/api/projects/{pid}").json()
    except Exception as e:  # noqa: BLE001
        stopped = f"{type(e).__name__}: {str(e)[:160]}"
        tb = traceback.format_exc()
        s = c.get(f"/api/projects/{pid}").json()
    row = {"tag": tag, "title": idea["title"], "category": idea.get("category") or "", "idea": idea["idea"], "project_id": pid, "seconds": round(time.time() - t0), "stopped": stopped}
    bad = s.get("status") != "delivered" or bool(stopped)
    row.update(collect(c, pid, s, out_dir, tag, with_shots and not bad))
    if bad:
        row.update(preserve_failure(c, pid, out_dir, tb))
        f = row.get("failure") or {}
        row["stopped"] = row["stopped"] or f"失敗：{f.get('message') or s.get('error')}"
        say(f"  ✗ {row['stopped']}　證據：{row['failed_dir']}")
    elif row.get("verdict") != "pass":            # 交付了但驗收沒全過：一樣留證據（artifacts 含每條 AC 的 note、POC 原始碼、驗收截圖），但不算「失敗」
        ev = preserve_failure(c, pid, out_dir, tb)
        row["evidence_dir"] = ev.get("failed_dir")
        if ev.get("preserve_error"):
            row["preserve_error"] = ev["preserve_error"]
        say(f"  △ 交付但驗收 {row.get('verdict')}（{len(row.get('unmet') or [])} 條沒過）　證據：{row['evidence_dir']}")
    if real and row["lite_calls"] > MAX_LITE_PER_IDEA and not stopped:
        row["stopped"] = f"lite 呼叫 {row['lite_calls']} 次，超過上限 {MAX_LITE_PER_IDEA}"
    return row


def table_md(rows: list[dict], real: bool, meta: dict | None = None) -> str:
    head = "| # | 點子 | 分類 | 狀態 | 版面 | 導覽 | 風格 | 功能巡檢 | 驗收 | 誠實擋下 | 未實作／模擬 | lite | Flash（other） | 秒 | 備註 |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|\n"
    lines = []
    for r in rows:
        note = r.get("stopped") or ("；".join(r.get("honesty_notes") or [])[:60])
        flash = " Flash!" if real and r.get("other_calls") else ""
        other = r.get("other_calls") or 0
        lines.append(f"| {r['tag']} | {r['title']} | {r.get('category') or '-'} | {r.get('status')} | {r.get('archetype') or '-'} | {r.get('nav') or '-'} | {r.get('style') or '-'} | "
                     f"{r.get('audit') or '-'} | {r.get('criteria')}（{r.get('verdict')}，第 {r.get('round')} 輪） | {'是' if r.get('honesty_blocked') else '否'} | "
                     f"{r.get('not_implemented')}／{r.get('simulated')} | {r.get('lite_calls')}{f"（語音填欄位 {r['poc_fill_calls']}）" if r.get('poc_fill_calls') else ""}{flash} | {other} | {r.get('seconds')} | {note} |")
    mode = "真實模型（lite）" if real else "LLM_MOCK（沒有呼叫真模型）"
    fails = [r for r in rows if r.get("failure")]
    detail = ""
    if fails:
        detail = "\n## 失敗細節\n\n" + "\n".join(
            f"- **{r['tag']} {r['title']}**（專案 {r['project_id']}）：{r['failure'].get('message')}\n"
            f"  - 步驟：{r['failure'].get('stage')}／{r['failure'].get('agent')}／{r['failure'].get('step')}；種類：{r['failure'].get('kind')}；可重試：{r['failure'].get('retryable')}\n"
            f"  - 原始錯誤：{str(r['failure'].get('detail'))[:300]}\n  - 證據：`{r.get('failed_dir')}`（含 traceback、DB 副本；重跑：`--replay`）" for r in fails) + "\n"
    unmet = [r for r in rows if r.get("unmet")]
    if unmet:
        detail += "\n## 沒過的驗收條件\n\n" + "\n".join(
            f"- **{r['tag']} {r['title']}**（verdict {r.get('verdict')}）" + (f"　證據：`{r.get('failed_dir') or r.get('evidence_dir')}`" if (r.get("failed_dir") or r.get("evidence_dir")) else "") + "\n"
            + "\n".join(f"  - {u['id']}（{u['status']}）：{(u['note'] or '（沒有 note）')[:150]}" for u in r["unmet"]) for r in unmet) + "\n"
    ver = (f"版本：git `{meta['git_commit']}`　未 commit 的改動：{meta['uncommitted_files']} 個檔"
           f"{'（跑的不是這個 commit 的純淨內容）' if meta['uncommitted_files'] else ''}　開跑時間：{meta['started_at']}\n\n") if meta else ""
    return f"# 多點子批次結果\n\n{ver}模式：{mode}　點子數：{len(rows)}\n\n{head}" + "\n".join(lines) + "\n" + detail


def montage(rows: list[dict], out_dir: Path) -> Path | None:
    """把每個點子的首頁（手機、桌面）並排成一張圖：先寫 HTML，再用 Dev B 的截圖工具截成 PNG（沒有就只留 HTML）。"""
    cells = []
    for r in rows:
        ph, dk = (r.get("shots") or {}).get("home_phone"), (r.get("shots") or {}).get("home_desktop")
        if not (ph or dk):
            continue
        cells.append(f"<div class=c><h4>{r['tag']} {r['title']}</h4><div class=r>" + (f"<img src='{ph}' width=195>" if ph else "") + (f"<img src='{dk}' width=420>" if dk else "")
                     + f"</div><small>{r.get('archetype') or '-'} / {r.get('style') or '-'}</small></div>")
    if not cells:
        return None
    html = out_dir / "homes.html"
    html.write_text("<meta charset=utf-8><style>body{font:13px sans-serif;margin:8px;display:flex;flex-wrap:wrap;gap:12px}.c{border:1px solid #ccc;padding:6px}"
                    ".r{display:flex;gap:6px;align-items:flex-start}img{border:1px solid #ddd}</style>" + "".join(cells), "utf-8")
    try:
        rt = str(Path(__file__).resolve().parents[2] / "poc-runtime")
        if rt not in sys.path:
            sys.path.insert(0, rt)
        from pocrt.screenshot import run_steps  # type: ignore
        tmp = out_dir / "_m"
        res = run_steps(html.resolve().as_uri(), [{"action": "wait", "value": "800"}, {"action": "screenshot"}], str(tmp), viewport=(1700, 1000))
        png = next((s["screenshot"] for s in reversed(res.get("steps") or []) if s.get("screenshot")), None)
        src = tmp / png if png and not Path(png).is_absolute() else Path(png) if png else None
        if src and src.is_file():
            dst = out_dir / "homes.png"
            shutil.copy(src, dst)
            shutil.rmtree(tmp, ignore_errors=True)
            return dst
    except Exception:  # noqa: BLE001
        pass
    return html


def replay(folder: str) -> int:
    """--replay <out/failed/<pid>>：把保留的 DB 複製到暫存，強制 LLM_MOCK=1，對失敗的專案 POST /retry，從失敗的那一步重跑。
    不花任何額度（LLM_MOCK）。印出原本的失敗、重跑結果；mock 的輸出通常能過，所以重點是「這一步的輸入狀態與流程」能不能重現／走得通，
    真正的 AI 輸出問題看 failed/<pid>/events.json 裡的 agent_output_rejected 與 failure.json 的 traceback。"""
    d = Path(folder)
    meta = json.loads((d / "failure.json").read_text("utf-8"))
    pid = meta["snapshot"]["id"]
    tmp = Path(tempfile.mkdtemp(prefix="replay-"))
    shutil.copy(d / "batch.db", tmp / "r.db")
    if (d / "batch.db.langgraph").is_file():
        shutil.copy(d / "batch.db.langgraph", tmp / "r.db.langgraph")
    os.environ.update({"IDEA2POC_DB": str(tmp / "r.db"), "POC_VERSIONS_DIR": str(tmp / "versions"), "ACCEPTANCE_OUT_DIR": str(tmp / "acceptance"),
                       "RESEARCH_CACHE_DIR": str(tmp / "rcache"), "LLM_USAGE_LOG": str(tmp / "usage.jsonl"), "POC_PREVIEW_PORT": str(_free_port()),
                       "LLM_MOCK": "1", "LLM_USE_RESERVE": "0", "IDEA2POC_AGENTS": "auto"})
    os.environ.pop("BATCH_REAL_APPROVED", None)
    f = meta.get("failure") or {}
    print(f"原本的失敗：{f.get('message')}\n  原始錯誤：{str(f.get('detail'))[:300]}")
    from fastapi.testclient import TestClient
    from backend.app import demo_record
    from backend.app.main import app
    try:
        with TestClient(app) as c:
            s0 = c.get(f"/api/projects/{pid}").json()
            print(f"還原後狀態：{s0['status']}（階段 {s0['stage']}）")
            if s0["status"] == "failed":
                r = c.post(f"/api/projects/{pid}/retry")
                if r.status_code >= 300:
                    print(f"重試被拒：{r.status_code} {r.text}")
                    return 1
            s = demo_record.drive(c, pid, lambda m: print(m, flush=True), deadline=10 * 60)
            print(f"重跑結果（LLM_MOCK）：{s['status']}")
            if s.get("failure"):
                print(f"又失敗了：{s['failure']['message']}\n{s['failure'].get('traceback') or ''}")
            return 0 if s["status"] == "delivered" else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="多點子批次跑測器")
    ap.add_argument("--ideas")
    ap.add_argument("--idea", action="append", default=[])
    ap.add_argument("--out")
    ap.add_argument("--replay", metavar="FAILED_DIR", help="用保留的失敗資料夾（out/failed/<pid>）以 LLM_MOCK 重跑失敗的那一步，不花額度")
    ap.add_argument("--real", action="store_true", help="用真模型（lite）；還需要環境變數 BATCH_REAL_APPROVED=1")
    ap.add_argument("--no-shots", action="store_true")
    ap.add_argument("--group", choices=["A", "B"], help="只跑題庫（--ideas 檔，例如 benchmark_ideas.json）裡 group 為 A 或 B 的點子")
    a = ap.parse_args(argv)
    if a.replay:
        return replay(a.replay)
    if not a.out:
        ap.error("需要 --out")
    ideas = load_ideas(a.ideas, a.idea)
    if a.group:
        ideas = [i for i in ideas if i.get("group") == a.group]
        if not ideas:
            ap.error(f"--group {a.group}：題庫裡沒有這一組的點子")
    if a.real and os.environ.get("BATCH_REAL_APPROVED") != "1":
        print("拒絕：真模型批次要 PM 核准後設 BATCH_REAL_APPROVED=1。", file=sys.stderr)
        return 2
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="batch-"))
    os.environ.update({"IDEA2POC_DB": str(tmp / "b.db"), "POC_VERSIONS_DIR": str(tmp / "versions"), "ACCEPTANCE_OUT_DIR": str(tmp / "acceptance"),
                       "RESEARCH_CACHE_DIR": str(tmp / "rcache"), "LLM_USAGE_LOG": str(tmp / "usage.jsonl"), "POC_PREVIEW_PORT": str(_free_port()),
                       "LLM_USE_RESERVE": "0", "IDEA2POC_AGENTS": "auto"})
    if a.real:
        os.environ.pop("LLM_MOCK", None)
    else:
        os.environ["LLM_MOCK"] = "1"
    from fastapi.testclient import TestClient
    from backend.app.main import app
    meta = {**git_meta(), "mode": "real" if a.real else "mock", "group": a.group, "ideas": [i["title"] for i in ideas]}
    rows: list[dict] = []
    say = lambda m: print(m, flush=True)  # noqa: E731
    with TestClient(app) as c:
        for i, idea in enumerate(ideas, 1):
            left = lite_left(a.real)
            if left is not None and left < MIN_LITE_LEFT:
                say(f"停止：今天 lite 剩 {left} 次，少於 {MIN_LITE_LEFT}；第 {i} 個點子起不跑。")
                break
            rows.append(run_one(c, idea, f"{i:02d}", out, a.real, say, not a.no_shots))
            (out / "summary.json").write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=2), "utf-8")
    (out / "summary.md").write_text(table_md(rows, a.real, meta), "utf-8")
    m = montage(rows, out)
    print(table_md(rows, a.real, meta))
    print(f"總表：{out / 'summary.md'}　並排圖：{m or '（沒有截圖）'}")
    shutil.rmtree(tmp, ignore_errors=True)
    return 0 if rows and all(not r.get("stopped") for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
