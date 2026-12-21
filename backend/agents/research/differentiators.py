"""Differentiators (PM 2026-12-21, prj_e99542537a): things the competitors lack that AI does for the user, as MVP options.

The user wanted the competitor analysis to end in "what they do not have, done for me by AI automation" and to pick those for
the POC. The synthesis call writes them; this module keeps only what holds up and links them to the MVP suggestions:

  clean(raw, comps, pains) → (differentiators, id_map, notes)
        kept: a feature, the AI part (ai_automation) and nothing a web POC cannot show (outside systems such as a bank or an
        e-invoice carrier, push, hardware, real login, maps) or that describes how the demo is built (「點擊模擬」).
        which_competitors: only names in the competitor table. evidence: only lines of a SOURCED competitor (it has a url,
        not AI inferred) found in its features / weaknesses / user_complaints; none → [] and unsupported=True (never AI推測).
  attach(mvps, raw_refs, diffs, id_map) → MVP suggestions with source="differentiator" + differentiator_ref; a differentiator
        no suggestion covers becomes one more option (priority should: the user can pick it at select_mvp).
  poc_talk(text) → the text is about the demo's build, not a feature (also used to drop such opportunities).
  clean_demo(raw) → the differentiator's 「try it」 (PM 2026-12-21: a picked differentiator gets an AC that says what to input and what
        appears): {how: say|type|click, input, where, button, expect[]} or None. expect must hold at least one string the user did
        not say / type (otherwise nothing shows the AI did anything); item + amount are split (「項目A 120 元」 → 項目A, 120).
        Written into Differentiator.demo only once the architect's schema has the field (extra="forbid").
"""
from __future__ import annotations

import re
from typing import Any, Optional

from shared.schemas import Competitor, Differentiator, Evidence, MvpSuggestion, PainPoint

from ..common.amounts import amount_parts
from ..common.robust import as_list, dicts, texts
from ..pm.scope import blocked

MAX_DIFFS = 5
MAX_EVIDENCE = 3
MAX_MVP = 10
TAG = "［AI 差異化］"

_POC_TALK = re.compile(r"POC|點擊模擬|模擬點擊|示範資料|假資料|測試資料|前端|原型|規則抽取|寫死", re.I)
_LINK = r"同步|串接|連動|綁定|匯入|對帳|讀取|連到|連結|介接"
_SYSTEMS = r"銀行|信用卡|金融機構|金融帳戶|電子發票|發票載具|載具|電子支付|行動支付|第三方支付|券商|證券|政府|健保|校務系統|學校系統|醫院系統|POS|API"
_OUTSIDE = re.compile(rf"(?:{_LINK})[^，。；]{{0,10}}(?:{_SYSTEMS})|(?:{_SYSTEMS})[^，。；]{{0,10}}(?:{_LINK})", re.I)


def poc_talk(text: str) -> bool:
    return bool(_POC_TALK.search(text or ""))


def outside_system(text: str) -> Optional[str]:
    """The part of the text that needs a real outside system (「自動同步銀行帳戶」), or None."""
    m = _OUTSIDE.search(text or "")
    return m.group(0) if m else None


def _n(t: Any) -> str:
    return re.sub(r"[\s，。、,.：:！!？?「」『』（）()\-—～~]", "", str(t or "")).lower()


def _comp(name: Any, comps: list[Competitor]) -> Optional[Competitor]:
    n = _n(name)
    if not n:
        return None
    exact = next((c for c in comps if _n(c.name) == n), None)
    return exact or next((c for c in comps if len(n) >= 2 and len(_n(c.name)) >= 2 and (n in _n(c.name) or _n(c.name) in n)), None)


def _line(comp: Competitor, text: Any) -> Optional[str]:
    """The competitor's own line (feature / weakness / complaint) the model quoted, or None."""
    t = _n(text)
    if not t:
        return None
    for item in [*comp.features, *comp.weaknesses, *comp.user_complaints]:
        i = _n(item)
        if i and (t == i or (min(len(t), len(i)) >= 4 and (t in i or i in t))):
            return item
    return None


def _evidence(raw: Any, comps: list[Competitor]) -> tuple[list[Evidence], list[str]]:
    """Verified evidence and the competitor names it came from. Only sourced competitors count."""
    out: list[Evidence] = []
    names: list[str] = []
    for e in dicts(raw):
        c = _comp(e.get("competitor"), comps)
        if c is None or not c.url or c.ai_inferred:
            continue
        line = _line(c, e.get("text") or e.get("quote"))
        if line is None:
            continue
        q = f"{c.name}：{line}"
        if any(x.quote == q for x in out):
            continue
        out.append(Evidence(url=c.url, quote=q, source_type="搜尋"))
        names.append(c.name)
        if len(out) >= MAX_EVIDENCE:
            break
    return out, names


_HOWS = ("say", "type", "click")


def _one_line(x: Any, n: int) -> str:
    """Plain text without quotes, at most n characters; longer → "" (a cut sentence would change what is tested)."""
    t = re.sub(r"\s+", " ", re.sub(r"[「」『』\"]", "", str(x))).strip() if isinstance(x, (str, int, float)) and not isinstance(x, bool) else ""
    return t if len(t) <= n else ""


def clean_demo(raw: Any) -> Optional[dict]:
    d = raw if isinstance(raw, dict) else {}
    inp, where, button = _one_line(d.get("input"), 40), _one_line(d.get("where"), 15), _one_line(d.get("button"), 12)
    how = str(d.get("how") or "").strip().lower()
    if how not in _HOWS:
        how = "type" if inp and where else "say" if inp else "click" if where else ""
    if not how or (how in ("say", "type") and not inp) or (how in ("type", "click") and not where):
        return None
    expect: list[str] = []
    for e in texts(d.get("expect"))[:3]:
        e = _one_line(e, 20)
        bare = re.fullmatch(r"(?:NT\$|US\$|\$|＄)?\s*(\d[\d,]*(?:\.\d+)?)\s*(?:元|塊錢|塊|圓)?", e)
        if bare:                                      # a lone amount: the number only (the screen may write NT$ / $ / 元)
            e = bare.group(1).replace(",", "")
        for part in (amount_parts(e) or [e]) if e else []:
            if part and part not in expect:
                expect.append(part)
    if not expect or all(_n(e) in _n(inp) for e in expect):
        return None                                   # nothing on screen would show the AI did the work
    blob = " ".join([inp, where, button, *expect])
    if poc_talk(blob) or outside_system(blob) or blocked(blob):
        return None
    return {"how": how, "input": inp if how != "click" else "", "where": where if how != "say" else "",
            "button": button if how == "type" else "", "expect": expect[:4]}


def _s(x: Any, n: int) -> str:
    return str(x).strip()[:n] if isinstance(x, (str, int, float)) and not isinstance(x, bool) else ""


def clean(raw: Any, comps: list[Competitor], pains: list[PainPoint]) -> tuple[list[Differentiator], dict[str, str], list[str], dict[str, list[str]]]:
    """(differentiators, {model's id / "diff-<order>" → kept id}, notes on what was dropped, {kept id → pain_refs})."""
    from .agent import pain_refs                    # same rule as the MVP suggestions' refs
    kept: list[Differentiator] = []
    id_map: dict[str, str] = {}
    notes: list[str] = []
    refs: dict[str, list[str]] = {}
    seen: set[str] = set()
    for i, d in enumerate(dicts(raw), 1):
        feature = _s(d.get("feature"), 40)
        ai = _s(d.get("ai_automation"), 80)
        lack = _s(d.get("what_competitors_lack"), 80)
        blob = f"{feature} {ai}"
        if not feature or _n(feature) in seen:
            continue
        if not ai:
            notes.append(f"「{feature}」沒有寫 AI 自動幫使用者做什麼，不算 AI 差異化")
            continue
        if poc_talk(blob):
            notes.append(f"「{feature}」寫的是示範版怎麼做，不是使用者得到的功能")
            continue
        out = outside_system(blob)
        if out:
            notes.append(f"「{feature}」要串接真實的外部系統（{out}），POC 做不到")
            continue
        blk = blocked(blob)
        if blk:
            notes.append(f"「{feature}」要靠{blk[0][0]}，POC 做不到")
            continue
        if len(kept) >= MAX_DIFFS:
            break
        ev, from_ev = _evidence(d.get("evidence"), comps)
        names = list(dict.fromkeys([c.name for c in (_comp(x, comps) for x in texts(d.get("which_competitors"))) if c] + from_ev))
        new_id = f"diff-{len(kept) + 1}"
        for key in {str(d.get("id") or "").strip().lower(), f"diff-{i}"} - {""}:
            id_map.setdefault(key, new_id)
        extra: dict[str, Any] = {}
        if "demo" in Differentiator.model_fields:        # the architect's field (extra="forbid": only once it exists)
            extra["demo"] = clean_demo(d.get("demo"))
            if extra["demo"] is None and d.get("demo"):
                notes.append(f"「{feature}」的示範操作不完整或看不出 AI 做了什麼，驗收只能看整體結果")
        kept.append(Differentiator(id=new_id, feature=feature, what_competitors_lack=lack, which_competitors=names,
                                   ai_automation=ai, evidence=ev, unsupported=not ev, **extra))
        refs[new_id] = pain_refs(as_list(d.get("pain_refs")), len(pains))
        seen.add(_n(feature))
    return kept, id_map, notes, refs


def rationale(d: Differentiator) -> str:
    parts = ([f"競品沒有：{d.what_competitors_lack}"] if d.what_competitors_lack else []) + [f"AI 自動：{d.ai_automation}"]
    return "；".join(parts)[:90]


def attach(mvps: list[MvpSuggestion], raw_refs: list[Any], diffs: list[Differentiator], id_map: dict[str, str],
           pain_refs_of: Optional[dict[str, list[str]]] = None) -> list[MvpSuggestion]:
    """Link suggestions to differentiators (the model's "diff" per suggestion, mapped to the kept ids) and add one option per
    differentiator nothing covers. At most MAX_MVP: extra non-must, non-differentiator suggestions go first."""
    ids = {d.id for d in diffs}
    out: list[MvpSuggestion] = []
    for m, r in zip(mvps, list(raw_refs) + [None] * (len(mvps) - len(raw_refs))):
        ref = id_map.get(str(r or "").strip().lower())
        if ref in ids:
            m = m.model_copy(update={"source": "differentiator", "differentiator_ref": ref})
        out.append(m)
    covered = {m.differentiator_ref for m in out if m.differentiator_ref}
    for d in diffs:
        if d.id in covered:
            continue
        if any(_n(m.title) == _n(d.feature) for m in out):     # same feature under its own name: link it instead of a duplicate
            k = next(k for k, m in enumerate(out) if _n(m.title) == _n(d.feature))
            out[k] = out[k].model_copy(update={"source": "differentiator", "differentiator_ref": d.id})
            continue
        out.append(MvpSuggestion(id=f"mvp-{len(out) + 1}", title=d.feature, rationale=rationale(d), priority="should",
                                 pain_refs=(pain_refs_of or {}).get(d.id, []), source="differentiator", differentiator_ref=d.id))
    while len(out) > MAX_MVP:
        k = next((k for k in range(len(out) - 1, -1, -1) if out[k].priority != "must" and out[k].source != "differentiator"), None)
        if k is None:
            break
        out.pop(k)
    taken = {m.id for m in out}
    if len(taken) != len(out):                                   # model ids repeated: renumber in order
        out = [m.model_copy(update={"id": f"mvp-{k}"}) for k, m in enumerate(out, 1)]
    return out
