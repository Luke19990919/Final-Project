"""#2 UIUX：3 套風格預設（風格預設庫）。

tokens 鍵名對齊 #3 開發 Agent 的 theme（backend/agents/dev/codegen.py）：
  primary, primary_fg, accent, bg, surface, ink, muted, line, danger, success, radius, font
其餘鍵（font_heading、shadow、density…）是給人看的補充，codegen 會忽略。
值只能用 # 色碼、px、字型名稱（codegen 會用正則過濾）。
"""
from __future__ import annotations

import copy
import re

_FONT_SANS = "'Noto Sans TC', 'PingFang TC', 'Microsoft JhengHei', system-ui, sans-serif"

STYLE_PRESETS: list[dict] = [
    {
        "id": "clean",
        "name": "清爽專業",
        "personality": "冷靜、可信、有效率；大量留白、色彩克制、資訊密度高",
        "audience": "重視效率與信任的使用者：上班族、研究生、B2B／工具型、預約、金融、資訊查詢類產品",
        "avoid_for": "主打社群互動或娛樂感的年輕族群產品（容易顯得冷淡）",
        "tokens": {
            "primary": "#2563EB", "primary_fg": "#FFFFFF", "accent": "#0EA5E9",
            "bg": "#F8FAFC", "surface": "#FFFFFF", "ink": "#0F172A", "muted": "#64748B", "line": "#E2E8F0",
            "danger": "#DC2626", "success": "#16A34A",
            "radius": "8px", "font": _FONT_SANS,
            "font_heading": _FONT_SANS, "shadow": "0 1px 2px rgba(15,23,42,0.06)", "density": "compact",
        },
    },
    {
        "id": "young",
        "name": "活潑年輕",
        "personality": "有活力、友善、有社群感；高彩度主色＋亮黃點綴、大圓角、輕鬆口語文案",
        "audience": "18–24 歲學生與年輕族群、社群／交換／媒合／揪團類服務，常用 IG、Dcard 的使用者",
        "avoid_for": "需要權威感或嚴肅情境的產品（醫療、法律、金融）",
        "tokens": {
            "primary": "#7C3AED", "primary_fg": "#FFFFFF", "accent": "#FACC15",
            "bg": "#FAF5FF", "surface": "#FFFFFF", "ink": "#1E1B4B", "muted": "#6B7280", "line": "#E9D5FF",
            "danger": "#E11D48", "success": "#10B981",
            "radius": "16px", "font": _FONT_SANS,
            "font_heading": _FONT_SANS, "shadow": "0 4px 14px rgba(124,58,237,0.12)", "density": "comfortable",
        },
    },
    {
        "id": "warm",
        "name": "溫暖生活",
        "personality": "親切、有人情味、生活感；大地色系、柔和背景、中等圓角",
        "audience": "重視人情味與在地連結的使用者：社區、二手／手作、餐飲、親子、寵物、家庭生活類",
        "avoid_for": "科技感或追求效率的工具型產品",
        "tokens": {
            "primary": "#C2410C", "primary_fg": "#FFFFFF", "accent": "#65A30D",
            "bg": "#FFF7ED", "surface": "#FFFDF9", "ink": "#3F2A1D", "muted": "#8A7060", "line": "#F1DFCC",
            "danger": "#B91C1C", "success": "#4D7C0F",
            "radius": "12px", "font": _FONT_SANS,
            "font_heading": "'Noto Serif TC', 'Songti TC', serif", "shadow": "0 2px 8px rgba(63,42,29,0.08)", "density": "comfortable",
        },
    },
]

STYLE_IDS = [s["id"] for s in STYLE_PRESETS]

# 長輩／視力不好時改用這 3 套（design/prodvigator_0to1/SPEC.md 9.1；pen.dev「0→1 找方向」第 8 步的 A／B／C）。
# 色碼已調到所有文字色對 bg、surface 都 ≥ 4.5（tests/test_elder_styles.py 鎖住）。
# font_size／font_weight_heading：Dev B codegen 對應 --c-font-size／--c-font-weight-heading（範圍 14～32px、整百）。
ELDER_PRESETS: list[dict] = [
    {
        "id": "elder_warm",
        "name": "暖陽大字",
        "personality": "暖色淺底、字大、圓角大，看起來親切",
        "audience": "長輩、視力退化的使用者，白天在室內用手機",
        "avoid_for": "要塞很多資訊的工具型畫面",
        "why": "暖色淺底、圓角 {radius}，看起來親切。",
        "rec_why": "淺色底比較接近一般手機畫面，字也比一般網頁的 16px 大。",
        "tokens": {
            "primary": "#B65314", "primary_fg": "#FFFFFF", "accent": "#FFD9B8",
            "bg": "#FFF4E6", "surface": "#FFFFFF", "ink": "#3A2A1A", "muted": "#866B52", "line": "#F1DEC6",
            "danger": "#B42318", "success": "#1F7A4D",
            "radius": "16px", "font": _FONT_SANS, "font_heading": _FONT_SANS,
            "font_size": "22px", "font_weight_heading": "800",
            "shadow": "0 2px 8px rgba(58,42,26,0.08)", "density": "comfortable",
        },
    },
    {
        "id": "elder_clinic",
        "name": "診所清爽",
        "personality": "冷色淺底、排版整齊，像診所或藥局的單子",
        "audience": "習慣看處方箋、藥袋的長輩與家屬",
        "avoid_for": "需要溫暖、娛樂感的產品",
        "why": "冷色淺底、圓角 {radius}，像診所或藥局的單子，資訊看起來整齊。",
        "rec_why": "",
        "tokens": {
            "primary": "#0E7D7F", "primary_fg": "#FFFFFF", "accent": "#CFE9EA",
            "bg": "#F3F8F9", "surface": "#FFFFFF", "ink": "#12303A", "muted": "#5B757E", "line": "#D3E3E6",
            "danger": "#B42318", "success": "#1F7A4D",
            "radius": "8px", "font": _FONT_SANS, "font_heading": _FONT_SANS,
            "font_size": "18px", "font_weight_heading": "700",
            "shadow": "0 1px 3px rgba(18,48,58,0.08)", "density": "compact",
        },
    },
    {
        "id": "elder_night",
        "name": "夜讀高對比",
        "personality": "深色底配白字和黃色按鈕，對比最強",
        "audience": "視力不好、怕刺眼，或常在晚上、光線暗的地方用手機的人",
        "avoid_for": "白天在戶外強光下使用（深色畫面會比較暗）",
        "why": "深色底配白字和黃色按鈕，光線暗或怕刺眼時比較好讀；白天在亮處看會比較暗。",
        "rec_why": "",
        "tokens": {
            "primary": "#FFD23F", "primary_fg": "#101114", "accent": "#FFD23F",
            "bg": "#101114", "surface": "#22242B", "ink": "#FFFFFF", "muted": "#B8BAC2", "line": "#3A3D47",
            "danger": "#FF8A80", "success": "#6EE7A0",
            "radius": "4px", "font": _FONT_SANS, "font_heading": _FONT_SANS,
            "font_size": "24px", "font_weight_heading": "900",
            "shadow": "none", "density": "comfortable",
        },
    },
]

ELDER_IDS = [s["id"] for s in ELDER_PRESETS]
ELDER_RECOMMENDED = "elder_warm"


def get_preset(style_id: str) -> dict | None:
    for s in STYLE_PRESETS + ELDER_PRESETS:
        if s["id"] == style_id:
            return copy.deepcopy(s)
    return None


# ---------------------------------------------------------------- 對比（WCAG 2.x；跟 Dev B style_previews.metrics_for 同公式）
_HEX = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})")
TEXT_COLORS = ("ink", "muted", "primary", "danger", "success")   # 會當文字色用的 key
BODY_PX_DEFAULT = 16                                              # 沒有 font_size 時 codegen 的內文字級


def rgb(c: str) -> tuple[int, int, int] | None:
    m = _HEX.fullmatch(str(c or "").strip())
    if not m:
        return None
    h = m.group(1)
    h = "".join(ch * 2 for ch in h) if len(h) == 3 else h
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def luminance(c: str) -> float | None:
    v = rgb(c)
    if v is None:
        return None
    lin = [(x / 255) / 12.92 if x / 255 <= 0.04045 else ((x / 255 + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(fg: str, bg: str) -> float | None:
    a, b = luminance(fg), luminance(bg)
    if a is None or b is None:
        return None
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def body_px(tokens: dict) -> int | float:
    m = re.fullmatch(r"(\d+(?:\.\d+)?)px", str(tokens.get("font_size", "")).strip())
    if not m:
        return BODY_PX_DEFAULT
    v = float(m.group(1))
    return int(v) if v == int(v) else v


def metrics(tokens: dict) -> dict:
    """{contrast: 內文字對背景, button_contrast: 按鈕字對按鈕底, body_px}，程式算的，四捨五入到小數 1 位
    （跟 Dev B style_previews.metrics_for 一樣，提案卡和理由的數字才會一致）。"""
    out: dict = {}
    c = contrast(tokens.get("ink"), tokens.get("bg"))
    if c is not None:
        out["contrast"] = round(c, 1)
    b = contrast(tokens.get("primary_fg"), tokens.get("primary"))
    if b is not None:
        out["button_contrast"] = round(b, 1)
    out["body_px"] = body_px(tokens)
    return out


def text_pairs(tokens: dict) -> dict[str, float]:
    """每個文字色對 bg、surface，以及按鈕字對按鈕底的對比。算不出來的略過。"""
    out = {}
    for f in TEXT_COLORS:
        for b in ("bg", "surface"):
            c = contrast(tokens.get(f), tokens.get(b))
            if c is not None:
                out[f"{f}/{b}"] = c
    c = contrast(tokens.get("primary_fg"), tokens.get("primary"))
    if c is not None:
        out["primary_fg/primary"] = c
    return out


def is_dark(tokens: dict) -> bool:
    lum = luminance(tokens.get("bg"))
    return lum is not None and lum < 0.2


def presets_for_prompt() -> str:
    """給 LLM 看的風格摘要（不含色碼，LLM 只負責寫理由與推薦）。"""
    return "\n".join(
        f"- id={s['id']}｜{s['name']}｜個性：{s['personality']}｜適合：{s['audience']}｜不適合：{s['avoid_for']}"
        for s in STYLE_PRESETS
    )
