"""#1 Research Agent: keyword expansion → search / crawl → pain-point dedupe and clustering → competitor table → MVP suggestions.

Interface: run(state) -> state
  reads:  state["idea_brief"] (IdeaBrief dict), state["project_id"]
  writes: state["research_report"] (ResearchReport dict)
          state["research"] = {"log": [...], "stats": {...}}  progress and statistics (for the front end / debugging)

Evidence rules: every pain-point quote is copied verbatim from the original text and checked programmatically
(the model cannot make it up). URL and quote both come from the collected data, not the model.
Pain points with no data source are marked source_type=AI推測, url=None.

Environment variables: RESEARCH_OFFLINE=1 (or LLM_MOCK=1) uses built-in fixture data with no network access.
"""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from pydantic import BaseModel, Field

from shared.schemas import Competitor, Evidence, IdeaBrief, MvpSuggestion, PainPoint, ResearchReport

from ..common import complete_json, is_mock, progress_handler
from . import mock, prompts
from .sources import appstore, ptt, websearch
from .sources.base import Document, norm

AGENT = "research"
EXTRACT_BATCH = 5
SEG_MAX = 90           # segment length cap (chars); a quote is 1–3 consecutive segments
_SEG_SPLIT = __import__("re").compile(r"(?<=[。！？!?；;])|\n+")


def segments(text: str) -> list[str]:
    """Split source text into numbered segments by sentence; merge fragments that are too short, cut ones that are too long. Segments are verbatim substrings of the source."""
    out: list[str] = []
    for part in _SEG_SPLIT.split(text):
        part = (part or "").strip()
        while len(part) > SEG_MAX:
            out.append(part[:SEG_MAX])
            part = part[SEG_MAX:]
        if not part:
            continue
        if out and len(out[-1]) < 12 and len(out[-1]) + len(part) <= SEG_MAX and (out[-1] + part) in text:
            out[-1] += part
        else:
            out.append(part)
    return out


def _resolve_seg(ref: str, segs: dict[int, list[str]]) -> tuple[int, str] | None:
    """"3.12" or "3.12-3.14" → (doc index, verbatim quote). Out of range / not contiguous / more than 3 segments → None."""
    try:
        a, _, b = str(ref).strip().partition("-")
        d1, s1 = (int(x) for x in a.split("."))
        d2, s2 = (int(x) for x in b.split(".")) if b else (d1, s1)
    except ValueError:
        return None
    if d1 != d2 or d1 not in segs or not (0 <= s1 <= s2 < len(segs[d1])) or s2 - s1 > 2:
        return None
    return d1, "".join(segs[d1][s1:s2 + 1])
MAX_EVIDENCE_PER_PAIN = 3


class _CompetitorDraft(BaseModel):
    name: str
    url: str | None = None
    features: list[str] = []
    pricing: str = ""
    strengths: list[str] = []
    weaknesses: list[str] = []
    user_complaints: list[str] = []


class _CompetitorOut(BaseModel):  # fewer than 3 fails validation → complete_json sends the error back to the model and retries
    competitors: list[_CompetitorDraft] = Field(min_length=3)


class _MvpDraft(BaseModel):
    title: str = Field(min_length=1)
    rationale: str = ""
    priority: str = "should"
    pain_refs: list[Any] = []          # "pain-N" (N = 1-based order of pain_points); checked against the real list in synthesize


class _SynthOut(BaseModel):
    opportunities: list[str] = []
    mvp_suggestions: list[_MvpDraft] = Field(min_length=1)


def _offline() -> bool:
    return is_mock() or os.getenv("RESEARCH_OFFLINE", "") in {"1", "true"}


class _Ctx:
    def __init__(self, state: dict, on_progress: Callable[[str], None] | None):
        self.state = state
        self.rs = state.setdefault("research", {"log": [], "stats": {}})
        self.on_progress = on_progress
        self.t0 = time.perf_counter()

    def log(self, msg: str) -> None:
        line = f"[{time.perf_counter() - self.t0:5.1f}s] {msg}"
        self.rs["log"].append(line)
        if self.on_progress:
            try:
                self.on_progress(msg)  # front end shows it directly; no timestamp
            except Exception:
                pass


def _product(brief: IdeaBrief) -> str:
    return f"{brief.title}：{brief.one_liner}（客群：{'、'.join(brief.target_users)}）"


# ------------------------------------------------------------------ 1. keyword expansion
def expand_keywords(brief: IdeaBrief, ctx: _Ctx) -> dict:
    out = complete_json(
        [{"role": "system", "content": prompts.EXPAND_SYSTEM},
         {"role": "user", "content": brief.model_dump_json(include={"title", "one_liner", "target_users", "pain_points", "must_have"})}],
        tier="cheap", agent=AGENT, state=ctx.state, max_tokens=1200, mock_response=mock.EXPAND)
    caps = {"keywords": 6, "pain_queries": 8, "ptt_boards": 4, "ptt_queries": 5, "app_terms": 4, "competitor_queries": 5}
    return {k: [str(x) for x in (out.get(k) or [])][:n] for k, n in caps.items()}


# ------------------------------------------------------------------ 2. collect
def collect(plan: dict, ctx: _Ctx) -> tuple[list[Document], list[dict], list[Document]]:
    """Return (pain_docs, apps, competitor_docs)."""
    if _offline():
        ctx.log("離線模式：使用內建示範資料")
        return mock.pain_docs(), mock.APPS, mock.competitor_docs()

    ctx.log("開始蒐集資料：PTT、Dcard／網路、App Store、競品搜尋")
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {
            "PTT": ex.submit(ptt.collect, plan["ptt_boards"] or ["Textbook"], plan["ptt_queries"], 5, 15),
            "Dcard／網路": ex.submit(websearch.collect, plan["pain_queries"], 5, 20, True),
            "競品搜尋": ex.submit(websearch.collect, plan["competitor_queries"], 5, 12, False),
            "App Store": ex.submit(lambda: [a for t in plan["app_terms"] for a in (_safe(appstore.search_apps, t, "tw", 5) or [])]),
        }
        name_of = {f: n for n, f in futs.items()}
        done = 0
        for f in as_completed(list(futs.values())):
            done += 1
            ctx.log(f"蒐集資料 {done}/{len(futs)}：{name_of[f]} 完成（{len(_safe_result(f) or [])} 筆）")
        ptt_docs, web_docs, comp_docs, apps = (_safe_result(futs[k]) for k in ("PTT", "Dcard／網路", "競品搜尋", "App Store"))

    uniq_apps: dict[Any, dict] = {}
    for a in apps or []:
        uniq_apps.setdefault(a["id"], a)
    apps = sorted(uniq_apps.values(), key=lambda a: -(a.get("rating_count") or 0))[:6]
    ctx.log(f"抓取 {len(apps)} 個 App 的評論")
    with ThreadPoolExecutor(max_workers=4) as ex:
        review_docs = [d for d in ex.map(lambda a: _safe(appstore.fetch_reviews, a), apps) if d]

    pain_docs = _dedupe_docs((ptt_docs or []) + (web_docs or []) + review_docs)
    ctx.log(f"蒐集完成：PTT {len(ptt_docs or [])} 篇、網路／Dcard {len(web_docs or [])} 篇、"
            f"App 評論 {len(review_docs)} 份、候選 App {len(apps)} 個、競品搜尋 {len(comp_docs or [])} 筆")
    return pain_docs, apps, comp_docs or []


def _safe(fn, *a):
    try:
        return fn(*a)
    except Exception:
        return None


def _safe_result(f):
    try:
        return f.result()
    except Exception:
        return []


def _dedupe_docs(docs: list[Document]) -> list[Document]:
    seen, out = set(), []
    for d in docs:
        if d.url not in seen:
            seen.add(d.url)
            out.append(d)
    return out


# ------------------------------------------------------------------ 3. extract complaints (verbatim quote check)
def extract_complaints(docs: list[Document], brief: IdeaBrief, ctx: _Ctx) -> list[dict]:
    sys = prompts.EXTRACT_SYSTEM.format(product=_product(brief))
    batches = [list(enumerate(docs))[i:i + EXTRACT_BATCH] for i in range(0, len(docs), EXTRACT_BATCH)]

    segs = {i: segments(d.text[:3000]) for i, d in enumerate(docs)}

    def one(batch: list[tuple[int, Document]]) -> list[dict]:
        body = "\n\n".join(f"### 資料 {i}（{d.platform}）{d.title}\n" + "\n".join(f"[{i}.{j}] {t}" for j, t in enumerate(segs[i]))
                           for i, d in batch)
        try:
            out = complete_json([{"role": "system", "content": sys}, {"role": "user", "content": body}],
                                tier="cheap", agent=AGENT, state=ctx.state, max_tokens=2500,
                                mock_response=mock.extract_for([i for i, _ in batch]))
            return out.get("items", [])
        except Exception as e:
            ctx.log(f"有一批資料分析失敗，已略過：{str(e)[:80]}")
            return []

    ctx.log(f"分析原始資料、抽出抱怨（共 {len(batches)} 批）")
    raw = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for k, items in enumerate(ex.map(one, batches), 1):
            raw += items
            ctx.log(f"分析原始資料 {k}/{len(batches)}")

    kept, dropped = [], 0
    for x in raw:
        if x.get("seg") is not None:          # segment-number form: the quote is the source segment itself (verbatim by construction)
            hit = _resolve_seg(x["seg"], segs)
            if hit is None:
                dropped += 1
                continue
            d, q = docs[hit[0]], hit[1].strip()
            if len(norm(q)) < 6:
                dropped += 1
                continue
            kept.append({"n": len(kept) + 1, "complaint": str(x.get("complaint", "")).strip(), "quote": q[:200],
                         "url": d.url, "source_type": d.source_type, "platform": d.platform})
            continue
        try:                                   # old form (doc + quote): still accepted, verified verbatim
            d = docs[int(x["doc"])]
        except (KeyError, ValueError, IndexError, TypeError):
            dropped += 1
            continue
        q = str(x.get("quote", "")).strip()
        if len(norm(q)) < 6 or norm(q) not in norm(d.text):
            dropped += 1
            continue
        kept.append({"n": len(kept) + 1, "complaint": str(x.get("complaint", "")).strip(), "quote": q,
                     "url": d.url, "source_type": d.source_type, "platform": d.platform})
    ctx.rs["stats"].update({"complaints_raw": len(raw), "complaints_verified": len(kept), "complaints_dropped_unverified": dropped})
    ctx.log(f"抽出抱怨 {len(raw)} 筆，原文比對通過 {len(kept)} 筆，丟棄找不到原文的 {dropped} 筆")
    return kept


# ------------------------------------------------------------------ 4. dedupe / cluster
def cluster(complaints: list[dict], brief: IdeaBrief, ctx: _Ctx) -> list[PainPoint]:
    listing = "\n".join(f"{c['n']}. {c['complaint']}（{c['platform']}）" for c in complaints) or "（沒有蒐集到資料）"
    user = f"需求摘要中使用者自述的痛點：{json.dumps(brief.pain_points, ensure_ascii=False)}\n\n蒐集到的抱怨：\n{listing}"
    out = complete_json([{"role": "system", "content": prompts.CLUSTER_SYSTEM.format(product=_product(brief))},
                         {"role": "user", "content": user}],
                        tier="default", agent=AGENT, state=ctx.state, max_tokens=3000, mock_response=mock.CLUSTER)
    by_n = {c["n"]: c for c in complaints}
    used: set[int] = set()
    pains: list[PainPoint] = []
    for cl in out.get("clusters", []):
        members = [by_n[m] for m in cl.get("members", []) if isinstance(m, int) and m in by_n and m not in used]
        if not members:
            continue
        used.update(m["n"] for m in members)
        # one piece of evidence per source; frequency = number of distinct sources
        per_url: dict[str, dict] = {}
        for m in members:
            per_url.setdefault(m["url"], m)
        ev = [Evidence(url=m["url"], quote=m["quote"], source_type=m["source_type"])
              for m in sorted(per_url.values(), key=lambda m: m["source_type"] != "爬蟲")[:MAX_EVIDENCE_PER_PAIN]]
        pains.append(PainPoint(summary=str(cl.get("summary", "")).strip(), frequency=len(per_url), evidence=ev))
    pains.sort(key=lambda p: -p.frequency)
    for ai in (out.get("ai_inferred") or [])[:3]:
        pains.append(PainPoint(summary=str(ai.get("summary", "")).strip(), frequency=0,
                               evidence=[Evidence(url=None, quote=f"AI 推測：{ai.get('reason', '')}", source_type="AI推測")]))
    if not pains:  # no data at all: fall back to the user's own pain points, marked AI inferred (contract: pain_points must not be empty)
        pains = [PainPoint(summary=x, frequency=0, evidence=[Evidence(url=None, quote=f"AI 推測：來自使用者自述，未找到外部資料佐證", source_type="AI推測")])
                 for x in brief.pain_points] or [PainPoint(summary=brief.one_liner, frequency=0,
                                                           evidence=[Evidence(url=None, quote="AI 推測：未找到外部資料", source_type="AI推測")])]
    ctx.log(f"痛點分群完成：{len(pains)} 個（有來源 {sum(p.frequency > 0 for p in pains)}、AI 推測 {sum(p.frequency == 0 for p in pains)}）")
    return pains


# ------------------------------------------------------------------ 5. competitors
def competitors(apps: list[dict], comp_docs: list[Document], complaints: list[dict], brief: IdeaBrief, ctx: _Ctx) -> list[Competitor]:
    app_lines = []
    for a in apps:
        c = [x["complaint"] for x in complaints if x["url"] == a.get("url")][:5]
        app_lines.append(json.dumps({"name": a["name"], "url": a["url"], "price": a.get("price"), "rating": a.get("rating"),
                                     "rating_count": a.get("rating_count"), "description": (a.get("description") or "")[:300],
                                     "complaints": c}, ensure_ascii=False))
    web_lines = [f"- {d.title} | {d.url}\n  {d.text[:300]}" for d in comp_docs[:12]]
    user = "## App Store\n" + ("\n".join(app_lines) or "（無）") + "\n\n## 網路搜尋\n" + ("\n".join(web_lines) or "（無）")
    out = complete_json([{"role": "system", "content": prompts.COMPETITOR_SYSTEM.format(product=_product(brief))},
                         {"role": "user", "content": user}],
                        _CompetitorOut, retries=2, tier="default", agent=AGENT, state=ctx.state, max_tokens=4000,
                        mock_response=mock.COMPETITORS).model_dump()
    known_urls = {a["url"] for a in apps if a.get("url")} | {d.url for d in comp_docs}
    result = []
    for c in out.get("competitors", [])[:6]:
        url = c.get("url")
        if url not in known_urls:
            url = None
        name = str(c.get("name", "")).strip().replace("（AI推測）", "")
        try:
            result.append(Competitor(name=name, url=url, features=c.get("features") or [], pricing=str(c.get("pricing") or ""),
                                     strengths=c.get("strengths") or [], weaknesses=c.get("weaknesses") or [],
                                     user_complaints=(c.get("user_complaints") or []) if url else [],
                                     sources=[url] if url else [], ai_inferred=url is None))
        except Exception:
            continue
    ctx.log(f"競品比較完成：{len(result)} 家（有來源 {sum(1 for c in result if c.url)}）")
    return result


# ------------------------------------------------------------------ 6. opportunities and MVP
def pain_refs(raw: Any, n_pains: int) -> list[str]:
    """Keep only refs to pain points that exist: "pain-N" / "N" / N → "pain-N" (1 ≤ N ≤ n_pains), no duplicates. Wrong refs are dropped
    (an MVP item without refs is shown as before, never guessed)."""
    out: list[str] = []
    for r in raw if isinstance(raw, list) else []:
        m = re.fullmatch(r"(?:pain-)?(\d+)", str(r).strip().lower())
        ref = f"pain-{int(m.group(1))}" if m and 1 <= int(m.group(1)) <= n_pains else None
        if ref and ref not in out:
            out.append(ref)
    return out


def synthesize(brief: IdeaBrief, pains: list[PainPoint], comps: list[Competitor], ctx: _Ctx) -> tuple[list[str], list[MvpSuggestion]]:
    user = json.dumps({
        "brief": brief.model_dump(include={"title", "one_liner", "target_users", "must_have", "nice_to_have", "constraints"}),
        "pain_points": [{"id": f"pain-{i}", "summary": p.summary, "frequency": p.frequency} for i, p in enumerate(pains, 1)],
        "competitors": [c.model_dump(include={"name", "strengths", "weaknesses", "user_complaints"}) for c in comps],
    }, ensure_ascii=False)
    out = complete_json([{"role": "system", "content": prompts.SYNTH_SYSTEM}, {"role": "user", "content": user}],
                        _SynthOut, retries=2, tier="default", agent=AGENT, state=ctx.state, max_tokens=3000,
                        mock_response=mock.SYNTH).model_dump()
    mvps = []
    for i, m in enumerate(out.get("mvp_suggestions", [])[:8], 1):
        pr = m.get("priority") if m.get("priority") in {"must", "should", "could"} else "should"
        mvps.append(MvpSuggestion(id=f"mvp-{i}", title=str(m.get("title", "")), rationale=str(m.get("rationale", "")), priority=pr,
                                  pain_refs=pain_refs(m.get("pain_refs"), len(pains))))
    return [str(x) for x in out.get("opportunities", [])][:5], mvps


# ------------------------------------------------------------------ entry point
def run(state: dict, on_progress: Callable[[str], None] | None = None) -> dict:
    with progress_handler(state.get("project_id", ""), on_progress):   # rate-limit waits etc. also show up as progress
        return _run(state, on_progress)


def _run(state: dict, on_progress: Callable[[str], None] | None) -> dict:
    brief = IdeaBrief.model_validate(state["idea_brief"])
    ctx = _Ctx(state, on_progress)
    ctx.log("開始研究：展開關鍵字")

    plan = expand_keywords(brief, ctx)
    ctx.rs["plan"] = plan
    ctx.log(f"關鍵字：{'、'.join(plan['keywords'])}")

    pain_docs, apps, comp_docs = collect(plan, ctx)
    complaints = extract_complaints(pain_docs, brief, ctx) if pain_docs else []
    # clustering and competitors do not depend on each other (MVP synthesis needs both), so run them in parallel: saves one flash round trip (~50s)
    ctx.log("痛點去重分群、整理競品比較表中")
    with ThreadPoolExecutor(max_workers=2) as ex:
        f_pains = ex.submit(cluster, complaints, brief, ctx)
        f_comps = ex.submit(competitors, apps, comp_docs, complaints, brief, ctx)
        pains, comps = f_pains.result(), f_comps.result()
    ctx.log("整理機會點與 MVP 建議中")
    opps, mvps = synthesize(brief, pains, comps, ctx)

    report = ResearchReport(project_id=state.get("project_id", ""), created_by=AGENT, keywords=plan["keywords"],
                            pain_points=pains, competitors=comps, opportunities=opps, mvp_suggestions=mvps)
    ctx.rs["stats"].update({"docs": len(pain_docs), "apps": len(apps), "competitors": len(comps),
                            "pain_points": len(pains), "issues": check_report(report)})
    state["research_report"] = report.model_dump(mode="json")
    ctx.log("研究完成" + (f"（待注意：{'；'.join(ctx.rs['stats']['issues'])}）" if ctx.rs['stats']['issues'] else ""))
    return state


def check_report(r: ResearchReport) -> list[str]:
    issues = []
    if len(r.competitors) < 3:
        issues.append(f"fewer than 3 competitors ({len(r.competitors)})")
    for p in r.pain_points:
        if not p.evidence:
            issues.append(f"pain point has no evidence: {p.summary}")
        for e in p.evidence:
            if e.source_type != "AI推測" and not e.url:
                issues.append(f"evidence has no URL: {p.summary}")
    if not any(p.frequency > 0 for p in r.pain_points):
        issues.append("no pain point has a real source (all AI inferred)")
    return issues
