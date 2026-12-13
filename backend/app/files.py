"""驗收截圖：Agent 存成本機檔案（絕對路徑），這裡改寫成 API URL 並提供靜態路由。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

DEFAULT_OUT = Path(__file__).resolve().parents[1] / "agents" / "research" / "out" / "acceptance"


def base_dir() -> Path:
    return Path(os.environ.get("ACCEPTANCE_OUT_DIR") or DEFAULT_OUT).resolve()


def url_for(pid: str, rel: str) -> str:
    return f"/api/projects/{pid}/evidence/{rel}"


def rewrite_evidence(pid: str, report: dict) -> None:
    """evidence_screenshot 若是 <base>/<pid>/ 底下的絕對路徑 → 改成 /api/projects/{pid}/evidence/<相對路徑>。"""
    root = (base_dir() / pid).resolve()
    for r in report.get("results", []):
        shot = r.get("evidence_screenshot")
        if shot and os.path.isabs(shot):
            try:
                r["evidence_screenshot"] = url_for(pid, Path(shot).resolve().relative_to(root).as_posix())
            except ValueError:
                pass                     # 不在預期目錄：原樣保留


def resolve(pid: str, rel: str) -> Optional[Path]:
    root = (base_dir() / pid).resolve()
    p = (root / rel).resolve()
    return p if root in p.parents and p.is_file() else None
