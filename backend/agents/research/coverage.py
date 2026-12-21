"""Does an acceptance plan perform every action the criterion asks for? (PM rule, 2026-12-19, prj_a7a41c5c15 AC-4:
"點擊新增標籤按鈕並輸入「科技」後…且在搜尋框輸入「科技」時…" but the plan only typed into the search box once.)

  ac_actions(description) → [{"kind": "click"|"fill"|"select", "target": str}] in order (one entry per occurrence)
  missing_actions(description, steps, spec) → the actions no plan step performs (human-readable, for the re-plan prompt / note)
  insert_missing_clicks(description, steps, spec) → before running (PM 2026-12-21, club project AC-1 left unknown in the last
        round): a click the criterion names but the plan skipped is inserted by code when the spec page has that control;
        a section heading with that text needs no click (its content is already on the page); only the rest stays missing

Not checked: things a browser cannot do (選取文字, 說出…, 拍照: the plan clicks the trigger instead, see acceptance rule 8).
"""
from __future__ import annotations

import re
from typing import Optional

from .locators import NTH_RE, label_of, spec_page, _route_at

_CLICK_VERB = r"(?:點擊|點選|點一下|點按|按下|按一下|輕觸|按(?![鈕鍵住]))"
_FILL_VERB = r"(?:輸入|填入|填寫|鍵入|打上)"
_SELECT_VERB = r"(?:選擇|勾選|切換到|切換至|篩選)"
_NOUN = r"(?:按鈕|按鍵|鈕|卡片|連結|圖示|選項|分頁|標籤頁)"

_CLICK_Q = re.compile(_CLICK_VERB + r"[^「」，。；、並後]{0,8}?「([^「」]{1,30})」")
_CLICK_BARE = re.compile(_CLICK_VERB + r"\s*([^「」，。；、\s並和後的]{1,10}?)" + _NOUN)
_FILL_Q = re.compile(_FILL_VERB + r"[^「」，。；]{0,8}?「([^「」]{1,40})」")
_SELECT_Q = re.compile(_SELECT_VERB + r"[^「」，。；]{0,6}?「([^「」]{1,30})」")
_VOICEISH = re.compile(r"麥克風|語音|錄音")      # also matches the ai_result voice button (ai-voice-btn) via "voice" in the selector
_CAMERAISH = re.compile(r"拍照|拍攝|相機")


_PASSIVE = re.compile(r"(被|自動|會|已|將|就)$")
# testids of Dev B's shared component controls → (component type, spec keys holding the button text, default text)
_COMP_TESTIDS = {
    "ai-btn": ("ai_result", ("button_label",), "產生 AI 回覆"), "ai-save": ("ai_result", ("save_label",), "存起來"),
    "export-btn": ("export_download", ("label",), "匯出"), "export-copy": ("export_download", (), "複製內容"),
    "copy-btn": ("copy_button", ("label",), "複製"), "tag-add": ("tag_editor", ("add_label",), "新增標籤"),
    "voice-btn": ("voice_input", ("label",), "按住說話"), "voice-retry": ("voice_input", ("retry_label",), "重新講一次"),
    "photo-btn": ("photo_capture", ("label",), "拍照辨識"), "photo-pick": ("photo_capture", ("file_label",), "從相簿或檔案選擇照片"),
    "nav-back": ("navbar", (), "返回"), "action-btn": ("action_button", ("label",), ""),
    "ai-voice-btn": ("ai_result", (), "按住說話"), "ai-replay": ("ai_result", (), "重新播放"), "ai-stop": ("ai_result", (), "停止"),
}


def ac_actions(description: str) -> list[dict]:
    d = description or ""
    found: list[tuple[int, dict]] = []
    taken: list[tuple[int, int]] = []
    claimed: set[tuple[int, int]] = set()
    quotes = [(m.start(), m.end()) for m in re.finditer(r"「[^「」]*」", d)]

    def add(m: re.Match, kind: str, target: str) -> None:
        if any(a <= m.start() < b for a, b in taken) or any(a < m.start() < b for a, b in quotes):
            return                                    # already matched, or inside quoted UI copy (「…請點擊下方按鈕…」)
        if kind == "fill" and (_PASSIVE.search(d[max(0, m.start() - 2):m.start()]) or re.search(r"被|自動", m.group(0).split("「")[0])):
            return                                    # 「被填入／自動填入「X」」 is a result, not something the user does
        q = (m.start(1), m.end(1)) if m.re.groups and "「" in m.group(0) else None
        if q and q in claimed:
            return                                    # 「在篩選下拉選單點擊「X」」: one quoted target is one action (test6 AC-8)
        if q:
            claimed.add(q)
        taken.append((m.start(), m.end()))
        found.append((m.start(), {"kind": kind, "target": target.strip()}))

    for m in _CLICK_Q.finditer(d):
        gap = m.group(0)[:m.group(0).index("「")]
        if re.search(_FILL_VERB + "|" + _SELECT_VERB, gap):
            continue                                  # 「點擊搜尋框輸入「X」」: X is typed (test6 AC-3), _FILL_Q takes it
        add(m, "click", m.group(1))
    for m in _CLICK_BARE.finditer(d):
        add(m, "click", m.group(1))
    for m in _FILL_Q.finditer(d):
        add(m, "fill", m.group(1))
    for m in _SELECT_Q.finditer(d):
        add(m, "select", m.group(1))
    return [a for _, a in sorted(found, key=lambda x: x[0])]


def _n(t: str) -> str:
    return re.sub(r"[\s「」\"'（）()]", "", str(t or "")).lower()


def _click_matches(target: str, st: dict, spec: Optional[dict], route: str) -> bool:
    sel = NTH_RE.sub("", str(st.get("selector") or ""))
    t = _n(target)
    lab = _n(label_of(sel))
    if t and (t in _n(sel) or (lab and (lab in t or t in lab))):
        return True
    lang = re.search(r"lang-(?:option|switch)-(zh|nan)\b", sel)       # the 國語／台語 gate and navbar switch (template, Dev B)
    if lang and t in ({"zh": ("國語", "華語", "中文"), "nan": ("台語", "臺語", "閩南語", "台灣話")}[lang.group(1)]):
        return True
    comps_all = [c for p in (spec or {}).get("pages") or [] for c in p.get("components") or [] if isinstance(c, dict)]
    if _VOICEISH.search(target) and (re.search(r"voice", sel) or any(
            c.get("type") == "voice_input" and lab and lab in _n(c.get("label")) for c in comps_all)):
        return True
    if _CAMERAISH.search(target) and (re.search(r"photo", sel) or any(
            c.get("type") == "photo_capture" and lab and lab in _n(c.get("label")) for c in comps_all)):
        return True
    ct = re.search(r"(?:testid=|data-testid=\"?)(" + "|".join(map(re.escape, _COMP_TESTIDS)) + r")\b", sel)
    if ct:                                           # a shared component's own control (ai-btn, export-btn…): its label is in the spec
        ctype, keys, default = _COMP_TESTIDS[ct.group(1)]
        for c in comps_all:
            if c.get("type") == ctype:
                labels = [_n(c.get(k)) for k in keys if c.get(k)] or [_n(default)]
                if ct.group(1) == "ai-voice-btn" and isinstance(c.get("voice"), dict) and c["voice"].get("label"):
                    labels = [_n(c["voice"]["label"])]
                if t and any(x and (t in x or x in t) for x in labels):
                    return True
    m = re.search(r"data-testid=\"?([\w\-]+)-(\w+)-(\d+)", sel) or re.search(r"^testid=([\w\-]+)-(\w+)-(\d+)$", sel)
    if m and spec:                                   # a click inside a spec component whose texts contain the target
        _, page = spec_page(spec, route)
        comps = (page or {}).get("components") or []
        n = int(m.group(3))
        if n < len(comps):
            blob = _n(str(comps[n]))
            return bool(t) and t in blob
    return False


def _verb(act: dict) -> str:
    return {"click": "點擊", "fill": "輸入", "select": "選擇"}[act["kind"]] + f"「{act['target']}」"


def _hits(description: str, steps: list[dict], spec: Optional[dict]) -> list[tuple[dict, Optional[int]]]:
    """Each action of the criterion with the plan step that performs it (None = no step does). One step serves one action."""
    used: set[int] = set()
    out: list[tuple[dict, Optional[int]]] = []
    for act in ac_actions(description):
        hit = None
        for i, st in enumerate(steps):
            if i in used:
                continue
            a = st.get("action")
            if act["kind"] == "fill" and a == "fill" and _n(act["target"]) and _n(act["target"]) in _n(st.get("value")):
                hit = i
            elif act["kind"] == "select" and ((a == "select" and _n(act["target"]) in _n(st.get("value")))
                                              or (a == "click" and _click_matches(act["target"], st, spec, _route_at(steps, i)))):
                hit = i
            elif act["kind"] == "click" and a == "click" and _click_matches(act["target"], st, spec, _route_at(steps, i)):
                hit = i
            if hit is not None:
                break
        if hit is not None:
            used.add(hit)
        out.append((act, hit))
    return out


def missing_actions(description: str, steps: list[dict], spec: Optional[dict] = None, needless: Optional[list[str]] = None) -> list[str]:
    """Actions of the criterion that no plan step performs. Each plan step can satisfy one action (fills are counted).
    needless: actions insert_missing_clicks found need no click (a section heading) — not reported."""
    skip = set(needless or [])
    return [_verb(a) for a, h in _hits(description, steps, spec) if h is None and _verb(a) not in skip]


# keys whose text is a control (a button) whatever the component type; "label" only for component types that are controls
_CONTROL_KEYS = ("button_label", "submit_label", "save_label", "retry_label", "add_label", "file_label")
_CONTROL_TYPES = {"button", "action_button", "photo_capture", "voice_input", "copy_button", "export_download", "link", "fab",
                  "share_button", "tab", "toggle"}
_ITEM_LISTS = ("actions", "row_actions", "buttons", "items_actions")
_HEADING_TYPES = {"section_title", "page_title", "hero", "heading", "title"}


def _same(target: str, label: str) -> int:
    """2 = same text, 1 = one contains the other (≥ 2 chars: 「新增活動」 ↔ 「＋ 新增活動」), 0 = different."""
    t, l = _n(target), _n(label)
    if not t or not l:
        return 0
    if t == l:
        return 2
    return 1 if min(len(t), len(l)) >= 2 and (t in l or l in t) else 0


def page_controls(spec: Optional[dict], route: str) -> list[tuple[str, str]]:
    """(label, selector) of the controls the spec puts on this page (component buttons, form submits, row / card actions, the
    navbar's back button) and the app's nav entries."""
    out: list[tuple[str, str]] = []
    _, page = spec_page(spec, route)
    for c in (page or {}).get("components") or []:
        if not isinstance(c, dict):
            continue
        for k in _CONTROL_KEYS:
            if isinstance(c.get(k), str) and c[k].strip():
                out.append((c[k].strip(), f"role=button[name={c[k].strip()}]"))
        if c.get("type") in _CONTROL_TYPES and isinstance(c.get("label"), str) and c["label"].strip():
            out.append((c["label"].strip(), f"role=button[name={c['label'].strip()}]"))
        for key in _ITEM_LISTS:
            for a in c.get(key) or [] if isinstance(c.get(key), list) else []:
                if isinstance(a, dict) and isinstance(a.get("label"), str) and a["label"].strip():
                    out.append((a["label"].strip(), f"text={a['label'].strip()}"))
        if c.get("type") == "navbar" and isinstance(c.get("back"), dict):
            out.append((str(c["back"].get("label") or "返回"), "testid=nav-back"))
    for n in (spec or {}).get("nav") or []:
        if isinstance(n, dict) and isinstance(n.get("label"), str) and n["label"].strip():
            out.append((n["label"].strip(), f"role=link[name={n['label'].strip()}]"))
    return out


def page_headings(spec: Optional[dict], route: str) -> list[str]:
    """Texts that title a part of the page (section titles, the navbar title, hero titles): shown, not clicked."""
    _, page = spec_page(spec, route)
    out = []
    for c in (page or {}).get("components") or []:
        if not isinstance(c, dict):
            continue
        if c.get("type") in _HEADING_TYPES:
            out += [str(c[k]) for k in ("text", "title", "heading") if isinstance(c.get(k), str) and c[k].strip()]
        elif c.get("type") == "navbar" and isinstance(c.get("title"), str):
            out.append(c["title"])
    return out


def insert_missing_clicks(description: str, steps: list[dict], spec: Optional[dict]) -> tuple[list[dict], list[str], list[str]]:
    """(steps, inserted, needless): every click the criterion names that no plan step performs gets a click step, placed before the
    step of the criterion's next action (or after the previous one), when the spec page at that point has a control with that
    text. A heading with that text (「新增活動」 as a section title above an inline form) needs no click: listed in needless.
    Anything else stays missing (a control the spec lacks is the spec's — ownership.decide)."""
    steps = [dict(st) for st in steps or [] if isinstance(st, dict)]
    inserted: list[str] = []
    needless: list[str] = []
    tried: set[str] = set()
    for _ in range(8):
        hits = _hits(description, steps, spec)
        k = next((i for i, (a, h) in enumerate(hits) if h is None and a["kind"] == "click" and _verb(a) not in tried), None)
        if k is None:
            break
        act = hits[k][0]
        tried.add(_verb(act))
        before = next((h for _, h in reversed(hits[:k]) if h is not None), None)
        after = next((h for _, h in hits[k + 1:] if h is not None), None)
        if after is not None and (before is None or after > before):
            pos = after
        elif before is not None:
            pos = before + 1
        else:
            pos = 1 if steps and steps[0].get("action") == "goto" else 0
        route = _route_at(steps, pos)
        found = sorted(((_same(act["target"], lab), sel) for lab, sel in page_controls(spec, route)), key=lambda x: -x[0])
        best = found[0][0] if found else 0                 # a control with that text wins over a heading with it
        head = max((_same(act["target"], h) for h in page_headings(spec, route)), default=0)
        if best:
            steps.insert(pos, {"action": "click", "selector": found[0][1], "expect_change": True,
                               "note": f"auto: 條件要點擊「{act['target']}」，計畫漏了，依設計規格的按鈕補上"})
            inserted.append(_verb(act))
        elif head:
            needless.append(_verb(act))
    return steps, inserted, needless
