"""Real-model smoke test: confirm which models the free tier can call (at most 6 calls; each tier stops at the first success).

  PYTHONPATH=. uv run --project backend python -m backend.agents.common.smoke

Candidate order comes from the PM; vision first tries the model chosen for default, with one tiny image.
No automatic retries (the call count stays exact); hitting a 429 is recorded and that candidate is skipped.
"""
from __future__ import annotations

import base64
import json
import struct
import sys
import time
import zlib

from . import llm  # loads .env

CANDIDATES = {
    "default": ["gemini/gemini-flash-latest", "gemini/gemini-2.5-flash"],
    "cheap": ["gemini/gemini-flash-lite-latest", "gemini/gemini-2.5-flash-lite"],
}
MAX_CALLS = 6


def _png_solid(w: int, h: int, rgb: tuple[int, int, int]) -> bytes:
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


def _call(model: str, content) -> dict:
    t0 = time.perf_counter()
    try:
        resp = llm.litellm.completion(model=model, messages=[{"role": "user", "content": content}], max_tokens=400, num_retries=0, timeout=60)
        u = resp.usage
        hidden = getattr(resp, "_hidden_params", {}) or {}
        return {"model": model, "ok": True, "ms": int((time.perf_counter() - t0) * 1000),
                "prompt_tokens": u.prompt_tokens, "completion_tokens": u.completion_tokens,
                "text": (resp.choices[0].message.content or "").strip()[:80],
                "finish_reason": resp.choices[0].finish_reason,
                "resp_model": getattr(resp, "model", None),
                "model_version": (hidden.get("original_response") or {}).get("modelVersion") if isinstance(hidden.get("original_response"), dict) else None,
                "error": ""}
    except Exception as e:
        return {"model": model, "ok": False, "ms": int((time.perf_counter() - t0) * 1000), "error": f"{type(e).__name__}: {str(e)[:300]}",
                "rate_limited": llm._classify(e) in ("rate", "quota")}


def main() -> int:
    if not llm.os.getenv("GEMINI_API_KEY"):
        print("No GEMINI_API_KEY")
        return 2
    calls, chosen = [], {}
    for tier in ("default", "cheap"):
        for m in CANDIDATES[tier]:
            if len(calls) >= MAX_CALLS:
                break
            r = _call(m, "用繁體中文回答：台灣的首都是哪裡？只回答城市名。")
            r["tier"] = tier
            calls.append(r)
            print(json.dumps(r, ensure_ascii=False))
            if r["ok"]:
                chosen[tier] = m
                break
    if "default" in chosen and len(calls) < MAX_CALLS:
        img = base64.b64encode(_png_solid(32, 32, (220, 38, 38))).decode()
        r = _call(chosen["default"], [{"type": "text", "text": "這張圖是什麼顏色？只回答一個顏色詞（繁體中文）。"},
                                      {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}])
        r["tier"] = "vision"
        r["vision_correct"] = r.get("ok") and "紅" in r.get("text", "")
        calls.append(r)
        print(json.dumps(r, ensure_ascii=False))
        if r.get("vision_correct"):
            chosen["vision"] = chosen["default"]
    print("CHOSEN", json.dumps(chosen), "calls", len(calls))
    return 0 if {"default", "cheap", "vision"} <= set(chosen) else 1


if __name__ == "__main__":
    sys.exit(main())
