from __future__ import annotations

import json
import tempfile
from pathlib import Path


def run(state: dict) -> dict:
    task = state.get("task", "build")
    prev = state.get("poc_build") or {}
    limits = ["假資料，重新整理後會重置"]
    if task == "fix":
        limits = ["已修正搜尋過濾問題"] + limits
    state["poc_build"] = {
        "preview_url": "http://localhost:5199/poc/demo/",   # 假網址；Dev B 換成真預覽
        "source_path": "poc-runtime/builds/demo",
        "features_implemented": ["刊登書籍", "依課程／書名搜尋", "預約面交"]
        + (["結合智慧手環的心率異常自動通報", "手機推播通知提醒"] if (state.get("options") or {}).get("fake_hardware") else []),
        "known_limitations": limits,
        "build_log": f"[fake] {task} ok (previous version {prev.get('version', 0)})",
    }
    if task == "fix":      # 真 dev 把修改紀錄寫在版本目錄的 poc_meta.json（不在交接物裡）；fake_fix_noop 模擬「報 ok 但沒改到東西」
        d = Path(tempfile.mkdtemp(prefix="fake-poc-"))
        noop = (state.get("options") or {}).get("fake_fix_noop")
        (d / "poc_meta.json").write_text(json.dumps({"fix_patch_files": [] if noop else ["src/generated/Home.jsx"],
                                                     "fix_summary": "" if noop else "調整了搜尋過濾"}), "utf-8")
        state["poc_build"]["source_path"] = str(d)
    return state
