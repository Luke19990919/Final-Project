"""Real previews for the style-selection step: one real POC per style option, 3 key screens each, as phone screenshots.

    out = build_style_previews(design_spec, options, project_id)
    out[option_id] = {"preview_url": ..., "screens": [{"route","name","image_url"}], "metrics": {...}}

Nothing is invented: screenshots come from a real build of the SAME spec with that option's tokens (chosen_style),
metrics are computed from the tokens (WCAG contrast, body px) and left out when they cannot be computed.
`base_url` = where the preview server is reachable (default: the standard preview URL). Each variant is its own throw-away project `<project_id>-style-<option_id>` so the real project's versions are not touched;
the PNGs are written into that build's dist/_style/ and are served by the existing preview URL (…/_style/1.png). `time_limit` (default 60 s) is shared by all options: once it runs out the remaining options come back with timed_out=True, no screens and no error. Never raises: a failed
option comes back with {"error": why, "screens": []}. No model call.
"""
from __future__ import annotations
import copy, re, shutil, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "poc-runtime"))
from backend.agents.dev import agent as dev_agent          # noqa: E402
from pocrt import VersionStore                              # noqa: E402
from pocrt.preview import preview_url                       # noqa: E402
from pocrt.screenshot import run_steps                      # noqa: E402

PHONE = (390, 760)


def _rgb(c: str) -> tuple[float, float, float] | None:
    m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", str(c or "").strip())
    if not m:
        return None
    h = m.group(1)
    h = "".join(ch * 2 for ch in h) if len(h) == 3 else h
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _lum(rgb) -> float:
    f = lambda v: v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (f(v) for v in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(fg: str, bg: str) -> float | None:
    a, b = _rgb(fg), _rgb(bg)
    if not a or not b:
        return None
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return round((la + 0.05) / (lb + 0.05), 1)


def metrics_for(tokens: dict) -> dict:
    """Only what can be measured from the tokens; a key is absent when it cannot be computed."""
    m: dict = {}
    c = contrast(tokens.get("ink"), tokens.get("bg"))
    if c is not None:
        m["contrast"] = c
    b = contrast(tokens.get("primary_fg"), tokens.get("primary"))
    if b is not None:
        m["button_contrast"] = b
    px = re.fullmatch(r"(\d+(?:\.\d+)?)px", str(tokens.get("font_size", "")))
    m["body_px"] = float(px.group(1)) if px else 16.0 if tokens else None
    if m["body_px"] is None:
        del m["body_px"]
    elif m["body_px"] == int(m["body_px"]):
        m["body_px"] = int(m["body_px"])
    return m


def key_screens(spec: dict, n: int = 3) -> list[dict]:
    """spec.key_screens when #2 provides it; otherwise the home page plus the next pages that hold real components, in order."""
    given = [s for s in (spec.get("key_screens") or []) if isinstance(s, dict) and s.get("route")]
    if given:
        return [{"route": s["route"], "name": s.get("name") or s["route"]} for s in given[:n]]
    out = []
    for p in spec.get("pages") or []:
        if p.get("components") and p.get("route"):
            out.append({"route": p["route"], "name": p.get("name") or p["route"]})
    out.sort(key=lambda s: s["route"] != "/")
    return out[:n]


def _slug(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "-", str(s))[:24] or "x"


def build_style_previews(spec, options: list[dict], project_id: str, store: VersionStore | None = None,
                         screens: int = 3, viewport=PHONE, base_url: str | None = None, time_limit: float = 60.0) -> dict[str, dict]:
    spec = dev_agent._plain(spec)
    store = store or VersionStore()
    keys = key_screens(spec, screens)
    out: dict[str, dict] = {}
    deadline = time.time() + time_limit
    for o in options:
        oid = str(o.get("id"))
        tokens = dict(o.get("preview") or o.get("tokens") or {})
        res = {"preview_url": None, "screens": [], "metrics": metrics_for(tokens)}
        out[oid] = res
        if time.time() >= deadline:                    # out of time: the proposal still goes out, just without pictures (no error: the UI says "no screenshots yet")
            res["timed_out"] = True
            continue
        try:
            s = copy.deepcopy(spec)
            s["chosen_style"] = {"id": oid, "name": o.get("label") or o.get("name") or oid, "tokens": tokens}
            pid = f"{_slug(project_id)}-style-{_slug(oid)}"
            b = dev_agent.build_poc(s, project_id=pid, store=store, serve=False)      # never starts a server: the caller's preview server serves the files
            if b.get("status") != "success":
                res["error"] = "這個提案的原型沒有建置成功"
                continue
            url = (f"{base_url.rstrip('/')}/preview/{pid}/{b['version']}/" if base_url else preview_url(pid, b["version"]))
            res["preview_url"] = url
            info = store.get(pid, b["version"])
            tmp = info.path / "_shots"
            shots = run_steps(url, [x for k in keys for x in ({"action": "goto", "value": "#" + k["route"]}, {"action": "wait", "value": "500"}, {"action": "screenshot"})],
                              str(tmp), viewport=viewport, timeout=max(10, min(90, int(deadline - time.time()) + 5)))
            png = [st["screenshot"] for st in shots.get("steps", []) if st.get("action") == "screenshot" and st.get("ok") and st.get("screenshot")]
            dest = info.dist / "_style"; dest.mkdir(parents=True, exist_ok=True)
            for i, (k, f) in enumerate(zip(keys, png), 1):
                shutil.copy(f, dest / f"{i}.png")
                res["screens"].append({**k, "image_url": url + f"_style/{i}.png"})
            shutil.rmtree(tmp, ignore_errors=True)
            if len(res["screens"]) < len(keys):
                res["error"] = "有畫面沒有截到"
            if time.time() > deadline:
                res["timed_out"] = True
        except Exception as e:  # noqa: BLE001
            res["error"] = f"預覽失敗：{str(e)[:120]}"
    return out


def rebuild_style_preview(spec, option: dict, project_id: str, store: VersionStore | None = None, base_url: str | None = None,
                          time_limit: float = 60.0) -> dict:
    """After a 'tweak' (the user changed one option's tokens): rebuild and re-shoot ONLY that option. `option` carries the tweaked tokens
    (`preview` or `tokens`). Returns the same entry shape as one value of build_style_previews(); new files get a new version, so old URLs are never reused."""
    out = build_style_previews(spec, [option], project_id, store=store, base_url=base_url, time_limit=time_limit)
    return out[str(option.get("id"))]
