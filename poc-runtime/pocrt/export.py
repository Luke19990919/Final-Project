"""Downloads for step 9: a single-file HTML (poc.html) and an SVG that Figma can open (poc-figma.svg).

    build_html(store, project_id, version) -> bytes        one self-contained HTML: JS, CSS, images and fonts inside, runs from file://
    build_figma_svg(store, project_id, version) -> bytes   every page as one picture (mobile width), side by side, name under each

Both raise FileNotFoundError when the project / version / build output does not exist. Results are cached in <version>/export/ and
rebuilt when anything in dist/ changes. A real .fig file cannot be produced: the SVG holds one PICTURE per page, not editable layers.
"""
from __future__ import annotations
import base64, hashlib, html, json, mimetypes, re, subprocess
from pathlib import Path
from urllib.parse import unquote
from .versions import VersionStore, VersionInfo

_SCREENSHOT_DIR = Path(__file__).resolve().parent.parent / "screenshot"
_CODE_VERSION = "1"                       # bump when the output format changes: invalidates the cache
PAGE_WIDTH, GAP, LABEL_H, HEAD_H = 390, 48, 56, 132
FIGMA_NOTE = "每頁是一張圖，不是可以編輯的圖層"

MIME = {".woff2": "font/woff2", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf", ".svg": "image/svg+xml", ".png": "image/png",
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".ico": "image/x-icon"}


def _info(store: VersionStore, project_id: str, version: int | str) -> VersionInfo:
    v = f"v{version}" if isinstance(version, int) or str(version).isdigit() else str(version)
    try:
        info = store.get(project_id, v)
    except ValueError as e:
        raise FileNotFoundError(str(e))
    if not (info.dist / "index.html").is_file():
        raise FileNotFoundError(f"{project_id}/{v}: no build output (dist/index.html)")
    return info


def _stamp(info: VersionInfo) -> str:
    h = hashlib.sha1(_CODE_VERSION.encode())
    for p in sorted(info.dist.rglob("*")):
        if p.is_file():
            st = p.stat(); h.update(f"{p.relative_to(info.dist)}:{st.st_size}:{int(st.st_mtime)}".encode())
    app = info.path / "src" / "generated" / "App.jsx"
    if app.is_file():
        h.update(app.read_bytes())
    return h.hexdigest()


def _cached(info: VersionInfo, name: str, make) -> bytes:
    d = info.path / "export"; f = d / name; s = d / (name + ".stamp"); stamp = _stamp(info)
    if f.is_file() and s.is_file() and s.read_text() == stamp:
        return f.read_bytes()
    data = make()
    d.mkdir(exist_ok=True); f.write_bytes(data); s.write_text(stamp)
    return data


def _data_uri(p: Path) -> str:
    mime = MIME.get(p.suffix.lower()) or mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


def _asset(dist: Path, ref: str) -> Path | None:
    """A reference such as ./assets/x.png, /assets/x.png or assets/x.png?v=1 -> the file inside dist (never outside it)."""
    ref = unquote(ref.split("?")[0].split("#")[0].strip())
    if not ref or ref.startswith(("data:", "http:", "https:", "//", "blob:")):
        return None
    p = (dist / ref.lstrip("/")).resolve()
    return p if p.is_file() and dist.resolve() in p.parents else None


def _inline_refs(text: str, dist: Path, *, css: bool) -> str:
    """Replace every reference to a file in dist/assets (url(...) in CSS, "./assets/..." strings in JS) with a data URI."""
    def one(ref: str, keep: str):
        p = _asset(dist, ref)
        return _data_uri(p) if p and p.suffix.lower() in MIME else keep
    if css:
        return re.sub(r"url\(\s*(['\"]?)([^'\")]+)\1\s*\)", lambda m: f"url({m.group(1)}{one(m.group(2), m.group(2))}{m.group(1)})", text)
    return re.sub(r"([\"'`])((?:\./|/)?assets/[^\"'`\s?#]+)\1", lambda m: f"{m.group(1)}{one(m.group(2), m.group(2))}{m.group(1)}", text)


def build_html(store: VersionStore, project_id: str, version: int | str) -> bytes:
    info = _info(store, project_id, version)
    return _cached(info, "poc.html", lambda: _make_html(info))


def _make_html(info: VersionInfo) -> bytes:
    dist = info.dist
    page = (dist / "index.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script\b[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*>\s*</script>", page)
    if len([s for s in scripts if _asset(dist, s)]) > 1 or list(dist.rglob("*.js")) and len(list(dist.rglob("*.js"))) > 1:
        raise RuntimeError("這個 POC 的程式被拆成多個檔案，沒辦法包成單一 HTML")
    hashes: list[str] = []

    def script(m):
        p = _asset(dist, m.group(1))
        if not p:
            return m.group(0)
        js = _inline_refs(p.read_text(encoding="utf-8"), dist, css=False).replace("</script", "<\\/script").replace("<!--", "<\\!--")
        hashes.append("'sha256-" + base64.b64encode(hashlib.sha256(js.encode("utf-8")).digest()).decode() + "'")
        return f'<script type="module">{js}</script>'

    def style(m):
        p = _asset(dist, m.group(1))
        if not p:
            return m.group(0)
        return "<style>" + _inline_refs(p.read_text(encoding="utf-8"), dist, css=True).replace("</style", "<\\/style") + "</style>"

    def icon(m):
        p = _asset(dist, m.group(2))
        return m.group(1) + _data_uri(p) + m.group(3) if p else m.group(0)

    page = re.sub(r"<script\b[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*>\s*</script>", script, page)
    page = re.sub(r"<link\b[^>]*rel=[\"']stylesheet[\"'][^>]*\bhref=[\"']([^\"']+)[\"'][^>]*>", style, page)
    page = re.sub(r"(<link\b[^>]*\bhref=[\"'])([^\"']+)([\"'][^>]*>)", icon, page)
    # the original policy says script-src 'self': an inline script needs its hash allowed, nothing else is loosened
    page = re.sub(r"script-src 'self'", "script-src " + " ".join(hashes or ["'none'"]), page)
    return page.encode("utf-8")


# ── Figma SVG ────────────────────────────────────────────────────────────────────────────────

def _pages(info: VersionInfo) -> list[dict]:
    """[{route, name}] from the generated App.jsx (Route -> PageN) and each page's title; parameter routes get a real id from mock.json."""
    gen = info.path / "src" / "generated"
    app = (gen / "App.jsx").read_text(encoding="utf-8") if (gen / "App.jsx").is_file() else ""
    sample = "1"
    try:
        mock = json.loads((gen / "mock.json").read_text(encoding="utf-8"))
        for rows in mock.values():
            if isinstance(rows, list) and rows and isinstance(rows[0], dict) and "id" in rows[0]:
                sample = str(rows[0]["id"]); break
    except Exception:
        pass
    out, seen = [], set()
    for path, comp in re.findall(r'<Route\s+path="([^"]+)"\s+element=\{<(\w+)\s*/>\}', app):
        if path == "*" or path in seen:
            continue
        seen.add(path)
        f = gen / "pages" / f"{comp}.jsx"
        title = ""
        if f.is_file():
            m = re.search(r'<Page\b[^>]*?\btitle="([^"]*)"', f.read_text(encoding="utf-8"))
            title = m.group(1) if m else ""
        route = re.sub(r":\w+", sample, path)
        out.append({"route": route, "name": title or ("首頁" if path == "/" else path.strip("/"))})
    if not out:
        out = [{"route": "/", "name": "首頁"}]
    return out


def _shoot(html_path: Path, pages: list[dict]) -> list[dict]:
    p = subprocess.run(["node", str(_SCREENSHOT_DIR / "pages.mjs")], cwd=_SCREENSHOT_DIR, capture_output=True, text=True, timeout=180,
                       input=json.dumps({"url": html_path.resolve().as_uri(), "pages": pages, "width": PAGE_WIDTH}))
    if p.returncode != 0:
        raise RuntimeError("截圖失敗：" + (p.stderr or p.stdout)[-400:])
    return json.loads(p.stdout)["pages"]


def build_figma_svg(store: VersionStore, project_id: str, version: int | str) -> bytes:
    info = _info(store, project_id, version)
    return _cached(info, "poc-figma.svg", lambda: _make_svg(store, info))


def _make_svg(store: VersionStore, info: VersionInfo) -> bytes:
    html_bytes = build_html(store, info.project_id, info.version)             # photograph the same file the user downloads
    shots = _shoot(info.path / "export" / "poc.html", _pages(info))
    ok = [s for s in shots if s["png_b64"]]
    if not ok:
        raise RuntimeError("每一頁都截圖失敗：" + "；".join(f"{s['name']}：{s['error']}" for s in shots)[:300])
    top = max(s["height"] for s in ok)
    width = GAP + len(ok) * (PAGE_WIDTH + GAP)
    height = HEAD_H + top + LABEL_H + GAP
    app = (info.path / "src" / "generated" / "App.jsx")
    brand = re.search(r'export const BRAND = "([^"]*)"', app.read_text(encoding="utf-8")) if app.is_file() else None
    title = html.escape(brand.group(1) if brand else info.project_id)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             f'<title>{title}</title>', f'<rect width="{width}" height="{height}" fill="#f4f4f5"/>',
             f'<text x="{GAP}" y="52" font-family="sans-serif" font-size="32" font-weight="700" fill="#18181b">{title}</text>',
             f'<text x="{GAP}" y="92" font-family="sans-serif" font-size="20" fill="#52525b">{html.escape(FIGMA_NOTE)}（手機寬度 {PAGE_WIDTH}px，共 {len(ok)} 頁）</text>',
             f'<text x="{GAP}" y="112" font-family="sans-serif" font-size="12" fill="#a1a1aa">專案代碼 {html.escape(info.project_id)}・{html.escape(info.version)}</text>']
    for i, s in enumerate(ok):
        x, uri = GAP + i * (PAGE_WIDTH + GAP), "data:image/png;base64," + s["png_b64"]
        parts.append(f'<g id="page-{i + 1}"><image x="{x}" y="{HEAD_H}" width="{PAGE_WIDTH}" height="{s["height"]}" href="{uri}" xlink:href="{uri}"/>'
                     f'<rect x="{x}" y="{HEAD_H}" width="{PAGE_WIDTH}" height="{s["height"]}" fill="none" stroke="#d4d4d8"/>'
                     f'<text x="{x}" y="{HEAD_H + top + 36}" font-family="sans-serif" font-size="24" fill="#18181b">{html.escape(s["name"])}</text></g>')
    parts.append("</svg>")
    return "\n".join(parts).encode("utf-8")
