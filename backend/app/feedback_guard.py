"""使用者回饋的驗收守門（USER-FB）：使用者的回饋原文要變成一條必查的驗收條件，而且「只有說明文字、沒有真的改變行為」不能判通過。
兩層：
1) add_fix_criteria(s)：試用回饋被分流為「修正」時，程式為每一項補 1 條 AC（source=feedback，不呼叫模型），驗收一定會檢查它。
2) guard(s)：驗收報告交出來後、存檔前，程式覆核「回饋 AC」：
   - 這一輪修正沒有真的改到程式或設計規格（s["_fix_applied"] 不成立）→ 一律判 fail；
   - POC 原始碼裡出現「已從…爬取／查詢／取得」這類資料來源聲稱，但沒有 build 前查到的 lookup_data（status ok／partial）撐腰 → 判 fail。
   不信模型自己說的「已滿足回饋」。"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

CLAIM_RE = re.compile(r"已(?:從|由)[^。\n]{0,24}(?:爬取|爬蟲|抓取|擷取|查詢|取得)|爬取自|資料(?:來源|取自)[:：]\s*(?:衛福部|政府|官方)")
SKIP_DIRS = {"node_modules", "dist", ".tts-cache", "audio", "__pycache__"}
EXTS = {".tsx", ".ts", ".jsx", ".js", ".html", ".json", ".md"}
MAX_FILE, MAX_FILES = 200_000, 400


def _fb_ids(s: dict) -> list[str]:
    return [a["id"] for a in (s.get("idea_brief") or {}).get("acceptance_criteria", []) or [] if a.get("source") == "feedback"]


def open_fix_log(s: dict) -> Optional[dict]:
    log = s.get("feedback_log") or []
    return log[-1] if log and not log[-1].get("closed") and log[-1].get("kind") in ("fix", "new_capability") else None


def fake_claims(source_path: Optional[str], limit: int = 3) -> list[str]:
    """POC 原始碼裡的資料來源聲稱（最多 limit 條，「檔名：片段」）。沒有資料夾或讀不到就回 []。"""
    root = Path(source_path or "")
    if not source_path or not root.is_dir():
        return []
    out, n = [], 0
    for p in sorted(root.rglob("*")):
        if n >= MAX_FILES or len(out) >= limit:
            break
        if not p.is_file() or p.suffix not in EXTS or SKIP_DIRS & set(p.relative_to(root).parts):
            continue
        n += 1
        try:
            if p.stat().st_size > MAX_FILE:
                continue
            m = CLAIM_RE.search(p.read_text("utf-8", "ignore"))
        except OSError:
            continue
        if m:
            out.append(f"{p.relative_to(root)}：{m.group(0)[:40]}")
    return out


def guard(s: dict) -> list[str]:
    """覆核回饋 AC，回傳被改成 fail 的 AC 編號；順便把 verdict 改成與 results 一致。"""
    ar = s.get("acceptance_report")
    ids = set(_fb_ids(s))
    if not isinstance(ar, dict) or not ids or not open_fix_log(s):
        return []
    reasons = []
    if not s.get("_fix_applied"):
        reasons.append("這一輪修正沒有真的改到程式或設計規格（沒有檔案被修改、頁面與元件也沒變），不能算已回應使用者的回饋")
    lk = s.get("lookup_data") or {}
    claims = [] if lk.get("status") in ("ok", "partial") else fake_claims((s.get("poc_build") or {}).get("source_path"))
    if claims:
        reasons.append("POC 裡有「資料是查來的」這類說法，但沒有 build 前查到的資料可以支持：" + "；".join(claims))
    if not reasons:
        return []
    owner = next((t for t in open_fix_log(s).get("targets") or [] if t in ("uiux", "dev")), "dev")
    changed = []
    for r in ar.get("results") or []:
        if r.get("criterion_id") in ids and r.get("status") != "fail":
            r["status"], r["owner"] = "fail", owner
            r["note"] = "；".join(reasons)[:300]
            changed.append(r["criterion_id"])
    if changed:
        ar["verdict"] = "fail"
    return changed
