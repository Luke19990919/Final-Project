"""IdeaBrief quality check: is it "qualified", and is every acceptance criterion checkable?"""
from __future__ import annotations

import re

from shared.schemas import IdeaBrief

VAGUE_WORDS = ["好用", "友善", "直覺", "美觀", "流暢", "快速", "方便", "清楚", "良好", "適當", "簡潔"]
IMPOSSIBLE_IN_POC = ["寄出 email", "寄送email", "寄信", "簡訊", "真實付款", "金流", "毫秒", "秒內", "QPS"]


_HEX = re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b|rgb\(", re.I)
_FONT = re.compile(r"Noto Sans|Helvetica|Arial|Roboto|微軟正黑|思源黑體|新細明體|字型為|字體為|font-family", re.I)


def validate_brief(brief: IdeaBrief) -> list[str]:
    """Return a list of issues; an empty list means the brief is qualified."""
    issues: list[str] = []
    if not brief.title.strip() or not brief.one_liner.strip():
        issues.append("title and one_liner must not be empty")
    if not brief.target_users:
        issues.append("target_users needs at least 1 item")
    if len(brief.pain_points) < 1:
        issues.append("pain_points needs at least 1 item")
    if not 3 <= len(brief.must_have) <= 8:
        issues.append(f"must_have should have 3-8 items (currently {len(brief.must_have)})")

    acs = brief.acceptance_criteria
    if not 8 <= len(acs) <= 15:
        issues.append(f"acceptance_criteria should have 8-15 items (currently {len(acs)})")
    ids = [a.id for a in acs]
    if len(set(ids)) != len(ids):
        issues.append("acceptance_criteria ids are duplicated")
    types = {a.type for a in acs}
    if "functional" not in types or "visual" not in types:
        issues.append("acceptance_criteria needs both functional and visual")
    if sum(a.type == "visual" for a in acs) < 2:
        issues.append("needs at least 2 visual criteria")

    covered = {a.maps_to_feature for a in acs if a.type == "functional" and a.maps_to_feature}
    for f in brief.must_have:
        if f not in covered:
            issues.append(f"must_have「{f}」has no matching functional criterion (maps_to_feature must match it word for word)")
        elif not any(a.type == "functional" and a.maps_to_feature == f and "「" in a.description for a in acs):
            issues.append(f"must_have「{f}」's functional criteria have no concrete test string in 「」 (what to type / click and what text appears)")
    for a in acs:
        if len(a.description) < 12:
            issues.append(f"{a.id} is too short to check: {a.description}")
        vague = [w for w in VAGUE_WORDS if w in a.description]
        if vague:
            issues.append(f"{a.id} uses vague words {vague}; rewrite as something visible on screen")
        if a.type == "visual" and (_HEX.search(a.description) or _FONT.search(a.description)):
            issues.append(f"{a.id} pins a colour code or font name (decided by the design style); rewrite as an observable requirement, e.g. 主要按鈕顏色和導覽列一致")
        bad = [w for w in IMPOSSIBLE_IN_POC if w in a.description]
        if bad:
            issues.append(f"{a.id} asks for something the POC (front end + fake data) cannot do: {bad}")
    return issues
