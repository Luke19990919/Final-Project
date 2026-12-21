"""給人看的「完整成果包」ZIP（GET /api/projects/{pid}/deliverable.zip）。

和 bundle.py 的 .i2p.zip（匯入用的專案包）不同：這份是交付給使用者的檔案，白話 markdown＋可直接開的 POC。
內容（外層有一個資料夾，解壓不會散一地）：
  README.md、需求書.md、研究報告.md、驗收報告.md、設計規格.json、poc/（最新版原始碼＋dist）、screenshots/（最新一輪驗收截圖）
絕不包含：.env／金鑰／資料庫檔／llm_usage／流程快照。打包後再掃描疑似金鑰（沿用 bundle.scan_secrets）。
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import bundle, db, files, trial_notes


class DeliverableError(ValueError):
    pass


EXCLUDE_NAMES = {"poc_meta.json", ".DS_Store"}
EXCLUDE_SUFFIX = {".db", ".sqlite", ".sqlite3", ".pem", ".key", ".log"}
STATUS_ICON = {"pass": "✅ 通過", "fail": "❌ 未通過", "unknown": "❔ 無法判定"}
VERDICT_TEXT = {"pass": "通過", "fail": "未通過", "unknown": "部分項目無法自動判定"}
PRIORITY = {"must": "必要", "should": "建議", "could": "可選"}


def _poc_dir_name(poc: dict) -> str:
    m = re.search(r"/preview/[^/]+/(v\d+)/?", poc.get("preview_url") or "")
    return m.group(1) if m else f"v{poc.get('version', 1)}"


def _bullets(items: list[str], empty: str = "（無）") -> str:
    return "\n".join(f"- {x}" for x in items) if items else empty


# ---------------------------------------------------------------- markdown
def brief_md(b: dict) -> str:
    ac = "\n".join(f"| {a['id']} | {'功能' if a['type'] == 'functional' else '外觀'} | {a['description']} |"
                   for a in b.get("acceptance_criteria", []))
    return (f"# 需求書：{b['title']}\n\n> {b['one_liner']}\n\n"
            f"## 目標使用者\n{_bullets(b.get('target_users', []))}\n\n## 要解決的痛點\n{_bullets(b.get('pain_points', []))}\n\n"
            f"## 必要功能（Must have）\n{_bullets(b.get('must_have', []))}\n\n## 加分功能（Nice to have）\n{_bullets(b.get('nice_to_have', []))}\n\n"
            f"## 限制\n{_bullets(b.get('constraints', []))}\n\n"
            f"## 驗收條件\n\n| 編號 | 類型 | 內容 |\n|---|---|---|\n{ac or '| - | - | （無） |'}\n\n"
            f"## 待釐清的問題\n{_bullets(b.get('open_questions', []))}\n")


def research_md(r: dict) -> str:
    out = ["# 研究報告\n", f"關鍵字：{'、'.join(r.get('keywords', [])) or '（無）'}\n", "## 使用者痛點\n"]
    for p in r.get("pain_points", []):
        out.append(f"### {p['summary']}（出現 {p.get('frequency', 1)} 次）")
        for e in p.get("evidence", []):
            src = f"[{e['source_type']}]({e['url']})" if e.get("url") else f"{e['source_type']}（無連結）"
            out.append(f"- 「{e['quote']}」— {src}")
        out.append("")
    out.append("## 競品分析\n")
    for c in r.get("competitors", []):
        tag = "　⚠ AI 推測，無來源" if c.get("ai_inferred") else ""
        out.append(f"### {c['name']}{tag}")
        if c.get("url"):
            out.append(f"網址：{c['url']}")
        if c.get("pricing"):
            out.append(f"定價：{c['pricing']}")
        for label, key in (("功能", "features"), ("優勢", "strengths"), ("弱點", "weaknesses"), ("使用者抱怨", "user_complaints"), ("來源", "sources")):
            if c.get(key):
                out.append(f"\n**{label}**\n{_bullets(c[key])}")
        out.append("")
    out += ["## 市場機會\n", _bullets(r.get("opportunities", [])), "\n## MVP 功能建議\n"]
    for m in r.get("mvp_suggestions", []):
        out.append(f"- **{m['title']}**（{PRIORITY.get(m.get('priority'), m.get('priority'))}）：{m.get('rationale', '')}")
    return "\n".join(out) + "\n"


def verdict_note(a: dict) -> str:
    """整體結論的白話說明：需求驗收條件幾條通過、功能巡檢幾項有問題（避免「無法判定」與「全部通過」看起來矛盾）。"""
    ac = [r for r in a.get("results", []) if not str(r.get("criterion_id", "")).startswith("SMOKE-")]
    sm = [r for r in a.get("results", []) if str(r.get("criterion_id", "")).startswith("SMOKE-")]
    bad = sum(r["status"] != "pass" for r in sm)
    t = f"需求驗收條件 {sum(r['status'] == 'pass' for r in ac)}/{len(ac)} 條通過"
    if sm:
        t += f"；功能巡檢 {len(sm)} 項中 {bad} 項有問題" if bad else f"；功能巡檢 {len(sm)} 項都正常"
    return t + "。整體結論同時看這兩部分，所以條件全過但巡檢有問題時，結論不會是「通過」。"


def acceptance_md(a: dict, brief: Optional[dict], shots: dict[str, str]) -> str:
    desc = {c["id"]: c["description"] for c in (brief or {}).get("acceptance_criteria", [])}
    rows, imgs, smoke_rows = [], [], []
    for r in a.get("results", []):
        if str(r.get("criterion_id", "")).startswith("SMOKE-"):    # 功能巡檢條目另列一節，不混在驗收條件裡
            ps = trial_notes.parse_smoke([r])[0]
            smoke_rows.append(f"| {ps['label']} | {STATUS_ICON.get(r['status'], r['status'])} | {ps['outcome']} | {ps['detail']} |")
            continue
        shot = shots.get(r.get("evidence_screenshot") or "")
        link = f"[截圖](screenshots/{shot})" if shot else ("（截圖遺失）" if r.get("evidence_screenshot") else "—")
        owner = {"uiux": "介面", "dev": "功能"}.get(r.get("owner") or "", "")
        rows.append(f"| {r['criterion_id']} | {desc.get(r['criterion_id'], '')} | {STATUS_ICON.get(r['status'], r['status'])} "
                    f"{('（' + owner + '問題）') if owner and r['status'] == 'fail' else ''} | {r.get('note', '') or ''} | {link} |")
        if shot:
            imgs.append(f"### {r['criterion_id']}\n\n![{r['criterion_id']}](screenshots/{shot})\n")
    return (f"# 驗收報告\n\nPOC 版本：v{a['poc_version']}　第 {a['round']} 輪　結論：**{VERDICT_TEXT.get(a['verdict'], a['verdict'])}**\n\n{verdict_note(a)}\n\n"
            "> 由 AI 依驗收條件自動判定；「無法判定」代表需要人工確認。\n\n"
            "| 編號 | 驗收條件 | 結果 | 備註 | 證據 |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n\n## 截圖\n\n" + ("\n".join(imgs) or "（無截圖）\n")
            + (("\n## 功能巡檢\n\n自動逐一操作畫面上的控制項的結果（不是需求書的驗收條件）。\n\n| 控制項 | 結果 | 狀況 | 說明 |\n|---|---|---|---|\n" + "\n".join(smoke_rows) + "\n") if smoke_rows else ""))


def notes_md(n: dict) -> str:
    """「試用前請知道」：可以試用／尚未實作／以模擬方式呈現三份清單與巡檢可用率。"""
    def block(title: str, items: list[dict], empty: str) -> str:
        if not items:
            return f"**{title}**\n\n{empty}\n"
        return f"**{title}**\n\n" + "\n".join(f"- {i['name']}" + (f"（{i['page']}）" if i.get("page") else "") + (f"：{i['detail']}" if i.get("detail") else "") for i in items) + "\n"
    sm = n.get("smoke")
    rate = f"功能巡檢：自動逐一操作畫面上的控制項，{sm['works']}/{sm['total']} 項可正常使用。\n\n" if sm and sm.get("total") else ""
    um = n.get("unmet_criteria") or []
    unmet = ""
    if um:
        lines = [f"- **{u['id']}**（{'無法判定' if u['status'] == 'unknown' else '未通過'}"
                 + (f"・{ {'uiux': '介面', 'dev': '功能'}.get(u.get('owner'), '') }問題" if u.get("owner") else "") + f"）{u.get('description', '')}\n  原因：{u.get('reason', '')}" for u in um]
        unmet = "**還沒通過的驗收條件（請特別留意）**\n\n" + "\n".join(lines) + "\n\n"
    return ("## 試用前請知道\n\n" + unmet + rate
            + block("可以試用的功能", n["usable"], "（沒有列出）") + "\n"
            + block("尚未實作的功能", n["not_implemented"], "沒有已知尚未實作的功能。") + "\n"
            + block("以模擬方式呈現的功能（不是真的功能）", n["simulated"], "沒有。") + "\n"
            + lookup_block(n))


def lookup_block(n: dict) -> str:
    if not n.get("looked_up") and not n.get("lookup_not_found"):
        return ""
    lines = [f"- **{i['name']}**：{i.get('detail', '')}" for i in n.get("looked_up") or []]
    if n.get("lookup_not_found"):
        lines.append("- 建置時查不到的名稱（執行時會顯示「示範版沒有查到資料」）：" + "、".join(n["lookup_not_found"]))
    if n.get("lookup_disclaimer"):
        lines.append(f"- {n['lookup_disclaimer']}")
    return "\n**真實資料（建置時從網路查的，有出處；不是模擬）**\n\n" + "\n".join(lines) + "\n"


def readme_md(p: dict, poc: dict, vdir: str, has_dist: bool, acc: Optional[dict], brief: Optional[dict], notes: Optional[dict] = None) -> str:
    verdict = (f"v{acc['poc_version']} 第 {acc['round']} 輪驗收：{VERDICT_TEXT.get(acc['verdict'], acc['verdict'])}"
               f"（{sum(r['status'] == 'pass' for r in acc['results'] if not r['criterion_id'].startswith('SMOKE-'))}/{sum(not r['criterion_id'].startswith('SMOKE-') for r in acc['results'])} 項驗收條件通過）。{verdict_note(acc)}") if acc else "尚無驗收報告"
    title = (brief or {}).get("title") or p.get("title") or p["id"]
    dist = ("## 怎麼打開 POC\n\nPOC 是一個純前端的可點擊原型（假資料，沒有後端、沒有登入）。\n\n"
            "1. 打開終端機，進到解壓出來的資料夾：\n   ```\n   cd poc/dist\n   python3 -m http.server 8080\n   ```\n"
            "2. 瀏覽器開 http://127.0.0.1:8080\n\n"
            "> 不要直接雙擊 `index.html`：瀏覽器會因為安全限制擋掉用 file:// 開啟的模組化網頁，畫面會是空白。\n"
            "> 沒有 Python 的話，也可以用 `npx serve poc/dist`。\n\n"
            "### 朗讀／語音（如果這個 POC 有「念出來」的功能）\n\n"
            "- 預先錄好的句子（建置時就知道的文字）已經存成音檔放在 `poc/dist` 裡，**離線也能唸**（國語、台語都可以）。\n"
            "- 執行時才產生的句子（例如 AI 回答、「已幫你設定早上八點吃降血壓藥」）需要原本的預覽伺服器提供的語音端點（`POST /_tts`）。**這份離線包沒有這個端點**：國語會退回瀏覽器內建朗讀（要看瀏覽器支援），台語這類句子**不會唸**，畫面會標示「台語語音尚未支援」。\n"
            "- 例如 AI 對話首頁的確認句是依你輸入的內容組成的，沒辦法事先錄好，所以在這份離線包裡**不會出聲**（文字照常顯示）。\n\n"
            "想改程式碼：`cd poc && npm install && npx vite`（開發模式）；`npx vite build` 重新產生 dist。\n"
            ) if has_dist else ("## 怎麼打開 POC\n\n這份成果包沒有已建置的 dist，請在 `poc/` 裡執行：`npm install && npx vite`。\n")
    limits = _bullets(poc.get("known_limitations", []), "（無）")
    return (f"# {title}\n\n這是「Idea → POC」多 Agent 工具為你的點子產出的完整成果包。\n\n"
            f"- 專案：{p['id']}\n- POC 版本：v{poc.get('version', '?')}（目錄 `poc/`，來源 {vdir}）\n- 驗收：{verdict}\n"
            f"- 打包時間：{datetime.now().strftime('%Y-%m-%d %H:%M')}\n\n{notes_md(notes) + chr(10) if notes else ''}{dist}\n"
            "## 檔案說明\n\n| 檔案 | 內容 |\n|---|---|\n| 需求書.md | 你確認過的需求與驗收條件 |\n"
            "| 研究報告.md | 痛點、競品、市場機會與 MVP 建議（含來源；標「AI 推測」的沒有來源） |\n"
            "| 驗收報告.md | 最新一輪的自動驗收結果與截圖連結 |\n| 設計規格.json | 介面設計規格（頁面、元件、風格） |\n"
            "| poc/ | POC 原始碼（不含 node_modules）與可直接開的 dist/ |\n| screenshots/ | 最新一輪驗收截圖 |\n\n"
            f"## 已知限制\n\n{limits}\n\n## 注意\n\n內容由 AI 產生，研究與驗收結果請人工複核後再作決策。\n")


# ---------------------------------------------------------------- 打包
def build(pid: str) -> tuple[bytes, str]:
    """回傳 (zip bytes, 建議檔名，純 ASCII)。沒有 POC → DeliverableError。"""
    bundle.safe_id(pid)
    p = db.get_project(pid)
    if not p:
        raise DeliverableError("project not found")
    poc = db.get_artifact(pid, "poc_build")
    if not poc:
        raise DeliverableError("這個專案還沒有 POC 可以下載")
    vname = _poc_dir_name(poc)
    vdir = bundle.versions_dir() / pid / vname
    if not vdir.is_dir():
        raise DeliverableError(f"找不到 POC 檔案（{vname}）；可能已被清除")
    brief, report = db.get_artifact(pid, "idea_brief"), db.get_artifact(pid, "research_report")
    design, acc = db.get_artifact(pid, "design_spec"), db.get_artifact(pid, "acceptance_report")

    members: dict[str, bytes] = {}
    for f in bundle._walk(vdir):                      # 不含 node_modules／.git、不跟隨 symlink
        rel = f.relative_to(vdir).as_posix()
        if f.name in EXCLUDE_NAMES or f.name.startswith(".env") or f.suffix.lower() in EXCLUDE_SUFFIX:
            continue
        members[f"poc/{rel}"] = f.read_bytes()
    has_dist = any(m.startswith("poc/dist/") for m in members)

    shots: dict[str, str] = {}                        # evidence_screenshot（原值）→ screenshots/ 底下的檔名
    if acc:
        prefix = f"/api/projects/{pid}/evidence/"
        used: set[str] = set()
        by_hash: dict[str, str] = {}
        for r in acc.get("results", []):
            ev = r.get("evidence_screenshot")
            if not ev or ev in shots:
                continue
            rel = ev[len(prefix):] if ev.startswith(prefix) else None
            src = files.resolve(pid, rel) if rel else (Path(ev) if Path(ev).is_absolute() and Path(ev).is_file() else None)
            if not src:
                continue
            data = src.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest in by_hash:                          # 內容完全相同的截圖只放一份（連結仍各自指到它）
                shots[ev] = by_hash[digest]
                continue
            base = f"{r.get('criterion_id') or 'AC'}_{src.name}"   # 檔名帶驗收編號，一看就知道是哪一條
            name, n = base, 2
            while name in used:
                name, n = f"{Path(base).stem}_{n}{Path(base).suffix}", n + 1
            used.add(name)
            by_hash[digest] = shots[ev] = name
            members[f"screenshots/{name}"] = data

    notes = trial_notes.build(pid, poc, brief, design, acc, lookup_data=db.get_artifact(pid, "lookup_data"))
    members["README.md"] = readme_md(p, poc, vname, has_dist, acc, brief, notes).encode()
    if brief:
        members["需求書.md"] = brief_md(brief).encode()
    if report:
        members["研究報告.md"] = research_md(report).encode()
    if acc:
        members["驗收報告.md"] = acceptance_md(acc, brief, shots).encode()
    if design:
        members["設計規格.json"] = json.dumps(design, ensure_ascii=False, indent=2).encode()

    if sum(len(v) for v in members.values()) > bundle.MAX_UNPACKED_BYTES:
        raise DeliverableError("成果包超過大小上限")
    hits = bundle.scan_secrets(members)
    if hits:
        raise DeliverableError("成果包含疑似金鑰，已拒絕產生：" + "；".join(h.split(":")[0] for h in hits[:5]))

    top = f"idea2poc_{pid}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name in ("README.md", "需求書.md", "研究報告.md", "驗收報告.md", "設計規格.json"):
            if name in members:
                z.writestr(f"{top}/{name}", members.pop(name))
        for name in sorted(members):
            z.writestr(f"{top}/{name}", members[name])    # 非 ASCII 檔名 zipfile 會自動設 UTF-8 旗標（bit 11）
    return buf.getvalue(), f"idea2poc_{pid}_poc-{vname}.zip"
