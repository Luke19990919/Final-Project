"""#2「永遠不崩潰」防護（PM 12/21，第 1 批真實批次 3 個點子在 #2 失敗）：
檢查或後處理本身出錯時，不能讓專案失敗，也不能當成「模型沒寫好」要它重寫（那只會白花 3 次呼叫）。
出錯的步驟記一筆（步驟名＋錯誤種類＋訊息），照樣往下做；最後寫進 spec.warnings 和 state["design_invariants"]["errors"]。

用法：
    guard.start()                                  # 每個任務（design／revise／finalize）開始時清空
    x = guard.safe("skeleton.apply", fn, a, b, default=None)
    guard.errors()                                 # → [{"step", "error"}]（去重）
"""
from __future__ import annotations

import contextvars
import logging
import traceback

log = logging.getLogger("uiux.guard")
_ERRORS: contextvars.ContextVar = contextvars.ContextVar("uiux_guard_errors", default=None)
_FIXED: contextvars.ContextVar = contextvars.ContextVar("uiux_guard_fixed", default=None)
_UNRESOLVED: contextvars.ContextVar = contextvars.ContextVar("uiux_guard_unresolved", default=None)
_INTERNAL: contextvars.ContextVar = contextvars.ContextVar("uiux_guard_internal", default=None)


def start() -> None:
    _ERRORS.set([])
    _FIXED.set([])
    _UNRESOLVED.set([])
    _INTERNAL.set([])


def _push(var: contextvars.ContextVar, item) -> None:
    cur = var.get()
    if cur is None:
        cur = []
        var.set(cur)
    if item not in cur:
        cur.append(item)


def fixed(what: str, plain: str = "") -> None:
    """最後一次嘗試的本地補救做了什麼：what＝工程版（給驗收看），plain＝給使用者看的白話一句（試用卡「系統補的」）。"""
    _push(_FIXED, (str(what), str(plain or "")))


def unresolved(problems: list[str]) -> None:
    """自我檢查最後還沒過、照樣交出的問題（PM 12/21：不能讓專案失敗，寫進 spec.warnings 讓驗收照實判斷）。"""
    _UNRESOLVED.set([])
    for x in problems:
        _push(_UNRESOLVED, str(x))


def internal(detail: str) -> None:
    """不給使用者看的說明（PM 12/21：修訂時沿用上一版的頁、驗收缺口其實是測試值…），只進 spec.warnings 的 detail，kind=internal。"""
    _push(_INTERNAL, str(detail))


def note(step: str, e: BaseException) -> None:
    item = {"step": step, "error": f"{type(e).__name__}: {str(e)[:200]}"}
    log.warning("#2 步驟 %s 出錯，已略過：%s\n%s", step, item["error"], "".join(traceback.format_exception(e))[-2000:])
    _push(_ERRORS, item)


def safe(step: str, fn, *args, default=None, **kw):
    try:
        return fn(*args, **kw)
    except Exception as e:                      # noqa: BLE001 — 這就是防護本身
        note(step, e)
        return default


def errors() -> list[dict]:
    return list(_ERRORS.get() or [])


def warnings() -> list[dict]:
    """給 spec.warnings 的 DesignWarning（架構師 12/21）：detail 是工程版（開頭帶類別），plain 是給試用卡的白話一句。"""
    from . import plain as P
    return ([P.item(f"（自我檢查沒過）{x[:300]}", "unresolved", P.for_problem(x)) for x in _UNRESOLVED.get() or []]
            + [P.item(f"（本地補救）{w}", "fixed", pl) for w, pl in _FIXED.get() or []]
            + [P.item(f"（內部檢查）「{x['step']}」出錯已略過：{x['error'][:120]}", "internal") for x in errors()]
            + [P.item(f"（內部說明）{x[:300]}", "internal") for x in _INTERNAL.get() or []])
