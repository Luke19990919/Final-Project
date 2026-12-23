"""Does an acceptance plan perform every action the criterion asks for? (PM rule, 2026-12-19, prj_a7a41c5c15 AC-4:
"點擊新增標籤按鈕並輸入「科技」後…且在搜尋框輸入「科技」時…" but the plan only typed into the search box once.)

  ac_actions(description) → [{"kind": "click"|"fill"|"select", "target": str}] in order (one entry per occurrence); a value set
                           with 「改成／設為…「X」」 is a fill with "set": True (a select or a click on X performs it too)
  missing_actions(description, steps, spec) → the actions no plan step performs (human-readable, for the re-plan prompt / note)
  insert_missing_clicks(description, steps, spec) → before running (PM 2026-12-21, club project AC-1 left unknown in the last
        round): a click the criterion names but the plan skipped is inserted by code when the spec page has that control;
        a section heading with that text needs no click (its content is already on the page); only the rest stays missing

  speech_lines(description) / use_speech(description, steps) → PM 2026-12-21 (prj_e99542537a AC-1/AC-2): a criterion that says
        「說／語音輸入「X」」 is run through Dev B's simulated-speech entry, one {"action": "speak", "value": X} step (the tool calls
        window.__i2pSimulateSpeech(X), the same path as a real recognition). Mic clicks / holds and the plan typing X itself are
        replaced; the chat's 送出 right after them goes too (what was heard is handled by the component). The speak step covers
        the criterion's 「點擊麥克風」 and 「輸入「X」」.
  autosaves(spec, route) / saved_not_filled(steps, spec) → Dev B 2026-12-21: a chat_home or a voice_input with fields saves the
        record as soon as every required field was heard (「已記下 ✓」, the list shows it; only a missing field gives 「還差…」), so
        nothing is left in the input box: an assert_value after the line is said becomes an assert_text of the same value.

Not checked: things a browser cannot do (選取文字, 拍照: the plan clicks the trigger instead, see acceptance rule 8).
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
# 「把每月預算改成「100」並按「儲存」」: setting a value is typing it too (PM 12/22, claude1 prj_31867994e3 AC-6/7). Only in the
# action part (before the first 「後」; with no 「後」, only 「把／將 X 改成「Y」」): 「按「完成」後，狀態改成「已完成」」 is a result.
_SET_VERB = r"(?:改成|改為|改到|設成|設為|設定為|設定成|調成|調為|調整為|調整成|調到|調高到|調低到)"
_SET_Q = re.compile(_SET_VERB + r"[^「」，。；]{0,4}?「([^「」]{1,40})」")
_SELECT_Q = re.compile(_SELECT_VERB + r"[^「」，。；]{0,6}?「([^「」]{1,30})」")
_VOICEISH = re.compile(r"麥克風|語音|錄音")      # also matches the ai_result voice button (ai-voice-btn) via "voice" in the selector
_VOICE_SEL = re.compile(r"voice|(?<![a-z])mic", re.I)      # voice-btn, ai-voice-btn, chat-mic (chat_home's 麥克風)
_CAMERAISH = re.compile(r"拍照|拍攝|相機")

SPEAK = "speak"                                   # Dev B's step: window.__i2pSimulateSpeech(value) (shot.mjs); agreed 2026-12-21
_SPEECH_Q = re.compile(r"(語音輸入|用語音說?|語音說|口述|用說的|說出|說(?![明服])|講出|講(?![座義解])|唸出|唸|念出)"
                       r"[^「」，。；]{0,8}?「([^「」]{1,60})」")
# the app is the one speaking (「AI 會說「…」」「系統回覆說」「朗讀「…」」); talking TO it (「對 AI 說「…」」) is user input
_APP_SPEAKS = re.compile(r"(?:(?:AI|ＡＩ|助理|機器人|系統|App|程式)\s*(?:會|就|自動|再)?\s*(?:語音)?|回覆|回答|回應|朗讀|播放|自動|會)\s*$", re.I)
_MIC_TARGET = re.compile(r"麥克風|錄音|按住說話|^語音(?:輸入)?(?:按鈕|按鍵|鈕|鍵)?$")
_MIC_STEP = re.compile(r"(?<![a-z])mic|voice-btn|麥克風|按住說話|錄音|🎤|🎙", re.I)
_SEND_STEP = re.compile(r"chat-send|name=送出|text=送出|^送出$", re.I)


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
    "reminder-test-btn": ("reminder", ("test_label",), "測試提醒"), "reminder-confirm": ("reminder", ("confirm.label",), ""),
    "reminder-snooze": ("reminder", ("snooze.label",), "等一下再提醒"),
}
# reminder (UIUX / Dev B 12/23): its buttons as (spec key, default text, testid) for page_controls
_REMINDER_BUTTONS = (("test_label", "測試提醒", "reminder-test-btn"), ("confirm.label", "", "reminder-confirm"),
                     ("snooze.label", "等一下再提醒", "reminder-snooze"))


def _key(c: dict, path: str):
    """c["a"]["b"] for "a.b" (None when missing)."""
    for k in path.split("."):
        c = c.get(k) if isinstance(c, dict) else None
    return c


def ac_actions(description: str) -> list[dict]:
    d = description or ""
    found: list[tuple[int, dict]] = []
    taken: list[tuple[int, int]] = []
    claimed: set[tuple[int, int]] = set()
    quotes = [(m.start(), m.end()) for m in re.finditer(r"「[^「」]*」", d)]

    def add(m: re.Match, kind: str, target: str, **extra) -> None:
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
        found.append((m.start(), {"kind": kind, "target": target.strip(), **extra}))

    for m in _CLICK_Q.finditer(d):
        gap = m.group(0)[:m.group(0).index("「")]
        if re.search(_FILL_VERB + "|" + _SELECT_VERB, gap):
            continue                                  # 「點擊搜尋框輸入「X」」: X is typed (test6 AC-3), _FILL_Q takes it
        add(m, "click", m.group(1))
    for m in _CLICK_BARE.finditer(d):
        add(m, "click", m.group(1))
    for m in _FILL_Q.finditer(d):
        add(m, "fill", m.group(1))
    after = re.search(r"後", d)
    for m in _SET_Q.finditer(d):
        clause = re.split(r"[，。；,]", d[:m.start()])[-1]
        if (m.start() < after.start()) if after else bool(re.search(r"[把將]", clause)):   # no 「後」: only 「把 X 改成「Y」」
            add(m, "fill", m.group(1), set=True)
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
    if _VOICEISH.search(target) and (_VOICE_SEL.search(sel) or any(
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
                labels = [_n(_key(c, k)) for k in keys if isinstance(_key(c, k), str) and _key(c, k).strip()] or [_n(default)]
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
    speaks = [i for i, st in enumerate(steps) if st.get("action") == SPEAK]
    for act in ac_actions(description):
        if act["kind"] == "click" and speaks and _MIC_TARGET.search(_n(act["target"])):
            out.append((act, speaks[0]))              # the speech entry stands in for pressing the mic (not used up: it also types)
            continue
        hit = None
        for i, st in enumerate(steps):
            if i in used:
                continue
            a = st.get("action")
            if act["kind"] == "fill" and a in ("fill", SPEAK) and _n(act["target"]) and _n(act["target"]) in _n(st.get("value")):
                hit = i
            elif act.get("set") and ((a == "select" and _n(act["target"]) and _n(act["target"]) in _n(st.get("value")))
                                     or (a == "click" and _click_matches(act["target"], st, spec, _route_at(steps, i)))):
                hit = i                                # 「把字體調成「大」」: typed, picked from a list or pressed are all fine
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
        if c.get("type") == "reminder":
            for k, default, tid in _REMINDER_BUTTONS:
                lab = _key(c, k)
                lab = lab.strip() if isinstance(lab, str) and lab.strip() else default
                if lab:
                    out.append((lab, f"testid={tid}"))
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


# ------------------------------------------------------------------ simulated speech (PM 2026-12-21)
def speech_lines(description: str) -> list[str]:
    """What the criterion has the USER say, in order: 「說／講／唸／語音輸入／用說的…「X」」. Lines the app says (「AI 回覆說「…」」,
    朗讀／播放) are not input. After the first 「後」 only a continued action counts (「…後，再說「Y」」)."""
    d = description or ""
    cut = re.search(r"後[，,、]?", d)
    out: list[str] = []
    for m in _SPEECH_Q.finditer(d):
        before = d[max(0, m.start() - 6):m.start()]
        app = _APP_SPEAKS.search(before)
        if app and not re.search(r"[對跟向和給]\s*$", before[:app.start()]):
            continue
        if cut and m.start() >= cut.end() and not re.search(r"(?:再|接著|然後|並且?|又)\s*$", d[max(0, m.start() - 3):m.start()]):
            continue
        x = m.group(2).strip()
        if x and x not in out:
            out.append(x)
    return out


def _sel_label(sel: str) -> str:
    """label_of, plus a CSS [name="…"] / [aria-label="…"] (the planner writes button[name="…"] for chips)."""
    m = re.search(r"""(?:name|aria-label)\*?=\s*["']?([^"'\]]+)""", sel or "")
    return label_of(sel) or (m.group(1).strip() if m else "")


def _micish(st: dict) -> bool:
    sel = str(st.get("selector") or "")
    return st.get("action") in ("click", "hold") and bool(_MIC_STEP.search(sel) or _MIC_STEP.search(_sel_label(sel)))


def _sendish(st: dict) -> bool:
    sel = str(st.get("selector") or "")
    return st.get("action") == "click" and bool(_SEND_STEP.search(sel) or _SEND_STEP.search(_sel_label(sel)))


def use_speech(description: str, steps: list[dict]) -> tuple[list[dict], list[str]]:
    """(steps, spoken lines): each line the criterion says goes in through one speak step (plus a short wait for the component to
    save and show it). It takes the place of the plan's mic click / hold or of the plan typing that line itself (and the chat's
    送出 right after either); with neither, it goes before the first assertion. Plans that already speak the line are left alone.
    A click on a canned sample sentence (≥ 12 chars) that already contains a result string is dropped: it would pass by itself
    (test8 round 1 AC-2 clicked 「我要手動新增紀錄…薪水，金額30000元…」 instead of saying 「發薪水三萬」)."""
    steps = [dict(st) for st in steps or [] if isinstance(st, dict)]
    done: list[str] = []
    lines = speech_lines(description)
    cut = re.search(r"後[，,、]?", description or "")
    results = [_n(q) for q in re.findall(r"「([^「」]+)」", description[cut.end():])] if cut else []
    if lines and results:                              # a canned sample sentence that already holds the result would pass by itself
        steps = [st for st in steps if not (st.get("action") == "click" and len(_n(_sel_label(str(st.get("selector") or "")))) >= 12
                                            and any(r and r in _n(_sel_label(str(st.get("selector") or ""))) for r in results))]
    for x in lines:
        if any(st.get("action") == SPEAK and _n(st.get("value")) == _n(x) for st in steps):
            continue
        pos: Optional[int] = None
        k = next((i for i, st in enumerate(steps) if st.get("action") == "fill" and _n(st.get("value")) == _n(x)), None)
        if k is not None:                              # the plan typed what should be said: replaced
            steps.pop(k)
            pos = k
            if k < len(steps) and _sendish(steps[k]):
                steps.pop(k)
        m = next((i for i, st in enumerate(steps) if _micish(st)), None)
        if m is not None:                              # a browser cannot talk into the mic: the speech entry does it
            steps.pop(m)
            pos = m if pos is None else min(pos, m)
            if m < len(steps) and _sendish(steps[m]):
                steps.pop(m)
        if pos is None:
            first_assert = next((i for i, st in enumerate(steps) if str(st.get("action") or "").startswith("assert")), len(steps))
            pos = max(first_assert, 1 if steps and steps[0].get("action") == "goto" else 0)
        steps[pos:pos] = [{"action": SPEAK, "value": x, "note": f"auto: 條件要說「{x}」，用模擬語音入口送出（不點麥克風等辨識）"},
                          {"action": "wait", "value": "800", "note": "auto"}]
        done.append(x)
    return steps, done


# ------------------------------------------------------------------ voice entries that save by themselves (Dev B 2026-12-21)
SAVED_TEXT = "已記下"          # the template's fixed line once a spoken / chatted record is saved (「已記下 ✓」)


def autosaves(spec: Optional[dict], route: str) -> bool:
    """The page's chat_home, or a voice_input with fields, saves the record by itself once every required field was heard
    (「已記下 ✓」, undo for 5 s, the list shows it at once) instead of leaving the words in the form. auto_save:false turns it off;
    a single-field voice_input (target only) and a form for another record (?ref=) never save by themselves."""
    if "ref=" in str(route or ""):
        return False
    _, page = spec_page(spec, str(route or "/").split("?", 1)[0])
    return any(isinstance(c, dict) and c.get("auto_save") is not False
               and (c.get("type") == "chat_home" or (c.get("type") == "voice_input" and c.get("fields")))
               for c in (page or {}).get("components") or [])


def saved_not_filled(steps: list[dict], spec: Optional[dict]) -> tuple[list[dict], list[str]]:
    """(steps, values): after a line is said (a speak step, or the mic) on a page whose entry saves by itself, the words are not left
    in the input box — the entry shows 「已記下 ✓」 with each 欄位＝值 and the list gets the row (with a field missing, 「已幫你填好：
    欄位＝值。還差…」 shows the values too). An assert_value of a value there could only fail, so it becomes an assert_text of the same
    value. PM 2026-12-21: a voice criterion never expects 「說完後輸入框填入 X」."""
    steps = [dict(st) for st in steps or [] if isinstance(st, dict)]
    said = next((i for i, st in enumerate(steps) if st.get("action") == SPEAK or (st.get("action") == "click" and _micish(st))), None)
    if said is None or not autosaves(spec, _route_at(steps, said)):
        return steps, []
    out: list[str] = []
    for st in steps[said + 1:]:
        v = str(st.get("value") or "").strip()
        if st.get("action") == "assert_value" and v:
            st.clear()
            st.update({"action": "assert_text", "value": v,
                       "note": f"auto: 說完必填齊了會直接存（「{SAVED_TEXT}」），輸入框不會留著「{v}」：改看畫面上記下的內容"})
            out.append(v)
    return steps, out


# ------------------------------------------------------------------ who understood the spoken line: the AI or the POC's rules (PM 12/21)
AI_FILL_INIT = "window.__I2P_FILL__ = true;"      # Dev B: an automated browser calls /_fill (the AI) only with this set


def rules_heard(steps: list[dict], res: dict, ai_on: bool) -> Optional[str]:
    """Why the line a criterion says was understood by the POC's rules instead of the AI (None: the AI did it, or nothing was said,
    or the run broke before the speech). Mock / CI never turn the AI on; in live the speak step's result may report
    {"fill": {"source": "ai"|"rules", "reason"}} (Dev B) — a missing report counts as the AI."""
    said_at = [i for i, st in enumerate(steps or []) if isinstance(st, dict) and st.get("action") == SPEAK]
    if not said_at:
        return None
    rs = {int(s.get("index", k)): s for k, s in enumerate(res.get("steps") or []) if isinstance(s, dict)}
    broke = [i for i, s in rs.items() if s.get("ok") is False and not str(s.get("action") or "").startswith("assert")]
    if broke and min(broke) < said_at[0]:
        return None                                   # something before the line failed: not about understanding it
    if not ai_on:
        return "這次驗收沒有開 AI 填欄位（mock／CI），這句話由 POC 的規則理解"
    for i in said_at:
        f = (rs.get(i) or {}).get("fill")
        if isinstance(f, dict) and f.get("source") not in (None, "ai"):
            return f"AI 填欄位這次沒有用上（{str(f.get('reason') or f.get('source'))[:60]}），這句話由 POC 的規則理解"
    return None
