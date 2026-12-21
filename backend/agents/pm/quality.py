"""IdeaBrief quality check: is it "qualified", and is every acceptance criterion checkable?"""
from __future__ import annotations

import re
from typing import Optional

from shared.schemas import IdeaBrief

from ..common.amounts import amount_parts
from .scope import FEATURE_TAG, SCOPE_TAG, feature_name_issues, scope_issues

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

# threshold features (budget over, stock low, expiring…): the AC must name the trigger and a value the demo data reaches at once
_THRESH = re.compile(r"超支|超出預算|超過(?:預算|上限|門檻|限額)|預算不足|庫存不足|存量不足|餘額不足|低於|高於|上限|下限|門檻|即將到期|快到期|過期")
_OVER = re.compile(r"超支|超出|超過")
_MONEY = re.compile(r"預算|花費|支出|消費|金額|元")
_WHEN = re.compile(r"當[^，。；]{0,20}時|一旦|累計[^，。；]{0,10}(?:超過|達到)")
_ADDS = re.compile(r"新增|再記|再加|加入一筆|記一筆")
THRESHOLD_MAX = 1000           # demo data: a few rows of tens to hundreds (PM 2026-12-20 example: 上限改成 1000)
# any idea (PM 2026-12-20, 12-idea batch): a number to cross (超過 2000、達到上限 30 人、3 次以上時) is a threshold too
_THRESH_NUM = re.compile(r"(?:超過|超出|高於|低於|少於|多於|大於|小於|達到|達|滿)\s*「?\d|\d[\d,]*\s*\S{0,3}(?:以上|以下)(?:時|就|的話)|額滿|超標")
# one action that sets the threshold off in the acceptance run
_ACT = re.compile(r"點擊|點選|按下|按「|並按|按\S{0,6}(?:鈕|鍵)|輸入|改成|改為|設為|設定為|選擇|勾選|新增|再記|加入|拖曳|刪除|上傳")
_ALERT = re.compile(_THRESH.pattern + r"|額滿|超標|已滿")
# PM 2026-12-20: one browser in the POC and in the acceptance run → two devices / live sync become two screens of the same browser
_DEVICES = re.compile(r"兩台|另一台|多台|多個裝置|多裝置|跨裝置|另一支手機|另一個裝置|其他裝置|即時同步|同步(?:到|至)(?:手機|電腦|平板|裝置|其他)"
                      r"|(?:手機|電腦|平板)(?:和|與|跟)(?:手機|電腦|平板)(?:同步|同時|之間)")
DEVICES_WHY = ("要求多裝置或即時同步，POC 和驗收都只有一個瀏覽器：改寫成在同一個瀏覽器的兩個畫面模擬，"
               "例：在〈A 方〉頁點擊「〈按鈕〉」後，切到〈B 方〉頁，出現「〈結果〉」")
THRESH_EXAMPLE = "例：把〈上限〉改成「〈示範資料一定會超過的小數值〉」並按「儲存」後，出現「〈提醒〉」；或在條件裡先新增一筆超過門檻的資料"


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


def ac_shape_issues(brief: IdeaBrief) -> list[str]:
    """PM 2026-12-20 (#1 found both on the voice-bookkeeping POC):
    (a) an item and its amount glued in one quote (「午餐 120 元」) while the POC shows two columns (「午餐」 / 「NT$ 120」) → write
        them apart: 項目「午餐」、金額 120;
    (b) a threshold AC (超支、額滿、超標、低於下限…, any idea) must name the trigger and a value the demo data reaches with one action
        (把上限改成「1000」並按「儲存」後，出現「已超過上限」), not 「當累計花費超過上限時」, a 5000 budget, or 「人數達到 30 人時」
        with nothing that makes it happen.
    Tagged COPY_TAG: one lite repair at most, never an escalation."""
    out = [f"{COPY_TAG} {a.id} {DEVICES_WHY}" for a in brief.acceptance_criteria if _DEVICES.search(a.description or "")]
    for a, d, _typed, results in _strings(brief):
        for q in results:
            parts = amount_parts(q)
            if parts:
                out.append(f"{COPY_TAG} {a.id} 把項目和金額黏成一串「{q}」：畫面常分兩欄顯示、金額格式也不一定，"
                           f"請拆開寫成 項目「{'」「'.join(parts[:-1])}」、金額 {parts[-1]}")
        if a.type != "functional" or not (_THRESH.search(d) or _THRESH_NUM.search(d)):
            continue
        nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", d)]
        when = _WHEN.search(d)
        if not nums:
            out.append(f"{COPY_TAG} {a.id} 是門檻類條件，要寫出觸發條件和數值，{THRESH_EXAMPLE}")
        elif when:
            out.append(f"{COPY_TAG} {a.id} 的門檻要等資料累積（「{when.group(0)}」），驗收時不會發生：改成一個操作就觸發，{THRESH_EXAMPLE}")
        elif not _ACT.search(d):
            out.append(f"{COPY_TAG} {a.id} 是門檻類條件，但沒有寫出由哪個操作觸發，示範資料不一定剛好到門檻：改成一個操作就觸發，{THRESH_EXAMPLE}")
        elif _OVER.search(d) and _MONEY.search(d) and min(nums) > THRESHOLD_MAX and not _ADDS.search(d):
            out.append(f"{COPY_TAG} {a.id} 的門檻 {min(nums)} 太高，示範資料（幾筆、每筆幾十到幾百元）觸發不了：改成 {THRESHOLD_MAX} 以下，"
                       f"或在條件裡先新增一筆超過門檻的資料")
    return out


# what an AC makes the user operate: buttons / tabs / menus (點擊「X」、點擊 X 按鈕、切換至 X 頁籤). Pages (在 X 頁) are not counted:
# a repair that has to rewrite a vague AC names the page a feature lives on, which is not a new feature.
_FLOW = [re.compile(r"(?:點擊|點選|按下|按|切換(?:至|到)?|進入|前往|打開|開啟)「?([^「」，。、；\s]{1,12}?)」?(?:按鈕|鈕|鍵|頁籤|分頁|選單|開關)"),
         re.compile(r"(?:點擊|點選|按下|按)「([^「」]{1,12})」")]
_N = lambda t: re.sub(r"[\s，。、,.：:！!？?「」『』]", "", str(t or "")).lower()


def flow_targets(description: str) -> list[str]:
    """The buttons, tabs and menus an AC operates (「在首頁點擊新增分類按鈕…」 → ["新增分類"]); quoted test data is not one."""
    return list(dict.fromkeys(m.group(1) for pat in _FLOW for m in pat.finditer(description or "")))


def keep_scope(before: IdeaBrief, after: IdeaBrief, issues: list[str], user_text: str = "",
               track: Optional[dict] = None) -> tuple[IdeaBrief, list[str]]:
    """PM 2026-12-20: a repair fixes the named problems only. It must not bring in a feature or a flow nobody had (the lite repair
    turned 「每筆旁邊顯示 Emoji」 into 「點擊新增分類按鈕並輸入「咖啡」後…☕」). Program check, after every repair:
      - an AC that now operates a button / tab / menu found nowhere before (the earlier brief, what the user said) and not named
        after a feature (「預約面交相關按鈕」 is 預約面交's) → back to the earlier version of that AC (dropped when it is new);
      - must_have items that were not there → back to the earlier list, unless an issue was about the features themselves;
      - more ACs than before → the added ones dropped, unless an issue asked for more (count / coverage / visual).
    Returns (brief, notes); notes say what was put back, for the log. track (optional dict) collects {"ids": AC ids put back or
    dropped, "features": their maps_to_feature}: issues about those never escalate to Flash (kept_back_issue)."""
    known = _N(" ".join([a.description for a in before.acceptance_criteria] + list(before.must_have) + list(before.nice_to_have)
                        + list(before.constraints) + [user_text]))
    feat_ok = any(i.startswith((FEATURE_TAG, SCOPE_TAG)) or "must_have should have" in i for i in issues)
    musts = [m for m in (_N(f) for f in list(before.must_have) + (list(after.must_have) if feat_ok else [])) if len(m) >= 2]
    known_t = lambda t: _N(t) in known or any(m in _N(t) for m in musts)      # 「預約面交相關」按鈕 belongs to 預約面交
    more_ok = any(k in i for i in issues for k in ("acceptance_criteria should have", "has no matching functional criterion",
                                                   "needs at least 2 visual", "needs both functional and visual"))
    out, notes = after.model_copy(deep=True), []
    new_f = [f for f in out.must_have if f not in before.must_have]
    if new_f and not feat_ok:
        out.must_have = list(before.must_have)
        notes.append(f"修正自己加了必要功能 {'、'.join(new_f)}：丟掉，用原本的必要功能")
    prev = {a.id: a for a in before.acceptance_criteria}
    old_desc = {a.description for a in before.acceptance_criteria}
    kept = []
    for a in out.acceptance_criteria:
        new_t = [t for t in flow_targets(a.description) if not known_t(t)]
        bad_map = a.type == "functional" and bool(a.maps_to_feature) and a.maps_to_feature not in out.must_have
        if not (new_t or bad_map):
            kept.append(a)
            continue
        why = f"多了使用者沒提過的操作「{'」「'.join(new_t)}」" if new_t else f"對到不存在的功能「{a.maps_to_feature}」"
        if track is not None:
            track.setdefault("ids", set()).add(a.id)
            if a.maps_to_feature:
                track.setdefault("features", set()).add(a.maps_to_feature)
        if a.id in prev:
            kept.append(prev[a.id])
            notes.append(f"{a.id} 修正後{why}：丟掉，用原本那條")
        else:
            notes.append(f"{a.id} 是修正多加的，而且{why}：丟掉")
    if not more_ok and len(kept) > len(before.acceptance_criteria):
        extra = len(kept) - len(before.acceptance_criteria)
        order = sorted(range(len(kept)), key=lambda i: (kept[i].id in prev, kept[i].description in old_desc, -i))
        drop = set(order[:extra])
        notes += [f"{kept[i].id} 是修正多加的（條數不能比原本多）：丟掉" for i in sorted(drop)]
        if track is not None:
            track.setdefault("ids", set()).update(kept[i].id for i in drop)
            track.setdefault("features", set()).update(kept[i].maps_to_feature for i in drop if kept[i].maps_to_feature)
        kept = [a for i, a in enumerate(kept) if i not in drop]
    out.acceptance_criteria = kept
    return out, notes


_AC_NO = re.compile(r"AC-(\d+)")
KEPT_BACK_WHY = "自動修正時加了使用者沒提過的操作，已改回原本那條"


def kept_back_issue(issue: str, track: Optional[dict]) -> bool:
    """The issue is about an AC keep_scope put back / dropped (by id, or by the feature it maps to)."""
    if not track:
        return False
    ids, feats = track.get("ids") or set(), track.get("features") or set()
    return any(re.search(rf"(?<![\w-]){re.escape(i)}(?!\d)", issue) for i in ids) or any(f"「{f}」" in issue for f in feats)


def _ac_no(ac_id: str, brief: IdeaBrief) -> str:
    m = _AC_NO.fullmatch(ac_id or "")
    if m:
        return m.group(1)
    ids = [a.id for a in brief.acceptance_criteria]
    return str(ids.index(ac_id) + 1) if ac_id in ids else ac_id


def kept_back_warnings(brief: IdeaBrief, issues: list[str], track: Optional[dict]) -> list[str]:
    """PM 2026-12-20: an AC put back keeps its problem; that never goes to Flash. Say it plainly in the brief's quality warning:
    「第 4 條 AC 仍缺少測試字串（自動修正時加了使用者沒提過的操作，已改回原本那條）」."""
    out: list[str] = []
    ids = track.get("ids") or set() if track else set()
    for i in issues:
        if not kept_back_issue(i, track):
            continue
        feat = re.search(r"must_have「([^」]+)」", i)
        if feat and "no concrete test string" in i:
            acs = [a for a in brief.acceptance_criteria if a.id in ids and a.maps_to_feature == feat.group(1)]
            out += [f"第 {_ac_no(a.id, brief)} 條 AC 仍缺少測試字串（{KEPT_BACK_WHY}）" for a in acs] or \
                   [f"必要功能「{feat.group(1)}」的驗收條件仍缺少測試字串（{KEPT_BACK_WHY}）"]
        elif feat and "no matching functional criterion" in i:
            out.append(f"必要功能「{feat.group(1)}」仍沒有對應的驗收條件（自動修正多加的條目用了使用者沒提過的操作，已丟掉）")
        else:
            m = _AC_NO.search(i)
            what = "太短，無法驗收" if "too short" in i else "用了模糊詞" if "vague words" in i else f"仍有問題：{i}"
            out.append(f"第 {_ac_no(m.group(0), brief) if m else '?'} 條 AC {what}（{KEPT_BACK_WHY}）")
    return list(dict.fromkeys(out))


def copy_warnings(brief: IdeaBrief, user_text: str) -> list[str]:
    """Soft rule (recorded, no repair call): quoted result text that reads like invented UI copy (a message / status / app name).
    It only works if #2 copies it verbatim into the DesignSpec, which #2 checks on its side."""
    if not user_text:
        return []
    out = []
    for a, d, typed, results in _strings(brief):
        for q in results:
            if q not in typed and not _in_user(q, user_text) and _COPY_MARK.search(q) and not _ALERT.search(q):   # 「預算已超支」: the feature itself
                out.append(f"{a.id} 的「{q}」是自訂的提示／狀態文案：設計必須照抄進規格，否則驗收會失敗")
        if brief.title and f"「{brief.title}」" in d and not _in_user(brief.title, user_text):
            out.append(f"{a.id} 引用了自訂的 App 名稱「{brief.title}」：設計的 app_name 必須一字不差")
    return out


def validate_brief(brief: IdeaBrief, user_text: str = "", idea: str = "") -> list[str]:
    """Return a list of issues; an empty list means the brief is qualified. With user_text, also check invented copy / elements;
    with idea, also that the idea's core became a feature (feature names must never be component names)."""
    issues: list[str] = feature_name_issues(brief, idea) + copy_issues(brief, user_text) + scope_issues(brief) + ac_shape_issues(brief)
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
