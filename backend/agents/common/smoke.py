"""Real-model smoke test: confirm that a tier's model ID works (and, optionally, that it can read images). Goes through llm.complete,
so it is counted in the cross-process quota ledger and the usage log (never calls litellm directly).

  PYTHONPATH=. uv run --project backend python -m backend.agents.common.smoke --tier cheap --vision   # 1 call: text + red image
  PYTHONPATH=. uv run --project backend python -m backend.agents.common.smoke --status                # today's quota only, no call

Each --tier is exactly 1 call; there are no automatic retries (LLM_MAX_RETRIES=0), so the count stays exact.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import struct
import sys
import time
import zlib

from . import llm


def _png_solid(w: int, h: int, rgb: tuple[int, int, int]) -> bytes:
    raw = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))

    def chunk(t: bytes, d: bytes) -> bytes:
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tier", action="append", default=[], help="tier to test (repeatable); 1 call each")
    ap.add_argument("--vision", action="store_true", help="attach a 32x32 red image in the same call and check it is read as red")
    ap.add_argument("--status", action="store_true", help="print quota_status() only")
    args = ap.parse_args(argv)
    if args.status or not args.tier:
        print(json.dumps(llm.quota_status(), ensure_ascii=False, indent=2))
        return 0
    if llm.is_mock() or not llm.has_api_key():
        print("Needs a real API key and LLM_MOCK must be off")
        return 2
    os.environ["LLM_MAX_RETRIES"] = "0"
    ok = True
    for tier in args.tier:
        q = "用繁體中文回答：台灣的首都是哪裡？只回答城市名。"
        content: object = q
        if args.vision:
            img = base64.b64encode(_png_solid(32, 32, (220, 38, 38))).decode()
            content = [{"type": "text", "text": "回答兩件事，用「｜」分隔：(1) " + q + " (2) 這張圖是什麼顏色？只回答一個顏色詞。"},
                       {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}}]
        st: dict = {"project_id": "smoke"}
        t0 = time.perf_counter()
        try:
            text = llm.complete([{"role": "user", "content": content}], tier=tier, agent="smoke", state=st, max_tokens=400)
            err = ""
        except llm.LLMError as e:
            text, err = "", str(e)[:300]
        u = (st.get("llm_usage") or [{}])[-1]
        row = {"tier": tier, "model": llm.model_for(tier), "ok": not err, "s": round(time.perf_counter() - t0, 1),
               "prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
               "text": text.strip()[:80], "error": err}
        if args.vision:
            row["vision_ok"] = bool(text) and "紅" in text.split("｜")[-1]
            ok &= row["vision_ok"]
        ok &= row["ok"]
        print(json.dumps(row, ensure_ascii=False))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
