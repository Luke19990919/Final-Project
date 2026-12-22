"""失敗要說得出「哪一步、哪個 Agent、為什麼」：不能只有 status=failed。

寫入：graph 的 agent 節點例外時，agent_failed 事件帶 step（節點代碼）／stage／agent／task／kind／完整 traceback；
      orchestrator 在整個 graph 失敗時再發一個 error 事件，帶同樣欄位（agent 節點引起的就沿用 agent_failed 的資料）。
讀取：for_project(p) 組出專案 GET 的 `failure`（沒失敗＝None）。"""
from __future__ import annotations

import traceback
from typing import Optional

from . import db

STAGE_LABEL = {"clarify": "釐清需求", "research": "研究", "design": "設計", "develop": "開發", "verify": "驗收"}
# 不重試也沒用的種類：額度用完、預算超過；其餘（限速、過載、逾時、驗證沒過、程式例外）都可以重試這一步
NOT_RETRYABLE = ("budget", "quota", "billing")
PLAIN = {
    "rate_limit": "模型服務暫時限速，等一下再試",
    "unavailable": "模型服務暫時過載，等一下再試",
    "timeout": "這一步等太久沒有回應",
    "validation": "AI 這一步的輸出格式或內容沒有通過檢查",
    "billing": "Claude 帳戶的預付額度用完了，要先到 Anthropic Console 加值，重試才有用",
    "quota": "今天的模型額度用完了，重試也沒用，要等隔天（或改看預錄的 Demo）",
    "budget": "這個專案的預算用完了",
    "interrupted": "後端重啟，執行被中斷",
    "exception": "這一步程式出錯",
}


def tb_text(e: BaseException) -> str:
    return "".join(traceback.format_exception(type(e), e, e.__traceback__))[-6000:]


def _last_event(pid: str, types: tuple[str, ...]) -> Optional[dict]:
    with db.conn() as c:
        q = ",".join("?" * len(types))
        r = c.execute(f"SELECT * FROM events WHERE project_id=? AND type IN ({q}) ORDER BY id DESC LIMIT 1", (pid, *types)).fetchone()
    return db._row(r, ("data",)) if r else None


def clip_output(out: dict, limit: int = 20000) -> str:
    import json
    try:
        return json.dumps(out, ensure_ascii=False, default=str)[:limit]
    except Exception:  # noqa: BLE001
        return repr(out)[:limit]


def on_graph_error(pid: str, e: BaseException) -> dict:
    """orchestrator 抓到 graph 例外時呼叫：回傳要放進 error 事件的欄位（step／stage／agent／task／kind／traceback）。"""
    msg = str(e) or repr(e)
    info = {"error": msg, "retryable": True, "traceback": tb_text(e)}
    ev = _last_event(pid, ("agent_failed",))
    if ev and (ev["data"].get("error") or "") == msg:
        d = ev["data"]
        info.update({k: d.get(k) for k in ("step", "stage", "agent", "task", "kind") if d.get(k)})
        info["problems"] = d.get("problems")
    else:
        p = db.get_project(pid) or {}
        info.update({"stage": p.get("stage"), "kind": "exception"})
    info["retryable"] = info.get("kind") not in NOT_RETRYABLE
    return info


def for_project(p: dict) -> Optional[dict]:
    if p.get("status") != "failed":
        return None
    ev = _last_event(p["id"], ("error",))
    d = dict(ev["data"]) if ev else {}
    at = ev["created_at"] if ev else p.get("updated_at")
    if not d.get("agent"):                       # 沒有 agent 資訊（重啟中斷／舊資料）→ 用最近一次失敗的 task 補
        t = next((t for t in reversed(db.list_tasks(p["id"])) if t["status"] == "failed"), None)
        if t and (not d.get("error") or d.get("kind") != "interrupted"):
            d.setdefault("error", t.get("error"))
            d.update({"agent": t["agent"], "task": t["task"], "stage": d.get("stage") or t["stage"], "kind": d.get("kind") or t.get("error_kind") or "exception"})
            at = t.get("finished_at") or at
    kind = d.get("kind") or "exception"
    stage = d.get("stage") or p.get("stage")
    raw = d.get("error") or p.get("error") or ""
    label = STAGE_LABEL.get(stage or "", stage or "")
    where = f"「{label}」階段" + (f"的 {d['agent']}（{d.get('step') or d.get('task')}）" if d.get("agent") else "")
    return {"step": d.get("step") or d.get("task") or stage, "stage": stage, "stage_label": label, "agent": d.get("agent"), "task": d.get("task"),
            "kind": kind, "message": f"{where}失敗：{PLAIN.get(kind, PLAIN['exception'])}", "detail": raw,
            "traceback": d.get("traceback"), "retryable": bool(d.get("retryable", True)) and kind not in NOT_RETRYABLE,
            "failed_at": at}
