"""專案預算：llm_usage 加總超過上限就不再啟動新的 Agent 任務。
上限：專案 options.budget_usd > 環境變數 IDEA2POC_BUDGET_USD > 預設 5 美元。"""
from __future__ import annotations

import os

from . import db, events

DEFAULT_BUDGET = 5.0


class BudgetExceeded(RuntimeError):
    pass


def limit_for(options: dict | None) -> float:
    if options and options.get("budget_usd") is not None:
        return float(options["budget_usd"])
    return float(os.environ.get("IDEA2POC_BUDGET_USD") or DEFAULT_BUDGET)


def spent(pid: str) -> float:
    return db.usage_summary(pid)["total"]["cost_usd"]


def status(pid: str, options: dict | None = None) -> dict:
    if options is None:                     # 預設一律以 DB 專案選項為準（調高預算後 retry 才會生效）
        options = (db.get_project(pid) or {}).get("options")
    lim, sp = limit_for(options), spent(pid)
    return {"limit_usd": lim, "spent_usd": round(sp, 6), "remaining_usd": round(max(lim - sp, 0), 6),
            "exceeded": sp >= lim}


def check(pid: str, options: dict | None = None) -> None:
    st = status(pid, options)
    if st["exceeded"]:
        events.emit(pid, "budget_exceeded", st)
        raise BudgetExceeded(f"已花費 ${st['spent_usd']} 達預算上限 ${st['limit_usd']}，停止新增 LLM 任務；"
                             f"調高 IDEA2POC_BUDGET_USD 或專案 options.budget_usd 後 POST /retry")


def warn_if_near(pid: str, options: dict | None = None) -> None:
    st = status(pid, options)
    if st["spent_usd"] >= 0.8 * st["limit_usd"] and not st["exceeded"]:
        if not any(e["type"] == "budget_warning" for e in db.events_after(pid, 0)):
            events.emit(pid, "budget_warning", st)


def provider(project_id: str) -> tuple[float, float]:
    """給 agents.common.llm.set_budget_provider 用：回傳 (上限 USD, 目前已花 USD)，以 DB 的 llm_usage 為準。
    後端執行時這是唯一的預算標準（options.budget_usd > IDEA2POC_BUDGET_USD > 預設 5）。"""
    p = db.get_project(project_id)
    return limit_for((p or {}).get("options")), spent(project_id)
