"""POST /api/poc/ask：產出的 POC 裡「問 AI」的真回答（適用所有點子）。

這個模組只有路由與守門（請求／回應 schema、每專案與全站每日上限、mock、20 秒逾時、用量記錄），
怎麼回答（分類、上網查資料、Haiku、組回答、快取、免責）由 `backend.agents.common.poc_ask`（AI 工程師）負責。
寫法照 app/poc_fill.py。金鑰只在後端。log 只記問題長度和類別，不記問題全文（健康問題算個資）。
"""
from __future__ import annotations

import concurrent.futures as cf
import contextvars
import importlib
import logging
import os
import sqlite3
import time
from typing import Any, Literal, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from . import db, usage

log = logging.getLogger(__name__)
router = APIRouter()

TIMEOUT_S = 20.0                    # 一次回答的上限（AI 端內部先以 15 秒為限）；逾時回 off，不重試
DEFAULT_CAP = 150                   # 全站每天最多幾題（IDEA2POC_POC_ASK_CAP；0＝全部拒絕）
DEFAULT_CAP_PROJECT = 30            # 每個專案每天最多幾題（IDEA2POC_POC_ASK_CAP_PROJECT）
MAX_QUESTION = 300
SITE = "*"                          # 全站計數用的 project_id 鍵


class AskRequest(BaseModel):
    question: str
    lang: Literal["zh-TW", "nan"] = "zh-TW"
    project_id: Optional[str] = None
    page: Optional[str] = None
    topic: Optional[str] = None              # ai_result 的 label＋placeholder（≤80 字），讓 AI 知道情境
    today: str = ""                          # YYYY-MM-DD
    speak: bool = False                      # 這個框有開朗讀：一般建議的回答限 80 字（沒開 150 字）；快取依 speak 分開存
    search_ok: bool = False                  # 這個框的規格 search_notice 是 true 才送 true；false 時查資料類的問題不會上網也不會呼叫模型
    search_page: Optional[str] = Field(default=None, max_length=20)      # 能上網查資料的那一頁頁名（Dev B 從 spec 找）；search_ok=false 遇到查資料類問題時，回覆會指到這一頁
    records_page: Optional[str] = Field(default=None, max_length=20)     # 「依你的紀錄」那句要指到的頁名（Dev B 的頁面提供）


class AskResponse(BaseModel):
    source: Literal["ai", "off"] = "off"
    kind: Optional[Literal["lookup", "advice", "own_data"]] = None
    text: str = ""                           # 畫面上顯示的全文（由程式組成）
    say: str = ""                            # 朗讀用的短句
    badge: str = ""
    points: list[dict[str, Any]] = Field(default_factory=list)      # [{text, source:int}]
    sources: list[dict[str, Any]] = Field(default_factory=list)     # [{n, url, title, site, kind, retrieved_at}]
    found: bool = False
    need_detail: bool = False
    disclaimer: Optional[str] = None
    search_notice: Optional[str] = None      # 只有 lookup 才有：「你的問題會送到搜尋引擎查資料」
    cached: bool = False
    reason: Optional[str] = None             # source=off 時的白話原因
    text_nan: Optional[str] = None           # 台語版（開了 lang_switch 的 POC 選台語時念）
    say_nan: Optional[str] = None
    disclaimer_nan: Optional[str] = None
    search_notice_nan: Optional[str] = None
    plain: str = ""                          # 含出處網址的純文字全文，給不能畫連結的地方（例如 chat_home 的對話）
    records_page: Optional[str] = None
    collection: Optional[str] = None         # 永遠是 null（後端看不到 spec）
    searched_at: Optional[str] = None


def _int_env(name: str, default: int) -> int:
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


def _day() -> str:
    return time.strftime("%Y-%m-%d")


def _init(c: sqlite3.Connection) -> None:
    c.execute("CREATE TABLE IF NOT EXISTS poc_ask_usage (day TEXT NOT NULL, project_id TEXT NOT NULL, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (day, project_id))")


def used_today(project_id: Optional[str] = None) -> int:
    with db.conn() as c:
        _init(c)
        r = c.execute("SELECT n FROM poc_ask_usage WHERE day=? AND project_id=?", (_day(), project_id or SITE)).fetchone()
    return int(r["n"]) if r else 0


def _take_slot(project_id: Optional[str]) -> Optional[str]:
    """原子地佔一次額度（全站＋該專案各一格）。成功回 None；失敗回白話原因（先看專案、再看全站）。"""
    day, pid = _day(), (project_id or "")
    with db.conn() as c:
        _init(c)
        c.execute("BEGIN IMMEDIATE")
        site = c.execute("SELECT n FROM poc_ask_usage WHERE day=? AND project_id=?", (day, SITE)).fetchone()
        mine = c.execute("SELECT n FROM poc_ask_usage WHERE day=? AND project_id=?", (day, pid)).fetchone() if pid else None
        if pid and (int(mine["n"]) if mine else 0) >= _int_env("IDEA2POC_POC_ASK_CAP_PROJECT", DEFAULT_CAP_PROJECT):
            return "這個 POC 今天的 AI 問答次數用完了"
        if (int(site["n"]) if site else 0) >= _int_env("IDEA2POC_POC_ASK_CAP", DEFAULT_CAP):
            return "今天的 AI 問答次數用完了"
        for key in ([SITE, pid] if pid else [SITE]):
            c.execute("INSERT INTO poc_ask_usage(day, project_id, n) VALUES(?, ?, 1) ON CONFLICT(day, project_id) DO UPDATE SET n=n+1", (day, key))
    return None


def _refund(project_id: Optional[str]) -> None:
    """AI 端回 off（沒有真的回答）時把額度還回去；逾時不還（模型可能已經被呼叫）。"""
    day, pid = _day(), (project_id or "")
    with db.conn() as c:
        _init(c)
        for key in ([SITE, pid] if pid else [SITE]):
            c.execute("UPDATE poc_ask_usage SET n=n-1 WHERE day=? AND project_id=? AND n>0", (day, key))


def _off(reason: str) -> AskResponse:
    return AskResponse(source="off", reason=reason)


def _ask_mod():
    return importlib.import_module("backend.agents.common.poc_ask")      # AI 工程師；沒有這個模組就當作沒開


def _needs_slot(mod, req: AskRequest) -> bool:
    try:
        return bool(mod.needs_slot(req.project_id, req.question, req.speak, req.search_ok))
    except Exception:  # noqa: BLE001  — 拿不準就當要佔額度（保守）
        return True


def _call_ai(mod, req: AskRequest) -> dict:
    return mod.answer(req.question, lang=req.lang, page=req.page, topic=(req.topic or "")[:80], project_id=req.project_id, today=req.today,
                  speak=req.speak, records_page=req.records_page, search_ok=req.search_ok, search_page=req.search_page)


def _kind(mod, q: str) -> Optional[str]:
    try:
        return mod.kind_of(q)
    except Exception:  # noqa: BLE001
        return None


def _clean(raw: Any) -> AskResponse:
    try:
        r = AskResponse.model_validate(raw if isinstance(raw, dict) else {})
    except Exception:  # noqa: BLE001
        return _off("AI 回答的格式不對，請稍後再試")
    if r.source == "ai" and not r.text.strip():
        return _off("AI 這次沒有給出回答，請換個問法再試")
    return r


def ask(req: AskRequest) -> AskResponse:
    q = (req.question or "").strip()[:MAX_QUESTION]
    if not q:
        return _off("沒有聽到問題")
    if os.environ.get("LLM_MOCK") == "1":
        return _off("測試環境（LLM_MOCK）沒有呼叫 AI")
    try:
        mod = _ask_mod()
    except ImportError:
        return _off("AI 問答還沒有啟用")
    req = req.model_copy(update={"question": q})
    slot = _needs_slot(mod, req)
    if slot:
        why = _take_slot(req.project_id)
        if why:
            return _off(why)
    if req.project_id:
        usage.set_context(req.project_id, "poc_ask", None)
    log.info("poc_ask: len=%d kind=%s slot=%s", len(q), _kind(mod, q), slot)          # 不記問題全文
    ex = cf.ThreadPoolExecutor(max_workers=1)
    try:
        fut = ex.submit(contextvars.copy_context().run, _call_ai, mod, req)          # 帶著用量 context 進執行緒
        try:
            raw = fut.result(timeout=TIMEOUT_S)
        except cf.TimeoutError:
            return _off("AI 回應太慢，請稍後再試")
        except Exception as e:  # noqa: BLE001
            log.warning("poc_ask failed: %s", type(e).__name__)
            if slot:
                _refund(req.project_id)
            return _off("AI 暫時無法使用，請稍後再試")
        out = _clean(raw)
        if slot and out.source == "off":
            _refund(req.project_id)
        return out
    finally:
        ex.shutdown(wait=False, cancel_futures=True)


@router.post("/api/poc/ask", response_model=AskResponse)
def poc_ask_route(req: AskRequest) -> AskResponse:
    return ask(req)
