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
import logging
import re
from pathlib import Path
from typing import Optional

from shared.schemas import FeatureStatus, FeedbackStep, LastFeedback, SmokeSummary, TrialItem, TrialNotes, UnmetCriterion

from . import bundle

SIM_PREFIX = "POC 以模擬方式呈現："
COMPONENT_SIM = {"voice_input": "語音輸入", "photo_capture": "拍照／掃描辨識", "ai_result": "AI 產生的結果"}
COMPONENT_DETAIL = {   # 與 agents/pm/simulated.py 的說明一致
    "voice_input": "在預覽畫面允許麥克風時會真的語音辨識，再由 AI 聽懂這句話填進欄位（AI 用不了時改用固定規則）；這個環境沒有麥克風（或拒絕使用）時，按麥克風會用示範句子代替你說話。必填的都講到就直接記下（幾秒內可復原），少講的會提示還差什麼",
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


def meta_audit(pid: str, poc: dict) -> tuple[Optional[list[dict]], Optional[dict]]:
    """該 POC 版本目錄 poc_meta.json 的 audit_controls／audit_summary（Dev B 的 save_audit 存的）；沒有就 (None, None)。"""
    d = _poc_dir(pid, poc or {})
    if not d or not (d / "poc_meta.json").is_file():
        return None, None
    try:
        m = json.loads((d / "poc_meta.json").read_text("utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, None
    ctl = m.get("audit_controls")
    return ([c for c in ctl if isinstance(c, dict)] if isinstance(ctl, list) else None), (m.get("audit_summary") if isinstance(m.get("audit_summary"), dict) else None)


def _norm(s: str) -> str:
    return re.sub(r"[\s／/、，,。．·（）()：:「」]", "", s or "").lower()


def _page_matches(feature: str, mapped: str) -> bool:
    a, b = _norm(feature), _norm(mapped)
    return bool(a and b and (a == b or a in b or b in a))


_RANK = {"no_screen": 0, "screen_only": 1, "demo_data": 2, "works": 3}


def by_feature(features: list[str], pages: list[dict], usable_names: list[str], not_impl_names: set[str], sim_names: set[str],
               controls: Optional[list[dict]]) -> list[FeatureStatus]:
    """每個 MVP 功能一列：對應畫面（design_spec.pages[].maps_to_feature）＋狀態。同一功能多種狀況取最差。0 次 LLM。"""
    bad = ("no_effect", "error", "dead_link")
    out: list[FeatureStatus] = []
    for f in features:
        mine = [p for p in pages if isinstance(p, dict) and _page_matches(f, p.get("maps_to_feature") or "")]
        names, routes = [p.get("name") or p.get("route") or "" for p in mine], [p.get("route") or "" for p in mine]
        if not mine:
            out.append(FeatureStatus(feature=f, status="no_screen", note="沒有任何畫面對應這個功能"))
            continue
        cands = []
        if f in sim_names or any(_page_matches(f, n) for n in sim_names):
            cands.append(("demo_data", "結果是示範資料，不是真的"))
        if f in not_impl_names:
            cands.append(("screen_only", "目前只有畫面，還不能操作"))
        checked = controls is not None and any(c.get("route") in routes for c in controls)
        if controls is not None:
            mine_c = [c for c in controls if c.get("route") in routes and c.get("outcome") != "skipped"]
            broken = [c for c in mine_c if c.get("outcome") in bad]
            if broken:
                cands.append(("screen_only", "這一頁有按鈕按了沒反應或出錯：" + "、".join(str(c.get("label") or "") for c in broken[:3])))
            elif not mine_c:
                cands.append(("screen_only", "這個功能的畫面上沒有可以操作的地方"))
        if f not in usable_names and not cands:
            cands.append(("screen_only", "目前只有畫面，還不能操作"))
        if not cands:
            out.append(FeatureStatus(feature=f, pages=names, routes=routes, status="works", note="可以操作", checked=checked))
            continue
        st, note = min(cands, key=lambda c: _RANK[c[0]])
        out.append(FeatureStatus(feature=f, pages=names, routes=routes, status=st, note=note, checked=checked))
    return out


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


def _named_pages(item: dict, quote: str, pages: list[dict]) -> list[dict]:
    """回饋指定的頁面：triage 的 maps_to（route 或頁面名稱）＋原話裡出現的頁面名稱。回傳 [{label, keys}]。"""
    out, seen = [], set()
    maps = str(item.get("maps_to") or "")
    for pg in pages:
        name, route = str(pg.get("name") or ""), str(pg.get("route") or "")
        hit = (maps and maps in (name, route)) or (len(name) >= 2 and name in quote)
        if hit and (name or route) not in seen:
            seen.add(name or route)
            out.append({"label": name or route, "keys": [k for k in (name, route) if k]})
    return out


def feedback_info(log: list[dict], pages: Optional[list[dict]] = None) -> tuple[Optional[LastFeedback], list[TrialItem]]:
    """上一則回饋的處理結果＋「使用者要求但這次沒有做到」的項目（連續兩次出現的同一個要求；UIUX／開發的修正沒有真的改到東西）。"""
    if not log:
        return None, []
    last, prev = log[-1], log[:-1]
    items = [i for i in last.get("items") or [] if i.get("kind") not in ("new_feature", "new_capability")] or [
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
            # 使用者指定了某個頁面（triage 的 maps_to 或原話提到頁面名稱），UIUX 這次卻只動到別的頁面（例如只新增頁面）
            named = _named_pages(it, q, pages or [])
            changed_pages = set(last.get("changed_pages") or [])
            has_pages = "changed_pages" in last                       # 舊紀錄沒有這個欄位：不判斷
            if named and has_pages and "uiux" in (it.get("targets") or last.get("targets") or []) and not uiux_unchanged \
                    and any(x.agent == "uiux" for x in steps) and not any(n in changed_pages for p in named for n in p["keys"]):
                shown = "、".join(p["label"] for p in named)
                tail = ("這次只動到：" + "、".join(sorted(c for c in changed_pages if not c.startswith("/")))) if changed_pages else ""
                reasons.append(f"你指定的頁面「{shown}」這次沒有被修改" + (f"（{tail}）" if tail else ""))
            any_repeat = any_repeat or repeated
            if reasons:
                short = q if len(q) <= 40 else q[:40] + "…"
                unmet.append(TrialItem(id=f"unmet-{k}", name=f"使用者要求但這次沒有做到：{short}", source="unmet_request",
                                       detail="；".join(reasons) + "。這個要求可能超出前端 POC 做得到的範圍，或需要你換個說法／直接決定要不要接受現況"))
    # 使用者指定了位置（「首頁要有…」）、需要的元件卻不在指定的頁：fix／new_feature 都檢查（AI 工程師的 pm.placement）
    placed: list[str] = []
    try:
        from backend.agents.pm.placement import placement_gap
    except Exception:                                    # 還沒有這個模組（或載入失敗）：略過這項檢查，不影響其他
        placement_gap = None
    if placement_gap and pages:
        for k, it in enumerate(last.get("items") or [], 1):
            try:
                why = placement_gap(it, pages)
            except Exception:
                why = None
            if why:
                q = (it.get("quote") or last.get("quote") or "").strip()
                placed.append(q)
                short = q if len(q) <= 40 else q[:40] + "…"
                unmet[:] = [u for u in unmet if u.name != f"使用者要求但這次沒有做到：{short}"]     # 位置檢查比「頁面沒被改」更精確：同一個要求只留這一筆
                unmet.append(TrialItem(id=f"unmet-place-{k}", name=f"使用者要求但這次沒有做到：{short}", source="unmet_request", detail=why))
    for k, it in enumerate([i for i in last.get("items") or [] if i.get("kind") == "new_capability" and i.get("capability") != "web_lookup"], 1):
        q = (it.get("quote") or "").strip()                              # 這個 POC 做不到的要求：照實放在試用卡，不交給 Dev 做假的
        unmet.append(TrialItem(id=f"unmet-cap-{k}", name=f"這個 POC 做不到：{q[:40]}", source="unmet_request",
                               detail="原因：POC 執行時不能連網，只能用模擬資料，並清楚標示是模擬的；這次不會做一個假的"))
    fb = LastFeedback(n=last.get("n", len(log)), quote=last.get("quote") or "", kind=last.get("kind") if last.get("kind") in ("fix", "new_feature", "new_capability") else "unknown",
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


def lookup_items(design: Optional[dict], lk: Optional[dict]) -> tuple[list[TrialItem], list[str]]:
    """ai_lookup 元件：查到的歸「真實資料（build 時查的，有出處）」；一筆都沒查到歸「尚未實作」；查不到的名稱逐一列出。"""
    comps = [(pg.get("name"), c) for pg in (design or {}).get("pages", []) or [] for c in pg.get("components", []) or []
             if isinstance(c, dict) and c.get("type") == "ai_lookup"]
    if not comps:
        return [], []
    lk = lk or {}
    found = [i for i in lk.get("items") or [] if any((t or {}).get("found") for t in (i.get("topics") or {}).values())]
    missing = list(lk.get("not_found") or [])
    if lk.get("status") in (None, "off", "offline", "failed") or not found:
        default = {"off": "這次沒有開啟 build 前查資料", "offline": "沒有網路或沒有搜尋工具", "failed": "搜尋失敗或查無結果"}.get(lk.get("status"), "沒有查資料")
        why = (lk.get("note") or "").strip() or default
        return [TrialItem(id="lookup-1", name="AI 查詢", source="lookup_empty", page=comps[0][0],
                          detail=f"AI 查詢：這次沒有查到資料（原因：{why}）；示範版會照實顯示「示範版沒有查到資料」")], missing
    day = lk.get("searched_at") or ""
    return [TrialItem(id="lookup-1", name="AI 查資料填入", source="lookup", page=comps[0][0],
                      detail=f"建置時從網路查的真實資料（有出處{('，查詢日期 ' + day) if day else ''}），不是模擬；共 {len(found)} 項有查到")], missing


log = logging.getLogger(__name__)


def auto_fixed(design: Optional[dict]) -> list[dict]:
    """design_spec.warnings → 試用卡「設計時自動修補」：只列 plain 非空的（去重）；內部檢查錯誤（kind=internal 或舊字串的「（內部檢查）」）不給使用者看，只記 log。"""
    out: list[dict] = []
    for w in (design or {}).get("warnings") or []:
        if isinstance(w, str):
            w = {"plain": "", "detail": w, "kind": "internal" if w.lstrip().startswith("（內部檢查）") else ""}
        if not isinstance(w, dict):
            continue
        if w.get("kind") == "internal" or not str(w.get("plain") or "").strip():
            if w.get("kind") == "internal":
                log.info("design_spec 內部檢查：%s", w.get("detail"))
            continue
        item = {"text": w["plain"].strip(), "kind": w.get("kind") if w.get("kind") in ("fixed", "unresolved", "invariant") else "fixed"}
        if item not in out:
            out.append(item)
    return out


def build(pid: str, poc: Optional[dict], brief: Optional[dict], design: Optional[dict], acc: Optional[dict],
          mvp: Optional[list] = None, feedback_log: Optional[list] = None, lookup_data: Optional[dict] = None) -> dict:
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
    # 元件帶 "added_by":"system"＝#2 的本地補救補上的（模型沒有產出）：誠實列為模擬，說法固定，卡片與 README 同一份資料
    for page in (design or {}).get("pages", []) or []:
        for comp in page.get("components", []) or []:
            if isinstance(comp, dict) and comp.get("added_by") == "system":
                label = "AI 對話元件" if comp.get("type") == "ai_result" else f"{COMPONENT_SIM.get(comp.get('type'), comp.get('type') or '元件')}元件"
                name = f"{label}（由系統補上）"
                if name in sim_names:
                    continue
                sim_names.add(name)
                simulated.append(TrialItem(id=f"sim-{len(simulated) + 1}", name=name, source="component", page=page.get("name"),
                                           detail=f"這個{' ' if label[0].isascii() else ''}{label}由系統補上（模型沒有產出）"))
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
    fb, unmet = feedback_info(feedback_log or [], (design or {}).get("pages") or [])
    gap_quotes = [i.name.split("：", 1)[-1].rstrip("…") for i in unmet if i.id.startswith("unmet-place")]
    usable_names = [f for f in usable_names if not any(similar(f, q) for q in gap_quotes)]     # 這個要求沒做到，就不能同時列成「可以試用」
    usable = [TrialItem(id=f"feat-{i}", name=f, source="feature") for i, f in enumerate(usable_names, 1)]
    not_impl.extend(unmet)
    ctl = [s for s in smoke if s["outcome"] != "fake_page"]      # fake_page＝頁面層級問題，不是控制項，不計入 works/total（與 Dev B 的 usable/total 一致）
    summary = SmokeSummary(works=sum(1 for s in ctl if s["outcome"] == "works"), total=len(ctl)) if ctl else None
    feats = [m.get("title") or m.get("label") or "" for m in (mvp or []) if isinstance(m, dict) and not m.get("user_note")] or list((brief or {}).get("must_have") or [])
    controls, _ = meta_audit(pid, poc or {})
    feat_rows = by_feature([f for f in feats if f], (design or {}).get("pages") or [], [u.name for u in usable],
                           {i.name for i in not_impl}, {i.name for i in simulated}, controls)
    looked_up, lk_missing = lookup_items(design, lookup_data)
    for it in looked_up:
        if it.source == "lookup_empty":
            not_impl.append(it)
    looked_up = [i for i in looked_up if i.source == "lookup"]
    return TrialNotes(usable=usable, not_implemented=not_impl, simulated=simulated, smoke=summary,
                      looked_up=looked_up, lookup_not_found=lk_missing, lookup_disclaimer=(lookup_data or {}).get("disclaimer") if looked_up or lk_missing else None, feedback=fb,
                      unmet_criteria=unmet_criteria(brief, acc), by_feature=feat_rows, auto_fixed=auto_fixed(design)).model_dump(mode="json")


def for_state(s: dict) -> dict:
    return build(s["project_id"], s.get("poc_build"), s.get("idea_brief"), s.get("design_spec"), s.get("acceptance_report"),
                 s.get("selected_mvp"), s.get("feedback_log"), s.get("lookup_data"))
