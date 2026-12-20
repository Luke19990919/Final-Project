"""#2 UIUX：使用者選風格時打的「調整」文字（state["style_note"]）→ 只改被選提案的 tokens。

規則式，不呼叫模型（不花額度、結果可重現）。看得懂的才改，改完重算對比：
- 文字色對 bg／surface、按鈕字對按鈕底 < 4.5，而且比原本更差 → 不採用，回「這項沒辦法調」並說原因。
- 字級只能 14～32px。
看不懂、或超出這裡能調的範圍（版面、功能、字型、背景色）→ 也誠實回「這項沒辦法調」，不假裝改了。

apply_note(tokens, note) -> {"tokens", "applied":[{request, key, label, from, to}], "kept":[{request, reason}], "declined":[{request, reason}]}
"""
from __future__ import annotations

import colorsys
import copy
import re

from .styles import BODY_PX_DEFAULT, body_px, contrast, is_dark, rgb, text_pairs

FLOOR = 4.5
PX_MIN, PX_MAX = 14, 32
RADIUS_MAX = 24

LABELS = {"font_size": "內文字級", "font_weight_heading": "標題粗細", "radius": "圓角", "primary": "主色",
          "accent": "重點色", "ink": "文字色", "muted": "次要文字色"}

# 顏色名 → 鮮豔的基準色；淺色主題往深調、深色主題往淺調到夠清楚
_COLORS = [("藍綠", "#0E9AA7"), ("粉紅", "#DB2777"), ("咖啡", "#92400E"), ("青", "#0891B2"), ("藍", "#2563EB"),
           ("綠", "#16A34A"), ("紅", "#DC2626"), ("橘", "#EA580C"), ("橙", "#EA580C"), ("紫", "#7C3AED"),
           ("黃", "#FACC15"), ("粉", "#DB2777"), ("棕", "#92400E"), ("灰", "#6B7280"), ("黑", "#1F1F23"), ("白", "#FFFFFF")]
_COLOR_WORD = "|".join(n for n, _ in _COLORS)

_SPLIT = re.compile(r"[，,、；;。！!？?\n]+|然後|還有|另外|並且|而且|以及|再來")
_SOFT = re.compile(r"柔|刺眼|太亮|太鮮|鮮豔|淡一點|淡雅|溫和|低調|不要太花")
_CONTRAST = re.compile(r"對比|看不清|清楚一點|更清楚|清楚些|字.{0,3}(深|黑)一點|字.{0,3}再(深|黑)")
_DARK_MODE = re.compile(r"深色|暗色|夜間|黑底|黑色背景|背景.{0,3}(黑|深|暗)")
_LIGHT_MODE = re.compile(r"淺色模式|白底|白色背景|背景.{0,3}(白|淺|亮)")
_BG = re.compile(r"背景|底色")
_FAMILY = re.compile(r"字型|明體|楷體|圓體|手寫|宋體|黑體|字體(?!.{0,4}(大|小))")
_HEADING = re.compile(r"標題")
_BOLD = re.compile(r"粗|重一點|明顯")
_THIN = re.compile(r"細|輕一點|不要那麼粗")
_RADIUS = re.compile(r"圓角|圓一點|更圓|圓潤|方一點|方正|直角|稜角")
_FONT = re.compile(r"字|大字|小字")
_UP = re.compile(r"太小|看不到|大")
_DOWN = re.compile(r"太大|小")
_MORE = re.compile(r"很多|很大|超|特別|非常|兩級")
_NUM_PX = re.compile(r"(\d{2})\s*(?:px|PX|像素|點|級|號)?")
_NEG = re.compile(r"不要|別|不用|不必|不需要")
_COLOR_REQ = re.compile(rf"({_COLOR_WORD})")

_SCOPE = "這裡只能調字級、標題粗細、圓角、主色、顏色柔和度和文字對比"


def _hex(v: tuple[float, float, float]) -> str:
    return "#" + "".join(f"{max(0, min(255, round(x))):02X}" for x in v)


def _mix(c: str, to: str, t: float) -> str:
    a, b = rgb(c), rgb(to)
    return _hex(tuple(x + (y - x) * t for x, y in zip(a, b)))


def _fit(c: str, tokens: dict, dark: bool) -> str | None:
    """把主色往深（淺色主題）或往淺（深色主題）調，直到當文字和按鈕底都 ≥ 4.5；做不到回 None。"""
    toward = "#FFFFFF" if dark else "#000000"
    for i in range(0, 101):
        x = _mix(c, toward, i / 100)
        if all((contrast(x, tokens[b]) or 0) >= FLOOR + 0.05 for b in ("bg", "surface")) \
                and (contrast(tokens.get("primary_fg"), x) or 0) >= FLOOR + 0.05:
            return x
    return None


def _desaturate(c: str, t: float) -> str:
    r, g, b = (x / 255 for x in rgb(c))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    return _hex(tuple(x * 255 for x in colorsys.hls_to_rgb(h, l, s * (1 - t))))


def _saturation(c: str) -> float:
    r, g, b = (x / 255 for x in rgb(c))
    return colorsys.rgb_to_hls(r, g, b)[2]


def _px(v: int | float) -> str:
    return f"{int(v) if v == int(v) else v}px"


def _radius(tokens: dict) -> int:
    m = re.fullmatch(r"(\d+)px", str(tokens.get("radius", "")).strip())
    return int(m.group(1)) if m else 8


def _worse(before: dict, after: dict) -> list[str]:
    """改完後低於 4.5、而且比原本差的組合（原本就不到 4.5 的不算在這次調整頭上）。"""
    return [k for k, v in after.items() if v < FLOOR and v < before.get(k, 99) - 1e-9]


_PAIR_NAMES = {"ink": "文字", "muted": "次要文字", "primary": "主色文字", "danger": "錯誤提示", "success": "成功提示",
               "bg": "背景", "surface": "卡片底", "primary_fg": "按鈕字"}


def _pair_text(k: str, v: float) -> str:
    a, b = k.split("/")
    if k == "primary_fg/primary":
        return f"按鈕上的字對比只有 {v:.1f}:1"
    return f"{_PAIR_NAMES.get(a, a)}放在{_PAIR_NAMES.get(b, b)}上對比只有 {v:.1f}:1"


# ---------------------------------------------------------------- 每一種要求
def _font(clause: str, t: dict) -> tuple[dict, str | None, str | None]:
    """回傳 (要改的 key→值, 不用改的原因, 沒辦法調的原因)。"""
    cur = body_px(t)
    m = _NUM_PX.search(clause)
    if m:
        want = int(m.group(1))
        if not PX_MIN <= want <= PX_MAX:
            return {}, None, f"內文字級只能 {PX_MIN}～{PX_MAX}px，{want}px 超出範圍"
    else:
        step = 4 if _MORE.search(clause) else 2
        up = bool(re.search(r"太小|看不到", clause)) or (not re.search(r"太大", clause) and _UP.search(clause) and not _DOWN.search(clause.replace("大小", "")))
        down = bool(re.search(r"太大", clause)) or (not up and _DOWN.search(clause.replace("大小", "")))
        if not up and not down:
            return {}, None, "看不出要放大還是縮小"
        want = cur + step if up else cur - step
        if want > PX_MAX:
            if cur >= PX_MAX:
                return {}, None, f"內文字級已經是上限 {PX_MAX}px"
            want = PX_MAX
        if want < PX_MIN:
            if cur <= PX_MIN:
                return {}, None, f"內文字級已經是下限 {PX_MIN}px"
            want = PX_MIN
    if want == cur:
        return {}, f"內文字級本來就是 {_px(cur)}", None
    return {"font_size": _px(want)}, None, None


def _heading(clause: str, t: dict) -> tuple[dict, str | None, str | None]:
    if re.search(r"大|小", clause) and not (_BOLD.search(clause) or _THIN.search(clause)):
        return {}, None, "標題大小跟著內文字級，沒辦法只調標題；要整體放大請說「字再大一點」"
    cur = int(t.get("font_weight_heading") or 700)
    if _THIN.search(clause):
        want = max(400, cur - 100)
    elif _BOLD.search(clause):
        want = min(900, cur + 100)
    else:
        return {}, None, "看不出標題要調粗還是調細"
    if want == cur:
        return {}, f"標題粗細已經是{'最粗' if want == 900 else '最細'}", None
    return {"font_weight_heading": str(want)}, None, None


def _radius_req(clause: str, t: dict) -> tuple[dict, str | None, str | None]:
    cur = _radius(t)
    if re.search(r"沒有圓角|不要圓角|直角", clause):
        want = 0
    elif re.search(r"方一點|方正|稜角|圓角.{0,2}小", clause):
        want = max(0, cur - 4)
    else:
        want = min(RADIUS_MAX, cur + 4)
    if want == cur:
        return {}, f"圓角已經是 {cur}px", None
    return {"radius": f"{want}px"}, None, None


def _color(clause: str, t: dict) -> tuple[dict, str | None, str | None]:
    name = _COLOR_REQ.search(clause).group(1)
    base = dict(_COLORS)[name]
    dark = is_dark(t)
    if name in ("白",) and not dark:
        return {}, None, "淺色底上白色主色看不到"
    if name in ("黑",) and dark:
        return {}, None, "深色底上黑色主色看不到"
    fit = _fit(base, t, dark)
    if fit is None or (not dark and name in ("黃",)):
        bc = contrast(t.get("primary_fg"), base) or 0
        tc = min(contrast(base, t["bg"]) or 0, contrast(base, t["surface"]) or 0)
        return {}, None, (f"{name}色當按鈕底時按鈕字對比只有 {bc:.1f}:1，當文字放在背景上只有 {tc:.1f}:1（至少要 {FLOOR}:1）；"
                          f"調深到夠清楚就看不出是{name}色了")
    if fit.upper() == str(t.get("primary", "")).upper():
        return {}, f"主色本來就是這個{name}色", None
    out = {"primary": fit}
    out["accent"] = fit if dark else _mix(fit, "#FFFFFF", 0.78)
    return out, None, None


def _soft(clause: str, t: dict) -> tuple[dict, str | None, str | None]:
    if _saturation(t["primary"]) < 0.25:
        return {}, "主色本來就不鮮豔", None
    dark = is_dark(t)
    p = _fit(_desaturate(t["primary"], 0.35), t, dark)
    if p is None:
        return {}, None, "顏色調柔和之後，字會不夠清楚"
    out = {"primary": p}
    if t.get("accent") and rgb(t["accent"]):
        out["accent"] = p if dark and str(t["accent"]).upper() == str(t["primary"]).upper() else _desaturate(t["accent"], 0.35)
    return out, None, None


def _stronger(clause: str, t: dict) -> tuple[dict, str | None, str | None]:
    dark = is_dark(t)
    out = {}
    if dark:
        if str(t.get("ink", "")).upper() != "#FFFFFF":
            out["ink"] = "#FFFFFF"
        if rgb(t.get("muted")):
            out["muted"] = _mix(t["muted"], "#FFFFFF", 0.4)
    else:
        if rgb(t.get("ink")):
            out["ink"] = _mix(t["ink"], "#000000", 0.5)
        if rgb(t.get("muted")):
            out["muted"] = _mix(t["muted"], t.get("ink") or "#000000", 0.4)
    out = {k: v for k, v in out.items() if v.upper() != str(t.get(k, "")).upper()}
    if not out:
        return {}, "文字對比已經是最高", None
    return out, None, None


def _classify(clause: str, t: dict):
    """回傳 (處理函式 | "kept:原因" | None, 沒辦法調的原因)。順序有意義：先比對意思最明確的說法。"""
    if _SOFT.search(clause):
        return _soft, None
    if _CONTRAST.search(clause):
        return _stronger, None
    color = _COLOR_REQ.search(clause.replace("黑底", "").replace("黑色背景", "").replace("白底", "").replace("白色背景", ""))
    if _DARK_MODE.search(clause) and not color:
        if is_dark(t):
            return "kept:本來就是深色底", None
        return None, "整套換成深色要改的不只一個顏色；要深色請改選「夜讀高對比」那套"
    if _LIGHT_MODE.search(clause) and not color:
        if not is_dark(t):
            return "kept:本來就是淺色底", None
        return None, "整套換成淺色要改的不只一個顏色；要淺色請改選「暖陽大字」或「診所清爽」"
    if _NEG.search(clause):
        return None, "我不確定要往哪個方向改；" + _SCOPE
    if _FAMILY.search(clause):
        return None, "這版只有一種字型，沒辦法換"
    if color:
        if _BG.search(clause):
            return None, "背景色要跟整套配色一起調，這版只開放換主色（按鈕和重點的顏色）"
        if _FONT.search(clause) and not re.search(r"主色|按鈕|色系", clause):
            return None, "文字顏色要顧對比，這版只開放換主色（按鈕和重點的顏色）"
        return _color, None
    if _HEADING.search(clause):
        return _heading, None
    if _RADIUS.search(clause):
        return _radius_req, None
    if _FONT.search(clause):
        return _font, None
    if _BG.search(clause):
        return None, "背景色要跟整套配色一起調，這版只開放換主色（按鈕和重點的顏色）"
    return None, f"看不出要調哪個設定；{_SCOPE}。版面或功能的修改，等原型做好後在試用時提出"


def clauses(note: str) -> list[str]:
    return [c.strip(" 　") for c in _SPLIT.split(note or "") if c and c.strip(" 　")]


def apply_note(tokens: dict, note: str) -> dict:
    t = copy.deepcopy(tokens)
    applied, kept, declined = [], [], []
    touched: dict[str, list[str]] = {}
    for clause in clauses(note):
        fn, why = _classify(clause, t)
        if fn is None:
            declined.append({"request": clause, "reason": why})
            continue
        if isinstance(fn, str):
            kept.append({"request": clause, "reason": fn.split(":", 1)[1]})
            continue
        change, same, cannot = fn(clause, t)
        if cannot:
            declined.append({"request": clause, "reason": cannot})
            continue
        if same:
            kept.append({"request": clause, "reason": same})
            continue
        before = text_pairs(t)
        trial = {**t, **change}
        bad = _worse(before, text_pairs(trial))
        if bad:
            declined.append({"request": clause, "reason": "改了之後" + "、".join(_pair_text(k, text_pairs(trial)[k]) for k in bad[:2])
                             + f"（至少要 {FLOOR}:1）"})
            continue
        for k, v in change.items():
            if str(t.get(k)) != str(v):
                touched.setdefault(k, [])
                if clause not in touched[k]:
                    touched[k].append(clause)
        t = trial
    # 只列「最後跟原本不一樣」的 key（前後兩句互相抵銷的不算改了）
    for k, reqs in touched.items():
        if str(t.get(k)) != str(tokens.get(k)):
            applied.append({"request": "、".join(reqs), "key": k, "label": LABELS.get(k, k), "from": tokens.get(k), "to": t.get(k)})
        elif not any(set(reqs) & set(x["request"].split("、")) for x in applied):
            kept.append({"request": "、".join(reqs), "reason": f"{LABELS.get(k, k)}前後的要求互相抵銷，最後跟原本一樣"})
    kept = [x for x in kept if not any(set(x["request"].split("、")) <= set(a["request"].split("、")) for a in applied)]
    return {"tokens": t, "applied": applied, "kept": kept, "declined": declined}


def _was(a: dict) -> str:
    if a["from"]:
        return str(a["from"])
    return f"{BODY_PX_DEFAULT}px（預設）" if a["key"] == "font_size" else "預設"


def summary(res: dict) -> str:
    """給使用者看的回覆：實際改了哪些 key、哪些不用改、哪些沒辦法調。沒有任何要求時回空字串。"""
    lines = []
    if res["applied"]:
        lines.append("依你的要求調整了：")
        lines += [f"- {a['label']}：{_was(a)} → {a['to']}（「{a['request']}」）" for a in res["applied"]]
    for k in res["kept"]:
        lines.append(f"這項不用調：「{k['request']}」——{k['reason']}。")
    for d in res["declined"]:
        lines.append(f"這項沒辦法調：「{d['request']}」——{d['reason']}。")
    return "\n".join(lines)
