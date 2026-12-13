"""預錄檔驗收檢查：python -m backend.app.bundle_check <bundle.i2p.zip> --topic textbook|petsitting|coffee

檢查：(1) recorded_with=live 且 status=delivered；(2) 內容真的是該題（寵物／咖啡的需求書、研究、設計不得出現教科書字樣；
各題必須出現自己的關鍵字）；(3) textbook 的驗收有 1 次退回後通過；(4) 統計 LLM 呼叫次數（依模型）與流程耗時。
只讀 bundle，不呼叫模型。有任何 ❌ 回傳 1。"""
from __future__ import annotations

import argparse
import json
import sys
import zipfile
from collections import Counter
from datetime import datetime

MUST = {"textbook": ["教科書", "二手"], "petsitting": ["寵物", "貓", "狗"], "coffee": ["咖啡", "點餐", "集點"]}
FORBID = {"petsitting": ["教科書", "課本", "書名", "課程"], "coffee": ["教科書", "課本", "書名", "課程"], "textbook": ["寵物", "咖啡"]}


def _jl(z: zipfile.ZipFile, name: str) -> list[dict]:
    return [json.loads(x) for x in z.read(name).decode("utf-8").splitlines() if x.strip()]


def check(path: str, topic: str) -> int:
    bad = 0

    def show(ok: bool, msg: str) -> None:
        nonlocal bad
        bad += 0 if ok else 1
        print(("✅ " if ok else "❌ ") + msg)

    z = zipfile.ZipFile(path)
    man = json.loads(z.read("manifest.json"))
    show(man.get("recorded_with") == "live", f"recorded_with={man.get('recorded_with')}（需要 live）")
    show(man.get("status") == "delivered", f"status={man.get('status')}（需要 delivered）")
    arts = _jl(z, "db/artifacts.jsonl")
    text = {t: "".join(a["data"] for a in arts if a["type"] == t) for t in {a["type"] for a in arts}}
    core = "".join(text.get(t, "") for t in ("idea_brief", "research_report", "design_spec"))
    hit = [k for k in MUST[topic] if k in core]
    show(bool(hit), f"內容含該題關鍵字：{hit or '無'}（期待之一：{MUST[topic]}）")
    for w in FORBID[topic]:
        n = core.count(w)
        show(n == 0, f"需求書／研究／設計中「{w}」出現 {n} 次" + ("" if n == 0 else "（可能混入其他題的內容，請人工確認）"))
    reports = sorted((a for a in arts if a["type"] == "acceptance_report"), key=lambda a: a["version"])
    verdicts = [json.loads(a["data"]).get("verdict") for a in reports]
    print(f"   驗收報告依序：{verdicts}")
    if topic == "textbook":
        show("fail" in verdicts and verdicts[-1] != "fail", "主 Demo：有退回 1 次、最後未再 fail")
    show(bool(verdicts) and verdicts[-1] in ("pass", "unknown"), f"最後一份驗收判定：{verdicts[-1] if verdicts else '無'}")
    usage = _jl(z, "db/llm_usage.jsonl")
    by = Counter(u["model"] for u in usage)
    ok_n = sum(1 for u in usage if u.get("ok"))
    print(f"   LLM 呼叫 {len(usage)} 次（成功 {ok_n}）：{dict(by)}；成本 ${man.get('llm_cost_usd', '?')}")
    tasks = _jl(z, "db/tasks.jsonl")
    try:
        t0 = min(datetime.fromisoformat(t["started_at"]) for t in tasks if t.get("started_at"))
        t1 = max(datetime.fromisoformat(t["finished_at"]) for t in tasks if t.get("finished_at"))
        print(f"   流程耗時（第一個到最後一個 task）：{(t1 - t0).total_seconds() / 60:.1f} 分鐘（含限速／過載等待）")
    except ValueError:
        pass
    fails = [t for t in tasks if t["status"] == "failed"]
    print(f"   失敗過的 task：{len(fails)}（{Counter(t.get('error_kind') for t in fails)}）")
    return 1 if bad else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("bundle")
    ap.add_argument("--topic", required=True, choices=list(MUST))
    a = ap.parse_args()
    sys.exit(check(a.bundle, a.topic))
