"""Shared base for research sources: the Document format, HTTP, and on-disk cache."""
from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal, Optional

import httpx

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
_HERE = Path(__file__).resolve().parents[1]
CACHE_DIR = Path(os.getenv("RESEARCH_CACHE_DIR") or (_HERE / ".cache"))


@dataclass
class Document:
    """One source text. `text` is the original content and is the only basis for checking quotes."""
    url: str
    title: str
    text: str
    platform: str                                  # ptt | dcard | appstore | web
    source_type: Literal["爬蟲", "搜尋"]            # crawled full text / search-result snippet
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def _cache_path(key: str) -> Path:
    return CACHE_DIR / (hashlib.sha1(key.encode()).hexdigest() + ".json")


def cache_get(key: str) -> Optional[object]:
    if os.getenv("RESEARCH_NO_CACHE"):
        return None
    p = _cache_path(key)
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
    return None


def cache_put(key: str, value: object) -> None:
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        _cache_path(key).write_text(json.dumps(value, ensure_ascii=False), "utf-8")
    except OSError:
        pass


def http_get(url: str, *, params: dict | None = None, cookies: dict | None = None, timeout: float = 15) -> httpx.Response:
    return httpx.get(url, params=params, cookies=cookies, headers={"User-Agent": UA, "Accept-Language": "zh-TW,zh;q=0.9"},
                     timeout=timeout, follow_redirects=True)


_WS = re.compile(r"\s+")


def norm(s: str) -> str:
    """Normalize for quote checks: drop whitespace, unify full-width punctuation, ignore case."""
    s = s.replace("，", ",").replace("。", ".").replace("！", "!").replace("？", "?").replace("：", ":").replace("「", "\"").replace("」", "\"")
    return _WS.sub("", s).lower()
