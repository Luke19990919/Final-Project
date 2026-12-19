"""IdeaBrief quality check: is it "qualified", and is every acceptance criterion checkable?"""
from __future__ import annotations

import re

from shared.schemas import IdeaBrief

from .scope import feature_name_issues, scope_issues

VAGUE_WORDS = ["好用", "友善", "直覺", "美觀", "流暢", "快速", "方便", "清楚", "良好", "適當", "簡潔"]
IMPOSSIBLE_IN_POC = ["寄出 email", "寄送email", "寄信", "簡訊", "真實付款", "金流", "毫秒", "秒內", "QPS"]


_HEX = re.compile(r"#[0-9A-Fa-f]{6}\b|#[0-9A-Fa-f]{3}\b|rgb\(", re.I)
_FONT = re.compile(r"Noto Sans|Helvetica|Arial|Roboto|微軟正黑|思源黑體|新細明體|字型為|字體為|font-family", re.I)


# UI elements #0 tends to invent (the user never asked for them, the spec then lacks them, and the AC can only fail)
_ELEMENT_WORDS = re.compile(r"返回鍵|返回按鈕|返回鈕|上一頁|頁面標題|標題列|頁首標題|側邊欄|漢堡選單|分頁標籤|輪播|浮動按鈕|頭像")
# quoted result text that reads like UI copy (a message / status / title), as opposed to test data
_COPY_MARK = re.compile(r"成功|失敗|錯誤|請|已|完成|提示|重新|尚無|目前|沒有|歡迎|確認|辨識|小幫手|中…|中\.\.\.")
_Q = re.compile(r"「([^「」]{1,40})」")
_AFTER = re.compile(r"後[，,、]?")
COPY_TAG = "[文案]"            # issues from copy_issues(): one lite repair, never a reason to escalate


def _in_user(text: str, user_text: str) -> bool:
    n = lambda t: re.sub(r"[\s，。、,.！!？?「」]", "", t or "")
    return bool(text) and n(text) in n(user_text)


def _strings(brief: IdeaBrief):
    for a in brief.acceptance_criteria:
        d = a.description or ""
        m = _AFTER.search(d)
        action, result = (d[:m.end()], d[m.end():]) if m else ("", d)
        yield a, d, set(_Q.findall(action)), _Q.findall(result)


def copy_issues(brief: IdeaBrief, user_text: str) -> list[str]:
    """Hard rule: ACs must not invent UI elements the user never mentioned (返回鍵, 頁面標題…): the DesignSpec will not have them
    and the check can only fail (prj_de182278a6 AC-6)."""
    if not user_text:
        return []
    out = []
    for a, d, _, _ in _strings(brief):
        for w in dict.fromkeys(_ELEMENT_WORDS.findall(d)):
            if not _in_user(w, user_text):
                out.append(f"{COPY_TAG} {a.id} 加了使用者沒提過的介面元素「{w}」：拿掉，或改寫成使用者要的東西")
    return out


def copy_warnings(brief: IdeaBrief, user_text: str) -> list[str]:
    """Soft rule (recorded, no repair call): quoted result text that reads like invented UI copy (a message / status / app name).
    It only works if #2 copies it verbatim into the DesignSpec, which #2 checks on its side."""
    if not user_text:
        return []
    out = []
    for a, d, typed, results in _strings(brief):
        for q in results:
            if q not in typed and not _in_user(q, user_text) and _COPY_MARK.search(q):
                out.append(f"{a.id} 的「{q}」是自訂的提示／狀態文案：設計必須照抄進規格，否則驗收會失敗")
        if brief.title and f"「{brief.title}」" in d and not _in_user(brief.title, user_text):
            out.append(f"{a.id} 引用了自訂的 App 名稱「{brief.title}」：設計的 app_name 必須一字不差")
    return out


def validate_brief(brief: IdeaBrief, user_text: str = "", idea: str = "") -> list[str]:
    """Return a list of issues; an empty list means the brief is qualified. With user_text, also check invented copy / elements;
    with idea, also that the idea's core became a feature (feature names must never be component names)."""
    issues: list[str] = feature_name_issues(brief, idea) + copy_issues(brief, user_text) + scope_issues(brief)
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
