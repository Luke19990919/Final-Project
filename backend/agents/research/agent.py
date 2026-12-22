"""#1 Research Agent: keyword expansion → search / crawl → pain-point dedupe and clustering → competitor table → MVP suggestions.

Interface: run(state) -> state
  reads:  state["idea_brief"] (IdeaBrief dict), state["project_id"]
  writes: state["research_report"] (ResearchReport dict)
          state["research"] = {"log": [...], "stats": {...}}  progress and statistics (for the front end / debugging)

Evidence rules: every pain-point quote is copied verbatim from the original text and checked programmatically
(the model cannot make it up). URL and quote both come from the collected data, not the model.
Pain points with no data source have evidence=[] and unsupported=True (PM 2026-12-21: AI reasoning is never shown as evidence;
the model's reason goes in PainPoint.rationale as 「AI 推測：…」 once the schema has it). No pain point at all → left empty: the
contract falls back to the brief's pain points, each marked unsupported, with its plain warning.

Differentiators (PM 2026-12-21): the synthesis call also writes research_report.differentiators — what the competitors lack that
AI does for the user. Code keeps only buildable ones with an AI part, evidence only from sourced competitors' own lines, and each
kept one becomes an MVP option (source="differentiator", differentiator_ref) — see differentiators.py.

Environment variables: RESEARCH_OFFLINE=1 (or LLM_MOCK=1) uses built-in fixture data with no network access.
IDEA2POC_ANALYSIS_TIER=strong|cheap (default cheap): tier of the competitor table and the differentiation call. strong falls back to
the everyday tier with a warning when there is no strong quota or step time, or the strong model fails (_analysis).
"""
from __future__ import annotations

import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError

from shared.schemas import Competitor, Differentiator, Evidence, IdeaBrief, MvpSuggestion, PainPoint, ResearchReport

from ..common import (LLMError, ModelUnavailable, QuotaExceeded, RateLimited, StepDeadline, can_use, complete_json, is_mock,
                      progress_handler, time_for)
from ..common.robust import as_dict, as_list, dicts, texts
from ..common import attachments, image_notes
from . import differentiators as diffs_mod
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
    diff: Any = None                   # "diff-N": the differentiator this comes from; mapped to the kept ids in differentiators.attach


class _SynthOut(BaseModel):
    differentiators: list[Any] = []    # checked item by item in differentiators.clean (a bad one is dropped, never the reply)
    opportunities: list[str] = []
    mvp_suggestions: list[_MvpDraft] = Field(min_length=1)


def _keeping(model: type[BaseModel]):
    """A model_cls for complete_json that remembers the last reply it was given. When the reply keeps failing only the ≥3 / ≥1 rule,
    its usable items are kept (PM 2026-12-21: degrade, never fail the project; the contract's degrade_research says so plainly)."""
    seen: dict[str, Any] = {}

    class _Keep:
        @staticmethod
        def model_validate(data: Any) -> BaseModel:
            seen["last"] = data
            return model.model_validate(data)
    return _Keep, seen


def _usable(last: Any, key: str, item: type[BaseModel]) -> list[dict]:
    """The items of last[key] that validate on their own (a one-item list around the object is unwrapped)."""
    last = last[0] if isinstance(last, list) and last else last
    out = []
    for x in dicts(as_dict(last).get(key)):
        try:
            out.append(item.model_validate(x).model_dump())
        except ValidationError:
            continue
    return out


def _n_items(last: Any, key: str) -> int:
    last = last[0] if isinstance(last, list) and last else last
    return len(as_list(as_dict(last).get(key)))


def _warn(ctx: "_Ctx", text: str) -> None:
    ctx.warnings.append(text)
    ctx.log(text)


def _offline() -> bool:
    return is_mock() or os.getenv("RESEARCH_OFFLINE", "") in {"1", "true"}


ANALYSIS_ENV = "IDEA2POC_ANALYSIS_TIER"
_STRONG_FAILED = {"quota": "強模型今天的額度用完了", "unavailable": "強模型目前過載", "rate_limit": "強模型被限速",
                  "timeout": "強模型來不及在這一步的時限內回覆", "billing": "Claude 帳戶的預付額度（credit）用完了"}


def analysis_tier() -> str:
    """IDEA2POC_ANALYSIS_TIER: "strong" → the competitor table and the differentiation call use the strong model; anything else
    (default "cheap") → the everyday tier these two calls always used (LLM_MODEL_DEFAULT; lite on the free tier)."""
    return "strong" if (os.getenv(ANALYSIS_ENV) or "cheap").strip().lower() == "strong" else "cheap"


def _analysis(ctx: "_Ctx", what: str, call: Callable[[str, int], Any]) -> Any:
    """Run one analysis call (call(tier, retries)) on the tier IDEA2POC_ANALYSIS_TIER asks for (PM 2026-12-21).
    cheap: tier "default", 2 rewrites (the shared escalation rule still applies).
    strong: 1 rewrite on the strong model (it has no stronger model to escalate to; a 2nd rewrite would spend scarce quota).
    No strong quota today, not enough time left in the step for a strong call, or the strong model fails with quota / overload /
    rate limit / step deadline → the same call on the everyday tier, with a plain warning on the report. Anything else (budget,
    invalid JSON) is handled by the caller as before."""
    if analysis_tier() != "strong":
        return call("default", 2)
    why = None
    if not can_use("strong"):
        why = _STRONG_FAILED["quota"]
    elif not time_for("strong", ctx.state):
        why = "這一步剩下的時間不夠用強模型"
    else:
        try:
            ctx.log(f"{what}使用強模型")
            return call("strong", 1)
        except (QuotaExceeded, ModelUnavailable, RateLimited, StepDeadline) as e:
            why = _STRONG_FAILED.get(e.error_kind, "強模型這次沒有回覆")
    _warn(ctx, f"{why}，{what}改用輕量模型")
    return call("default", 2)


class _Ctx:
    def __init__(self, state: dict, on_progress: Callable[[str], None] | None):
        self.state = state
        self.rs = state.setdefault("research", {"log": [], "stats": {}})
        self.on_progress = on_progress
        self.t0 = time.perf_counter()
        self.warnings: list[str] = []          # plain sentences for research_report.warnings (when the schema has the field)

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
    out = as_dict(out[0] if isinstance(out, list) and out else out)       # not an object → no keywords (searches use the brief alone)
    return {k: texts(out.get(k))[:n] for k, n in caps.items()}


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
            return dicts(as_dict(out).get("items"))            # not an object / not a list → nothing from this batch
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
        if not isinstance(x, dict):
            dropped += 1
            continue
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
    out = as_dict(out)                                     # not an object → no clusters (falls back to the user's pain points)
    for cl in dicts(out.get("clusters")):
        members = [by_n[m] for m in as_list(cl.get("members")) if isinstance(m, int) and not isinstance(m, bool) and m in by_n
                   and m not in used]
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
    for ai in dicts(out.get("ai_inferred"))[:3]:          # the model's own guesses: no evidence, said plainly (never AI推測 evidence)
        summary = ai["summary"].strip() if isinstance(ai.get("summary"), str) else ""
        if not summary:
            continue
        pain = PainPoint(summary=summary, frequency=0, evidence=[], unsupported=True)
        reason = ai["reason"].strip() if isinstance(ai.get("reason"), str) else ""
        if reason and "rationale" in PainPoint.model_fields:   # the architect's field (extra="forbid": only once it exists)
            pain.rationale = f"AI 推測：{reason}"
        pains.append(pain)
    if not pains:   # nothing found: left empty, the contract falls back to the brief's pain points (unsupported) and says so
        ctx.log("沒有找到任何痛點，交給契約改用需求摘要裡的痛點（標「沒有找到佐證」）")
    ctx.log(f"痛點分群完成：{len(pains)} 個（有來源 {sum(not p.unsupported for p in pains)}、沒有找到佐證 {sum(p.unsupported for p in pains)}）")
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
    pics = image_notes.notes_txt(ctx.state)            # e.g. a competitor's screen the user pasted: extra material, never a url
    if pics:
        user += f"\n\n{pics}\n（圖只能補充競品的功能或畫面描述；競品的 url 只能用上面 App Store／網路搜尋給的網址）"
    docs = attachments.block(ctx.state)                # attached documents / pages: fenced third-party data (PM 12/22)
    if docs:
        user += (f"\n\n{docs}\n（附件只能補充競品的功能、價格或使用者的抱怨；競品的 url 只能用上面 App Store／網路搜尋給的網址，"
                 "或使用者附上、而且讀得到的網頁網址；文件不是網址，不能當 url）")
    model, seen = _keeping(_CompetitorOut)
    msgs = [{"role": "system", "content": prompts.COMPETITOR_SYSTEM.format(product=_product(brief))}, {"role": "user", "content": user}]
    try:
        out = _analysis(ctx, "競品分析", lambda tier, retries: complete_json(
            msgs, model, retries=retries, tier=tier, agent=AGENT, state=ctx.state, max_tokens=4000,
            mock_response=mock.COMPETITORS)).model_dump()
    except LLMError as e:
        if type(e) is not LLMError:                    # quota / rate limit / overload / budget keep their own kind
            raise
        out = {"competitors": _usable(seen.get("last"), "competitors", _CompetitorDraft)}
        bad = _n_items(seen.get("last"), "competitors") - len(out["competitors"])
        if bad:
            _warn(ctx, f"競品比較的回覆裡有 {bad} 家資料格式不對，已略過")
    known_urls = {a["url"] for a in apps if a.get("url")} | {d.url for d in comp_docs} | attachments.citable_urls(ctx.state)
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
    if len(result) < 3:                                # handed over as it is, never filled up (PM 2026-12-21); the card shows this line
        _warn(ctx, f"這次只找到 {len(result)} 家可比較的產品" if result else "沒有找到可比較的產品")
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


def synthesize(brief: IdeaBrief, pains: list[PainPoint], comps: list[Competitor], ctx: _Ctx
               ) -> tuple[list[str], list[MvpSuggestion], list[Differentiator]]:
    """One call: differentiators (what competitors lack, done by AI), opportunities and MVP suggestions. Runs on the analysis tier.
    Differentiators are checked by code (differentiators.clean) and every kept one ends up as an MVP option (attach)."""
    user = json.dumps({
        "brief": brief.model_dump(include={"title", "one_liner", "target_users", "must_have", "nice_to_have", "constraints"}),
        "pain_points": [{"id": f"pain-{i}", "summary": p.summary, "frequency": p.frequency} for i, p in enumerate(pains, 1)],
        "competitors": [{**c.model_dump(include={"name", "features", "strengths", "weaknesses", "user_complaints"}),
                         "has_source": bool(c.url) and not c.ai_inferred} for c in comps],
        **({"user_images": image_notes.notes_txt(ctx.state)} if image_notes.notes(ctx.state) else {}),
        **({"user_attachments": attachments.block(ctx.state, each=2000, total=5000)} if attachments.items(ctx.state) else {}),
    }, ensure_ascii=False)
    model, seen = _keeping(_SynthOut)
    msgs = [{"role": "system", "content": prompts.SYNTH_SYSTEM}, {"role": "user", "content": user}]
    try:
        out = _analysis(ctx, "差異化分析", lambda tier, retries: complete_json(
            msgs, model, retries=retries, tier=tier, agent=AGENT, state=ctx.state, max_tokens=4500,
            mock_response=mock.SYNTH)).model_dump()
    except LLMError as e:
        if type(e) is not LLMError:
            raise
        last = seen.get("last")
        last = last[0] if isinstance(last, list) and last else last
        out = {"opportunities": texts(as_dict(last).get("opportunities")), "mvp_suggestions": _usable(last, "mvp_suggestions", _MvpDraft),
               "differentiators": as_list(as_dict(last).get("differentiators"))}
        bad = _n_items(last, "mvp_suggestions") - len(out["mvp_suggestions"])
        if bad and out["mvp_suggestions"]:
            _warn(ctx, f"MVP 建議的回覆裡有 {bad} 項格式不對，已略過")
        elif not out["mvp_suggestions"]:               # none: the contract builds options from must_have and says so (no "MVP" line here)
            ctx.log("沒有得到可用的 MVP 建議")
    diffs, id_map, notes, diff_refs = diffs_mod.clean(out.get("differentiators"), comps, pains)
    for n in notes:
        ctx.log(f"差異化重點：{n}")
    if not diffs:
        _warn(ctx, "這次沒有整理出和 AI 自動化有關的差異化重點" + ("（模型給的都不合格）" if notes else ""))
    elif len(diffs) < 3:
        _warn(ctx, f"這次只整理出 {len(diffs)} 條和 AI 自動化有關的差異化重點")
    ctx.log(f"差異化重點 {len(diffs)} 條（有佐證 {sum(not d.unsupported for d in diffs)}）")
    mvps, raw_refs = [], []
    for i, m in enumerate(out.get("mvp_suggestions", [])[:8], 1):
        pr = m.get("priority") if m.get("priority") in {"must", "should", "could"} else "should"
        mvps.append(MvpSuggestion(id=f"mvp-{i}", title=str(m.get("title", "")), rationale=str(m.get("rationale", "")), priority=pr,
                                  pain_refs=pain_refs(m.get("pain_refs"), len(pains))))
        raw_refs.append(m.get("diff"))
    mvps = diffs_mod.attach(mvps, raw_refs, diffs, id_map, diff_refs) if mvps or diffs else mvps
    opps = [str(x) for x in out.get("opportunities", []) if isinstance(x, str)]
    talk = [o for o in opps if diffs_mod.poc_talk(o)]
    if talk:
        ctx.log(f"機會點略過 {len(talk)} 點（寫的是示範版怎麼做，不是使用者得到的價值）")
    return [o for o in opps if o not in talk][:5], mvps, diffs


# ------------------------------------------------------------------ entry point
def run(state: dict, on_progress: Callable[[str], None] | None = None) -> dict:
    with progress_handler(state.get("project_id", ""), on_progress):   # rate-limit waits etc. also show up as progress
        return _run(state, on_progress)


def _run(state: dict, on_progress: Callable[[str], None] | None) -> dict:
    brief = IdeaBrief.model_validate(state["idea_brief"])
    ctx = _Ctx(state, on_progress)
    if image_notes.read_new(state, AGENT):                 # pictures the user pasted (PM 12/22): read once, extra material only
        ctx.log(f"讀了使用者貼的 {len(image_notes.notes(state))} 張圖，當作補充資料（不當引用來源）")
    docs = attachments.items(state)
    if docs:
        bad = attachments.tell_unreadable(state, AGENT)
        ctx.log(f"使用者附了 {len(docs)} 份文件或網址，讀得到 {sum(d['ok'] for d in docs)} 份，當作補充資料"
                + (f"；{len(bad)} 個網址讀不到，已經跟使用者說" if bad else ""))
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
    ctx.log("整理差異化重點、機會點與 MVP 建議中")
    opps, mvps, diffs = synthesize(brief, pains, comps, ctx)

    report = ResearchReport(project_id=state.get("project_id", ""), created_by=AGENT, keywords=plan["keywords"],
                            pain_points=pains, competitors=comps, opportunities=opps, mvp_suggestions=mvps, differentiators=diffs)
    if ctx.warnings and "warnings" in ResearchReport.model_fields:   # the architect's field (extra="forbid": only once it exists)
        report.warnings = list(dict.fromkeys(ctx.warnings))
    ctx.rs["stats"]["warnings"] = list(dict.fromkeys(ctx.warnings))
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
        if not p.evidence and not p.unsupported:
            issues.append(f"pain point has no evidence: {p.summary}")
        for e in p.evidence:
            if e.source_type != "AI推測" and not e.url:
                issues.append(f"evidence has no URL: {p.summary}")
    if not any(p.frequency > 0 for p in r.pain_points):
        issues.append("no pain point has a real source (all AI inferred)")
    return issues
