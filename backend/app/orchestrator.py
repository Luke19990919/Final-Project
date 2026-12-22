"""把 LangGraph 包成「專案生命週期」：start / resume / retry，背景執行緒跑，狀態同步進 DB。"""
from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from . import db, events, failure
from .graph import build_graph


class Orchestrator:
    def __init__(self) -> None:
        c = sqlite3.connect(db.db_path() + ".langgraph", check_same_thread=False)  # 與業務表分檔（避免 checkpoints 表名衝突）
        self.saver = SqliteSaver(c)
        self.graph = build_graph(self.saver)
        self.pool = ThreadPoolExecutor(max_workers=8)
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, pid: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(pid, threading.Lock())

    @staticmethod
    def _cfg(pid: str) -> dict:
        return {"configurable": {"thread_id": pid}, "recursion_limit": 100}

    def _drive(self, pid: str, inp: Any, cfg: dict | None = None, reopened_from: str | None = None) -> None:
        with self._lock(pid):
            db.update_project(pid, status="running", error=None)
            events.emit(pid, "status", {"status": "running"})
            try:
                self.graph.invoke(inp, cfg or self._cfg(pid))
            except Exception as e:  # noqa: BLE001
                db.update_project(pid, status="failed", error=str(e) or repr(e), waiting_for=None)
                events.emit(pid, "error", failure.on_graph_error(pid, e))
                return
            snap = self.graph.get_state(self._cfg(pid))
            if snap.next:
                # 暫停在 interrupt：統一在這裡寫 waiting（節點重跑時不會誤改狀態）
                irq = next(i.value for t in snap.tasks for i in t.interrupts)
                db.update_project(pid, status="waiting",
                                  waiting_for={k: v for k, v in irq.items() if k != "kind"})
                if irq.get("checkpoint_id"):      # 記下「進入此把關前」的快照 id，撤回時從這裡分叉
                    db.set_checkpoint_lg_id(irq["checkpoint_id"], snap.config["configurable"]["checkpoint_id"])
                if reopened_from and irq.get("checkpoint_id"):
                    db.tag_reopened(irq["checkpoint_id"], reopened_from)
                    db.update_project(pid, stage=db.get_checkpoint(irq["checkpoint_id"])["stage"],
                                      round=self.graph.get_state(self._cfg(pid)).values["s"].get("round", 0))
                events.emit(pid, "waiting", irq)
                return
            events.emit(pid, "status", {"status": db.get_project(pid)["status"]})

    def start(self, pid: str) -> Future:
        p = db.get_project(pid)
        first = {"role": "user", "content": p["idea"]}
        msgs = db.list_messages(pid)
        meta0 = (msgs[0].get("meta") or {}) if msgs else {}
        for k in ("images", "files", "urls"):           # 建專案時附的圖／文件／網址：只放參照，內容在專案資料夾（backend.app.images.load／docs.load_text）
            if meta0.get(k):
                first[k] = meta0[k]
        state = {"project_id": pid, "idea": p["idea"], "stage": "", "round": 0, "options": p["options"] or {},
                 "messages": [first], "pm": {"answers": {}}, "awaiting_user": False}
        return self.pool.submit(self._drive, pid, {"s": state})

    @staticmethod
    def _mark_running(pid: str) -> None:
        """在 HTTP 回應之前就把狀態改成 running：否則 202 回去時 DB 還是舊的 failed／waiting，
        馬上輪詢的人（前端、demo_record.drive）會讀到過期狀態。"""
        db.update_project(pid, status="running", waiting_for=None, error=None)

    def resume(self, pid: str, value: Any) -> Future:
        self._mark_running(pid)
        return self.pool.submit(self._drive, pid, Command(resume=value))

    def retry(self, pid: str) -> Future:
        self._mark_running(pid)
        return self.pool.submit(self._drive, pid, None)

    def reopen(self, pid: str, lg_checkpoint_id: str, reopened_from: str) -> Future:
        """從把關節點進入前的歷史快照分叉重跑（LangGraph time-travel）。"""
        cfg = {"configurable": {"thread_id": pid, "checkpoint_id": lg_checkpoint_id}, "recursion_limit": 100}
        return self.pool.submit(self._drive, pid, None, cfg, reopened_from)

    def has_snapshot(self, pid: str, lg_checkpoint_id: str) -> bool:
        return self.graph.get_state({"configurable": {"thread_id": pid, "checkpoint_id": lg_checkpoint_id}}
                                    ).config is not None
