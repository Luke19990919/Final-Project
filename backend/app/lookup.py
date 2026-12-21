"""build 前查資料（ai_lookup 元件的資料）：uiux_finalize 之後、dev_build 之前。
POC 執行時不連網，所以資料在這裡查好、存成 lookup_data，Dev B 把它放進 POC 的 data/lookup_data.json。
誠實規則（程式強制，不信模型）：沒有 url＋日期的 topic 一律 found=false 且不留內容；disclaimer、status、not_found 全由程式算。"""
from __future__ import annotations

import os
import re
from datetime import date
from typing import Optional

from shared.schemas import LOOKUP_DISCLAIMER_GENERAL, LOOKUP_DISCLAIMER_MEDICAL

MAX_SUBJECTS, MAX_TOPICS = 5, 6
MEDICAL_RE = re.compile(r"藥|副作用|交互作用|禁忌|劑量|處方|醫|病|症|疫苗|寵物|獸")


def lookup_on(s: dict) -> bool:
    """預設開；options.lookup=off（或 false/0）、或環境變數 IDEA2POC_LOOKUP=0 關掉。"""
    v = (s.get("options") or {}).get("lookup")
    if v is not None:
        return str(v).lower() not in ("off", "false", "0", "no")
    return os.environ.get("IDEA2POC_LOOKUP", "1").strip().lower() not in ("0", "false", "off", "no")


def plan_of(design: Optional[dict]) -> list[dict]:
    """整理 design_spec.lookup_plan：id 唯一、subjects 去重最多 5、topics 要有 key 最多 6。沒有可查的就丟掉那一項。"""
    out, seen = [], set()
    for i, p in enumerate((design or {}).get("lookup_plan") or [], 1):
        if not isinstance(p, dict):
            continue
        pid = str(p.get("id") or f"lk{i}")
        subs = list(dict.fromkeys(str(x).strip() for x in p.get("subjects") or [] if str(x).strip()))[:MAX_SUBJECTS]
        topics = [{"key": str(t["key"]).strip(), "label": str(t.get("label") or t["key"]).strip()}
                  for t in p.get("topics") or [] if isinstance(t, dict) and str(t.get("key") or "").strip()][:MAX_TOPICS]
        if pid in seen or not subs or not topics:
            continue
        seen.add(pid)
        out.append({"id": pid, "domain": str(p.get("domain") or ""), "subject_field": str(p.get("subject_field") or "").strip(), "subjects": subs, "topics": topics})
    return out


def has_plan(s: dict) -> bool:
    return bool(plan_of(s.get("design_spec")))


DOMAINS = ("medical", "food", "price", "spec", "place", "general")


def _medical(plan: list[dict]) -> bool:
    """有明寫 domain 就照它（只有 medical 才用醫療聲明；寵物也屬 medical）；沒寫才用 topics 的字猜。"""
    return any(p["domain"] == "medical" or (p["domain"] not in DOMAINS and MEDICAL_RE.search(" ".join([t["key"] + t["label"] for t in p["topics"]]))) for p in plan)


def _empty(plan: list[dict], status: str, note: str) -> dict:
    return {"status": status, "searched_at": None, "note": note, "searches": 0,
            "items": [{"plan_id": p["id"], "subject": x, "aliases": [], "topics": {}} for p in plan for x in p["subjects"]]}


def off_agent(s: dict) -> dict:
    s["lookup_data"] = _empty(plan_of(s.get("design_spec")), "off", "這次沒有開啟 build 前查資料")
    return s


def fake_lookup(s: dict) -> dict:
    """LLM_MOCK／沒有真 Agent：誠實說沒查到，不編資料。"""
    s["lookup_data"] = _empty(plan_of(s.get("design_spec")), "offline", "沒有網路或沒有搜尋工具，這次沒有查到資料")
    return s


def _valid_source(x) -> Optional[dict]:
    if not isinstance(x, dict):
        return None
    url, when = str(x.get("url") or "").strip(), str(x.get("retrieved_at") or "").strip()
    if not re.match(r"https?://\S+", url) or not when:
        return None
    return {"url": url, "title": str(x.get("title") or "")[:120], "retrieved_at": when[:10],
            "site": str(x.get("site") or "")[:40], "kind": str(x.get("kind") or "")[:20]}


def normalize(s: dict) -> None:
    """依計畫整理 Agent 的 lookup_data：只留計畫裡的名稱與欄位，程式重算 found／not_found／status／disclaimer。"""
    plan = plan_of(s.get("design_spec"))
    raw = s.get("lookup_data") if isinstance(s.get("lookup_data"), dict) else {}
    given = {(str(i.get("plan_id")), str(i.get("subject"))): i for i in raw.get("items") or [] if isinstance(i, dict)}
    items, not_found, any_found, all_found = [], [], False, True
    for p in plan:
        for subj in p["subjects"]:
            g = given.get((p["id"], subj)) or {}
            tops = {}
            for t in p["topics"]:
                tp = (g.get("topics") or {}).get(t["key"]) or {}
                srcs = [x for x in (_valid_source(y) for y in tp.get("sources") or []) if x]
                text = str(tp.get("text") or "").strip()
                found = bool(tp.get("found")) and bool(text) and bool(srcs)       # 沒出處＝沒查到
                tops[t["key"]] = {"found": found, "text": text if found else "", "sources": srcs if found else []}
            hit = any(t["found"] for t in tops.values())
            any_found, all_found = any_found or hit, all_found and all(t["found"] for t in tops.values())
            if not hit:
                not_found.append(subj)
            items.append({"plan_id": p["id"], "subject": subj,
                          "aliases": list(dict.fromkeys(str(a).strip() for a in g.get("aliases") or [] if str(a).strip()))[:6], "topics": tops})
    st = raw.get("status") if raw.get("status") in ("off", "offline") else ("ok" if items and all_found else "partial" if any_found else "failed")
    if st in ("off", "offline"):
        any_found = False
        items = [dict(i, topics={k: {"found": False, "text": "", "sources": []} for k in i["topics"]}) for i in items]
        not_found = list(dict.fromkeys(i["subject"] for i in items))
    s["lookup_data"] = {"status": st, "searched_at": (str(raw.get("searched_at") or "")[:10] or (date.today().isoformat() if any_found else None)),
                        "items": items, "not_found": list(dict.fromkeys(not_found)),
                        "disclaimer": LOOKUP_DISCLAIMER_MEDICAL if _medical(plan) else LOOKUP_DISCLAIMER_GENERAL,
                        "note": str(raw.get("note") or "")[:200], "searches": int(raw.get("searches") or 0)}
