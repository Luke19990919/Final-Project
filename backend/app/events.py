from __future__ import annotations

from . import db


def emit(project_id: str, type_: str, data: dict) -> int:
    return db.add_event(project_id, type_, data)
