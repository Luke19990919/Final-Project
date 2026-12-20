"""試用前告訴使用者：可以試用／尚未實作／以模擬方式呈現三份清單＋巡檢可用率（shared.schemas.TrialNotes）。

純函式、不呼叫模型。資料來源（缺的來源就當沒有）：
  ① usable        poc_build.features_implemented，扣掉下面 ②③ 已列出的名稱
  ② not_implemented  POC 版本目錄 poc_meta.json 的 vocabulary_gaps（kind=custom 標 custom_gap，其餘 vocabulary_gap）、
                     驗收報告 SMOKE-n 條目中 outcome 為 no_effect／error／dead_link 的
  ③ simulated     idea_brief.constraints 裡「POC 以模擬方式呈現：」開頭的行；design_spec 裡 voice_input／photo_capture／ai_result 元件
  smoke           驗收報告 SMOKE-n 條目：works／total（outcome=works 才算可用；nav_only_action 算在 total、不算可用、也不列入 ②）
SMOKE-n 條目格式（CriterionResult.note）：「<outcome>｜<控制項名稱>｜<說明>」；找不到 outcome 就依 status（pass→works、fail→no_effect）。
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Optional

from shared.schemas import FeedbackStep, LastFeedback, SmokeSummary, TrialItem, TrialNotes, UnmetCriterion

from . import bundle

SIM_PREFIX = "POC 以模擬方式呈現："
COMPONENT_SIM = {"voice_input": "語音輸入", "photo_capture": "拍照／掃描辨識", "ai_result": "AI 產生的結果"}
COMPONENT_DETAIL = {   # 與 agents/pm/simulated.py 的說明一致
    "voice_input": "在預覽畫面允許麥克風時會真的語音辨識；拒絕麥克風或沒有麥克風時，按下麥克風會填入標示「模擬」的示範內容",
    "photo_capture": "會開啟相機實際拍照，辨識結果為示範資料",
}
SMOKE_OUTCOMES = ("works", "no_effect", "error", "dead_link", "nav_only_action", "fake_page")
_OUTCOME = re.compile(r"\b(" + "|".join(SMOKE_OUTCOMES) + r")\b")
BAD_OUTCOME = {"no_effect": "按了沒有反應", "error": "操作時會出錯", "dead_link": "連結沒有對應的頁面", "fake_page": "這個功能目前只有一個換頁的空殼頁面"}


def _poc_dir(pid: str, poc: dict) -> Optional[Path]:
    m = re.search(r"/preview/[^/]+/(v\d+)/?", poc.get("preview_url") or "")
    for cand in (bundle.versions_dir() / pid / (m.group(1) if m else f"v{poc.get('version', 1)}"), Path(poc.get("source_path") or "")):
        if cand and cand.is_dir():
            return cand
    return None


def _meta_gaps(pid: str, poc: dict) -> list[dict]:
    d = _poc_dir(pid, poc)
    if not d or not (d / "poc_meta.json").is_file():
        return []
    try:
        return [g for g in (json.loads((d / "poc_meta.json").read_text("utf-8")).get("vocabulary_gaps") or []) if isinstance(g, dict)]
    except (OSError, json.JSONDecodeError):
        return []


def parse_smoke(results: list[dict]) -> list[dict]:
    out = []
    for r in results or []:
        if not str(r.get("criterion_id", "")).startswith("SMOKE-"):
            continue
        note = str(r.get("note") or "")
        m = _OUTCOME.search(note)
        outcome = m.group(1) if m else {"pass": "works", "fail": "no_effect"}.get(r.get("status"), "unknown")
        parts = [x.strip() for x in note.split("｜")]
        label = parts[1] if len(parts) >= 2 and parts[1] else (re.sub(_OUTCOME, "", note).strip(" ｜:：") or r["criterion_id"])
        detail = parts[2] if len(parts) >= 3 else ""
        out.append({"id": r["criterion_id"], "outcome": outcome, "label": label, "detail": detail})
    return out


MVP_FLAG = "前端 POC 做不到"      # pm/mvp.py 對前端做不到的選項加的標記：「［加分：前端 POC 做不到…］」


def _mechanisms(text: str) -> list[tuple[str, Optional[str]]]:
    """feature 名稱碰到 PM scope 的哪些機制 → [(機制名稱, 模擬它的元件或 None)]。scope 模組載入失敗就當沒有。"""
    try:
        from backend.agents.pm import scope
        return [(m, c) for m, c, _ in scope.mechanisms(text)]
    except Exception:
        return []


def _bigrams(t: str) -> set[str]:
    t = re.sub(r"[\s，。、！？!?,.：:；;「」『』（）()\-]", "", t or "")
    return {t[i:i + 2] for i in range(len(t) - 1)}


def similar(a: str, b: str) -> bool:
    """兩句回饋是不是同一個要求（字元二連詞的重疊係數 ≥ 0.45）；很短的句子要求相同。"""
    x, y = _bigrams(a), _bigrams(b)
    if min(len(x), len(y)) < 3:
        return bool(a) and a.strip() == (b or "").strip()
    return len(x & y) / min(len(x), len(y)) >= 0.45


def feedback_info(log: list[dict]) -> tuple[Optional[LastFeedback], list[TrialItem]]:
    """上一則回饋的處理結果＋「使用者要求但這次沒有做到」的項目（連續兩次出現的同一個要求；UIUX／開發的修正沒有真的改到東西）。"""
    if not log:
        return None, []
    last, prev = log[-1], log[:-1]
    items = [i for i in last.get("items") or [] if i.get("kind") != "new_feature"] or [
        {"quote": last.get("quote"), "maps_to": None, "summary": last.get("summary")}]
    steps = [FeedbackStep(**x) for x in last.get("steps") or []]
    uiux_unchanged = any(x.agent == "uiux" and x.changed is False for x in steps)
    dev_unchanged = any(x.agent == "dev" and x.changed is False for x in steps) and not any(x.agent == "dev" and x.changed for x in steps)
    unmet: list[TrialItem] = []
    any_repeat = False
    if last.get("kind") == "fix":
        for k, it in enumerate(items, 1):
            q = (it.get("quote") or last.get("quote") or "").strip()
            old = [(p.get("quote") or "") for e in prev for p in ([x for x in e.get("items") or [] if x.get("kind") != "new_feature"] or [{"quote": e.get("quote")}])]
            old_maps = {x.get("maps_to") for e in prev for x in e.get("items") or [] if x.get("maps_to")}
            repeated = bool(q) and (any(similar(q, o) for o in old) or (it.get("maps_to") in old_maps if it.get("maps_to") else False))
            reasons = []
            if repeated:
                reasons.append("同樣的要求連續出現在多次回饋裡，前幾次修正沒有解決")
            if uiux_unchanged and "uiux" in (it.get("targets") or last.get("targets") or []):
                reasons.append("UIUX 檢視後沒有修改設計規格")
            if dev_unchanged and "dev" in (it.get("targets") or last.get("targets") or []):
                reasons.append("開發的修正沒有套用到程式")
            any_repeat = any_repeat or repeated
            if reasons:
                short = q if len(q) <= 40 else q[:40] + "…"
                unmet.append(TrialItem(id=f"unmet-{k}", name=f"使用者要求但這次沒有做到：{short}", source="unmet_request",
                                       detail="；".join(reasons) + "。這個要求可能超出前端 POC 做得到的範圍，或需要你換個說法／直接決定要不要接受現況"))
    fb = LastFeedback(n=last.get("n", len(log)), quote=last.get("quote") or "", kind=last.get("kind") if last.get("kind") in ("fix", "new_feature") else "unknown",
                      targets=[t for t in last.get("targets") or [] if t in ("uiux", "dev")], summary=last.get("summary") or "",
                      steps=steps, deferred=[d for d in last.get("deferred") or [] if d], repeated=any_repeat)
    return fb, unmet


def unmet_criteria(brief: Optional[dict], acc: Optional[dict]) -> list[UnmetCriterion]:
    """驗收整體不是 pass 時，列出沒通過（fail）與無法判定（unknown）的需求驗收條件；不含 SMOKE-*（巡檢另列在尚未實作）。"""
    if not acc or acc.get("verdict") == "pass":
        return []
    desc = {c["id"]: c.get("description", "") for c in (brief or {}).get("acceptance_criteria", []) or []}
    out = []
    for r in acc.get("results", []) or []:
        cid = str(r.get("criterion_id", ""))
        if cid.startswith("SMOKE-") or r.get("status") not in ("fail", "unknown"):
            continue
        unk = r["status"] == "unknown"
        note = (r.get("note") or "").strip()
        out.append(UnmetCriterion(id=cid, description=desc.get(cid, ""), status=r["status"], owner=None if unk else r.get("owner"),
                                  reason=note or ("AI 無法判定這一條，需要你親自確認" if unk else "驗收沒有通過（沒有留下說明）"),
                                  evidence_screenshot=r.get("evidence_screenshot")))
    out.sort(key=lambda u: (u.status != "fail", u.id))
    return out


def build(pid: str, poc: Optional[dict], brief: Optional[dict], design: Optional[dict], acc: Optional[dict],
          mvp: Optional[list] = None, feedback_log: Optional[list] = None) -> dict:
    """回傳 TrialNotes 的 dict（已通過 schema 驗證）。"""
    not_impl: list[TrialItem] = []
    simulated: list[TrialItem] = []
    seen_gap: set[str] = set()
    for i, g in enumerate(_meta_gaps(pid, poc or {}), 1):
        name = (g.get("name") or g.get("page") or "").strip()
        if not name or name in seen_gap:
            continue
        seen_gap.add(name)
        not_impl.append(TrialItem(id=f"gap-{i}", name=name, page=g.get("page") or None,
                                  source="custom_gap" if g.get("kind") == "custom" else "vocabulary_gap",
                                  detail=g.get("description") or "這個功能目前只以文字占位，還不能操作"))
    smoke = parse_smoke((acc or {}).get("results", []))
    for s in smoke:
        if s["outcome"] in BAD_OUTCOME:
            not_impl.append(TrialItem(id=f"smoke-{s['id'].split('-', 1)[1]}", name=s["label"], source=s["outcome"],
                                      detail=s["detail"] or BAD_OUTCOME[s["outcome"]]))
    sim_names: set[str] = set()
    for line in (brief or {}).get("constraints", []) or []:
        if str(line).startswith(SIM_PREFIX):
            body = str(line)[len(SIM_PREFIX):]
            name, _, detail = body.partition("：")
            name = name.strip()
            if name and name not in sim_names:
                sim_names.add(name)
                simulated.append(TrialItem(id=f"sim-{len(simulated) + 1}", name=name, source="constraint", detail=detail.strip() or body))
    for page in (design or {}).get("pages", []) or []:
        for comp in page.get("components", []) or []:
            if isinstance(comp, dict) and comp.get("type") in COMPONENT_SIM:
                name = COMPONENT_SIM[comp["type"]]
                if name not in sim_names:
                    sim_names.add(name)
                    simulated.append(TrialItem(id=f"sim-{len(simulated) + 1}", name=name, source="component", page=page.get("name"),
                                               detail=COMPONENT_DETAIL.get(comp["type"], "以模擬方式呈現，不是真的功能")))
    flagged = {str(c.get("label") or c.get("title") or ""): c for c in (mvp or []) if isinstance(c, dict) and MVP_FLAG in str(c.get("description") or "")}
    covered_comps = {c["type"] for pg in (design or {}).get("pages", []) or [] for c in pg.get("components", []) or []
                     if isinstance(c, dict) and c.get("type") in COMPONENT_SIM}
    hidden = {i.name for i in not_impl} | sim_names
    usable_names = []
    for f in (poc or {}).get("features_implemented", []) or []:
        if f in hidden:
            continue
        mech = _mechanisms(f)
        hard = [m for m, comp in mech if comp is None]
        if f in flagged or hard:                                   # 硬體／推播／擴充功能／地圖／登入…前端做不到：誠實列為模擬
            why = hard[0] if hard else "前端 POC 做不到的機制"
            simulated.append(TrialItem(id=f"sim-{len(simulated) + 1}", name=f, source="mvp_flag" if f in flagged else "mechanism",
                                       detail=f"「{why}」需要真實的裝置或系統，前端 POC 做不到，這裡只用示範資料或畫面模擬"))
            continue
        soft = [(m, comp) for m, comp in mech if comp]               # 元件模擬的能力（AI、金流、語音、拍照）
        if soft and soft[0][1] in covered_comps:                    # 元件那一筆已經列在「模擬」裡了，不重複
            continue
        if soft:
            simulated.append(TrialItem(id=f"sim-{len(simulated) + 1}", name=f, source="mechanism",
                                       detail="結果是示範資料，不是真的" + soft[0][0]))
            continue
        usable_names.append(f)
    usable = [TrialItem(id=f"feat-{i}", name=f, source="feature") for i, f in enumerate(usable_names, 1)]
    fb, unmet = feedback_info(feedback_log or [])
    not_impl.extend(unmet)
    ctl = [s for s in smoke if s["outcome"] != "fake_page"]      # fake_page＝頁面層級問題，不是控制項，不計入 works/total（與 Dev B 的 usable/total 一致）
    summary = SmokeSummary(works=sum(1 for s in ctl if s["outcome"] == "works"), total=len(ctl)) if ctl else None
    return TrialNotes(usable=usable, not_implemented=not_impl, simulated=simulated, smoke=summary, feedback=fb, unmet_criteria=unmet_criteria(brief, acc)).model_dump(mode="json")


def for_state(s: dict) -> dict:
    return build(s["project_id"], s.get("poc_build"), s.get("idea_brief"), s.get("design_spec"), s.get("acceptance_report"),
                 s.get("selected_mvp"), s.get("feedback_log"))
