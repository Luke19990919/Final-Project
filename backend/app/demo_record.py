"""預錄 Demo：用 API 自動走完所有把關（像使用者一路回答），到 delivered 後匯出專案包。

  cd backend && python -m backend.app.demo_record --topic textbook --out demo_bundles/textbook.i2p.zip
  python -m backend.app.demo_record --all            # 只錄 1 個 Demo 主題（預設 textbook；DEMO_RECORD_TOPICS=a,b 可指定）
  python -m backend.app.demo_record --idea "…" --out x.i2p.zip

沒有 API 金鑰時加 LLM_MOCK=1（mock 的 #2 只對得上二手教科書那題；petsitting／coffee 需要真 LLM）。
正式預錄建議用獨立 DB：IDEA2POC_DB=/tmp/record.db。"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

from . import bundle, db

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "agents" / "uiux" / "eval" / "cases"
TOPICS = {"textbook": "textbook.json", "petsitting": "petsitting.json", "coffee": "coffee.json"}
DEMO_TOPICS = [x.strip() for x in os.environ.get("DEMO_RECORD_TOPICS", "textbook").split(",") if x.strip() in TOPICS] or ["textbook"]   # --all 錄的主題：預設只有 1 個
DEADLINE = 20 * 60


def topic_idea(name: str) -> str:
    st = json.loads((CASES / TOPICS[name]).read_text(encoding="utf-8"))["state"]
    return st["idea"]


def drive(c: TestClient, pid: str, say=print, deadline: float = DEADLINE) -> dict:
    """自動回答：問題選第一個選項；MVP 取推薦（沒有就全選）；風格取推薦（沒有就第一個）；試用 accept。"""
    t0 = time.time()
    while time.time() - t0 < deadline:
        s = c.get(f"/api/projects/{pid}").json()
        if s["status"] in ("delivered", "failed"):
            return s
        if s["status"] != "waiting":
            time.sleep(0.5)
            continue
        if s["waiting_for"]["type"] == "message":
            msgs = c.get(f"/api/projects/{pid}/messages").json()
            qs = next((m["meta"]["questions"] for m in reversed(msgs)
                       if m["role"] == "assistant" and (m.get("meta") or {}).get("questions")), [])
            answers = {q["id"]: ((lambda o: o.get("label", "") if isinstance(o, dict) else o)(q["options"][0]) if q.get("options") else "都可以") for q in qs}   # 選項可能是 {label,desc}
            say(f"  回答問題：{list(answers.values())}")
            r = c.post(f"/api/projects/{pid}/messages", json={"content": "；".join(answers.values()) or "好", "answers": answers})
        else:
            cp = s["pending_checkpoint"]
            opts = cp["options"]
            rec = [o["id"] for o in opts if o.get("recommended")]
            if cp["kind"] == "confirm_brief":
                ids = ["approve"]
            elif cp["kind"] == "select_pain":
                ids = [o["id"] for o in opts]
            elif cp["kind"] == "select_mvp":
                ids = rec or [o["id"] for o in opts]
            elif cp["kind"] == "select_style":
                ids = rec[:1] or [opts[0]["id"]]
            elif cp["kind"] == "evidence" and any(o["id"] == "skip" for o in opts):
                ids = ["skip"]      # real-person evidence needs uploads reviewed one by one: an unattended run skips it
            elif any(o["id"] == "accept" for o in opts):
                ids = ["accept"]
            else:   # validation steps (debate_decide / expert_decide / evidence …): the recommended ones, else the first real option
                ids = rec or [next((o["id"] for o in opts if o["id"] != "skip"), opts[0]["id"])]
            say(f"  把關 {cp['kind']} → {ids}")
            r = c.post(f"/api/projects/{pid}/checkpoints/{cp['id']}/decision", json={"option_ids": ids})
        if r.status_code >= 300:
            raise RuntimeError(f"{r.status_code} {r.text}")
        time.sleep(0.3)
    raise TimeoutError(f"{deadline}s 內沒跑完（pid={pid}）")


class QuotaExhausted(RuntimeError):
    """每日額度用完：重試也沒用，要等隔天。"""


_DAILY = re.compile(r"per.?day|daily|PerDay|每日", re.I)
_TRANSIENT = re.compile(r"429|rate.?limit|quota|RESOURCE_EXHAUSTED|overloaded|503|timeout|timed out|逾時|未回應|Too Many", re.I)


def classify_failure(error: str) -> str:
    """daily（今天沒救了）｜transient（等一下重試）｜fatal（不重試）"""
    if _DAILY.search(error or "") and re.search(r"429|quota|RESOURCE_EXHAUSTED|rate", error or "", re.I):
        return "daily"
    return "transient" if _TRANSIENT.search(error or "") else "fatal"


def record(idea: str, out: str, title: str | None = None, say=print, resume: str | None = None,
           max_retries: int = 6, backoff: float = 60.0, reject_once: str | None = None) -> dict:
    """走完流程後匯出。被限速／逾時（transient）就等一下再 POST /retry 續跑，不會整個失敗重來；
    每日額度用完 → QuotaExhausted（已跑的專案保留，可用 --resume <project_id> 隔天續錄）。"""
    from .main import app
    with TestClient(app) as c:
        if resume:
            pid = resume
            say(f"續錄專案 {pid}")
            if c.get(f"/api/projects/{pid}").status_code != 200:
                raise RuntimeError(f"找不到專案 {pid}（要用同一個 IDEA2POC_DB）")
            if c.get(f"/api/projects/{pid}").json()["status"] == "failed":
                c.post(f"/api/projects/{pid}/retry")
        else:
            opts: dict = {"fake_rejections": 0}
            if reject_once:        # 展示用：驗收第 1 輪指定一條不通過（只換判定結果，截圖與其他檢查仍是真的）；格式 AC-2[:owner]
                ac, _, owner = reject_once.partition(":")
                opts["acceptance_stub"] = {"default": "pass", "fail": {ac: {"owner": owner or "dev", "rounds": [1]}}}
            pid = c.post("/api/projects", json={"idea": idea, "title": title, "options": opts}).json()["id"]
            say(f"專案 {pid}：{idea}")
        attempts = 0
        while True:
            s = drive(c, pid, say)
            if s["status"] == "delivered":
                break
            kind = classify_failure(s.get("error") or "")
            tk = [t for t in c.get(f"/api/projects/{pid}/tasks").json() if t["status"] == "failed"]
            if tk and tk[-1].get("error_kind") == "quota":          # llm.py 的 QuotaExceeded＝每日額度
                kind = "daily"
            elif tk and tk[-1].get("error_kind") in ("rate_limit", "unavailable") and kind != "daily":
                kind = "transient"
            overloaded = bool(tk) and tk[-1].get("error_kind") == "unavailable"
            if kind == "daily":
                raise QuotaExhausted(f"每日額度用完（專案 {pid} 已保留，明天用 --resume {pid} 續錄）：{(s.get('error') or '')[:200]}")
            if kind == "fatal" or attempts >= max_retries:
                raise RuntimeError(f"沒有交付（專案 {pid}）：status={s['status']} error={s['error']}")
            attempts += 1
            wait = min(backoff * attempts, 300)
            if overloaded:                                # 503 過載通常持續 1～2 分鐘：至少等 2.5 分鐘（backoff 很小的測試不受影響）
                wait = max(wait, min(150.0, backoff * 2.5))
            say(f"  {'模型過載（503）' if overloaded else '被限速／逾時'}，{wait:.0f} 秒後重試（第 {attempts}/{max_retries} 次）：{(s.get('error') or '')[:80]}")
            time.sleep(wait)
            c.post(f"/api/projects/{pid}/retry")
        if reject_once:
            hist = c.get(f"/api/projects/{pid}").json().get("acceptance_history") or []
            if not any(r.get("verdict") == "fail" for r in hist):
                say(f"  ⚠ 指定的退回（{reject_once}）沒有發生（驗收條件 id 可能不存在）：這題沒有「退回 1 次」的流程")
        bundle.export_project(pid, out)
        say(f"已匯出 → {out}")
        return {"project_id": pid, "out": out}


def _is_live_bundle(path: str) -> bool:
    import zipfile
    try:
        man = json.loads(zipfile.ZipFile(path).read("manifest.json"))
        return man.get("recorded_with") == "live" and man.get("status") == "delivered"
    except Exception:  # noqa: BLE001
        return False


def main(argv: list[str]) -> int:
    # 免費額度預設（環境變數或 .env 已設定就尊重）：Agent 會因限速等待，逾時放大 2 倍；並行 2；保留額度預設不動用（--use-reserve 才開）
    try:
        from dotenv import dotenv_values, find_dotenv
        dv = dotenv_values(find_dotenv(usecwd=True))
    except ImportError:
        dv = {}
    for k, v in (("IDEA2POC_TIMEOUT_SCALE", "2"), ("LLM_MAX_CONCURRENCY", "2")):
        if k not in os.environ and not dv.get(k):
            os.environ[k] = v
    ap = argparse.ArgumentParser(prog="python -m backend.app.demo_record")
    ap.add_argument("--topic", choices=list(TOPICS))
    ap.add_argument("--idea")
    ap.add_argument("--out")
    ap.add_argument("--out-dir", help="預錄檔輸出資料夾（預設 backend/demo_bundles；重錄建議先輸出到 backend/demo_bundles/_new/，驗收後再換上去）")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--force", action="store_true", help="--all 時連已錄好的真 LLM 版也重錄（預設會跳過）")
    ap.add_argument("--resume", metavar="PROJECT_ID", help="續錄先前被中斷／失敗的專案（同一個 IDEA2POC_DB）")
    ap.add_argument("--cooldown", type=float, default=float(os.environ.get("DEMO_RECORD_COOLDOWN", 60)),
                    help="題目之間等待秒數（免費額度有每分鐘上限；預設 60）")
    ap.add_argument("--reject-once", metavar="AC[:owner]", default=None,
                    help="驗收第 1 輪指定一條不通過（展示退回流程）。--all 時預設只套用在 textbook 並用 AC-2:dev；--topic 要自己指定")
    ap.add_argument("--use-reserve", action="store_true",
                    help="允許動用保留額度（LLM_USE_RESERVE=1）。預設不動用；只有快錄完、確定不夠時才開")
    a = ap.parse_args(argv)
    if a.use_reserve:
        os.environ["LLM_USE_RESERVE"] = "1"
    db.init_db()
    odir = Path(a.out_dir) if a.out_dir else ROOT / "demo_bundles"
    odir.mkdir(parents=True, exist_ok=True)
    if a.resume:
        out = a.out or str(odir / f"{a.topic or 'custom'}.i2p.zip")
        try:
            record("", out, resume=a.resume)
            return 0
        except QuotaExhausted as e:
            print(f"額度用完：{e}", file=sys.stderr)
            return 2
        except Exception as e:  # noqa: BLE001
            print(f"失敗：{e}", file=sys.stderr)
            return 1
    jobs = []
    if a.all:
        jobs = [(topic_idea(t), str(odir / f"{t}.i2p.zip"),
                 (a.reject_once or "AC-2:dev") if t == "textbook" else None) for t in DEMO_TOPICS]
    elif a.topic or a.idea:
        idea = a.idea or topic_idea(a.topic)
        jobs = [(idea, a.out or str(odir / f"{a.topic or 'custom'}.i2p.zip"), a.reject_once)]
    else:
        ap.error("需要 --topic／--idea／--all／--resume")
    rc, first = 0, True
    for idea, out, rej in jobs:
        if a.all and not a.force and _is_live_bundle(out):
            print(f"略過（已是真 LLM 版）：{Path(out).name}（--force 可重錄）")
            continue
        if not first and a.cooldown > 0:
            print(f"（等 {a.cooldown:.0f} 秒再錄下一題，避免被限速）")
            time.sleep(a.cooldown)
        first = False
        try:
            record(idea, out, reject_once=rej)
        except QuotaExhausted as e:
            print(f"額度用完，停止：{e}\n已完成的預錄檔都保留；之後再跑 --all 會自動略過已完成的、續錄剩下的。", file=sys.stderr)
            return 2
        except Exception as e:  # noqa: BLE001
            print(f"失敗：{idea[:20]}… → {e}", file=sys.stderr)
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
