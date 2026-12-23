"""第 4～6 步（驗證）：persona 辯論 → 缺口分析＋專家問卷 → 真人資料。

本模組只放「程式要負責的部分」，模型只產內容、程式負責不能被模型改掉的事實：
  normalize_debate／normalize_gap  存檔前整理模型輸出（寫死免責聲明、算次數、查引用、組矩陣、invites 一定空）
  fake_debate／fake_gap／fake_extract  LLM_MOCK／IDEA2POC_AGENTS=fake 用的決定性假 Agent（內容來自 research_report，不憑空編）
  questionnaire_md／interview_md  可複製／下載的題目（沒有寄出功能）
  證言：add_file／extract／review／recompute  證言一定要在原檔找得到、一定要使用者逐則審核，數字全由程式算
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import uuid
from pathlib import Path
from typing import Optional

from shared.schemas.models import DEBATE_DISCLAIMER, EvidenceReport

from . import db

MAX_BYTES = 1_000_000
TEXT_EXT = (".txt", ".md", ".csv")
BINARY_EXT = (".mp3", ".wav", ".m4a", ".aac", ".mp4", ".mov", ".webm", ".mkv", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic", ".pdf", ".docx")
LOCK = threading.RLock()


def validation_on(s: dict) -> bool:
    """第 4～6 步預設關：options.validation="on"（或 true）、或環境變數 IDEA2POC_VALIDATION=1 才會跑；Demo 預設值由 PM 決定。"""
    v = (s.get("options") or {}).get("validation")
    if v is not None:
        return str(v).lower() in ("on", "true", "1", "yes")
    return os.environ.get("IDEA2POC_VALIDATION", "0").strip().lower() in ("1", "true", "on", "yes")


# ---------------------------------------------------------------- 第 4 步
def _pain_quotes(rr: dict) -> dict[int, list[dict]]:
    return {i: [e for e in (p.get("evidence") or []) if isinstance(e, dict)] for i, p in enumerate(rr.get("pain_points") or [], 1)}


def normalize_debate(s: dict) -> None:
    d = s.get("persona_debate")
    if not isinstance(d, dict):
        return
    d["source"] = "ai_simulated"
    d["disclaimer"] = DEBATE_DISCLAIMER
    pq = _pain_quotes(s.get("research_report") or {})
    personas = [p for p in (d.get("personas") or []) if isinstance(p, dict)][:6]
    for p in personas:
        p["is_synthetic"] = True
        ok = []
        for g in p.get("grounded_in") or []:
            if not isinstance(g, dict):
                continue
            hit = next((e for e in pq.get(g.get("pain_index"), []) if g.get("quote") and g["quote"].strip() and
                        (g["quote"].strip() in str(e.get("quote") or "") or str(e.get("quote") or "") in g["quote"])), None)
            if hit:
                ok.append({"pain_index": g["pain_index"], "quote": str(hit.get("quote")), "url": hit.get("url")})
        p["grounded_in"] = ok
    d["personas"] = personas
    ids = {p.get("id") for p in personas}
    for q in d.get("questions") or []:
        if not isinstance(q, dict):
            continue
        q["turns"] = [t for t in (q.get("turns") or []) if isinstance(t, dict) and t.get("persona_id") in ids]
        q["pro_turns"] = sum(1 for t in q["turns"] if t.get("stance") == "pro")
        q["con_turns"] = sum(1 for t in q["turns"] if t.get("stance") == "con")
        last = [t.get("stance") for t in q["turns"] if t.get("round") == max([x.get("round", 1) for x in q["turns"]] or [1])]
        q["one_sided"] = bool(last) and not any(st in ("con", "neutral") for st in last)           # 程式判斷：最後一輪沒有任何人反對或保留
        q["one_sided_note"] = "這次模擬沒有出現反對意見，不代表真人也同意" if q["one_sided"] else None
        for k in ("stance_before", "stance_after"):
            q[k] = {pid: max(-100, min(100, int(v))) for pid, v in (q.get(k) or {}).items() if pid in ids and isinstance(v, (int, float))}
    for h in d.get("hypotheses") or []:
        if isinstance(h, dict):
            h["status"] = "unverified"
            if h.get("from_persona_id") not in ids:
                h["from_persona_id"] = None


def fake_debate(s: dict) -> dict:
    rr, br = s.get("research_report") or {}, s.get("idea_brief") or {}
    pq = _pain_quotes(rr)
    users = [u for u in br.get("target_users") or [] if u] or ["主要使用者"]
    personas = []
    for i, u in enumerate(users[:2] + (["對價格敏感的使用者"] if len(users) < 2 else []), 1):
        ev = (pq.get(i) or pq.get(1) or [None])[0]
        personas.append({"id": f"p{i}", "name": f"模擬人物{i}", "role": u, "age": None, "background": f"（AI 模擬）{u}",
                         "grounded_in": [{"pain_index": i if pq.get(i) else 1, "quote": ev["quote"], "url": ev.get("url")}] if ev else []})
    pains = [p.get("summary", "") for p in rr.get("pain_points") or []]
    q = {"id": "dq1", "text": f"這個產品要先解決「{pains[0] if pains else br.get('title', '')}」嗎？", "pro_label": "先解決", "con_label": "先不要",
         "turns": [{"round": 1, "persona_id": "p1", "stance": "pro", "text": "對我來說這是最麻煩的地方。"},
                   {"round": 1, "persona_id": personas[-1]["id"], "stance": "con", "text": "我比較在意別的，不確定會不會用。"}],
         "stance_before": {"p1": 40, personas[-1]["id"]: -20}, "stance_after": {"p1": 50, personas[-1]["id"]: 0},
         "common_ground": ["兩邊都希望操作簡單"]}
    s["persona_debate"] = {"personas": personas, "questions": [q],
                           "hypotheses": [{"id": "hyp-1", "text": "目標客群真的願意為這個痛點改變現在的做法", "from_persona_id": "p1", "question_id": "dq1", "needs": "interview"},
                                          {"id": "hyp-2", "text": "價格不是主要的阻力", "from_persona_id": personas[-1]["id"], "question_id": "dq1", "needs": "questionnaire"}]}
    return s


# ---------------------------------------------------------------- 第 5 步
def _matrix(rr: dict) -> dict:
    comps = [c for c in rr.get("competitors") or [] if isinstance(c, dict)]
    feats: list[str] = []
    for c in comps:
        for f in c.get("features") or []:
            if f and f not in feats:
                feats.append(f)
    feats = feats[:8]
    cells = []
    for c in comps:
        has = set(c.get("features") or [])
        weak = " ".join(c.get("weaknesses") or [])
        cells.append(["has" if f in has else "partial" if f and f in weak else "unknown" for f in feats])     # 模型沒提到＝unknown，不是 none
    return {"features": feats, "competitors": [c.get("name", "") for c in comps], "cells": cells, "basis": "research_report"}


def normalize_gap(s: dict) -> None:
    g = s.get("gap_questionnaire")
    if not isinstance(g, dict):
        return
    rr = s.get("research_report") or {}
    m, comps = g.get("matrix"), [c.get("name", "") for c in rr.get("competitors") or [] if isinstance(c, dict)]
    ok = (isinstance(m, dict) and m.get("competitors") == comps and isinstance(m.get("cells"), list) and len(m["cells"]) == len(comps)
          and all(isinstance(r, list) and len(r) == len(m.get("features") or []) and all(c in ("has", "partial", "none", "unknown") for c in r) for r in m["cells"]))
    g["matrix"] = {**m, "basis": "research_report"} if ok else _matrix(rr)     # Agent 已逐格查證過就用它的；形狀不對就由程式從研究報告組
    pq = _pain_quotes(rr)
    for o in g.get("opportunities") or []:
        if isinstance(o, dict):
            o["evidence_count"] = sum(1 for e in pq.get(o.get("pain_index"), []) if e.get("source_type") != "AI推測")
    g["invites"] = []
    g["delivery"] = {"mode": "copy", "note": "本機 Demo 無法寄出連結；請複製或下載題目自行寄出，回收後在第 6 步貼回或上傳"}
    g["competitor_meta"] = [{"name": c.get("name", ""), "url": c.get("url"), "ai_inferred": not c.get("url")} for c in rr.get("competitors") or [] if isinstance(c, dict)]


def fake_gap(s: dict) -> dict:
    rr = s.get("research_report") or {}
    hyps = (s.get("persona_debate") or {}).get("hypotheses") or []
    opps = [{"id": f"op-{i}", "text": t, "pain_index": 1 if (rr.get("pain_points") or []) else None, "to_verify": "真的有人因為這一點改用嗎？"}
            for i, t in enumerate(rr.get("opportunities") or [], 1)]
    gaps = [{"id": f"gap-{i}", "question": h.get("text", ""), "kind": "info_gap", "reason": "目前只有 AI 模擬的說法，沒有真人資料", "hypothesis_id": h.get("id")} for i, h in enumerate(hyps[:2], 1)]
    gaps.append({"id": f"gap-{len(gaps) + 1}", "question": "競品的功能覆蓋", "kind": "evidence_sufficient", "reason": "研究報告已有競品資料", "hypothesis_id": None})
    qs = [{"id": f"eq-{i}", "gap_id": g["id"], "text": f"請問您{g['question']}嗎？為什麼？", "helps_with": "確認假設", "drafted_by": "ai"} for i, g in enumerate(gaps[:2], 1)]
    s["gap_questionnaire"] = {"opportunities": opps, "gaps": gaps, "questions": qs}
    return s


def questionnaire_md(g: dict, title: str = "") -> str:
    lines = [f"# 專家／使用者問卷草稿{('：' + title) if title else ''}", "", "> 題目由 AI 草擬，請自行檢查後再寄出（本系統不會寄出任何東西）。", ""]
    for i, q in enumerate(g.get("questions") or [], 1):
        lines += [f"{i}. {q.get('text', '')}", f"   - 用來確認：{q.get('helps_with', '')}" if q.get("helps_with") else ""]
    return "\n".join(l for l in lines if l is not None) + "\n"


def interview_md(g: dict, d: Optional[dict], title: str = "") -> str:
    lines = [f"# 訪談大綱{('：' + title) if title else ''}", "", "> 題目由 AI 草擬；訪談後請把逐字稿存成 .txt／.md 上傳到第 6 步。", "", "## 想驗證的假設", ""]
    hyps = [h for h in (d or {}).get("hypotheses") or [] if h.get("needs") in ("interview", "questionnaire")]
    lines += [f"- {h.get('text', '')}" for h in hyps] or ["- （沒有）"]
    lines += ["", "## 建議題目", ""] + [f"{i}. {q.get('text', '')}" for i, q in enumerate(g.get("questions") or [], 1)]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- 第 6 步：真人資料
def evidence_dir(pid: str) -> Path:
    base = os.environ.get("IDEA2POC_EVIDENCE_DIR") or str(Path(db.db_path()).resolve().parent / "evidence")
    return Path(base) / pid


def load(pid: str) -> dict:
    return db.get_artifact(pid, "evidence_report") or EvidenceReport(project_id=pid).model_dump(mode="json")


def recompute(r: dict) -> dict:
    """數字與狀態全由程式算：verified 證言的不同受訪者數；結論要全部證言都 verified 才是 verified。"""
    tm = {t["id"]: t for t in r["testimonies"]}
    for f in r["findings"]:
        ts = [tm[i] for i in f["testimony_ids"] if i in tm and tm[i]["review_status"] != "rejected"]
        f["testimony_ids"] = [t["id"] for t in ts]
        f["respondent_count"] = len({t["respondent_label"] for t in ts if t["review_status"] == "verified"})
        f["status"] = "unverified" if not ts else "verified" if all(t["review_status"] == "verified" for t in ts) else "pending_review"
    ver = [t for t in r["testimonies"] if t["review_status"] == "verified"]
    r["counts"] = {"files": len(r["files"]), "respondents": len({t["respondent_label"] for t in ver}), "verified": len(ver),
                   "pending": sum(1 for t in r["testimonies"] if t["review_status"] == "pending")}
    r["empty"] = not r["files"]
    r["one_sided"] = bool(r["findings"]) and all(f["stance"] == "support" for f in r["findings"])      # 程式判斷，不是模型
    r["one_sided_note"] = "這次擷取到的結論都是支持的；AI 可能漏掉反對或保留的話，請對照原文檢查" if r["one_sided"] else None
    r["recall_note"] = _recall_note(r["files"], r["testimonies"])
    return r


def _recall_note(files: list[dict], testimonies: list[dict]) -> Optional[str]:
    """文字與計算只維護一份：AI 工程師的 zero_to_one.recall_note（N＝AI 擷取數、M＝各檔 lines 加總，沒有就不編數字）。
    import 失敗才退回最簡版（不寫行數），不會讓證據頁壞掉。"""
    try:
        from backend.agents.research.zero_to_one import recall_note
        return recall_note(files, testimonies)
    except Exception:  # noqa: BLE001
        if not files:
            return None
        n = sum(1 for t in testimonies if (t.get("extracted_by") or "ai") == "ai")
        return f"這次擷取 {n} 段，AI 可能漏掉：請回頭對照原文"


def _save(pid: str, r: dict) -> dict:
    return db.save_artifact(pid, "evidence_report", recompute(r), "research")


def add_file(pid: str, name: str, text: str, consent_scope: str, reviewer: Optional[str], respondent_label: str, source: str = "upload") -> dict:
    """回傳 EvidenceFile；格式不收時丟 ValueError(訊息)（415 或 413 由呼叫端決定）。"""
    low = name.lower()
    if low.endswith(BINARY_EXT) or not low.endswith(TEXT_EXT):
        raise ValueError("415:請先轉成逐字稿文字檔（.txt／.md／.csv）")
    raw = text.encode("utf-8")
    if len(raw) > MAX_BYTES:
        raise ValueError("413:檔案超過 1 MB")
    if not consent_scope.strip():
        raise ValueError("422:請填同意範圍（受訪者同意這份資料用在哪裡）")
    fid = "ef-" + uuid.uuid4().hex[:8]
    d = evidence_dir(pid)
    d.mkdir(parents=True, exist_ok=True)
    (d / fid).write_bytes(raw)
    f = {"id": fid, "name": name[:120], "kind": "survey_csv" if low.endswith(".csv") else "transcript", "size": len(raw),
         "sha256": hashlib.sha256(raw).hexdigest(), "lines": len(text.splitlines()), "uploaded_at": db.now(),
         "consent": {"scope": consent_scope.strip(), "reviewer": (reviewer or None)}, "respondent_label": (respondent_label or "").strip() or name[:40], "source": source}
    with LOCK:
        r = load(pid)
        r["files"].append(f)
        _save(pid, r)
    return f


# ---------------------------------------------------------------- 訪談頁
ANSWER_PREFIX = "受訪者答"
CONSENT_SUGGESTIONS = ["只用於這個專案的需求驗證，不公開", "可匿名引用在這個專案的報告裡"]


def interview_questions(pid: str) -> Optional[list[dict]]:
    g = db.get_artifact(pid, "gap_questionnaire")
    if not g:
        return None
    return [{"id": f"q{i}", "text": q.get("text", ""), "helps_with": q.get("helps_with") or ""} for i, q in enumerate(g.get("questions") or [], 1)]


def interview_page(pid: str) -> Optional[dict]:
    qs = interview_questions(pid)
    if qs is None:
        return None
    d = db.get_artifact(pid, "persona_debate") or {}
    r = load(pid)
    sessions = []
    for f in r["files"]:
        if f.get("source") == "interview_form":
            sessions.append({"file_id": f["id"], "respondent_label": f["respondent_label"], "at": f["uploaded_at"],
                             "answered": sum(1 for l in (read_text(pid, f["id"]) or "").splitlines() if l.startswith(ANSWER_PREFIX)), "total": len(qs)})
    return {"title": (db.get_artifact(pid, "idea_brief") or {}).get("title", ""),
            "hypotheses": [{"text": h.get("text", ""), "needs": h.get("needs")} for h in d.get("hypotheses") or [] if h.get("needs") in ("interview", "questionnaire")],
            "questions": qs, "consent_suggestions": CONSENT_SUGGESTIONS, "sessions": sessions,
            "evidence_url": f"/api/projects/{pid}/real-evidence", "counts": r["counts"]}


def _one_line(t: str) -> str:
    return re.sub(r"\s+", " ", t or "").strip()


def build_transcript(label: str, consent_scope: str, qs: list[dict], answers: list[dict], notes: Optional[str]) -> str:
    """逐字稿：每個回答固定一行（換行轉空白，原文行號穩定）；語音轉出的字明講「可能有錯字」。回答用使用者原話，不改寫。"""
    by_id = {q["id"]: q for q in qs}
    lines = [f"訪談逐字稿｜受訪者：{_one_line(label)}｜同意範圍：{_one_line(consent_scope)}", ""]
    for a in answers:
        q = by_id[a["question_id"]]
        voice = a.get("input") == "voice"
        lines += [f"訪談者問（{q['id'].upper()}）：{_one_line(q['text'])}",
                  f"{ANSWER_PREFIX}{'（語音轉文字，可能有錯字）' if voice else ''}：{_one_line(a['answer'])}"]
    if _one_line(notes or ""):
        lines += ["", f"訪談者備註：{_one_line(notes)}"]
    return "\n".join(lines) + "\n"


def add_interview(pid: str, label: str, consent_scope: str, reviewer: Optional[str], answers: list[dict], notes: Optional[str]) -> dict:
    """訪談頁送出 → 組逐字稿 → 走和上傳一樣的 add_file（之後擷取／審核流程完全相同）。不合格丟 ValueError('碼:白話')。"""
    qs = interview_questions(pid)
    if qs is None:
        raise ValueError("404:還沒有訪談大綱")
    label = _one_line(label)
    if not label:
        raise ValueError("422:請填受訪者代號（例如 A01）")
    if len(label) > 40:
        raise ValueError("422:受訪者代號太長（最多 40 字）")
    if not consent_scope.strip():
        raise ValueError("422:請填同意範圍（受訪者同意這份資料用在哪裡）")
    ids = {q["id"] for q in qs}
    kept, seen = [], set()
    for a in answers:
        qid = a.get("question_id")
        if qid not in ids:
            raise ValueError(f"422:找不到題目 {qid}")
        if qid in seen:
            raise ValueError(f"422:題目 {qid} 重複了")
        seen.add(qid)
        if a.get("input") not in (None, "text", "voice"):
            raise ValueError("422:input 只能是 text 或 voice")
        if _one_line(a.get("answer", "")):
            kept.append(a)
    if not kept:
        raise ValueError("422:至少要回答一題才能送出")
    kept.sort(key=lambda a: int(a["question_id"][1:]))
    text = build_transcript(label, consent_scope, qs, kept, notes)
    safe = re.sub(r"[^\w\-]+", "_", label)[:30] or "interview"
    return add_file(pid, f"interview-{safe}.txt", text, consent_scope, reviewer, label, source="interview_form")


def delete_file(pid: str, fid: str) -> bool:
    with LOCK:
        r = load(pid)
        if not any(f["id"] == fid for f in r["files"]):
            return False
        r["files"] = [f for f in r["files"] if f["id"] != fid]
        r["testimonies"] = [t for t in r["testimonies"] if t["file_id"] != fid]
        _save(pid, r)
    try:
        (evidence_dir(pid) / fid).unlink()
    except OSError:
        pass
    return True


def read_text(pid: str, fid: str) -> Optional[str]:
    p = evidence_dir(pid) / fid
    return p.read_text("utf-8") if p.is_file() and re.fullmatch(r"ef-[0-9a-f]{8}", fid) else None


def locate(text: str, quote: str) -> Optional[dict]:
    """quote 必須是原檔的子字串；回行號（從 1 起）。找不到回 None。"""
    q = quote.strip()
    if not q:
        return None
    i = text.find(q)
    if i < 0:
        return None
    a = text.count("\n", 0, i) + 1
    return {"line_start": a, "line_end": a + q.count("\n")}


def fake_extractor(pid: str, file: dict, text: str, start_no: int, hyps: list[dict]) -> dict:
    """假擷取：原檔每個有內容的行當一則證言（原樣、不改寫）。"""
    tests = []
    rows = [l.strip() for l in text.splitlines() if len(l.strip()) >= 6]
    ans = [l.split("：", 1)[1].strip() for l in rows if l.startswith(ANSWER_PREFIX) and "：" in l]
    if ans:                                                  # 訪談頁的逐字稿：只取「受訪者答」，題目和備註不是證言
        rows = [a for a in ans if len(a) >= 6]
    for l in rows[:6]:
        loc = locate(text, l)
        tests.append({"id": f"T{start_no + len(tests)}", "quote": l, "file_id": file["id"], "locator": loc, "respondent_label": file["respondent_label"],
                      "extracted_by": "ai", "review_status": "pending", "hypothesis_ids": []})
    finds = [{"statement": "（假資料）受訪者提到了以上幾點", "stance": "mixed", "testimony_ids": [t["id"] for t in tests]}] if tests else []
    return {"testimonies": tests, "findings": finds, "dropped": [], "calls": 1}


def _next_no(r: dict) -> int:
    return max([int(m.group(1)) for x in r["testimonies"] if (m := re.fullmatch(r"T(\d+)", x["id"]))] + [0]) + 1


def extract(pid: str, extractor, files: Optional[list[str]] = None) -> dict:
    """對已上傳檔案逐檔擷取證言（extractor(pid, file, text, start_no, hypotheses)->{testimonies, findings, dropped}；每檔約 1 次模型呼叫）。
    不信任 extractor：每則證言的 quote 都再用 locate() 對原檔驗一次，找不到的丟棄記進 dropped、locator 由程式重填；一律 pending，等使用者逐則審核。"""
    with LOCK:
        r = load(pid)
        r["extract_status"], r["extract_error"] = "running", ""
        _save(pid, r)
    err = ""
    try:
        hyps = [{"id": h["id"], "text": h["text"]} for h in (db.get_artifact(pid, "persona_debate") or {}).get("hypotheses") or []]
        for f in [f for f in load(pid)["files"] if not files or f["id"] in files]:
            text = read_text(pid, f["id"]) or ""
            with LOCK:
                r = load(pid)
                r["testimonies"] = [t for t in r["testimonies"] if t["file_id"] != f["id"]]
                start = _next_no(r)
            out = extractor(pid, f, text, start, hyps) or {}
            with LOCK:
                r = load(pid)
                r["testimonies"] = [t for t in r["testimonies"] if t["file_id"] != f["id"]]
                kept: set[str] = set()
                for t in out.get("testimonies") or []:
                    loc = locate(text, str(t.get("quote") or ""))
                    if not loc:
                        r["dropped"].append({"kind": "testimony", "file_id": f["id"], "text": str(t.get("quote"))[:120], "reason": "逐字稿裡找不到這段話"})
                        continue
                    r["testimonies"].append({"id": str(t["id"]), "quote": str(t["quote"]).strip(), "file_id": f["id"], "locator": loc,
                                             "respondent_label": str(t.get("respondent_label") or f["respondent_label"]), "extracted_by": "ai",
                                             "review_status": "pending", "stance": t.get("stance") if t.get("stance") in ("support", "refute", "reserved") else None,
                                             "hypothesis_ids": [h for h in t.get("hypothesis_ids") or [] if h in {x["id"] for x in hyps}]})
                    kept.add(str(t["id"]))
                r["dropped"] += [d for d in out.get("dropped") or [] if isinstance(d, dict)]
                alive = {t["id"] for t in r["testimonies"]}
                r["findings"] = [x for x in r["findings"] if any(i in alive for i in x["testimony_ids"])]      # 重新擷取後，證言都不在了的結論拿掉
                for fi in out.get("findings") or []:
                    ids = [i for i in fi.get("testimony_ids") or [] if i in kept]
                    if ids and str(fi.get("statement") or "").strip():
                        r["findings"].append({"id": "F" + uuid.uuid4().hex[:6], "statement": str(fi["statement"]),
                                              "stance": fi.get("stance") if fi.get("stance") in ("support", "refute", "mixed") else "mixed", "testimony_ids": ids})
                _save(pid, r)
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"[:300]
    with LOCK:
        r = load(pid)
        r["extract_status"], r["extract_error"] = ("error" if err else "idle"), err
        return _save(pid, r)


def review(pid: str, tid: str, status: str) -> Optional[dict]:
    with LOCK:
        r = load(pid)
        t = next((t for t in r["testimonies"] if t["id"] == tid), None)
        if not t:
            return None
        t["review_status"] = status
        return _save(pid, r)
