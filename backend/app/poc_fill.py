"""POST /api/poc/fill：產出的 POC 把使用者說（或打）的一句話交給 AI 理解，再填進欄位。

這個模組只有路由與守門（請求／回應 schema、每日上限、lite 額度檢查、mock、逾時），模型怎麼理解由
`backend.agents.common.poc_fill.fill_fields`（AI 工程師）負責；誠實守門（不編造使用者沒說的值）也在那邊。
金鑰只在後端；用 lite（default tier），不用 Flash；逾時 8 秒、不重試。

接線：`app.include_router(poc_fill.router)`（main.py；等 PM 說可以動共用檔再接）。
"""
from __future__ import annotations

import concurrent.futures as cf
import contextvars
import logging
import os
import sqlite3
import time
from typing import Any, Literal, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import db, images, usage

log = logging.getLogger(__name__)
router = APIRouter()

TIMEOUT_S = 8.0                    # 一次呼叫的上限；逾時就回 off，不重試
DEFAULT_CAP = 150                  # 每天最多幾次（IDEA2POC_POC_FILL_CAP 可改；0＝全部拒絕）
MIN_LITE_LEFT = 100                # lite 今天剩不到這麼多次就拒絕（把額度留給主流程）
MAX_TEXT, MAX_FIELDS, MAX_RECORDS = 500, 40, 6


class FillField(BaseModel):
    id: str
    label: str = ""
    type: str = "text"                       # text|number|money|date|time|select|textarea|… （POC 欄位的型別，AI 端依它決定值的格式）
    options: Optional[list[str]] = None      # select 的選項（值必須是其中之一）
    unit: Optional[str] = None
    required: bool = False
    hint: Optional[str] = None               # UIUX 給的欄位提示（例「一天吃幾次」）


class FillRequest(BaseModel):
    text: str
    fields: list[FillField]
    today: str = ""                          # YYYY-MM-DD，讓「明天」「下週三」換算成日期
    lang: Literal["zh-TW", "nan"] = "zh-TW"
    project_id: Optional[str] = None
    page: Optional[str] = None               # 目前頁面 route，給 AI 判斷情境
    image: Optional[str] = None              # 可選：使用者貼上的截圖／照片（data URL：image/jpeg｜png｜webp，解碼後 ≤1.5 MB，超過 413）。不落地、不寫 DB／log


class FillResponse(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)       # {欄位 id: 值}；只放使用者真的說到的
    records: list[dict[str, Any]] = Field(default_factory=list)  # 一句話說了多筆時的逐筆值（最多 6 筆），沒有就空
    missing: list[str] = Field(default_factory=list)           # 必填但這句話沒說到的欄位 id
    heard: str = ""                          # AI 聽懂的一句話復述（給畫面顯示「我聽到…」）
    source: Literal["ai", "off"] = "off"     # off＝這次沒有用 AI（原因看 reason），POC 端改用規則
    reason: Optional[str] = None             # source=off 時的白話原因


# ---------------------------------------------------------------- 每日計數（自己一張小表，不動 db.py）
def _cap() -> int:
    try:
        return max(0, int(os.environ.get("IDEA2POC_POC_FILL_CAP", DEFAULT_CAP)))
    except ValueError:
        return DEFAULT_CAP


def _day() -> str:
    return time.strftime("%Y-%m-%d")


def _init(c: sqlite3.Connection) -> None:
    c.execute("CREATE TABLE IF NOT EXISTS poc_fill_usage (day TEXT PRIMARY KEY, n INTEGER NOT NULL DEFAULT 0)")


def used_today() -> int:
    with db.conn() as c:
        _init(c)
        r = c.execute("SELECT n FROM poc_fill_usage WHERE day=?", (_day(),)).fetchone()
    return int(r["n"]) if r else 0


def _take_slot(cap: int) -> bool:
    """原子地佔一次額度；超過上限回 False。"""
    with db.conn() as c:
        _init(c)
        c.execute("BEGIN IMMEDIATE")
        r = c.execute("SELECT n FROM poc_fill_usage WHERE day=?", (_day(),)).fetchone()
        n = int(r["n"]) if r else 0
        if n >= cap:
            return False
        c.execute("INSERT INTO poc_fill_usage(day, n) VALUES(?, 1) ON CONFLICT(day) DO UPDATE SET n=n+1", (_day(),))
        return True


def _lite_left() -> Optional[int]:
    """lite 和它的第一個備援今天合計還剩幾次（備援是另一份額度；PM 12/22 主 lite 用完會自動改用備援）。"""
    try:
        from backend.agents.common import llm, quota
        main = llm.model_for("default")             # 實際用的模型（換供應商時跟著換），不寫死
        left = []
        for m in [main] + llm.fallback_chain("default", main)[:1]:
            n = 0 if llm.spent_today(m) else quota.remaining(m, include_reserve=False)
            if n is None:
                return None
            left.append(n)
        return sum(left)
    except Exception:  # noqa: BLE001
        return None


def _off(reason: str, heard: str = "") -> FillResponse:
    return FillResponse(source="off", reason=reason, heard=heard)


# ---------------------------------------------------------------- 主流程
def _clean(raw: Any, req: FillRequest) -> FillResponse:
    """AI 端回的 dict 再守一次門：只收請求裡有的欄位 id、records 最多 6 筆、missing 只列必填且沒填到的。"""
    ids = {f.id for f in req.fields}
    raw = raw if isinstance(raw, dict) else {}
    values = {k: v for k, v in (raw.get("values") or {}).items() if k in ids and v not in (None, "")} if isinstance(raw.get("values"), dict) else {}
    recs = [{k: v for k, v in r.items() if k in ids} for r in (raw.get("records") or []) if isinstance(r, dict)][:MAX_RECORDS] if isinstance(raw.get("records"), list) else []
    recs = [r for r in recs if r]
    missing = [f.id for f in req.fields if f.required and f.id not in values and not (recs and all(f.id in r for r in recs))]
    return FillResponse(values=values, records=recs, missing=missing, heard=str(raw.get("heard") or "")[:200], source="ai")


def _ai_reads_images() -> bool:
    """AI 端的 fill_fields 收不收 image 參數（AI 工程師還沒接上時回 False）。"""
    import inspect
    try:
        from backend.agents.common.poc_fill import fill_fields
        ps = inspect.signature(fill_fields).parameters
        return "image" in ps or any(p.kind is inspect.Parameter.VAR_KEYWORD for p in ps.values())
    except Exception:  # noqa: BLE001
        return False


def _call_ai(req: FillRequest, image: Optional[tuple[str, bytes]] = None) -> dict:
    from backend.agents.common.poc_fill import fill_fields          # AI 工程師；沒有這個模組就當作沒開
    extra = {"image": image} if image else {}                       # 有圖才多傳 image=(mime, bytes)；沒圖時呼叫方式和以前完全一樣
    return fill_fields(req.text, [f.model_dump(exclude_none=True) for f in req.fields], req.today, req.lang, page=req.page, **extra)


def fill(req: FillRequest, image: Optional[tuple[str, bytes]] = None) -> FillResponse:
    text = (req.text or "").strip()[:MAX_TEXT]
    if not text and not image:
        return _off("沒有聽到內容")
    if not req.fields:
        return _off("這個畫面沒有可以填的欄位")
    if os.environ.get("LLM_MOCK") == "1":
        return _off("測試環境（LLM_MOCK）沒有呼叫 AI", heard=text[:200])
    if image and not _ai_reads_images():           # 還沒接上讀圖：不佔額度、不會 500
        return _off("這次沒辦法看圖（AI 讀圖還沒接上）", heard=text[:200])
    left = _lite_left()
    if left is not None and left < MIN_LITE_LEFT:
        return _off("今天的 AI 額度快用完了，先用內建規則（不影響其他功能）")
    if not _take_slot(_cap()):
        return _off("今天的 AI 輔助填寫次數已用完，先用內建規則")
    req = req.model_copy(update={"text": text, "fields": req.fields[:MAX_FIELDS], "image": None})   # 圖片位元組不留在 req 裡
    if req.project_id:
        usage.set_context(req.project_id, "poc_fill_img" if image else "poc_fill", None)      # 用量只記「有圖」（agent 名稱），不記圖片內容      # 計入該專案的 lite 呼叫（批次工具的每點子上限會算到）
    ex = cf.ThreadPoolExecutor(max_workers=1)
    try:
        fut = ex.submit(contextvars.copy_context().run, _call_ai, req, image)    # 帶著上面的用量 context 進執行緒
        try:
            raw = fut.result(timeout=TIMEOUT_S)
        except cf.TimeoutError:
            return _off("AI 回應太慢，先用內建規則")
        except ImportError:
            return _off("AI 輔助填寫還沒有啟用")
        except Exception as e:  # noqa: BLE001
            log.warning("poc_fill failed: %s: %s", type(e).__name__, str(e)[:200])
            return _off("AI 暫時無法使用，先用內建規則")
        return _clean(raw, req)
    finally:
        ex.shutdown(wait=False, cancel_futures=True)       # 逾時的那次讓它自己結束，不卡住這個請求


@router.post("/api/poc/fill", response_model=FillResponse)
def poc_fill_route(req: FillRequest) -> FillResponse:
    img = None
    if req.image:
        try:
            img = images.parse_data_url(req.image)
        except images.ImageError as e:
            raise HTTPException(e.status, e.msg)
    return fill(req, img)
