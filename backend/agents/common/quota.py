"""Cross-process rate limiting and daily quota ledger (SQLite). Every real model attempt must go through acquire().

Why: the Gemini free tier limits RPM / RPD per underlying model. When several programs run at once (backend, eval scripts,
Dev B's fix_eval), per-process counting would exceed the quota. Every program shares one SQLite file and checks + records
inside an exclusive transaction (BEGIN IMMEDIATE).

Counting rule: every attempt actually sent to the provider is one (retries, failures and 429s included), recorded just before it is sent.

Settings (env vars win; otherwise built-in MODEL_LIMITS; otherwise the global fallback):
  LLM_RPM_<KEY> / LLM_RPD_<KEY> / LLM_RPD_RESERVE_<KEY>    KEY = model name without the provider prefix, upper case,
                                                         non-alphanumerics → _ (gemini/gemini-3.8-flash → GEMINI_3_8_FLASH)
  LLM_RPM / LLM_RPD                                      fallback for models not listed (0 = no cap)
  LLM_USE_RESERVE=1                                      allow use of the reserved quota (only for the Demo and other essential runs)
  LLM_QUOTA_DB                                           ledger path; default backend/data/llm_quota.db
  LLM_QUOTA_RESET_TZ                                     daily reset time zone; default America/Los_Angeles
                                                         (Gemini API RPD resets at midnight Pacific time = Taiwan 16:00 in winter, 15:00 in summer)
"""
from __future__ import annotations

import os
import re
import sqlite3
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Optional
from zoneinfo import ZoneInfo

_HERE = Path(__file__).resolve().parent
_DEFAULT_DB = _HERE.parents[1] / "data" / "llm_quota.db"     # backend/data/ (gitignored)

# Real free-tier limits the user checked in AI Studio (2026-12-13); RPM is set a little below the official value as a buffer.
MODEL_LIMITS: dict[str, dict[str, int]] = {
    "gemini/gemini-3.5-flash-lite": {"rpm": 12, "rpd": 500, "reserve": 0},   # official RPM 15 / RPD 500
    "gemini/gemini-3.8-flash": {"rpm": 4, "rpd": 20, "reserve": 5},          # official RPM 5 / RPD 20
}


class QuotaUnavailable(Exception):
    """Today's quota is used up (or only the reserve is left and this program may not use it). llm.py turns it into QuotaExceeded."""


def _key(model: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", model.split("/", 1)[-1].upper()).strip("_")


def limits(model: str) -> dict[str, int]:
    """Precedence: LLM_<X>_<KEY> env var > built-in MODEL_LIMITS > global LLM_RPM / LLM_RPD > 0 (no cap)."""
    base, k = MODEL_LIMITS.get(model, {}), _key(model)

    def pick(env: str, field: str, global_env: Optional[str]) -> int:
        for v in (os.getenv(f"{env}_{k}"), base.get(field), os.getenv(global_env) if global_env else None):
            if v is not None and str(v).strip().isdigit():
                return int(v)
        return 0
    return {"rpm": pick("LLM_RPM", "rpm", "LLM_RPM"), "rpd": pick("LLM_RPD", "rpd", "LLM_RPD"),
            "reserve": pick("LLM_RPD_RESERVE", "reserve", None)}


def _tz() -> ZoneInfo:
    return ZoneInfo(os.getenv("LLM_QUOTA_RESET_TZ") or "America/Los_Angeles")


def day_key(now: Optional[float] = None) -> str:
    return datetime.fromtimestamp(now if now is not None else time.time(), _tz()).strftime("%Y-%m-%d")


def reset_at(now: Optional[float] = None) -> datetime:
    """Next daily reset (aware datetime, in the reset time zone)."""
    local = datetime.fromtimestamp(now if now is not None else time.time(), _tz())
    nxt = (local + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return nxt


def db_path() -> Path:
    p = os.getenv("LLM_QUOTA_DB")
    if p:
        return Path(p)
    if os.getenv("PYTEST_CURRENT_TEST"):          # tests never touch the real ledger
        return Path(tempfile.gettempdir()) / f"llm_quota_test_{os.getpid()}.db"
    return _DEFAULT_DB


def _conn() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(path), timeout=30, isolation_level=None)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("""CREATE TABLE IF NOT EXISTS attempts (
        id INTEGER PRIMARY KEY AUTOINCREMENT, model TEXT NOT NULL, ts REAL NOT NULL, day TEXT NOT NULL,
        agent TEXT DEFAULT '', project_id TEXT DEFAULT '', note TEXT DEFAULT '')""")
    c.execute("CREATE INDEX IF NOT EXISTS ix_attempts_model_day ON attempts(model, day)")
    c.execute("CREATE INDEX IF NOT EXISTS ix_attempts_model_ts ON attempts(model, ts)")
    return c


def _use_reserve() -> bool:
    return os.getenv("LLM_USE_RESERVE", "").strip().lower() in {"1", "true", "yes"}


def acquire(model: str, *, agent: str = "", project_id: str = "", note: str = "",
            on_wait: Optional[Callable[[str], None]] = None, sleep: Callable[[float], None] = time.sleep) -> float:
    """Wait until RPM allows, check RPD, and record one attempt (atomic across processes). Returns seconds waited.
    RPD used up (reserve excluded unless LLM_USE_RESERVE=1) → QuotaUnavailable; nothing is recorded."""
    lim = limits(model)
    waited = 0.0
    while True:
        now = time.time()
        c = _conn()
        try:
            c.execute("BEGIN IMMEDIATE")
            day = day_key(now)
            if lim["rpd"] > 0:
                used = c.execute("SELECT COUNT(*) FROM attempts WHERE model=? AND day=?", (model, day)).fetchone()[0]
                cap = lim["rpd"] - (0 if _use_reserve() else lim["reserve"])
                if used >= cap:
                    c.execute("ROLLBACK")
                    left_reserve = max(0, lim["rpd"] - used)
                    raise QuotaUnavailable(
                        f"{model} daily quota exhausted (per day): used {used}/{lim['rpd']} today"
                        + (f", {left_reserve} reserved for essential runs (LLM_USE_RESERVE=1)" if left_reserve else "")
                        + f"; resets {reset_at(now).isoformat()}")
            wait = 0.0
            if lim["rpm"] > 0:
                rows = c.execute("SELECT ts FROM attempts WHERE model=? AND ts>? ORDER BY ts", (model, now - 60)).fetchall()
                if len(rows) >= lim["rpm"]:
                    wait = 60 - (now - rows[len(rows) - lim["rpm"]][0]) + 0.05
            if wait <= 0:
                c.execute("INSERT INTO attempts(model, ts, day, agent, project_id, note) VALUES (?,?,?,?,?,?)",
                          (model, now, day, agent, project_id, note))
                c.execute("COMMIT")
                return waited
            c.execute("ROLLBACK")
        finally:
            c.close()
        if on_wait and wait >= 2:
            on_wait(f"模型限速（{model.split('/')[-1]} 每分鐘最多 {lim['rpm']} 次），等待 {int(wait + 0.999)} 秒")
        sleep(wait)
        waited += wait


def record(model: str, n: int = 1, *, ts: Optional[float] = None, note: str = "") -> None:
    """Add attempts by hand (e.g. back-filling usage from before the ledger existed)."""
    ts = ts if ts is not None else time.time()
    c = _conn()
    try:
        c.execute("BEGIN IMMEDIATE")
        c.executemany("INSERT INTO attempts(model, ts, day, note) VALUES (?,?,?,?)", [(model, ts, day_key(ts), note)] * n)
        c.execute("COMMIT")
    finally:
        c.close()


def remaining(model: str, *, include_reserve: Optional[bool] = None) -> Optional[int]:
    """Calls left today; None = no RPD cap. By default the reserve is excluded (unless LLM_USE_RESERVE=1)."""
    lim = limits(model)
    if lim["rpd"] <= 0:
        return None
    c = _conn()
    try:
        used = c.execute("SELECT COUNT(*) FROM attempts WHERE model=? AND day=?", (model, day_key())).fetchone()[0]
    finally:
        c.close()
    use_res = _use_reserve() if include_reserve is None else include_reserve
    return max(0, lim["rpd"] - used - (0 if use_res else lim["reserve"]))


def status(models: list[str]) -> dict:
    now = time.time()
    c = _conn()
    try:
        day = day_key(now)
        seen = [r[0] for r in c.execute("SELECT DISTINCT model FROM attempts WHERE day=?", (day,))]
        out = {}
        for m in list(dict.fromkeys(models + seen)):
            lim = limits(m)
            used = c.execute("SELECT COUNT(*) FROM attempts WHERE model=? AND day=?", (m, day)).fetchone()[0]
            last_min = c.execute("SELECT COUNT(*) FROM attempts WHERE model=? AND ts>?", (m, now - 60)).fetchone()[0]
            out[m] = {
                "used_today": used, "rpd": lim["rpd"] or None, "reserve": lim["reserve"],
                "remaining": max(0, lim["rpd"] - used) if lim["rpd"] else None,                       # including the reserve
                "remaining_general": max(0, lim["rpd"] - used - lim["reserve"]) if lim["rpd"] else None,  # what ordinary work can use
                "rpm": lim["rpm"] or None, "used_last_minute": last_min,
            }
    finally:
        c.close()
    r = reset_at(now)
    return {"day": day, "reset_at": r.isoformat(), "reset_at_utc": r.astimezone(timezone.utc).isoformat(),
            "use_reserve": _use_reserve(), "db": str(db_path()), "models": out}
