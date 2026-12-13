"""Agent 執行逾時：在獨立執行緒跑 run(state)，超過時限就放棄等待並讓節點失敗（可 retry）。
注意：Python 無法強殺執行緒，逾時的 Agent 可能還在背景跑完，結果會被丟棄。"""
from __future__ import annotations

import contextvars
import inspect
import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="agent")

DEFAULT_TIMEOUTS = {"pm_clarify": 120, "pm_mvp": 120, "research": 600, "uiux": 300, "dev": 900, "verify": 600}


class AgentTimeout(TimeoutError):
    pass


def timeout_for(key: str) -> float:
    env = os.environ.get(f"IDEA2POC_TIMEOUT_{key.upper()}") or os.environ.get("IDEA2POC_AGENT_TIMEOUT")
    if env:
        return float(env)
    # 免費額度／被限速時 llm.py 的退避重試很花時間：IDEA2POC_TIMEOUT_SCALE 一次放大所有預設時限
    return float(DEFAULT_TIMEOUTS.get(key, 300)) * float(os.environ.get("IDEA2POC_TIMEOUT_SCALE") or 1)


def run_with_timeout(fn, state: dict, key: str, on_progress=None) -> dict:
    """fn 若有第二個參數（如 research.run 的 on_progress(str)），就傳進度回呼。"""
    t = timeout_for(key)
    ctx = contextvars.copy_context()
    args = (state,)
    if on_progress is not None:
        try:
            if len([p for p in inspect.signature(fn).parameters.values()
                    if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]) >= 2:
                args = (state, on_progress)
        except (TypeError, ValueError):
            pass
    fut = _pool.submit(ctx.run, fn, *args)
    try:
        return fut.result(timeout=t)
    except FutTimeout:
        fut.cancel()
        raise AgentTimeout(f"agent '{key}' 超過 {t:g} 秒未回應（IDEA2POC_TIMEOUT_{key.upper()} 可調整）") from None
