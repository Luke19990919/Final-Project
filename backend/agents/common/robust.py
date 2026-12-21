"""Never fail a project in deterministic post-processing (PM 2026-12-21, 12-idea batch: a project failed inside #0).

The keyword rules and checks that run after a model call (simulated capabilities, quality rules, scope, sources, triage…) are
helpers: when one raises on output nobody foresaw, that step is skipped, a plain warning goes into the caller's list (#0 puts it in
IdeaBrief.quality_warnings) and the traceback into the log, and the agent hands over what it has. Model calls are not wrapped here:
an agent decides itself what an unusable model reply means.
"""
from __future__ import annotations

import logging
from typing import Any, Callable, Optional

log = logging.getLogger("idea2poc.agents")


def step_warning(label: str, err: BaseException) -> str:
    return f"自動檢查「{label}」出錯，已略過這一步（{type(err).__name__}）；其餘內容照常產出"


def guard(errors: Optional[list], label: str, fn: Callable[..., Any], *args: Any, default: Any = None, **kwargs: Any) -> Any:
    """fn(*args, **kwargs); when it raises: log the traceback, add step_warning(label, …) to errors (once) and return default
    (called when it is callable, so default=list gives a fresh list)."""
    try:
        return fn(*args, **kwargs)
    except Exception as e:  # noqa: BLE001 — a post-processing step never fails the project
        log.exception("post-processing step %r failed", label)
        if errors is not None:
            w = step_warning(label, e)
            if w not in errors:
                errors.append(w)
        return default() if callable(default) else default


def as_dict(x: Any) -> dict:
    return x if isinstance(x, dict) else {}


def as_list(x: Any) -> list:
    """A list as it is; a tuple as a list; anything else (None, a string, a number, a dict) → []."""
    return list(x) if isinstance(x, (list, tuple)) else []


def dicts(x: Any) -> list[dict]:
    """The dict items of a list (anything else → [])."""
    return [i for i in as_list(x) if isinstance(i, dict)]


def texts(x: Any) -> list[str]:
    """Text items of a list (a string alone → [it]); numbers become text, None / bool / containers are dropped."""
    items = [x] if isinstance(x, str) else as_list(x)
    out = []
    for i in items:
        if isinstance(i, bool) or i is None:
            continue
        if isinstance(i, (str, int, float)) and str(i).strip():
            out.append(str(i).strip())
    return out
