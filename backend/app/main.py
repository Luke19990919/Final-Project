"""FastAPI 入口。啟動：backend/run.sh（或 uvicorn backend.app.main:app）。"""
from __future__ import annotations

import asyncio
import json
import os
import re
from urllib.parse import quote
from contextlib import asynccontextmanager
import threading
from typing import Any, Literal, Optional, Union

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from shared.schemas import ARTIFACT_TYPES, SCHEMA_VERSION, Stage

from . import budget, bundle, concept, db, docs, failure, faults, files, images, poc_ask, poc_fill, trial_notes, usage, validation
from . import deliverable as deliverable_pkg
from .orchestrator import Orchestrator

STAGES = [("clarify", "釐清需求"), ("research", "研究"), ("design", "設計"), ("develop", "開發"), ("verify", "驗收")]
WAIT_TIMEOUT = 30.0


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:                                   # repo 根目錄 .env（金鑰、IDEA2POC_BUDGET_USD…）；不覆蓋已設的環境變數
        from dotenv import find_dotenv, load_dotenv
        load_dotenv(find_dotenv(usecwd=True))
    except ImportError:
        pass
    db.init_db()
    usage.try_register_sink()
    app.state.orch = Orchestrator()
    for p in db.list_projects():           # 後端重啟前正在執行的專案：標成失敗，使用者可按「重試」從中斷處續跑
        if p["status"] == "running":
            msg = "後端重啟，執行被中斷；按「重試」會從中斷的步驟繼續"
            db.update_project(p["id"], status="failed", error=msg, waiting_for=None)
            db.add_event(p["id"], "error", {"error": msg, "retryable": True, "kind": "interrupted", "stage": p["stage"]})
    yield


app = FastAPI(title="Idea→POC Backend", version=SCHEMA_VERSION, lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"],
                   expose_headers=["Content-Disposition"])    # 前端跨來源下載要讀得到檔名
app.include_router(poc_ask.router)                            # POST /api/poc/ask：POC 的「問 AI」真回答（上限、逾時在 poc_ask.py）
app.include_router(poc_fill.router)                           # POST /api/poc/fill：POC 用 AI 理解一句話再填欄位（上限與額度檢查在 poc_fill.py）


# ---------------------------------------------------------------- 請求模型
class FileIn(BaseModel):
    name: str
    text: Optional[str] = None     # .txt／.md／.csv：前端讀出的文字
    data: Optional[str] = None     # .pdf／.docx：檔案內容的 base64（可帶 data: 前綴）；後端抽出文字


class CreateProject(BaseModel):
    idea: str
    title: Optional[str] = None
    options: dict = {}            # 例 {"fake_rejections": 1}（假驗收前幾輪退回；預設 1）
    images: Optional[list[str]] = None   # 可選：首頁「＋」附的圖片，data URL（jpeg｜png｜webp），最多 3 張、每張解碼後 ≤1.5 MB；成為第一則使用者訊息的附件
    files: Optional[list[FileIn]] = None   # 可選：附的文件 [{name, text}]（前端讀檔後送文字）；收 .txt／.md／.csv（text，≤200 KB）與 .pdf／.docx（data base64，原檔 ≤5 MB，抽出文字截在 200 KB 內），最多 3 個
    urls: Optional[list[str]] = None       # 可選：附的網址（http／https，最多 3 個）；後端抓標題與正文純文字（≤2 萬字）；讀不到會記錄原因，不會讓請求失敗


SKIP_MARK = "__skip__"                       # answers 的值＝使用者按「略過」


class PostMessage(BaseModel):
    content: str
    answers: Optional[dict[str, Union[str, list[str]]]] = None   # 可選：{question_id: 字串（單選／自由文字）或 [字串…]（複選：選項文字）}
    images: Optional[list[str]] = None         # 可選：使用者貼上的截圖，data URL（image/jpeg｜png｜webp），最多 3 張、每張解碼後 ≤1.5 MB；存在專案資料夾，不進 DB／log
    files: Optional[list[FileIn]] = None       # 同 CreateProject.files
    urls: Optional[list[str]] = None           # 同 CreateProject.urls
    start_now: bool = False                    # 「就照這樣開始」：#0 不再追問，缺的先假設（標 AI 推測）直接出需求書


class PostDecision(BaseModel):
    option_ids: list[str] = []
    text: str = ""
    images: Optional[list[str]] = None         # 同 PostMessage.images
    files: Optional[list[FileIn]] = None       # 同 PostMessage.files（含 .pdf／.docx）
    urls: Optional[list[str]] = None           # 同 PostMessage.urls（含 SSRF 防護）


# ---------------------------------------------------------------- 輔助
def _parse_images(urls: Optional[list[str]]):
    try:
        return images.parse_many(urls)
    except images.ImageError as e:
        raise HTTPException(e.status, e.msg)


async def _parse_docs(files, urls):
    try:
        return await asyncio.to_thread(docs.parse_files, files), docs.parse_urls(urls)   # pdf／docx 抽字放背景執行緒
    except docs.DocError as e:
        raise HTTPException(e.status, e.msg)


async def _attach_docs(pid: str, pfiles, purls) -> dict:
    """存文件、抓網址（在背景執行緒，總共約 ≤8 秒）→ 放進訊息 meta 的 {files, urls} 參照（沒有的鍵不放）。"""
    out = {}
    fs = docs.save_files(pid, pfiles)
    if fs:
        out["files"] = fs
    us = await asyncio.to_thread(docs.fetch_all, pid, purls) if purls else []
    if us:
        out["urls"] = us
    return out


def _need(pid: str) -> dict:
    p = db.get_project(pid)
    if not p:
        raise HTTPException(404, f"project {pid} not found")
    return p


# ---------------------------------------------------------------- 外殼用：pending_action／status_label（派生欄位，不入庫）
MODE = "0to1"
_SHORT = {"clarify": "等你回覆", "confirm_brief": "等你確認需求", "select_pain": "等你確認痛點", "debate_decide": "等你決定先服務誰",
          "expert_decide": "等你決定要不要問專家", "evidence": "等你補真人資料", "select_mvp": "等你選方案",
          "select_style": "等你選視覺提案", "trial": "原型做好了，等你確認"}
_STAGE_RUNNING = {"clarify": "整理需求中", "research": "研究中", "design": "設計中", "develop": "開發中", "verify": "驗收中"}


def _pending_action(p: dict, cp: Optional[dict]) -> Optional[dict]:
    wf = p.get("waiting_for") or {}
    if p["status"] != "waiting":
        return None
    if cp and cp.get("status") == "pending":
        return {"type": "decide", "kind": cp["kind"], "label": "等你決定", "short": _SHORT.get(cp["kind"], "等你決定"),
                "question": cp["question"], "checkpoint_id": cp["id"], "index": None, "total": None}
    if wf.get("type") == "message":
        qs = [m for m in db.list_messages(p["id"]) if m["role"] == "assistant" and (m.get("meta") or {}).get("questions")]
        questions = (qs[-1]["meta"]["questions"] if qs else [])
        return {"type": "answer", "kind": "clarify", "label": "等你回答", "short": _SHORT["clarify"],
                "question": (questions[0]["text"] if questions else ""), "checkpoint_id": None,
                "index": 1 if questions else None, "total": len(questions) or None}
    return None


def _status_label(p: dict, action: Optional[dict]) -> str:
    if action:
        return f"0→1・{action['short']}"
    if p["status"] == "delivered":
        return "0→1・已結案"
    if p["status"] == "failed":
        return "0→1・出了問題，等你按重試"
    return f"0→1・{_STAGE_RUNNING.get(p['stage'] or 'clarify', '進行中')}"


def snapshot(pid: str) -> dict:
    p = _need(pid)
    cur = p["stage"] or "clarify"
    idx = [k for k, _ in STAGES].index(cur)
    delivered = p["status"] == "delivered"
    stages = []
    for i, (k, label) in enumerate(STAGES):
        if delivered or i < idx:
            st = "done"
        elif i == idx:
            st = {"waiting": "waiting", "failed": "failed"}.get(p["status"], "running")
        else:
            st = "pending"
        stages.append({"key": k, "label": label, "status": st})
    waiting = p["waiting_for"]
    cp = db.get_checkpoint(waiting["checkpoint_id"]) if waiting and waiting.get("checkpoint_id") else None
    rows = db.list_artifact_rows(pid)
    latest: dict[str, dict] = {}
    for r in rows:
        latest[r["type"]] = r
    stale = [t for t, r in latest.items() if r["stale"]]
    action = _pending_action(p, cp)
    brief = db.get_artifact(pid, "idea_brief")
    short = ((brief or {}).get("title") or "").strip() or p["title"]
    return {"id": p["id"], "title": p["title"], "idea": p["idea"], "status": p["status"], "stage": cur,
            "short_title": short, "mode": MODE, "status_label": _status_label(p, action), "pending_action": action,
            "stale_artifacts": stale,
            "round": p["round"], "stages": stages, "waiting_for": waiting, "pending_checkpoint": cp,
            "error": p["error"], "failure": failure.for_project(p), "created_at": p["created_at"], "updated_at": p["updated_at"]}


async def _maybe_wait(fut, wait: bool) -> None:
    if wait:
        try:
            await asyncio.wait_for(asyncio.wrap_future(fut), WAIT_TIMEOUT)
        except asyncio.TimeoutError:
            pass


# ---------------------------------------------------------------- 路由
def mode() -> str:
    """live｜replay。replay＝回放預錄 Demo：不呼叫 LLM，所有會推進流程的寫入端點一律 403。"""
    return "replay" if os.environ.get("IDEA2POC_MODE", "live").lower() == "replay" else "live"


REPLAY_MSG = "回放模式：這是預先錄好的 Demo，不會呼叫模型，也無法新建或修改專案"


def _require_live() -> None:
    if mode() == "replay":
        raise HTTPException(403, detail={"code": "replay_mode", "message": REPLAY_MSG})


@app.get("/api/health")
def health():
    return {"ok": True, "schema_version": SCHEMA_VERSION, "mode": mode()}


@app.post("/api/projects", status_code=201)
async def create_project(body: CreateProject, request: Request, wait: bool = False):
    _require_live()
    opts = {"fake_rejections": 1, **body.options}
    try:
        faults.normalize(opts)
    except ValueError as e:
        raise HTTPException(422, str(e))
    parsed_imgs = _parse_images(body.images)       # 先驗證再建專案：圖不合格不會留下空專案
    pfiles, purls = await _parse_docs(body.files, body.urls)
    p = db.create_project(body.idea, body.title or body.idea[:30] or ("圖片點子" if parsed_imgs else ""), opts)
    imgs = images.save(p["id"], parsed_imgs)
    extra = await _attach_docs(p["id"], pfiles, purls)
    db.add_message(p["id"], "user", body.idea, meta=({"images": imgs} if imgs else {}) | extra or None)
    fut = request.app.state.orch.start(p["id"])
    await _maybe_wait(fut, wait)
    return snapshot(p["id"])


@app.get("/api/projects")
def list_projects():
    return [snapshot(p["id"]) for p in db.list_projects()]


@app.get("/api/projects/{pid}/poc/controls")
def poc_controls(pid: str, version: Optional[int] = None):
    """第 9 步「這一頁可以點哪裡」：POC 版本的功能巡檢控制項（驗收時存進 poc_meta.json 的 audit_controls）。沒有資料時 available:false（200）。"""
    _need(pid)
    poc = db.get_artifact(pid, "poc_build", version)
    if not poc:
        return {"available": False, "version": version, "controls": [], "summary": None}
    ctl, summ = trial_notes.meta_audit(pid, poc)
    return {"available": ctl is not None, "version": poc.get("version"), "controls": ctl or [], "summary": summ}


class EvidenceUpload(BaseModel):
    name: str
    text: str
    consent_scope: str = ""
    reviewer: Optional[str] = None
    respondent_label: str = ""


class InterviewAnswer(BaseModel):
    question_id: str
    answer: str = ""
    input: Optional[str] = None                 # "text"｜"voice"（語音轉文字會在逐字稿標「可能有錯字」）


class InterviewSession(BaseModel):
    respondent_label: str
    consent_scope: str = ""
    reviewer: Optional[str] = None
    answers: list[InterviewAnswer] = []
    notes: Optional[str] = None


class EvidenceReview(BaseModel):
    review_status: Literal["verified", "rejected"]


@app.get("/api/projects/{pid}/questionnaire.md")
def questionnaire_md(pid: str):
    _need(pid)
    g = db.get_artifact(pid, "gap_questionnaire")
    if not g:
        raise HTTPException(404, "gap_questionnaire not produced yet")
    return Response(validation.questionnaire_md(g, (db.get_artifact(pid, "idea_brief") or {}).get("title", "")), media_type="text/markdown; charset=utf-8")


@app.get("/api/projects/{pid}/interview-outline.md")
def interview_md(pid: str):
    _need(pid)
    g = db.get_artifact(pid, "gap_questionnaire")
    if not g:
        raise HTTPException(404, "gap_questionnaire not produced yet")
    return Response(validation.interview_md(g, db.get_artifact(pid, "persona_debate"), (db.get_artifact(pid, "idea_brief") or {}).get("title", "")),
                    media_type="text/markdown; charset=utf-8")


# 第 6 步真人資料（注意：不用 /evidence，那條路徑已經是驗收截圖）。檔案內容用 JSON 的 text 傳（前端讀成文字）；音訊／影片／圖片不收。
@app.get("/api/projects/{pid}/real-evidence")
def get_real_evidence(pid: str):
    _need(pid)
    return validation.load(pid)


@app.post("/api/projects/{pid}/real-evidence/files")
def upload_real_evidence(pid: str, body: EvidenceUpload):
    _require_live()
    _need(pid)
    try:
        return validation.add_file(pid, body.name, body.text, body.consent_scope, body.reviewer, body.respondent_label)
    except ValueError as e:
        code, _, msg = str(e).partition(":")
        raise HTTPException(int(code), msg)


@app.get("/api/projects/{pid}/interview")
def get_interview(pid: str):
    """第 6 步「進行訪談」頁的資料：大綱題目（q1…）、要驗證的假設、已完成的訪談。還沒有缺口分析 → 404。"""
    _need(pid)
    page = validation.interview_page(pid)
    if page is None:
        raise HTTPException(404, "還沒有訪談大綱")
    return page


@app.post("/api/projects/{pid}/interview/sessions")
def post_interview_session(pid: str, body: InterviewSession):
    """訪談頁送出一位受訪者：組成逐字稿存成真人資料檔（之後擷取、審核同上傳的檔）。先驗證再寫檔。"""
    _require_live()
    _need(pid)
    try:
        return validation.add_interview(pid, body.respondent_label, body.consent_scope, body.reviewer, [a.model_dump() for a in body.answers], body.notes)
    except ValueError as e:
        code, _, msg = str(e).partition(":")
        raise HTTPException(int(code), msg)


@app.delete("/api/projects/{pid}/real-evidence/files/{fid}")
def delete_real_evidence(pid: str, fid: str):
    _require_live()
    _need(pid)
    if not validation.delete_file(pid, fid):
        raise HTTPException(404, "file not found")
    return validation.load(pid)


@app.get("/api/projects/{pid}/real-evidence/files/{fid}/raw")
def real_evidence_raw(pid: str, fid: str, line: Optional[int] = None):
    """原文（回查證言用）：line 給了就只回那一行前後 2 行，並標出行號。"""
    _need(pid)
    text = validation.read_text(pid, fid)
    if text is None:
        raise HTTPException(404, "file not found")
    if line is None:
        return {"file_id": fid, "text": text}
    rows = text.splitlines()
    a, b = max(1, line - 2), min(len(rows), line + 2)
    return {"file_id": fid, "line": line, "from": a, "lines": [{"n": n, "text": rows[n - 1]} for n in range(a, b + 1)]}


@app.post("/api/projects/{pid}/real-evidence/extract", status_code=202)
def extract_real_evidence(pid: str):
    _require_live()
    _need(pid)
    r = validation.load(pid)
    if not r["files"]:
        raise HTTPException(422, "還沒有上傳任何檔案")
    if r.get("extract_status") == "running":
        return {"status": "running"}
    from .registry import get_extractor

    def run() -> None:
        fn, _real = get_extractor()
        tid = db.start_task(pid, "research", "evidence_extract", "research", 0)
        usage.set_context(pid, "research", tid)
        validation.extract(pid, fn)
        db.finish_task(tid)
    threading.Thread(target=run, daemon=True).start()
    return {"status": "running"}


@app.post("/api/projects/{pid}/real-evidence/testimonies/{tid}/review")
def review_real_evidence(pid: str, tid: str, body: EvidenceReview):
    _require_live()
    _need(pid)
    r = validation.review(pid, tid, body.review_status)
    if not r:
        raise HTTPException(404, "testimony not found")
    return r


@app.get("/api/projects/{pid}/concept")
def get_concept(pid: str):
    """第 7 步概念書：唯讀、即時由 idea_brief／research_report／select_mvp 決定組出來（0 次 LLM）。需求書還沒產生時 404。"""
    _need(pid)
    c = concept.build(pid)
    if c is None:
        raise HTTPException(404, "idea_brief not produced yet")
    return c


def _poc_export(pid: str, version: Optional[int], fn_name: str, media: str, filename: str) -> Response:
    """POC 下載（HTML／Figma 用 SVG）：檔案由 Dev B 的 pocrt.export 產生（有快取，第一次可能要 10～40 秒）。"""
    _need(pid)
    pb = db.get_artifact(pid, "poc_build")
    if not pb:
        raise HTTPException(404, "這個專案還沒有產生 POC，所以沒有東西可以下載")
    ver = version or pb["version"]
    if not (bundle.versions_dir() / pid / f"v{ver}").is_dir():
        raise HTTPException(404, f"找不到第 {ver} 版的 POC 檔案，可能還沒產生或已被清掉")
    try:
        import sys
        from pathlib import Path
        root = str(Path(__file__).resolve().parents[2] / "poc-runtime")
        if root not in sys.path:
            sys.path.insert(0, root)
        from pocrt import VersionStore                        # type: ignore
        from pocrt import export as pexport                   # type: ignore
        fn = getattr(pexport, fn_name)
    except (ImportError, AttributeError):
        raise HTTPException(503, "這個匯出功能還沒準備好，請稍後再試")
    try:
        data = fn(VersionStore(bundle.versions_dir()), pid, ver)
    except FileNotFoundError:
        raise HTTPException(404, f"找不到第 {ver} 版的 POC 檔案，可能還沒產生或已被清掉")
    except RuntimeError as e:                    # pocrt.export 的 RuntimeError 訊息是寫好的白話中文（例：POC 被拆成多個 chunk）
        msg = str(e)
        raise HTTPException(500, msg if re.search(r"[\u4e00-\u9fff]", msg) and len(msg) <= 200 else "匯出時發生問題，請稍後再試")   # 只放行中文白話訊息，英文／路徑之類的內部資訊不外露
    except Exception:  # noqa: BLE001
        raise HTTPException(500, "匯出時發生問題，請稍後再試")
    return Response(data, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"})


@app.get("/api/projects/{pid}/poc.html")
def poc_html(pid: str, version: Optional[int] = Query(None, ge=1)):
    """下載 POC 的單一 HTML 檔（?version=N，預設最新版）。沒有 POC → 404（白話）。"""
    return _poc_export(pid, version, "build_html", "text/html; charset=utf-8", "poc.html")


@app.get("/api/projects/{pid}/poc-figma.svg")
def poc_figma_svg(pid: str, version: Optional[int] = Query(None, ge=1)):
    """下載給 Figma 匯入用的 SVG（?version=N，預設最新版）。第一次可能要等 10～40 秒（逐頁截圖）。沒有 POC → 404（白話）。"""
    return _poc_export(pid, version, "build_figma_svg", "image/svg+xml", "poc-figma.svg")


@app.get("/api/projects/{pid}/export")
def export_project(pid: str, with_attachments: bool = False):
    """下載專案包（.i2p.zip）：資料庫紀錄＋交接物＋POC 版本＋驗收截圖＋流程快照。不含任何金鑰。
    使用者在問答貼上的截圖可能含個資，預設不帶（?with_attachments=true 才帶；不帶時訊息裡只留 {name,mime,bytes,omitted:true}）。"""
    _need(pid)
    try:
        data = bundle.export_project(pid, with_attachments=with_attachments)
    except bundle.BundleError as e:
        raise HTTPException(409, str(e))
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{pid}.i2p.zip"'})


@app.get("/api/projects/{pid}/deliverable.zip")
def deliverable(pid: str):
    """下載「完整成果包」（給人看的 ZIP：README、需求書、研究報告、驗收報告＋截圖、設計規格、POC 原始碼與 dist）。
    專案有 POC 就能下載（不必已交付；回放模式也可，因為只讀）。沒有 POC／檔案不見／疑似含金鑰 → 409 {detail}。"""
    _need(pid)
    try:
        data, name = deliverable_pkg.build(pid)
    except (deliverable_pkg.DeliverableError, bundle.BundleError) as e:
        raise HTTPException(409, str(e))
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f"attachment; filename=\"{name}\"; filename*=UTF-8''{quote(name)}",
                             "Cache-Control": "no-store"})


@app.post("/api/projects/import", status_code=201)
async def import_project(request: Request, force: bool = False, new_id: bool = False):
    """匯入專案包：body 直接放 zip 位元組（Content-Type: application/zip）。壞包／不安全的包整包拒收（422）。"""
    n = int(request.headers.get("content-length") or 0)
    if n > bundle.MAX_UNPACKED_BYTES:
        raise HTTPException(413, "檔案太大")
    body = await request.body()
    try:
        return await asyncio.to_thread(bundle.import_bundle, body, force, new_id)
    except bundle.BundleError as e:
        raise HTTPException(422, str(e))


@app.get("/api/projects/{pid}")
def get_project(pid: str):
    return snapshot(pid)


@app.get("/api/projects/{pid}/messages")
def get_messages(pid: str):
    _need(pid)
    return db.list_messages(pid)


@app.post("/api/projects/{pid}/messages", status_code=202)
async def post_message(pid: str, body: PostMessage, request: Request, wait: bool = False):
    _require_live()
    p = _need(pid)
    parsed_imgs = _parse_images(body.images)       # 先驗證再 claim：圖不合格不會吃掉這次等待
    pfiles, purls = await _parse_docs(body.files, body.urls)
    if not db.claim_waiting(pid, "message"):       # 原子：重複送出只有第一次算數
        raise HTTPException(409, f"project is not waiting for a message (status={p['status']}, "
                                 f"waiting_for={p['waiting_for']})")
    answers, skipped, multi = body.answers, [], {}
    if answers is not None:
        # 複選：值可以是 list。正規化成「字串」放進 answers（舊 Agent 照讀），原始清單放 multi（pm.answers_multi）。
        # 「略過」：{qid: "__skip__"}（或空清單）＝還沒說，不是答案（#0 要自己假設並標 AI 推測）
        norm: dict[str, str] = {}
        for k, v in answers.items():
            if isinstance(v, list):
                items = [x.strip() for x in v if isinstance(x, str) and x.strip() and x.strip() != SKIP_MARK]
                if items:
                    multi[k] = items
                norm[k] = "、".join(items) if items else SKIP_MARK
            else:
                norm[k] = v or ""
        skipped = [k for k, v in norm.items() if v.strip() == SKIP_MARK]
        answers = {k: v for k, v in norm.items() if k not in skipped}
    content = body.content
    if skipped and not content.strip():
        content = "；".join(answers.values()) or "（略過）"
    imgs = images.save(pid, parsed_imgs)
    extra = await _attach_docs(pid, pfiles, purls)
    db.add_message(pid, "user", content, meta=({"skipped": skipped} if skipped else {}) | ({"answers_multi": multi} if multi else {}) | ({"images": imgs} if imgs else {}) | extra or None)
    fut = request.app.state.orch.resume(pid, {"content": content, "answers": answers, "answers_multi": multi, "skipped": skipped, "start_now": body.start_now, "images": imgs, **extra})
    await _maybe_wait(fut, wait)
    return snapshot(pid)


@app.get("/api/projects/{pid}/checkpoints")
def get_checkpoints(pid: str):
    _need(pid)
    return db.list_checkpoints(pid)


@app.post("/api/projects/{pid}/checkpoints/{cid}/decision", status_code=202)
async def post_decision(pid: str, cid: str, body: PostDecision, request: Request, wait: bool = False):
    _require_live()
    p = _need(pid)
    cp = db.get_checkpoint(cid)
    if not cp or cp["project_id"] != pid:
        raise HTTPException(404, "checkpoint not found")
    parsed_imgs = _parse_images(body.images)       # 圖片位元組不進 DB：決定只存 option_ids／text，圖存檔後只傳參照
    pfiles, purls = await _parse_docs(body.files, body.urls)       # 附件不合格 → 整個決定都不送出（先驗證再 claim）
    mine = {"option_ids": body.option_ids, "text": body.text}
    if cp["status"] == "decided":
        # 冪等：同樣的決定重送 → 200 回目前快照；不同 → 409
        same = cp["user_decision"] == {"option_ids": mine["option_ids"], "text": mine["text"]}
        if same:
            return snapshot(pid)
        raise HTTPException(409, "checkpoint already decided with a different decision")
    if not (p["status"] == "waiting" and (p["waiting_for"] or {}).get("checkpoint_id") == cid):
        raise HTTPException(409, f"project not waiting on this checkpoint yet (status={p['status']})")
    valid = {o["id"] for o in cp["options"]}
    if not body.option_ids or any(i not in valid for i in body.option_ids):
        raise HTTPException(422, f"option_ids must be non-empty subset of {sorted(valid)}")
    if not cp["multi_select"] and len(body.option_ids) != 1:
        raise HTTPException(422, "this checkpoint is single-select")
    if cp["kind"] == "evidence" and body.option_ids == ["adopt"] and not validation.load(pid)["counts"]["verified"]:
        raise HTTPException(409, "還沒有審核通過的真人資料，請先上傳並逐則審核，或選略過")
    if cp["kind"] == "evidence" and "interview" in body.option_ids:      # 「進行訪談」是開頁面，不是決定；送出會吃掉這張卡，所以擋下
        raise HTTPException(422, "進行訪談要先到訪談頁完成，之後再選採納或略過")
    if cp["kind"] == "debate_decide" and "skip" in body.option_ids and len(body.option_ids) > 1:
        raise HTTPException(422, "略過不能和其他選項一起選")
    if cp["kind"] in ("confirm_brief", "trial") and body.option_ids == ["revise"] and not body.text.strip():
        raise HTTPException(422, "revise requires text feedback")
    if not db.claim_checkpoint(cid, mine):          # 原子 claim：並發重送只有一個贏
        return snapshot(pid)
    db.update_project(pid, status="running", waiting_for=None)
    imgs = images.save(pid, parsed_imgs)
    extra = await _attach_docs(pid, pfiles, purls)
    if body.text.strip() or imgs or extra:
        db.add_message(pid, "user", body.text, meta={"checkpoint_id": cid, **({"images": imgs} if imgs else {}), **extra})
    from . import events
    events.emit(pid, "checkpoint_decided", db.get_checkpoint(cid))
    fut = request.app.state.orch.resume(pid, {**mine, "images": imgs, **extra})
    await _maybe_wait(fut, wait)
    return snapshot(pid)


STAGE_LABEL = dict(STAGES)
REOPEN_OK = ("waiting", "delivered", "failed")


_TRIAL_SCENARIOS = [
    ("fix", "修正現有功能（只重做 UIUX 修訂＋開發修正＋驗收，不重選 MVP／風格）", ["triage", "revise", "fix", "verify"], 0),
    ("new_feature", "新功能（回到 MVP 範圍確認，重新設計、選風格、開發、驗收）",
     ["triage", "pm_mvp", "design", "finalize", "build", "verify"], 2),
]


def _trial_scenarios(pid: str) -> list[dict]:
    """試用把關「要調整」的兩種走法各自會做哪些任務、預估花費／機器耗時（＝這些任務上次成功的實際值；沒跑過的列在 never_run）。
    實際走哪條由系統依回饋內容判斷（triage），這裡只是讓使用者重做前知道範圍。"""
    out = []
    for choice, label, tasks, gates in _TRIAL_SCENARIOS:
        st = db.last_task_stats(pid, tasks)
        out.append({"choice": choice, "label": label, "tasks": tasks, "human_gates": gates,
                    "estimated_cost_usd": round(sum(v["cost_usd"] for v in st.values()), 6),
                    "estimated_seconds": round(sum(v["seconds"] or 0 for v in st.values()), 1),
                    "never_run": [t for t in tasks if t not in st],
                    "note": "耗時只含機器執行時間，不含你做決定的等待；實際可能因限速／過載更久"})
    return out


def _reopen_plan(pid: str, cid: str) -> tuple[dict, dict, dict]:
    p = _need(pid)
    cp = db.get_checkpoint(cid)
    if not cp or cp["project_id"] != pid:
        raise HTTPException(404, "checkpoint not found")
    if cp["status"] != "decided" or cp["superseded"]:
        raise HTTPException(409, "只能撤回「已決定且未被作廢」的把關點")
    b = budget.status(pid, p["options"])
    blocked = None
    if mode() == "replay":
        blocked = REPLAY_MSG + "；要示範撤回請用 MODE=live"
    elif p["status"] not in REOPEN_OK:
        blocked = f"專案正在執行（status={p['status']}），請等它暫停或失敗後再撤回"
    elif b["exceeded"]:
        blocked = (f"預算已用完（已花 ${b['spent_usd']} / 上限 ${b['limit_usd']}）；撤回會產生新的 LLM 費用，"
                   "請先調高 IDEA2POC_BUDGET_USD 或專案 options.budget_usd")
    if not cp.get("lg_checkpoint_id") and not db.get_checkpoint(cid):
        raise HTTPException(409, "此把關點沒有可回溯的快照")
    costs = db.downstream_costs(pid, cp["created_at"])
    order = [k for k, _ in STAGES]
    rerun = sorted(({"stage": c["stage"], "label": STAGE_LABEL.get(c["stage"], c["stage"]),
                     "tasks": c["tasks"], "past_cost_usd": round(c["cost"], 6)} for c in costs),
                   key=lambda x: order.index(x["stage"]))
    stale = sorted({r["type"] for r in db.list_artifact_rows(pid) if r["created_at"] > cp["created_at"]})
    scenarios = _trial_scenarios(pid) if cp["kind"] == "trial" else None
    plan = {"checkpoint_id": cid, "kind": cp["kind"], "stage": cp["stage"], "rerun_stages": rerun,
            "estimated_cost_usd": round(sum(r["past_cost_usd"] for r in rerun), 6),
            "will_mark_stale": stale, "budget": b, "blocked_reason": blocked, "scenarios": scenarios,
            "note": ("重新決定後，只有在你做出會改變下游的選擇時才會重跑下列階段；"
                     "預估＝這些階段上一次的實際花費。" if cp["kind"] == "trial" else
                     "決定後會重跑下列階段；預估＝這些階段上一次的實際花費。")}
    return p, cp, plan


@app.get("/api/projects/{pid}/checkpoints/{cid}/reopen-preview")
def reopen_preview(pid: str, cid: str):
    """撤回前的提示：會重跑哪些階段、預估花費、哪些交接物會標成過期、是否被預算擋住。"""
    return _reopen_plan(pid, cid)[2]


class ReopenBody(BaseModel):
    reason: str = ""
    acknowledge_cost: bool = False      # 前端提示並經使用者確認後才送 true


@app.post("/api/projects/{pid}/checkpoints/{cid}/reopen", status_code=202)
async def reopen(pid: str, cid: str, body: ReopenBody, request: Request, wait: bool = False):
    _require_live()
    p, cp, plan = _reopen_plan(pid, cid)
    if plan["blocked_reason"]:
        raise HTTPException(409, plan["blocked_reason"])
    if not body.acknowledge_cost:
        raise HTTPException(422, "acknowledge_cost 必須為 true（先用 reopen-preview 提示使用者並取得確認）")
    orch = request.app.state.orch
    lg = db.get_checkpoint_lg_id(cid)
    if not lg or not orch.has_snapshot(pid, lg):
        raise HTTPException(409, "此把關點沒有可回溯的快照（可能是舊版資料）")
    casc = db.reopen_cascade(pid, cp["created_at"], cid)
    db.update_project(pid, status="running", waiting_for=None, error=None)
    from . import events
    events.emit(pid, "checkpoint_reopened", {"checkpoint_id": cid, "kind": cp["kind"], "reason": body.reason,
                                             "superseded_checkpoints": casc["superseded_checkpoints"]})
    for a in casc["stale_artifacts"]:
        events.emit(pid, "artifact_stale", a)
    if body.reason.strip():
        db.add_message(pid, "user", f"（撤回決策）{body.reason}", meta={"checkpoint_id": cid, "reopen": True})
    fut = orch.reopen(pid, lg, cid)
    await _maybe_wait(fut, wait)
    return snapshot(pid)


@app.post("/api/projects/{pid}/retry", status_code=202)
async def retry(pid: str, request: Request, wait: bool = False):
    _require_live()
    p = _need(pid)
    if p["status"] != "failed":
        raise HTTPException(409, "only failed projects can be retried")
    fut = request.app.state.orch.retry(pid)
    await _maybe_wait(fut, wait)
    return snapshot(pid)


@app.get("/api/projects/{pid}/artifacts")
def list_artifacts(pid: str):
    _need(pid)
    return [{**r, "stale": bool(r["stale"])} for r in db.list_artifact_rows(pid)]


@app.get("/api/projects/{pid}/artifacts/{type_}")
def get_artifact(pid: str, type_: str, version: Optional[int] = None):
    _need(pid)
    if type_ not in ARTIFACT_TYPES:
        raise HTTPException(404, f"unknown artifact type; one of {ARTIFACT_TYPES}")
    a = db.get_artifact(pid, type_, version)
    if not a:
        raise HTTPException(404, "artifact not produced yet")
    return a


@app.get("/api/projects/{pid}/full")
def full(pid: str):
    """一次拿快照＋對話＋把關點＋各交接物最新版（前端組合 Project 用）。"""
    snap = snapshot(pid)
    arts = {t: db.get_artifact(pid, t) for t in ARTIFACT_TYPES}
    return {**snap, "messages": db.list_messages(pid), "checkpoints": db.list_checkpoints(pid),
            "artifacts": {k: v for k, v in arts.items() if v}}


@app.get("/api/projects/{pid}/attachments/{name}")
def attachment(pid: str, name: str):
    """問答裡使用者貼上的截圖（messages[].meta.images[].url）。"""
    _need(pid)
    f = images.resolve(pid, name)
    if not f:
        raise HTTPException(404, "attachment not found（可能是匯入的專案包沒有帶圖片）")
    return FileResponse(f, headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})


@app.get("/api/projects/{pid}/evidence/{rel:path}")
def evidence(pid: str, rel: str):
    """驗收截圖（acceptance_report.results[].evidence_screenshot 就是這個路徑）。"""
    _need(pid)
    f = files.resolve(pid, rel)
    if not f:
        raise HTTPException(404, "evidence not found")
    return FileResponse(f)


@app.get("/api/projects/{pid}/tasks")
def get_tasks(pid: str):
    _need(pid)
    return db.list_tasks(pid)


@app.get("/api/projects/{pid}/usage")
def get_usage(pid: str):
    p = _need(pid)
    return {**db.usage_summary(pid), "budget": budget.status(pid, p["options"])}


@app.get("/api/projects/{pid}/events")
async def sse(pid: str, request: Request, last_event_id: Optional[str] = Query(None, alias="last_event_id")):
    _need(pid)
    start = int(request.headers.get("last-event-id") or last_event_id or 0)

    async def gen():
        last = start
        idle = 0
        yield "retry: 2000\n\n"
        while not await request.is_disconnected():
            evs = await asyncio.to_thread(db.events_after, pid, last)
            for e in evs:
                last = e["id"]
                yield f"id: {e['id']}\nevent: {e['type']}\ndata: {json.dumps(e['data'], ensure_ascii=False)}\n\n"
            idle = 0 if evs else idle + 1
            if idle and idle % 15 == 0:
                yield ": keepalive\n\n"
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
