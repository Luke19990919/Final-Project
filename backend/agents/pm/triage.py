"""#0 trial-feedback triage: is the user's feedback after trying the POC a fix to what already exists, or a new feature?

Interface: run(state) -> state (agreed with the architect, backend/app/graph.py triage_feedback / _after_triage)
  reads:  state["user_feedback"] (the user's own words), state["selected_mvp"], state["idea_brief"], state["design_spec"]["pages"]
  writes: state["feedback_triage"] = {
            "kind": "fix" | "new_capability" | "new_feature",   # fix if ANY item is a fix; else new_capability if any; else new_feature
            "capabilities": [{"capability", "quote", "summary", "maps_to"}],   # the new_capability items, also in items
            "targets": ["uiux", "dev"] subset,      # union of the fix items' targets ([] when there is no fix)
            "summary": one sentence for the user,   # shown as「我判斷這是…：{summary}」
            "items": [{"kind", "targets", "quote", "maps_to", "summary", "at"}]}
          at: routes of the existing pages the item's words name as the place (「首頁的地方…」 → ["/"]), for fix AND new_feature,
              computed here without the model (pm/placement.named_pages); the trial card checks the request really landed there.

Rules (feedback is taken literally; never inflated into a bigger feature):
  - fix  = something inside the confirmed MVP / existing pages is broken or missing (a button, text, a step that does nothing).
           Only valid when it maps to an existing page route or MVP title (maps_to); otherwise it becomes new_feature.
           targets: interface / copy / missing button or element → ["uiux", "dev"]; logic broken, layout already right → ["dev"].
  - new_feature = a capability outside the confirmed scope. Its option title later quotes the user verbatim (pm/mvp.py).
  - new_capability (PM 2026-12-20) = something the POC cannot do while it runs (going online, crawling, looking things up live):
    never a fix handed to Dev (#3 once faked 「已從衛福部爬取」). capability:
      web_lookup  = reference facts that can be looked up BEFORE the build for the demo data (ingredients, specs, price ranges, cautions, opening hours…):
                    #1 research/lookup.py searches them with sources, an ai_lookup component shows them;
      unsupported = needs a live connection while running (即時、最新、天氣、股價、推播、簡訊、付款…): tell the user plainly.
    Code decides too, not only the model: wording that asks the AI to go online / crawl is never left as a fix or new_feature.
    maps_to = the existing page or MVP feature it belongs to (where the lookup would show), or null.
  - Ambiguous → fix (cheaper to get wrong), as long as it maps.
  - quote must be a verbatim excerpt of user_feedback (checked here; repaired to the closest clause, else the whole feedback).
One lite call, never escalated (tier cheap, escalate=False, retries=1). LLM_MOCK gives a deterministic keyword-based result.
Errors propagate: the graph falls back to the old pm_mvp path.
"""
from __future__ import annotations

import json
import re
from typing import Any

from ..common import complete_json, is_mock
from ..common.robust import as_dict, as_list, dicts, guard, log, texts
from .placement import named_pages

AGENT = "pm"
TARGETS = {"uiux", "dev"}
KINDS = ("fix", "new_feature", "new_capability")

SYSTEM = """你是「#0 PM Agent」，要判斷使用者試用 POC 後的回饋，是「修正現有功能」還是「新功能」。回饋一律照字面處理，不要擴大解讀。

輸入有：使用者回饋原話、這次確認的 MVP 功能、POC 的頁面清單（name、route、元件）。

規則：
1. 一則回饋可能講好幾件事，拆成 items，每項一件事。
2. fix：MVP 或現有頁面「範圍內」的東西壞了、少了、沒反應、文字不對（例如某頁少了按鈕、按了沒反應、欄位錯）。
   - maps_to 必填：填對應頁面的 route（例如 "/settings"），或 MVP 功能標題，只能用輸入裡真的有的。
   - targets：介面、文案、字太小、顏色、缺按鈕或元件 → ["uiux","dev"]；
     畫面元件都在、只是按了沒反應、資料沒出現、頁面還是空的、數字不對（邏輯或資料問題）→ 只有 ["dev"]。
3. new_feature：要求 MVP 和現有頁面都沒有的新能力。maps_to 給 null。
4. new_capability：要求 POC「執行時」做不到的能力，例如上網查資料、爬網頁、自動搜尋、即時資訊、真的寄信或推播。
   這種一律不是 fix（POC 執行時不能連網，交給開發只會做出假的「已查詢」）。capability 二選一：
   - "web_lookup"：可以在建置前先查好的參考資料（例如某樣東西的成分、規格、價格行情、注意事項、營業時間），查到的會附出處。
   - "unsupported"：一定要執行當下連網才有意義的（即時、最新價格、天氣、路況、真的寄出通知、付款）。
   maps_to：這個能力要出現在哪個現有頁面或 MVP 功能（有的話），否則 null；targets 給 []。
5. 模糊時偏 fix，但前提是找得到對應的頁面或 MVP 功能；找不到才判 new_feature。
   例：MVP 已有「語音輸入」，回饋「沒有語音對話功能」→ 使用者其實是說語音輸入用不了 → fix，maps_to 語音輸入那一頁的 route。
6. quote：從回饋「逐字」複製這一項對應的片段，不可改字、不可摘要。
7. summary：一句話（≤40 字），直接對使用者說（用「你」，不要寫「使用者」），例如「你說的麥克風按鈕在語音輸入頁，屬於現有功能要修正」。

只輸出 JSON：{"items": [{"kind": "fix|new_feature|new_capability", "capability": "web_lookup|unsupported|null", "targets": ["uiux","dev"],
"quote": "", "maps_to": "/route 或 MVP 標題 或 null", "summary": ""}],
"summary": "整體一句話判斷理由"}"""


def _norm(t: str) -> str:
    return re.sub(r"[\s，。、,.！!？?「」『』\"'：:；;（）()~～]", "", t or "")


def _clauses(feedback: str) -> list[str]:
    return [c.strip() for c in re.split(r"[，。！？!?；;\n]|、(?=[^、]{4,})", feedback or "") if c.strip()]


def _fix_quote(quote: str, feedback: str) -> str:
    """Keep the model's quote when it is verbatim; otherwise the feedback clause sharing the most characters with it; else the whole feedback."""
    if quote and _norm(quote) and _norm(quote) in _norm(feedback):
        return quote.strip()
    cl = _clauses(feedback)
    if quote and cl:
        best = max(cl, key=lambda c: len(set(c) & set(quote)))
        if len(set(best) & set(quote)) >= 2:
            return best
    return feedback.strip()


def _context(state: dict) -> dict:
    s = lambda v: v.strip() if isinstance(v, str) else ""                      # noqa: E731 — text fields only (never "None")
    pages = [{"name": s(p.get("name")) or None, "route": s(p.get("route")) or None,
              "components": [s(c.get("type")) + (f":{s(c.get('label')) or s(c.get('title'))}" if s(c.get("label")) or s(c.get("title")) else "")
                             for c in dicts(p.get("components")) if s(c.get("type"))][:12]}
             for p in dicts(as_dict(state.get("design_spec")).get("pages"))]
    mvp = [s(m.get("title")) for m in dicts(state.get("selected_mvp")) if s(m.get("title"))]
    if not mvp:
        mvp = texts(as_dict(state.get("idea_brief")).get("must_have"))
    return {"mvp": mvp, "pages": pages}


def _valid_maps(ctx: dict) -> dict[str, str]:
    """Accepted maps_to values (normalised → canonical): page routes, page names (→ route), MVP titles."""
    out: dict[str, str] = {}
    for p in ctx["pages"]:
        if p.get("route"):
            out[_norm(p["route"])] = p["route"]
            if p.get("name"):
                out[_norm(p["name"])] = p["route"]
    for m in ctx["mvp"]:
        out[_norm(m)] = m
    return out


def _bigrams(t: str) -> set[str]:
    t = _norm(t).lower()
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _guess_maps(text: str, ctx: dict, min_shared: int = 2) -> str | None:
    """Map by shared 2-character chunks with page names / labelled components / MVP titles (≥2 in common).
    Used when the model's maps_to is invalid, and in mock mode."""
    best, score, tb = None, min_shared - 1, _bigrams(text)
    for p in ctx["pages"]:
        keys = [p.get("name") or ""] + [c.split(":", 1)[1] for c in p.get("components") or [] if ":" in c]
        for key in keys:
            s = len(_bigrams(key) & tb)
            if key and s > score:
                best, score = p.get("route"), s
    for m in ctx["mvp"]:
        s = len(_bigrams(m) & tb)
        if s > score:
            best, score = m, s
    return best


_FIX_WORDS = re.compile(r"沒有|沒反應|按了|點了|沒辦法|不能|無法|壞|錯|少了|沒有.{0,8}(按鈕|欄位|按鍵)|找不到|看不到|太小|看不清|顏色|空的|還是空")
_UI_WORDS = re.compile(r"按鈕|欄位|按鍵|文字|字|顏色|版面|畫面|圖示|位置|太小|看不清")


# asking the AI / the app to go online, crawl or search by itself (not 「網路不穩」 or 「網路上看到」)
_ONLINE = re.compile(r"(去|上|到|從|用)(網路|網上|網頁|官網|線上|google|Google).{0,8}(查|爬|找|抓|搜)|爬(資料|蟲|取|網)|上網(查|找|搜|抓|爬)|參考(網路|網上|線上)"
                     r"|連網|聯網|(AI|ＡＩ|系統|程式|App|app|APP|它).{0,8}(上網|去查|去找|去搜尋|查詢資料|爬|(自己|自動)(查|找|抓|搜尋))"
                     r"|自動(上網|搜尋|爬)|自動(查|抓).{0,10}(資料|資訊|行情|價格|天氣)|(查|抓|搜尋?).{0,4}(最新|即時)的?")
_LIVE = re.compile(r"即時|最新|現在的|當下|天氣|股價|匯率|路況|新聞|推播|簡訊|寄(信|出)|email|E-?mail|付款|刷卡|定位|GPS|叫車|訂位")


def capability_of(text: str) -> str | None:
    """web_lookup / unsupported when the words ask for going online at all; None otherwise."""
    if not _ONLINE.search(text or ""):
        return None
    return "unsupported" if _LIVE.search(text) else "web_lookup"


CAP_SUMMARY = {
    "web_lookup": "你要的是讓 AI 先上網查資料再帶進來，這是 POC 目前沒有的能力：可以在建置前把示範資料查好並附出處，POC 執行時不會即時連網",
    "unsupported": "你要的需要 POC 執行時即時連網，POC 做不到，只能用模擬資料呈現，並清楚標示是模擬的",
}


def _mock(feedback: str, ctx: dict) -> dict:
    """Offline (LLM_MOCK) result: the whole feedback as one item, keyword rules only."""
    maps = _guess_maps(feedback, ctx, min_shared=1)
    if cap := capability_of(feedback):
        it = {"kind": "new_capability", "capability": cap, "targets": [], "quote": feedback, "maps_to": maps, "summary": CAP_SUMMARY[cap]}
    elif _FIX_WORDS.search(feedback) and maps:
        it = {"kind": "fix", "targets": ["uiux", "dev"] if _UI_WORDS.search(feedback) else ["dev"], "quote": feedback,
              "maps_to": maps, "summary": f"你提到的問題對應到現有的「{maps}」，屬於修正"}
    else:
        it = {"kind": "new_feature", "targets": [], "quote": feedback, "maps_to": None, "summary": "你提到的內容不在目前的範圍內，屬於新功能"}
    return {"items": [it], "summary": it["summary"]}


def _finalize(raw: dict, feedback: str, ctx: dict) -> dict:
    valid = _valid_maps(ctx)
    items = []
    for it in as_list(raw.get("items"))[:6]:
        if not isinstance(it, dict):
            continue
        kind = it["kind"] if isinstance(it.get("kind"), str) and it["kind"] in KINDS else "new_feature"
        quote = _fix_quote(it["quote"] if isinstance(it.get("quote"), str) else "", feedback)
        summary = it["summary"].strip()[:80] if isinstance(it.get("summary"), str) else ""
        maps, cap = None, capability_of(quote)
        if cap or kind == "new_capability":                # by code too: going online is never a fix the POC can do
            given = it.get("capability") if isinstance(it.get("capability"), str) else ""
            cap = cap or (given if given in CAP_SUMMARY else "unsupported")
            if kind != "new_capability":
                summary = CAP_SUMMARY[cap]
            m = it["maps_to"] if isinstance(it.get("maps_to"), str) else ""
            items.append({"kind": "new_capability", "capability": cap, "targets": [], "quote": quote,
                          "maps_to": valid.get(_norm(m)) or _guess_maps(quote + m, ctx), "summary": summary or CAP_SUMMARY[cap]})
            continue
        if kind == "fix":
            m = it["maps_to"] if isinstance(it.get("maps_to"), str) else ""
            maps = valid.get(_norm(m)) or _guess_maps(quote + m, ctx)
            if not maps:                                  # agreed rule: a fix must map to something that exists
                kind, summary = "new_feature", summary or "找不到對應的現有頁面或功能，當作新功能"
        targets = sorted({t for t in texts(it.get("targets")) if t in TARGETS}, key=["uiux", "dev"].index) if kind == "fix" else []
        if kind == "fix" and not targets:
            targets = ["uiux", "dev"]
        items.append({"kind": kind, "targets": targets, "quote": quote, "maps_to": maps,
                      "summary": summary or ("屬於現有功能的修正" if kind == "fix" else "屬於新功能")})
    if not items:                                         # nothing usable from the model: decided by code alone (online words too)
        cap = capability_of(feedback)
        items = [{"kind": "new_capability", "capability": cap, "targets": [], "quote": feedback.strip(),
                  "maps_to": _guess_maps(feedback, ctx), "summary": CAP_SUMMARY[cap]}] if cap else \
                [{"kind": "new_feature", "targets": [], "quote": feedback.strip(), "maps_to": None, "summary": "無法拆解回饋，當作新功能"}]
    fixes = [i for i in items if i["kind"] == "fix"]
    caps = [i for i in items if i["kind"] == "new_capability"]
    targets = [t for t in ("uiux", "dev") if any(t in i["targets"] for i in fixes)]
    kind = "fix" if fixes else "new_capability" if caps else "new_feature"
    summary = raw["summary"].strip()[:80] if isinstance(raw.get("summary"), str) else ""
    if not summary or (kind == "new_capability" and not raw_says_capability(raw)):
        summary = (fixes or caps or items)[0]["summary"]
    return {"kind": kind, "targets": targets, "summary": summary, "items": items,
            "capabilities": [{k: i[k] for k in ("capability", "quote", "summary", "maps_to")} for i in caps]}


def raw_says_capability(raw: dict) -> bool:
    """Did the model itself call any item new_capability? If not, its overall summary describes a fix / new feature: replace it."""
    return any(isinstance(i, dict) and i.get("kind") == "new_capability" for i in as_list(as_dict(raw).get("items")))


def run(state: dict) -> dict:
    """Never raises on the model's reply or on odd page data (PM 2026-12-21): a reply that is not an object, or a step that fails,
    falls back to the decision by code alone (capability words, else new_feature); only the model call itself may raise."""
    fb = state.get("user_feedback")
    feedback = fb.strip() if isinstance(fb, str) else ""
    ctx = guard(None, "回饋分流：整理頁面", _context, state, default=lambda: {"mvp": [], "pages": []})
    if not feedback:
        state["feedback_triage"] = {"kind": "new_feature", "targets": [], "summary": "沒有收到回饋內容", "items": [], "capabilities": []}
        return state
    user: dict[str, Any] = {"feedback": feedback, **ctx}
    raw = complete_json([{"role": "system", "content": SYSTEM}, {"role": "user", "content": json.dumps(user, ensure_ascii=False)}],
                        tier="cheap", agent=AGENT, state=state, max_tokens=1500, retries=1, escalate=False,
                        mock_response=_mock(feedback, ctx) if is_mock() else None)
    if isinstance(raw, list):                             # a one-item list around the object (seen with some models)
        raw = next((x for x in raw if isinstance(x, dict)), {})
    if not isinstance(raw, dict):
        log.warning("triage: the model reply is not an object (%s); deciding by code", type(raw).__name__)
        raw = {}
    out = guard(None, "回饋分流", _finalize, raw, feedback, ctx, default=lambda: _finalize({}, feedback, ctx))
    spec = as_dict(state.get("design_spec"))
    for it in out["items"]:
        it["at"] = guard(None, "回饋分流：對應頁面", named_pages, it["quote"], dicts(spec.get("pages")), dicts(spec.get("nav")),
                         default=list)
    state["feedback_triage"] = out
    return state
