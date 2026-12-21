from __future__ import annotations

import copy
import json
from pathlib import Path

# UIUX 維護的範例（與 #2 實際輸出同步、通過 schema 與 contracts）；有就用，沒有退回下面的內建舊格式
_EXAMPLE = Path(__file__).resolve().parents[2] / "agents" / "uiux" / "examples" / "demo_design_spec.json"

def _styles() -> list[dict]:
    """假 #2 的三個提案：直接用 UIUX 的 pen.dev 三組色系（agents/uiux/styles.py 的 STYLE_PRESETS），不另存色碼，避免兩邊不同步。"""
    from backend.agents.uiux.styles import STYLE_PRESETS
    return [{"id": f"style-{p['id']}", "name": p["name"], "recommended": i == 0, "rationale": p["personality"], "audience": p["audience"],
             "tokens": dict(p["tokens"])} for i, p in enumerate(STYLE_PRESETS)]


_STYLES = _styles()
_PAGES = [
    {"name": "首頁", "purpose": "搜尋與瀏覽書籍", "maps_to_feature": "依課程／書名搜尋",
     "components": ["搜尋框", "書籍卡片列表", "刊登按鈕"], "states": ["empty", "loading", "error"], "copy": {"search_placeholder": "輸入課程或書名"}},
    {"name": "刊登書籍", "purpose": "上架一本書", "maps_to_feature": "刊登書籍",
     "components": ["書名輸入", "價格輸入", "書況選擇", "送出按鈕"], "states": ["loading", "error", "success"], "copy": {"submit": "刊登"}},
    {"name": "書籍詳情", "purpose": "查看並預約面交", "maps_to_feature": "預約面交",
     "components": ["書籍資訊", "賣家資訊", "預約面交按鈕", "時間地點選擇"], "states": ["loading", "error"], "copy": {"reserve": "預約面交"}},
]
_FLOW = "flowchart LR\n  A[首頁] --> B[搜尋書籍]\n  B --> C[書籍詳情]\n  C --> D[預約面交]\n  A --> E[刊登書籍]"


def run(state: dict) -> dict:
    task = state.get("task", "design")
    if task == "design" and _EXAMPLE.is_file():
        spec = copy.deepcopy(json.loads(_EXAMPLE.read_text(encoding="utf-8")))
        spec["chosen_style"] = None
        state["design_spec"] = spec
    elif task == "design":
        state["design_spec"] = {"user_flow": _FLOW, "pages": _PAGES, "style_options": _STYLES, "chosen_style": None}
    elif task == "finalize":
        spec = dict(state["design_spec"])
        spec["chosen_style"] = state.get("chosen_style")
        state["design_spec"] = spec
    elif task == "revise":
        spec = dict(state["design_spec"])
        spec["pages"] = [dict(p) for p in spec.get("pages", [])]
        if (state.get("options") or {}).get("fake_revise_add_page"):      # 測試用：模擬 revise 改變頁面結構
            spec["pages"].append({"name": "語音輸入", "route": "/voice-input", "purpose": "用說的輸入", "maps_to_feature": "搜尋",
                                  "components": ["麥克風按鈕"], "states": ["loading", "error"], "copy": {}})
        state["design_spec"] = spec
    return state
