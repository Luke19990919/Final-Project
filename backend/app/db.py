"""SQLite 資料層（W1）。表：projects、messages、artifacts、tasks、checkpoints、llm_usage、events。
W2 評估搬 Supabase/Postgres 時，只需替換本檔。"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "app.db"


def db_path() -> str:
    return os.environ.get("IDEA2POC_DB", str(DEFAULT_DB))


SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY, title TEXT, idea TEXT,
  status TEXT,            -- created|running|waiting|delivered|failed
  stage TEXT, round INTEGER DEFAULT 0,
  waiting_for TEXT,       -- JSON: {"type":"message"|"checkpoint", "checkpoint_id":...}
  options TEXT, error TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, role TEXT, agent TEXT,
  content TEXT, meta TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS artifacts(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, type TEXT, version INTEGER,
  data TEXT, created_by TEXT, created_at TEXT, UNIQUE(project_id,type,version));
CREATE TABLE IF NOT EXISTS tasks(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, agent TEXT, task TEXT, stage TEXT,
  round INTEGER, status TEXT, error TEXT, error_kind TEXT, started_at TEXT, finished_at TEXT);
CREATE TABLE IF NOT EXISTS checkpoints(
  id TEXT PRIMARY KEY, project_id TEXT, stage TEXT, kind TEXT, seq INTEGER, question TEXT,
  options TEXT, multi_select INTEGER, allow_text INTEGER, status TEXT, context TEXT,
  decision TEXT, created_at TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS llm_usage(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, task_id INTEGER, agent TEXT, model TEXT,
  tier TEXT, prompt_tokens INTEGER, completion_tokens INTEGER, cost_usd REAL,
  latency_ms INTEGER, ok INTEGER, error TEXT, created_at TEXT, fallback_from TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS llm_raw(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, task_id INTEGER, agent TEXT, model TEXT, ok INTEGER, error TEXT,
  output TEXT, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_raw_p ON llm_raw(project_id,id);
CREATE TABLE IF NOT EXISTS events(
  id INTEGER PRIMARY KEY AUTOINCREMENT, project_id TEXT, type TEXT, data TEXT, created_at TEXT);
CREATE INDEX IF NOT EXISTS ix_events_p ON events(project_id,id);
CREATE INDEX IF NOT EXISTS ix_msgs_p ON messages(project_id,id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:10]}"


@contextmanager
def conn():
    p = db_path()
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(p, timeout=30)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    try:
        yield c
        c.commit()
    finally:
        c.close()


def init_db() -> None:
    with conn() as c:
        c.executescript(SCHEMA)
        for table, col, ddl in [("tasks", "error_kind", "TEXT"), ("checkpoints", "applied", "INTEGER DEFAULT 0"),
                                ("checkpoints", "lg_checkpoint_id", "TEXT"), ("checkpoints", "superseded", "INTEGER DEFAULT 0"),
                                ("checkpoints", "reopened_from", "TEXT"), ("artifacts", "stale", "INTEGER DEFAULT 0"),
                                ("llm_usage", "fallback_from", "TEXT DEFAULT ''")]:
            if col not in {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")


def _j(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def _row(r: Optional[sqlite3.Row], json_cols: tuple[str, ...] = ()) -> Optional[dict]:
    if r is None:
        return None
    d = dict(r)
    for k in json_cols:
        if d.get(k) is not None:
            d[k] = json.loads(d[k])
    return d


# ---- projects
def create_project(idea: str, title: str, options: dict) -> dict:
    pid = new_id("prj")
    with conn() as c:
        c.execute("INSERT INTO projects(id,title,idea,status,stage,round,options,created_at,updated_at)"
                  " VALUES(?,?,?,?,?,?,?,?,?)",
                  (pid, title, idea, "created", "clarify", 0, _j(options), now(), now()))
    return get_project(pid)


def get_project(pid: str) -> Optional[dict]:
    with conn() as c:
        return _row(c.execute("SELECT * FROM projects WHERE id=?", (pid,)).fetchone(),
                    ("waiting_for", "options"))


def list_projects() -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
    return [_row(r, ("waiting_for", "options")) for r in rows]


def update_project(pid: str, **fields: Any) -> None:
    if not fields:
        return
    for k in ("waiting_for", "options"):
        if k in fields:
            fields[k] = _j(fields[k]) if fields[k] is not None else None
    fields["updated_at"] = now()
    cols = ", ".join(f"{k}=?" for k in fields)
    with conn() as c:
        c.execute(f"UPDATE projects SET {cols} WHERE id=?", (*fields.values(), pid))


# ---- messages
def add_message(pid: str, role: str, content: str, agent: str = "", meta: Optional[dict] = None) -> dict:
    with conn() as c:
        cur = c.execute("INSERT INTO messages(project_id,role,agent,content,meta,created_at) VALUES(?,?,?,?,?,?)",
                        (pid, role, agent, content, _j(meta or {}), now()))
        mid = cur.lastrowid
        return _row(c.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone(), ("meta",))


def list_messages(pid: str) -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT * FROM messages WHERE project_id=? ORDER BY id", (pid,)).fetchall()
    return [_row(r, ("meta",)) for r in rows]


# ---- artifacts
def save_artifact(pid: str, type_: str, data: dict, created_by: str) -> dict:
    """自動遞增版本；回傳蓋章後的 data。"""
    with conn() as c:
        v = (c.execute("SELECT MAX(version) m FROM artifacts WHERE project_id=? AND type=?",
                       (pid, type_)).fetchone()["m"] or 0) + 1
        data = {**data, "project_id": pid, "version": v, "created_by": created_by,
                "created_at": data.get("created_at") or now()}
        c.execute("INSERT INTO artifacts(project_id,type,version,data,created_by,created_at) VALUES(?,?,?,?,?,?)",
                  (pid, type_, v, _j(data), created_by, now()))
    return data


def get_artifact(pid: str, type_: str, version: Optional[int] = None) -> Optional[dict]:
    q = "SELECT data FROM artifacts WHERE project_id=? AND type=? "
    args: list = [pid, type_]
    if version:
        q += "AND version=?"
        args.append(version)
    else:
        q += "ORDER BY version DESC LIMIT 1"
    with conn() as c:
        r = c.execute(q, args).fetchone()
    return json.loads(r["data"]) if r else None


def list_artifact_versions(pid: str) -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT type,version,created_by,created_at FROM artifacts WHERE project_id=?"
                         " ORDER BY type,version", (pid,)).fetchall()
    return [dict(r) for r in rows]


# ---- tasks
def start_task(pid: str, agent: str, task: str, stage: str, round_: int) -> int:
    with conn() as c:
        return c.execute("INSERT INTO tasks(project_id,agent,task,stage,round,status,started_at)"
                         " VALUES(?,?,?,?,?,?,?)", (pid, agent, task, stage, round_, "running", now())).lastrowid


def finish_task(tid: int, error: Optional[str] = None, kind: Optional[str] = None) -> None:
    """kind: validation | timeout | budget | exception"""
    with conn() as c:
        c.execute("UPDATE tasks SET status=?,error=?,error_kind=?,finished_at=? WHERE id=?",
                  ("failed" if error else "done", error, kind, now(), tid))


def list_tasks(pid: str) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM tasks WHERE project_id=? ORDER BY id", (pid,))]


# ---- checkpoints
_CP_JSON = ("options", "context", "decision")


def _cp(r: Optional[sqlite3.Row]) -> Optional[dict]:
    d = _row(r, _CP_JSON)
    if d:
        d["multi_select"] = bool(d["multi_select"])
        d["allow_text"] = bool(d["allow_text"])
        d["user_decision"] = d.pop("decision")
        d["superseded"] = bool(d.get("superseded"))
        d.pop("applied", None)
    return d


def get_or_create_pending_checkpoint(pid: str, stage: str, kind: str, question: str, options: list[dict],
                                     multi_select: bool, allow_text: bool, context: dict,
                                     lg_checkpoint_id: Optional[str] = None) -> tuple[dict, bool]:
    """冪等：同一專案若已有未決的 checkpoint 就回傳它（節點在 interrupt 後會重跑）。"""
    with conn() as c:
        r = c.execute("SELECT * FROM checkpoints WHERE project_id=? AND COALESCE(applied,0)=0 ORDER BY created_at LIMIT 1",
                      (pid,)).fetchone()
        if r:
            return _cp(r), False
        seq = (c.execute("SELECT COUNT(*) n FROM checkpoints WHERE project_id=? AND kind=?",
                         (pid, kind)).fetchone()["n"]) + 1
        cid = new_id("cp")
        c.execute("INSERT INTO checkpoints(id,project_id,stage,kind,seq,question,options,multi_select,allow_text,"
                  "status,context,decision,created_at,decided_at,lg_checkpoint_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (cid, pid, stage, kind, seq, question, _j(options), int(multi_select), int(allow_text),
                   "pending", _j(context), None, now(), None, lg_checkpoint_id))
        return _cp(c.execute("SELECT * FROM checkpoints WHERE id=?", (cid,)).fetchone()), True


def list_artifact_rows(pid: str) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute(
            "SELECT type,version,created_by,created_at,COALESCE(stale,0) stale FROM artifacts WHERE project_id=? "
            "ORDER BY type,version", (pid,))]


def reopen_cascade(pid: str, cp_created_at: str, reopened_cid: str) -> dict:
    """撤回：把該把關點「之後」產出的交接物標 stale、之後的 checkpoint 標 superseded（含尚未決定的）。"""
    with conn() as c:
        arts = [dict(r) for r in c.execute(
            "SELECT type,version FROM artifacts WHERE project_id=? AND created_at>? AND COALESCE(stale,0)=0",
            (pid, cp_created_at))]
        c.execute("UPDATE artifacts SET stale=1 WHERE project_id=? AND created_at>?", (pid, cp_created_at))
        sup = [r["id"] for r in c.execute("SELECT id FROM checkpoints WHERE project_id=? AND created_at>? AND id!=?",
                                          (pid, cp_created_at, reopened_cid))]
        c.execute("UPDATE checkpoints SET superseded=1,applied=1 WHERE project_id=? AND created_at>? AND id!=?",
                  (pid, cp_created_at, reopened_cid))
        c.execute("UPDATE checkpoints SET superseded=1 WHERE id=?", (reopened_cid,))
    return {"stale_artifacts": arts, "superseded_checkpoints": sup}


def tag_reopened(cid: str, from_cid: str) -> None:
    with conn() as c:
        c.execute("UPDATE checkpoints SET reopened_from=? WHERE id=?", (from_cid, cid))


def downstream_costs(pid: str, since: str) -> list[dict]:
    """since 之後執行的任務，依階段彙整過去花費（供撤回預估）。"""
    with conn() as c:
        rows = c.execute(
            "SELECT t.stage stage, COUNT(DISTINCT t.id) tasks, COALESCE(SUM(u.cost_usd),0) cost "
            "FROM tasks t LEFT JOIN llm_usage u ON u.task_id=t.id WHERE t.project_id=? AND t.started_at>? "
            "GROUP BY t.stage", (pid, since)).fetchall()
    return [dict(r) for r in rows]


def last_task_stats(pid: str, labels: list[str]) -> dict[str, dict]:
    """每種任務（tasks.task，例如 revise／fix／design）最近一次「成功」的花費與耗時（供撤回預估；沒跑過的不在結果裡）。"""
    from datetime import datetime
    out: dict[str, dict] = {}
    with conn() as c:
        for lb in labels:
            t = c.execute("SELECT id, started_at, finished_at FROM tasks WHERE project_id=? AND task=? AND status='done' "
                          "ORDER BY id DESC LIMIT 1", (pid, lb)).fetchone()
            if not t:
                continue
            cost = c.execute("SELECT COALESCE(SUM(cost_usd),0) FROM llm_usage WHERE task_id=?", (t["id"],)).fetchone()[0]
            try:
                secs = (datetime.fromisoformat(t["finished_at"]) - datetime.fromisoformat(t["started_at"])).total_seconds()
            except (TypeError, ValueError):
                secs = None
            out[lb] = {"cost_usd": round(cost, 6), "seconds": None if secs is None else round(secs, 1)}
    return out


def set_checkpoint_lg_id(cid: str, lg: str) -> None:
    with conn() as c:
        c.execute("UPDATE checkpoints SET lg_checkpoint_id=? WHERE id=?", (lg, cid))


def get_checkpoint_lg_id(cid: str) -> Optional[str]:
    with conn() as c:
        r = c.execute("SELECT lg_checkpoint_id FROM checkpoints WHERE id=?", (cid,)).fetchone()
    return r["lg_checkpoint_id"] if r else None


def get_checkpoint(cid: str) -> Optional[dict]:
    with conn() as c:
        return _cp(c.execute("SELECT * FROM checkpoints WHERE id=?", (cid,)).fetchone())


def list_checkpoints(pid: str) -> list[dict]:
    with conn() as c:
        return [_cp(r) for r in c.execute("SELECT * FROM checkpoints WHERE project_id=? ORDER BY created_at", (pid,))]


def claim_checkpoint(cid: str, decision: dict) -> bool:
    """原子地把 pending → decided。只有第一個呼叫者回 True（重複送出只算一次）。"""
    with conn() as c:
        cur = c.execute("UPDATE checkpoints SET status='decided',decision=?,decided_at=? WHERE id=? AND status='pending'",
                        (_j(decision), now(), cid))
        return cur.rowcount == 1


def mark_checkpoint_applied(cid: str) -> None:
    with conn() as c:
        c.execute("UPDATE checkpoints SET applied=1 WHERE id=?", (cid,))


def claim_waiting(pid: str, type_: str) -> bool:
    """原子地把 waiting(type_) → running；用來擋重複送出的訊息。"""
    with conn() as c:
        cur = c.execute("UPDATE projects SET status='running',waiting_for=NULL,updated_at=? "
                        "WHERE id=? AND status='waiting' AND waiting_for LIKE ?",
                        (now(), pid, f'%"type": "{type_}"%'))
        return cur.rowcount == 1


# ---- llm_usage
def add_usage(pid: str, agent: str, model: str, prompt_tokens: int = 0, completion_tokens: int = 0,
              cost_usd: float = 0.0, tier: str = "", latency_ms: int = 0, ok: bool = True,
              error: str = "", task_id: Optional[int] = None, fallback_from: str = "") -> None:
    with conn() as c:
        c.execute("INSERT INTO llm_usage(project_id,task_id,agent,model,tier,prompt_tokens,completion_tokens,"
                  "cost_usd,latency_ms,ok,error,created_at,fallback_from) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (pid, task_id, agent, model, tier, prompt_tokens, completion_tokens, cost_usd,
                   latency_ms, int(ok), error, now(), fallback_from or ""))


def usage_summary(pid: str) -> dict:
    with conn() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM llm_usage WHERE project_id=? ORDER BY id", (pid,))]
    return {"calls": rows,
            "total": {"prompt_tokens": sum(r["prompt_tokens"] or 0 for r in rows),
                      "completion_tokens": sum(r["completion_tokens"] or 0 for r in rows),
                      "cost_usd": round(sum(r["cost_usd"] or 0 for r in rows), 6)}}


RAW_LIMIT, RAW_KEEP = 20000, 20          # 每筆最多 2 萬字；每個專案只留最後 20 筆（不讓 DB 無限長）
_SECRET = re.compile(r"AIza[0-9A-Za-z_\-]{20,}|sk-[0-9A-Za-z_\-]{20,}|(?i:bearer)\s+[0-9A-Za-z._\-]{20,}|(?i:api[_-]?key)[\"'\s:=]+[0-9A-Za-z._\-]{16,}")


def add_llm_raw(pid: str, agent: str, model: str, ok: bool, error: str, output: str, task_id: Optional[int] = None) -> None:
    """模型回的原始文字（事後重現問題用）。截斷 2 萬字、遮掉長得像金鑰的字串；不存 headers／請求內容。"""
    out = _SECRET.sub("[已遮蔽]", str(output or "")[:RAW_LIMIT])
    with conn() as c:
        c.execute("INSERT INTO llm_raw(project_id,task_id,agent,model,ok,error,output,created_at) VALUES(?,?,?,?,?,?,?,?)",
                  (pid, task_id, agent, model, int(ok), _SECRET.sub("[已遮蔽]", str(error or "")[:500]), out, now()))
        c.execute("DELETE FROM llm_raw WHERE project_id=? AND id NOT IN (SELECT id FROM llm_raw WHERE project_id=? ORDER BY id DESC LIMIT ?)", (pid, pid, RAW_KEEP))


def list_llm_raw(pid: str) -> list[dict]:
    with conn() as c:
        return [dict(r) for r in c.execute("SELECT * FROM llm_raw WHERE project_id=? ORDER BY id", (pid,))]


# ---- events (SSE 來源，可用 Last-Event-ID 重播)
def add_event(pid: str, type_: str, data: dict) -> int:
    with conn() as c:
        return c.execute("INSERT INTO events(project_id,type,data,created_at) VALUES(?,?,?,?)",
                         (pid, type_, _j(data), now())).lastrowid


def events_after(pid: str, after_id: int) -> list[dict]:
    with conn() as c:
        rows = c.execute("SELECT * FROM events WHERE project_id=? AND id>? ORDER BY id", (pid, after_id)).fetchall()
    return [_row(r, ("data",)) for r in rows]
