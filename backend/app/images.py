"""使用者貼上的截圖（data URL）：驗證、存進專案資料夾、之後讀回。

兩個入口共用：POST /api/poc/fill 的 `image`（單張，不落地）與 ProdVigator 問答的 `images`（最多 3 張，存檔以便重跑、回放）。
只收 image/jpeg、png、webp；解碼後 ≤ 1.5 MB；內容開頭的檔頭要和宣告的格式一致。圖片位元組不寫進 DB／log／LangGraph 狀態，
訊息裡只留 {name, mime, bytes, url}。
"""
from __future__ import annotations

import base64
import binascii
import os
import re
import uuid
from pathlib import Path

MAX_BYTES = 1_572_864                 # 1.5 MB（解碼後）
MAX_IMAGES = 3                        # 問答一則訊息最多幾張
EXT = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
_RE = re.compile(r"^data:(image/(?:jpeg|png|webp));base64,([A-Za-z0-9+/=\s]+)$")
NAME_RE = re.compile(r"^img-[0-9a-f]{12}\.(?:jpg|png|webp)$")
ANY_NAME_RE = re.compile(r"^(?:img-[0-9a-f]{12}\.(?:jpg|png|webp)|(?:doc|web)-[0-9a-f]{12}\.txt)$")   # 專案附件資料夾裡所有合法檔名（圖片＋文件＋網頁文字）


class ImageError(ValueError):
    def __init__(self, status: int, msg: str):
        super().__init__(msg)
        self.status, self.msg = status, msg


def _magic_ok(mime: str, b: bytes) -> bool:
    if mime == "image/jpeg":
        return b[:3] == b"\xff\xd8\xff"
    if mime == "image/png":
        return b[:8] == b"\x89PNG\r\n\x1a\n"
    return b[:4] == b"RIFF" and b[8:12] == b"WEBP"


def parse_data_url(s: str) -> tuple[str, bytes]:
    """→ (mime, bytes)；不合格丟 ImageError（413＝太大、422＝格式不對），訊息是給使用者看的白話。"""
    if not isinstance(s, str):
        raise ImageError(422, "圖片格式不對")
    head = s[:64]
    if not head.startswith("data:"):
        raise ImageError(422, "圖片格式不對，請重新貼上或選擇圖片")
    m = _RE.match(s)
    if not m:
        raise ImageError(422, "只能使用 JPEG、PNG 或 WebP 圖片")
    if len(m.group(2)) > MAX_BYTES * 4 // 3 + 16:            # 先用長度擋，免得為了拒絕還去解一大包
        raise ImageError(413, "圖片太大了（上限 1.5 MB），請縮小或裁切後再貼上")
    try:
        raw = base64.b64decode(re.sub(r"\s+", "", m.group(2)), validate=True)
    except (binascii.Error, ValueError):
        raise ImageError(422, "圖片內容無法讀取，請重新貼上") from None
    if len(raw) > MAX_BYTES:
        raise ImageError(413, "圖片太大了（上限 1.5 MB），請縮小或裁切後再貼上")
    if not raw or not _magic_ok(m.group(1), raw):
        raise ImageError(422, "圖片內容和格式不符，請重新貼上")
    return m.group(1), raw


def parse_many(urls: list[str] | None) -> list[tuple[str, bytes]]:
    urls = urls or []
    if len(urls) > MAX_IMAGES:
        raise ImageError(422, f"一次最多 {MAX_IMAGES} 張圖片")
    return [parse_data_url(u) for u in urls]


# ---------------------------------------------------------------- 存檔（問答用）
def attach_dir() -> Path:
    return Path(os.environ.get("ATTACHMENTS_DIR") or Path(__file__).resolve().parents[1] / "data" / "attachments")


def save(pid: str, parsed: list[tuple[str, bytes]]) -> list[dict]:
    """存進 <attach_dir>/<pid>/；回 [{name, mime, bytes, url}]（放進訊息 meta，不含圖片位元組）。"""
    out = []
    if not parsed:
        return out
    d = attach_dir() / pid
    d.mkdir(parents=True, exist_ok=True)
    for mime, raw in parsed:
        name = f"img-{uuid.uuid4().hex[:12]}.{EXT[mime]}"
        (d / name).write_bytes(raw)
        out.append({"name": name, "mime": mime, "bytes": len(raw), "url": f"/api/projects/{pid}/attachments/{name}"})
    return out


def resolve(pid: str, name: str) -> Path | None:
    if not ANY_NAME_RE.match(name):
        return None
    p = attach_dir() / pid / name
    return p if p.is_file() else None


def load(pid: str, name: str) -> tuple[str, bytes] | None:
    """給 Agent 讀圖：→ (mime, bytes) 或 None（檔案不在，例如匯入的 bundle 沒帶圖）。"""
    p = resolve(pid, name)
    if not p:
        return None
    mime = next((m for m, e in EXT.items() if p.suffix == "." + e), "")
    return mime, p.read_bytes()
