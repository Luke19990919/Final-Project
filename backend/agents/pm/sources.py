"""Step 2 (0→1): where each requirement came from (the user or an AI guess), the draft table during Q&A, skipped questions.

No model calls. The model proposes values and sources inside the calls #0 already makes (DECIDE → draft, BRIEF → field_sources /
assumptions); this module only enforces the rules the screen depends on:
  * a field whose question the user skipped is never "user" (skipped = not said yet; an assumption there is an AI guess);
  * "user" needs some sign the user said it: they answered a question for that field, or the value shares words with what they wrote;
  * an empty value has no source (the screen shows 「還沒說」); an unknown source stays None (no tag; never guessed as ai_guess).
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Optional

SKIP = "__skip__"

# Same keys, order and labels as backend/app/brief_draft.ROWS (copied: agents do not import backend.app).
DRAFT_ROWS = [("pain_points", "想解決的問題"), ("target_users", "目標客群"), ("alternative", "現有替代方案"),
              ("demand", "需求假設"), ("business", "商業假設"), ("research_method", "研究方法"),
              ("decision_rule", "判定條件"), ("must_have", "必要功能"), ("constraints", "限制與假設")]
FIELDS = tuple(f for f, _ in DRAFT_ROWS)
BRIEF_FIELDS = ("target_users", "pain_points", "must_have", "constraints")      # IdeaBrief list fields that carry a source tag
KINDS = ("alternative", "demand", "business", "research_method", "decision_rule")  # Assumption.kind
MAX_ASSUMPTIONS = 8

_PUNCT = re.compile(r"[\s\u3000，。、！？；：,.!?;:「」『』（）()【】\[\]\"'／/·・…—\-]+")
_STOP = {"使用", "可以", "一個", "這個", "我們", "他們", "需要", "希望", "想要", "就是", "什麼", "時候", "如果", "因為", "所以"}


def is_skip(v: Any) -> bool:
    return isinstance(v, str) and v.strip() == SKIP


def norm(t: Any) -> str:
    return _PUNCT.sub("", str(t or "")).lower()


def _grams(t: str) -> set[str]:
    s = norm(t)
    return {s[i:i + 2] for i in range(len(s) - 1)} - _STOP


def mentions(value: Any, user_text: str) -> bool:
    """Does the value share enough words with what the user wrote? (weak, on purpose: it only blocks a blatant 「user」)."""
    items = value if isinstance(value, (list, tuple)) else [value]
    u = norm(user_text)
    ug = _grams(user_text)
    for it in items:
        v = norm(it)
        if not v:
            continue
        if len(v) <= 3:
            if v in u:
                return True
            continue
        g = _grams(v)
        if len(g & ug) >= (1 if len(g) <= 3 else 2):
            return True
    return False


def ai_items(value: Any, user_text: str) -> list[str]:
    """With several values (a LIST: a string is one phrase even with 、 inside), the ones the user never said — but only when the
    user did say some of them (the user picked 2 options, the AI added a 3rd). All unsaid → [] (a paraphrase is judged by settle's
    usual rule)."""
    if not isinstance(value, (list, tuple)):
        return []
    items = [str(x).strip() for x in value if str(x).strip()]
    if len(items) < 2:
        return []
    unsaid = [x for x in items if not mentions(x, user_text)]
    return unsaid if len(unsaid) < len(items) else []


def _text(v: Any) -> Optional[str]:
    if isinstance(v, (list, tuple)):
        v = "、".join(str(x).strip() for x in v if str(x).strip())     # several values: one string joined with 「、」 (contract)
    v = v.strip() if isinstance(v, str) else (None if v is None else str(v))
    return v or None


# ---------------------------------------------------------------- history views
def skipped_fields(history: Iterable[dict]) -> set[str]:
    out = set()
    for h in history:
        qs = {q.get("id"): q for q in h.get("questions") or []}
        for qid in h.get("skipped") or []:
            f = (qs.get(qid) or {}).get("field")
            if f:
                out.add(f)
    return out


def answered_fields(history: Iterable[dict]) -> set[str]:
    out = set()
    for h in history:
        ans = h.get("answers") or {}
        for q in h.get("questions") or []:
            if q.get("field") and str(ans.get(q.get("id"), "")).strip() and not is_skip(ans.get(q.get("id"))):
                out.add(q["field"])
    return out


def skipped_questions(history: Iterable[dict]) -> list[dict]:
    out = []
    for h in history:
        qs = {q.get("id"): q for q in h.get("questions") or []}
        out += [qs[i] for i in h.get("skipped") or [] if i in qs]
    return out


def repeats_skipped(q: dict, history: list[dict]) -> bool:
    """A new question that asks again what the user skipped (same field, or the same wording)."""
    t = norm(q.get("text"))
    for s in skipped_questions(history):
        if (q.get("field") and q.get("field") == s.get("field")) or (t and t == norm(s.get("text"))):
            return True
    return False


# ---------------------------------------------------------------- rules
def settle(field: str, value: Any, source: Any, *, skipped: set[str], answered: set[str], user_text: str,
           assume: bool = False) -> tuple[Optional[str], Optional[str]]:
    """(value, source) after the rules. assume=True (start_now, or the field was skipped): an untagged value becomes ai_guess."""
    val = _text(value)
    if not val:
        return None, None
    src = source if source in ("user", "ai_guess") else None
    if field in skipped and src == "user":
        src = "ai_guess"
    if src == "user" and field not in answered and not mentions(value, user_text):
        src = "ai_guess"
    if src == "user" and ai_items(value, user_text):         # several values and some the user never said: never "user"
        src = "ai_guess"
    if src is None and (assume or field in skipped) and not (field in answered or mentions(value, user_text)):
        src = "ai_guess"
    return val, src


def draft(raw: Any, history: list[dict], user_text: str) -> dict:
    """The draft table from the DECIDE call's `draft` → {"rows":[{field,label,value,source,editable}], "missing":n} (fixed 9 rows)."""
    raw = raw if isinstance(raw, dict) else {}
    sk, ans = skipped_fields(history), answered_fields(history)
    rows = []
    for field, label in DRAFT_ROWS:
        cell = raw.get(field)
        value, source = (cell.get("value"), cell.get("source")) if isinstance(cell, dict) else (cell, None)
        extra = ai_items(value, user_text) if value else []
        value, source = settle(field, value, source, skipped=sk, answered=ans, user_text=user_text)
        row = {"field": field, "label": label, "value": value, "source": source, "editable": True}
        if extra and value:
            row["ai_items"] = extra                       # the values in a multi-value row that the AI added (the row is ai_guess)
        rows.append(row)
    return {"rows": rows, "missing": sum(1 for r in rows if r["value"] is None)}


def apply_to_brief(brief: Any, history: list[dict], user_text: str, start_now: bool = False) -> None:
    """Enforce the rules on IdeaBrief.field_sources and .assumptions (in place)."""
    sk, ans = skipped_fields(history), answered_fields(history)
    given = dict(brief.field_sources or {})
    fs: dict[str, str] = {}
    for f in BRIEF_FIELDS:
        value = getattr(brief, f, None)
        _, src = settle(f, value, given.get(f), skipped=sk, answered=ans, user_text=user_text, assume=start_now)
        if src:
            fs[f] = src
    for f, src in given.items():                       # other fields the model tagged (title, one_liner, nice_to_have…): same rules
        if f not in fs and f not in BRIEF_FIELDS and hasattr(brief, f):
            _, s = settle(f, getattr(brief, f), src, skipped=sk, answered=ans, user_text=user_text, assume=start_now)
            if s:
                fs[f] = s
    brief.field_sources = fs
    extra = {f: ai_items(getattr(brief, f, None), user_text) for f in list(BRIEF_FIELDS) + [f for f in fs if f not in BRIEF_FIELDS]}
    extra = {f: v for f, v in extra.items() if v}
    for f in extra:
        fs[f] = "ai_guess"                             # a field with any AI-added item is never "user" as a whole
    if hasattr(brief, "ai_items"):
        brief.ai_items = extra                         # which items the AI added, so the screen can mark them one by one
    kept = []
    for a in brief.assumptions or []:
        if a.kind not in KINDS:
            continue
        text, src = settle(a.kind, a.text, a.source, skipped=sk, answered=ans, user_text=user_text, assume=True)
        if not text:
            continue
        a.text, a.source = text, src or "ai_guess"
        kept.append(a)
    for i, a in enumerate(kept[:MAX_ASSUMPTIONS], 1):
        a.id = f"AS-{i}"
    brief.assumptions = kept[:MAX_ASSUMPTIONS]


_TITLE_SPLIT = re.compile(r"[：:－—|｜，,（(]")


def short_title(title: str, acs: Iterable[Any], user_text: str, limit: int = 12) -> str:
    """The brief title doubles as the sidebar's short project name. Too long → the part before the first separator,
    but only when no AC quotes the full title and the user did not write it (the design copies quoted names verbatim)."""
    t = (title or "").strip()
    if len(t) <= limit or t in (user_text or ""):
        return t
    if any(t in str(getattr(a, "description", "") or "") for a in acs):
        return t
    head = _TITLE_SPLIT.split(t, 1)[0].strip()
    return head if 2 <= len(head) <= limit else t
