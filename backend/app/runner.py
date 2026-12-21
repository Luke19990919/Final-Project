"""Agent 執行逾時：在獨立執行緒跑 run(state)，超過時限就放棄等待並讓節點失敗（可 retry）。
注意：Python 無法強殺執行緒，逾時的 Agent 可能還在背景跑完，結果會被丟棄。"""
from __future__ import annotations

import contextvars
import inspect
import os
import time
from typing import Optional
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutTimeout

_pool = ThreadPoolExecutor(max_workers=16, thread_name_prefix="agent")

DEFAULT_TIMEOUTS = {"pm_clarify": 120, "pm_mvp": 120, "research": 600, "uiux": 300, "dev": 900, "verify": 600}


class AgentTimeout(TimeoutError):
    pass


# 步驟截止時間：agent 的每一次 LLM 呼叫 timeout 不能超過步驟剩餘時間（否則 120 秒的呼叫剛好等於 120 秒的步驟時限，整步 timeout）。
# 兩種讀法：state["_step_deadline"]（epoch 秒，time.time()）或 runner.remaining()（contextvar，剩餘秒數；沒有時限回 None）。
_deadline: contextvars.ContextVar[Optional[float]] = contextvars.ContextVar("step_deadline", default=None)   # time.monotonic() 的截止點


def remaining() -> Optional[float]:
    """目前這個步驟還剩幾秒（agent 執行緒內呼叫）；不在步驟裡回 None。可能是 0 或負數（已經超時）。"""
    d = _deadline.get()
    return None if d is None else d - time.monotonic()


def cap_timeout(want: float, floor: float = 1.0) -> float:
    """把一次 LLM 呼叫想用的 timeout 限制在步驟剩餘時間內（至少 floor 秒）；不在步驟裡原樣回傳。"""
    rem = remaining()
    return want if rem is None else max(floor, min(want, rem))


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
    mono_deadline = time.monotonic() + t
    if isinstance(state, dict):
        state["_step_deadline"] = time.time() + t

    def _call(*a):
        _deadline.set(mono_deadline)
        return fn(*a)
    fut = _pool.submit(ctx.run, _call, *args)
    try:
        out = fut.result(timeout=t)
        if isinstance(out, dict):
            out.pop("_step_deadline", None)
        return out
    except FutTimeout:
        fut.cancel()
        if isinstance(state, dict):
            state.pop("_step_deadline", None)
        raise AgentTimeout(f"agent '{key}' 超過 {t:g} 秒未回應（IDEA2POC_TIMEOUT_{key.upper()} 可調整）") from None
