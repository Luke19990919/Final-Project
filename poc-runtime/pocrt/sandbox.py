"""Sandboxed build.

Isolation level (POC): generated code is only *built* (vite bundles it; it is never executed in
Python/Node on the host). The build subprocess gets a scrubbed env (no API keys), cwd confined to
the version workspace, a wall-clock timeout and output cap. Real container isolation = future work.
"""
from __future__ import annotations
import hashlib, json, os, re, shutil, subprocess, time
from dataclasses import dataclass
from pathlib import Path
from .paths import DEPS_DIR, TEMPLATE
from .versions import VersionInfo

_ENV_KEEP = ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SHELL")


def _clean_env() -> dict:
    env = {k: os.environ[k] for k in _ENV_KEEP if k in os.environ}
    env.update(CI="1", NODE_ENV="production", npm_config_update_notifier="false",
               npm_config_audit="false", npm_config_fund="false")
    return env


def _run(cmd, cwd, timeout):
    t = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, env=_clean_env(), capture_output=True, text=True, timeout=timeout)
        out, code = (p.stdout or "") + (p.stderr or ""), p.returncode
    except subprocess.TimeoutExpired as e:
        out, code = f"TIMEOUT after {timeout}s\n{(e.stdout or b'')[-2000:]}", 124
    return code, out[-12000:], time.time() - t


def ensure_deps() -> Path:
    """Install template deps once into poc-runtime/.deps; reinstall only when template/package.json changes."""
    DEPS_DIR.mkdir(exist_ok=True)
    pkg = TEMPLATE / "package.json"
    h = hashlib.sha256(pkg.read_bytes()).hexdigest()
    stamp = DEPS_DIR / ".pkg.sha"
    if (DEPS_DIR / "node_modules").exists() and stamp.exists() and stamp.read_text() == h:
        return DEPS_DIR / "node_modules"
    shutil.copy(pkg, DEPS_DIR / "package.json")
    code, out, _ = _run(["npm", "install", "--include=dev", "--no-audit", "--no-fund"], DEPS_DIR, 600)
    if code:
        raise RuntimeError("npm install failed:\n" + out)
    stamp.write_text(h)
    return DEPS_DIR / "node_modules"


class DependencyViolation(Exception):
    """Generated code tried to add/use an npm package that is not in the template."""


# (?<!['"]) : a JSON key such as "from": "category" in the spec data is not an import
_IMPORT_RE = re.compile(r"""(?:(?<!['"])\bfrom\s*|(?<!['"])\bimport\s*\(?\s*|(?<!['"])\brequire\s*\(\s*)(['"])([^'"\n]+)\1""")
_SRC_EXT = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".css", ".html"}


def _pkg_name(spec: str) -> str:
    parts = spec.split("/")
    return "/".join(parts[:2]) if spec.startswith("@") else parts[0]


def check_dependencies(info: VersionInfo) -> None:
    """Hard rule: no new npm deps. (1) workspace package.json must equal the template's,
    (2) every bare import in the workspace source must resolve to a template dependency."""
    tpl = json.loads((TEMPLATE / "package.json").read_text(encoding="utf-8"))
    ws_file = info.path / "package.json"
    ws = json.loads(ws_file.read_text(encoding="utf-8")) if ws_file.exists() else None
    if ws != tpl:
        raise DependencyViolation("package.json differs from the template; adding npm dependencies is not allowed")
    allowed = set(tpl.get("dependencies", {})) | set(tpl.get("devDependencies", {}))
    bad: dict[str, str] = {}
    for f in info.path.rglob("*"):
        if not f.is_file() or f.suffix not in _SRC_EXT or any(p in {"node_modules", "dist"} for p in f.relative_to(info.path).parts):
            continue
        if f.suffix == ".css":
            specs = re.findall(r"@import\s+(?:url\()?['\"]([^'\")]+)", f.read_text(encoding="utf-8", errors="ignore"))
        else:
            specs = [m.group(2) for m in _IMPORT_RE.finditer(f.read_text(encoding="utf-8", errors="ignore"))]
        for sp in specs:
            if sp.startswith((".", "/", "http:", "https:", "data:", "node:", "virtual:")) or sp.endswith((".css", ".json", ".svg", ".png")) and sp.startswith("."):
                continue
            if _pkg_name(sp) not in allowed:
                bad.setdefault(_pkg_name(sp), str(f.relative_to(info.path)))
    if bad:
        raise DependencyViolation("imports of packages not in the template: " + ", ".join(f"{k} (in {v})" for k, v in bad.items()))


@dataclass
class BuildResult:
    ok: bool
    log: str
    seconds: float
    fatal: bool = False      # True = policy violation, must not be 'fixed' by retrying


def build_workspace(info: VersionInfo, timeout: int = 180) -> BuildResult:
    try:
        check_dependencies(info)
    except DependencyViolation as e:
        return BuildResult(False, f"DEPENDENCY CHECK FAILED: {e}", 0.0, fatal=True)
    nm = ensure_deps()
    link = info.path / "node_modules"
    if link.is_symlink() or link.exists():
        link.unlink() if link.is_symlink() else shutil.rmtree(link)
    link.symlink_to(nm, target_is_directory=True)
    code, out, secs = _run([str(nm / ".bin" / "vite"), "build"], info.path, timeout)
    link.unlink()                      # keep version dir source-only + dist
    ok = code == 0 and (info.dist / "index.html").exists()
    return BuildResult(ok, out, secs)
