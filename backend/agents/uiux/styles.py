"""#2 UIUX：3 套風格預設（風格預設庫）。

tokens 鍵名對齊 #3 開發 Agent 的 theme（backend/agents/dev/codegen.py）：
  primary, primary_fg, accent, bg, surface, ink, muted, line, danger, success, radius, font
其餘鍵（font_heading、shadow、density…）是給人看的補充，codegen 會忽略。
值只能用 # 色碼、px、字型名稱（codegen 會用正則過濾）。
"""
from __future__ import annotations

import copy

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


def get_preset(style_id: str) -> dict | None:
    for s in STYLE_PRESETS:
        if s["id"] == style_id:
            return copy.deepcopy(s)
    return None


def presets_for_prompt() -> str:
    """給 LLM 看的風格摘要（不含色碼，LLM 只負責寫理由與推薦）。"""
    return "\n".join(
        f"- id={s['id']}｜{s['name']}｜個性：{s['personality']}｜適合：{s['audience']}｜不適合：{s['avoid_for']}"
        for s in STYLE_PRESETS
    )
