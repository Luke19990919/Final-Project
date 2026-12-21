"""LLM 用量記錄。Agent 呼叫 record_usage()；調度器把目前的 project_id/agent 帶入 contextvar。"""
from __future__ import annotations

import contextvars
from typing import Optional

from . import db

_ctx: contextvars.ContextVar[dict] = contextvars.ContextVar("usage_ctx", default={})


def set_context(project_id: str, agent: str, task_id: Optional[int]) -> None:
    _ctx.set({"project_id": project_id, "agent": agent, "task_id": task_id})


def record_usage(model: str, prompt_tokens: int = 0, completion_tokens: int = 0, cost_usd: float = 0.0,
                 tier: str = "", latency_ms: int = 0, ok: bool = True, error: str = "",
                 project_id: str = "", agent: str = "", fallback_from: str = "") -> None:
    c = _ctx.get()
    pid = project_id or c.get("project_id", "")
    if not pid:
        return
    db.add_usage(pid, agent or c.get("agent", ""), model, prompt_tokens, completion_tokens, cost_usd,
                 tier, latency_ms, ok, error, c.get("task_id"), fallback_from or "")


def sink(rec: dict) -> None:
    """給 AI 工程師的 common.llm.set_usage_sink(sink) 用：收 {project_id, agent, model, tier, ...}。"""
    raw = rec.get("raw_output")
    if raw:                               # llm.py 若在 usage 記錄帶 raw_output（模型原始回覆），另存一份供失敗重現；不放進 llm_usage 表
        pid = rec.get("project_id") or _ctx.get().get("project_id", "")
        if pid:
            try:
                db.add_llm_raw(pid, rec.get("agent") or _ctx.get().get("agent", ""), rec.get("model", ""), rec.get("ok", True) and rec.get("tag") != "json_invalid", rec.get("error", "") or "",
                               raw, _ctx.get().get("task_id"))
            except Exception:  # noqa: BLE001
                pass
    if rec.get("tag") == "json_invalid":  # 補送的「這份回覆解析／驗證失敗」記錄：只留原始輸出（標 FAILED），不算一次呼叫、不重複計用量
        return
    record_usage(rec.get("model", ""), rec.get("prompt_tokens", 0), rec.get("completion_tokens", 0),
                 rec.get("cost_usd", 0.0), rec.get("tier", ""), rec.get("latency_ms", 0),
                 rec.get("ok", True), rec.get("error", "") or "",
                 project_id=rec.get("project_id", ""), agent=rec.get("agent", ""),
                 fallback_from=rec.get("fallback_from") or "")


def try_register_sink() -> None:
    try:
        from backend.agents.common import llm  # type: ignore
        llm.set_usage_sink(sink)
    except Exception:
        return
    try:                                   # 限速等待提示（沒有 on_progress 的節點，例如 #0）→ SSE agent_progress
        if hasattr(llm, "set_progress_sink"):
            from . import events

            def _progress(project_id: str, agent: str, message: str) -> None:
                if project_id:
                    events.emit(project_id, "agent_progress", {"agent": agent, "task": "llm", "message": str(message)})
            llm.set_progress_sink(_progress)
    except Exception:
        pass
    try:                                   # 步驟截止時間：每次呼叫的 timeout 不超過步驟剩餘時間（llm.py 實作 set_deadline_provider 後自動生效）
        from . import runner
        if hasattr(llm, "set_deadline_provider"):
            llm.set_deadline_provider(runner.remaining)
    except Exception:
        pass
    try:                                   # 預算以後端為唯一標準（llm.py 實作 set_budget_provider 後自動生效）
        from . import budget
        if hasattr(llm, "set_budget_provider"):
            llm.set_budget_provider(budget.provider)
    except Exception:
        pass
