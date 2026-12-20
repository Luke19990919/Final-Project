"""run_steps(): drive a POC in headless Chromium and screenshot every step (for #1 acceptance).

    from pocrt.screenshot import run_steps
    res = run_steps("http://127.0.0.1:4173/preview/demo-textbook/v1/", steps, out_dir)

Step: {"action": goto|click|fill|select|wait|screenshot|assert_text, "selector", "value", "note"}
  selector: "text=申請交換" | "role=button[name=刊登]" | "testid=browse-search-0" | CSS
  goto value: "" (base url) | "#/browse" (hash route) | absolute url
Failed step -> ok=false + error, run CONTINUES. First step is an implicit goto(base url) if not given.
"""
from __future__ import annotations
import json, subprocess
from pathlib import Path

_DIR = Path(__file__).resolve().parent.parent / "screenshot"


def run_steps(url: str, steps: list[dict], out_dir: str, viewport=(1280, 800), timeout: int = 120,
              step_timeout_ms: int | None = None, fake_media: bool = False, init_script: str | None = None, default_lang: str | None = "zh") -> dict:
    """step_timeout_ms: how long one click/fill/assert waits for its element (tool default 5000). Offline tests may shorten it."""
    payload = {"url": url, "steps": steps, "out_dir": str(Path(out_dir).resolve()), "viewport": list(viewport)}
    if default_lang is None:
        payload["no_default_lang"] = True      # the run is about the 國語／台語 gate itself: do not preset poc.lang
    if init_script:
        payload["init_script"] = init_script
    if fake_media:
        payload["fake_media"] = True      # fake camera/mic + webdriver hidden: exercises the real getUserMedia path
    if step_timeout_ms:
        payload["step_timeout_ms"] = step_timeout_ms
    p = subprocess.run(["node", str(_DIR / "shot.mjs")], input=json.dumps(payload), capture_output=True,
                       text=True, timeout=timeout, cwd=_DIR)
    if p.returncode != 0:
        return {"ok": False, "steps": [], "console_errors": [], "error": (p.stderr or p.stdout)[-1500:]}
    return json.loads(p.stdout)
