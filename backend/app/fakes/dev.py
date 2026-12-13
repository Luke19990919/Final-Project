from __future__ import annotations


def run(state: dict) -> dict:
    task = state.get("task", "build")
    prev = state.get("poc_build") or {}
    limits = ["假資料，重新整理後會重置"]
    if task == "fix":
        limits = ["已修正搜尋過濾問題"] + limits
    state["poc_build"] = {
        "preview_url": "http://localhost:5199/poc/demo/",   # 假網址；Dev B 換成真預覽
        "source_path": "poc-runtime/builds/demo",
        "features_implemented": ["刊登書籍", "依課程／書名搜尋", "預約面交"],
        "known_limitations": limits,
        "build_log": f"[fake] {task} ok (previous version {prev.get('version', 0)})",
    }
    return state
