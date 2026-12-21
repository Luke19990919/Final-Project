"""An IdeaBrief from model output that is almost right (PM 2026-12-21, never crash): a conservative clean-up before the schema check.

Strict first: output that already validates is used exactly as it is. Only when it does not, shapes are fixed, content never made up:
  - keys the schema does not have are dropped (the schema forbids extra keys);
  - a string where a list belongs → a one-item list; list items that are not text (null, true, nested lists) are dropped;
  - field_sources values other than user / ai_guess are dropped (= source unknown: the screen shows no tag);
  - ai_items values that are a string → a one-item list;
  - an acceptance criterion written as a plain string becomes one; its type is mapped from common synonyms (視覺／UI → visual,
    anything else → functional); a missing id gets the next free AC-n; one with no description is dropped;
  - assumptions with an unknown kind or no text are dropped;
  - an empty title / one-liner is taken from the user's own idea (their words, never invented).
What was dropped or changed is said in plain words (notes → IdeaBrief.quality_warnings). Output that is not an object at all still
fails (ValueError), so complete_json asks the model again.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel

from shared.schemas import AcceptanceCriterion, IdeaBrief

from ..common.robust import as_list, texts

CRITERION_FROM_FEATURE = "可以使用「{f}」這項功能"        # the last-resort criterion: the feature's own words, nothing else
LIST_FIELDS = ("target_users", "pain_points", "must_have", "nice_to_have", "constraints", "open_questions", "quality_warnings")
KINDS = ("alternative", "demand", "business", "research_method", "decision_rule")
SOURCES = ("user", "ai_guess")
_TEXT_KEYS = ("description", "text", "desc", "name", "title", "label", "value", "summary")
_FUNCTIONAL = {"function", "functionality", "behavior", "behaviour", "feature", "logic", "功能", "功能性", "操作", "行為"}
_VISUAL = {"visual", "ui", "layout", "design", "style", "appearance", "look", "視覺", "外觀", "版面", "畫面", "介面", "樣式"}
FIELD_LABELS = {"target_users": "目標客群", "pain_points": "想解決的問題", "must_have": "必要功能", "nice_to_have": "加分功能",
                "constraints": "限制與假設", "open_questions": "待確認問題", "quality_warnings": "品質提醒"}


def _plain(x: Any) -> Any:
    """A pydantic object (possibly built without validation) → a dict of its fields; anything else as it is."""
    if isinstance(x, BaseModel):
        return {k: getattr(x, k) for k in type(x).model_fields if hasattr(x, k)}
    return x


def _text(x: Any) -> str:
    x = _plain(x)
    if isinstance(x, bool) or x is None:
        return ""
    if isinstance(x, (str, int, float)):
        return str(x).strip()
    if isinstance(x, dict):
        for k in _TEXT_KEYS:
            if isinstance(x.get(k), str) and x[k].strip():
                return x[k].strip()
    return ""


def _items(x: Any) -> list[str]:
    """A list field: text items, a {text: …} dict item counts as its text."""
    if isinstance(x, (str, int, float)) and not isinstance(x, bool):
        return texts(x)
    return [t for t in (_text(i) for i in as_list(x)) if t]


def _criteria(x: Any, notes: list[str]) -> list[dict]:
    desc_of = lambda a: next((t for t in (_text(a.get(k)) for k in ("description", "desc", "text")) if t), "")   # noqa: E731
    raw = [{"description": a} if isinstance(a, str) else a for a in (_plain(a) for a in as_list(x))]
    kept_raw = [a for a in raw if isinstance(a, dict) and desc_of(a)]
    dropped = len(raw) - len(kept_raw)
    given = {_text(a.get("id")) for a in kept_raw} - {""}            # only criteria that stay reserve their id
    out, n = [], 0
    for a in kept_raw:
        desc = desc_of(a)
        aid = _text(a.get("id"))
        if not aid:
            n += 1
            while f"AC-{n}" in given:
                n += 1
            aid = f"AC-{n}"
            given.add(aid)
        t = str(a.get("type") or "").strip().lower() if isinstance(a.get("type"), str) else ""
        typ = t if t in ("functional", "visual") else "visual" if t in _VISUAL else "functional"
        if t and t not in ("functional", "visual") and t not in _VISUAL and t not in _FUNCTIONAL:
            notes.append(f"{aid} 的類型「{t[:20]}」不認得，當成{'外觀' if typ == 'visual' else '功能'}類")
        out.append({"id": aid, "description": desc, "type": typ, "maps_to_feature": _text(a.get("maps_to_feature")) or None,
                    "source": "feedback" if a.get("source") == "feedback" else None})
    if dropped:
        notes.append(f"丟掉 {dropped} 條沒有內容的驗收條件")
    return out


def _assumptions(x: Any, notes: list[str]) -> list[dict]:
    out, dropped = [], 0
    for i, a in enumerate((_plain(a) for a in as_list(x)), 1):
        kind = a.get("kind") if isinstance(a, dict) and isinstance(a.get("kind"), str) else ""
        text = _text(a.get("text")) if isinstance(a, dict) else ""
        if kind not in KINDS or not text:
            dropped += 1
            continue
        src = a.get("source") if isinstance(a.get("source"), str) and a.get("source") in SOURCES else "ai_guess"
        out.append({"id": _text(a.get("id")) or f"AS-{i}", "kind": kind, "text": text, "source": src})
    if dropped:
        notes.append(f"丟掉 {dropped} 條格式不對的假設")
    return out


def coerce_brief(raw: Any, idea: str = "", notes: Optional[list[str]] = None) -> dict:
    """The clean-up above → a dict IdeaBrief accepts. Raises ValueError when raw is not an object (or a list holding one)."""
    notes = notes if notes is not None else []
    raw = _plain(raw)
    if isinstance(raw, list):
        raw = next((_plain(x) for x in raw if isinstance(_plain(x), dict)), None)
    if not isinstance(raw, dict):
        raise ValueError("the brief must be a JSON object")
    out: dict[str, Any] = {}
    idea_t = re.sub(r"\s+", " ", str(idea or "")).strip()
    title, one = _text(raw.get("title")), _text(raw.get("one_liner"))
    if not title and idea_t:
        title = (re.split(r"[，。！？；,.!?;\n]", idea_t)[0].strip() or idea_t)[:16]
        notes.append("專案名稱是空的，先用你的點子開頭代替")
    if not one and idea_t:
        one = idea_t[:60]
        notes.append("一句話說明是空的，先用你的點子原文代替")
    out["title"], out["one_liner"] = title, one
    for f in LIST_FIELDS:
        v = raw.get(f)
        items = _items(v)
        if isinstance(v, list) and len(items) < len(v):
            notes.append(f"「{FIELD_LABELS[f]}」裡丟掉 {len(v) - len(items)} 個不是文字的項目")
        out[f] = items
    out["acceptance_criteria"] = _criteria(raw.get("acceptance_criteria"), notes)
    out["assumptions"] = _assumptions(raw.get("assumptions"), notes)
    ai = raw.get("ai_items") if isinstance(raw.get("ai_items"), dict) else {}
    out["ai_items"] = {str(k): _items(v) for k, v in ai.items() if _items(v)}
    fs = raw.get("field_sources") if isinstance(raw.get("field_sources"), dict) else {}
    out["field_sources"] = {str(k): v for k, v in fs.items() if isinstance(v, str) and v in SOURCES}   # others: source unknown
    for k in ("project_id", "created_by"):
        if isinstance(raw.get(k), str):
            out[k] = raw[k]
    if isinstance(raw.get("version"), int) and not isinstance(raw.get("version"), bool):
        out["version"] = raw["version"]
    ca = raw.get("created_at")
    if isinstance(ca, datetime):
        out["created_at"] = ca
    elif isinstance(ca, str):
        try:
            datetime.fromisoformat(ca.replace("Z", "+00:00"))
            out["created_at"] = ca
        except ValueError:
            pass
    return out


def brief_model(idea: str = "", notes: Optional[list[str]] = None):
    """For complete_json(model_cls=…): strict IdeaBrief validation first; on failure the clean-up, then validation again.
    Notes (what the clean-up changed) are added only for the attempt that is returned."""

    class _Lenient:
        @staticmethod
        def model_validate(data: Any) -> IdeaBrief:
            try:
                return IdeaBrief.model_validate(data)
            except Exception:  # noqa: BLE001 — ValidationError or a wrong type: try the clean-up below
                pass
            mine: list[str] = []
            try:
                fixed = coerce_brief(data, idea, mine)
            except ValueError:
                raise
            except Exception as e:  # noqa: BLE001 — complete_json only retries on ValueError / ValidationError
                raise ValueError(f"the brief could not be cleaned up: {type(e).__name__}") from e
            brief = IdeaBrief.model_validate(fixed)                               # still invalid → ValidationError → model asked again
            if notes is not None and mine:                                         # only what the user would see changed
                notes.append(f"AI 產生的需求摘要有部分格式不對，已自動整理：{'；'.join(dict.fromkeys(mine))}")
            return brief

    return _Lenient


def ensure_brief(obj: Any, idea: str = "", notes: Optional[list[str]] = None) -> IdeaBrief:
    """Always an IdeaBrief: a valid one is returned as it is (a validated copy); a broken one is cleaned up; in the worst case (not
    even an object) a brief that holds only the user's idea, with a note saying so. Never raises."""
    try:
        data = obj.model_dump(warnings=False) if isinstance(obj, BaseModel) else obj
    except Exception:  # noqa: BLE001
        data = _plain(obj)
    try:
        return brief_model(idea, notes).model_validate(data)           # strict first, the clean-up only when that fails
    except Exception:  # noqa: BLE001
        idea_t = re.sub(r"\s+", " ", str(idea or "")).strip()
        if notes is not None:
            notes.append("需求摘要的內容無法使用，只保留你的點子原文；請按「修改」補上內容")
        return IdeaBrief(title=(idea_t[:16] or "未命名點子"), one_liner=idea_t[:60])


def handover(brief: IdeaBrief, idea: str = "", notes: Optional[list[str]] = None) -> IdeaBrief:
    """What the next agents and the architect's contract rely on, fixed without inventing anything (in place, returned):
    a duplicate AC id gets the next free AC-n; an empty must_have takes the features the ACs map to (the model's own words).
    No criterion at all (after #0's targeted retry) → one 「可以使用「〈功能〉」這項功能」 per must_have, marked AI-added; with no must_have
    either, nothing is made up and the contract fails with its own plain reason."""
    taken = {a.id for a in brief.acceptance_criteria}
    seen: set[str] = set()
    renamed = []
    for a in brief.acceptance_criteria:
        if a.id in seen:
            n = 1
            while f"AC-{n}" in taken:
                n += 1
            renamed.append(f"{a.id}→AC-{n}")
            a.id = f"AC-{n}"
            taken.add(a.id)
        seen.add(a.id)
    if renamed and notes is not None:
        notes.append(f"驗收條件的編號重複，已重新編號（{'、'.join(renamed)}）")
    if not brief.must_have:
        feats = list(dict.fromkeys(a.maps_to_feature for a in brief.acceptance_criteria if a.maps_to_feature))[:8]
        if feats:
            brief.must_have = feats
            if notes is not None:
                notes.append("必要功能是空的，先用驗收條件對應的功能代替，請確認")
    if not brief.acceptance_criteria and brief.must_have:
        # PM 2026-12-21: still no criterion after the targeted retry → one per must_have, in the features' own words, marked
        # AI-added (ai_items / field_sources) so the user sees and edits them at confirm_brief. Never a criterion unrelated to them.
        acs = [AcceptanceCriterion(id=f"AC-{i}", type="functional", maps_to_feature=f, description=CRITERION_FROM_FEATURE.format(f=f))
               for i, f in enumerate(brief.must_have, 1)]
        brief.acceptance_criteria = acs
        brief.ai_items = {**brief.ai_items, "acceptance_criteria": [a.description for a in acs]}
        brief.field_sources = {**brief.field_sources, "acceptance_criteria": "ai_guess"}
        if notes is not None:
            notes.append(f"AI 沒有寫出驗收條件，先依必要功能補了 {len(acs)} 條「可以使用〈功能〉」（標為 AI 補的），請在確認需求時檢查或修改")
    return brief
