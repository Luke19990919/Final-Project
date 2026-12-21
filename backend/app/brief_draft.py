"""第 2 步「需求草稿」表格的列：由程式從 IdeaBrief（含 field_sources、assumptions）組，不用模型。

問答期間的草稿由 #0 放在提問訊息的 meta.draft（同樣的格式）；需求書產生後（confirm_brief）放在 checkpoint.context.draft。
前端只認一種格式：{"rows":[{field,label,value,source,editable,ai_items?}], "missing":n}（ai_items＝該列裡 AI 補的項目，選填）。
value=None＝「還沒說」；source＝"user"｜"ai_guess"｜None（None＝不知道來源，畫面不貼標籤，不要自己猜成 AI 推測）。
"""
from __future__ import annotations

from typing import Optional

# (field, 標籤, 來源：IdeaBrief 欄位名 or assumption kind)
ROWS = [("pain_points", "想解決的問題", "brief"), ("target_users", "目標客群", "brief"),
        ("alternative", "現有替代方案", "assumption"), ("demand", "需求假設", "assumption"), ("business", "商業假設", "assumption"),
        ("research_method", "研究方法", "assumption"), ("decision_rule", "判定條件", "assumption"),
        ("must_have", "必要功能", "brief"), ("constraints", "限制與假設", "brief")]


def _join(v) -> Optional[str]:
    if isinstance(v, (list, tuple)):
        v = "；".join(str(x).strip() for x in v if str(x).strip())
    v = (v or "").strip() if isinstance(v, str) else v
    return v or None


def build(brief: Optional[dict]) -> dict:
    b = brief or {}
    fs = b.get("field_sources") or {}
    ass = [a for a in b.get("assumptions") or [] if isinstance(a, dict)]
    rows = []
    for field, label, kind in ROWS:
        if kind == "brief":
            value = _join(b.get(field)) or (_join(b.get("one_liner")) if field == "pain_points" else None)
            source = fs.get(field) if value else None
        else:
            mine = [a for a in ass if a.get("kind") == field and (a.get("text") or "").strip()]
            value = _join([a["text"] for a in mine])
            source = ("user" if all(a.get("source") == "user" for a in mine) else "ai_guess") if mine else None
        row = {"field": field, "label": label, "value": value, "source": source, "editable": True}
        items = [x for x in (b.get("ai_items") or {}).get(field) or [] if str(x).strip()] if kind == "brief" else []
        if items and value:
            row["ai_items"] = items                       # 這一列裡 AI 自己補的那幾項（逐項標示用）；整列 source 一定是 ai_guess
            row["source"] = "ai_guess"
        rows.append(row)
    return {"rows": rows, "missing": sum(1 for r in rows if r["value"] is None),
            "quality_warnings": [str(w) for w in b.get("quality_warnings") or [] if str(w).strip()]}
