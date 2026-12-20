"""Does an acceptance plan perform every action the criterion asks for? (PM rule, 2026-12-19, prj_a7a41c5c15 AC-4:
"點擊新增標籤按鈕並輸入「科技」後…且在搜尋框輸入「科技」時…" but the plan only typed into the search box once.)

  ac_actions(description) → [{"kind": "click"|"fill"|"select", "target": str}] in order (one entry per occurrence)
  missing_actions(description, steps, spec) → the actions no plan step performs (human-readable, for the re-plan prompt / note)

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


def missing_actions(description: str, steps: list[dict], spec: Optional[dict] = None) -> list[str]:
    """Actions of the criterion that no plan step performs. Each plan step can satisfy one action (fills are counted)."""
    used: set[int] = set()
    out = []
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
        if hit is None:
            verb = {"click": "點擊", "fill": "輸入", "select": "選擇"}[act["kind"]]
            out.append(f"{verb}「{act['target']}」")
        else:
            used.add(hit)
    return out
