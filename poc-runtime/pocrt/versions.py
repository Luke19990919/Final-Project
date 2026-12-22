"""Each build gets its own directory: versions/<project_id>/v<N>/{src files..., dist/}."""
from __future__ import annotations
import json, re, shutil
from dataclasses import dataclass
from pathlib import Path
from .paths import TEMPLATE, VERSIONS_DIR

_SAFE = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_SKIP = {"node_modules", "dist", "package-lock.json", "export"}


def safe_id(s: str) -> str:
    if not _SAFE.match(s) or s in {".", ".."}:
        raise ValueError(f"unsafe project id: {s!r}")
    return s


@dataclass
class VersionInfo:
    project_id: str
    version: str          # "v1"
    path: Path            # workspace dir

    @property
    def dist(self) -> Path:
        return self.path / "dist"


class VersionStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else VERSIONS_DIR

    def project_dir(self, project_id: str) -> Path:
        return self.root / safe_id(project_id)

    def list_versions(self, project_id: str) -> list[str]:
        d = self.project_dir(project_id)
        if not d.exists():
            return []
        vs = [p.name for p in d.iterdir() if p.is_dir() and re.fullmatch(r"v\d+", p.name)]
        return sorted(vs, key=lambda v: int(v[1:]))

    def get(self, project_id: str, version: str) -> VersionInfo:
        if not re.fullmatch(r"v\d+", version):
            raise ValueError(f"bad version {version!r}")
        return VersionInfo(project_id, version, self.project_dir(project_id) / version)

    def create(self, project_id: str, copy_from: str | None = None) -> VersionInfo:
        """Allocate next version dir seeded from the template (or from an earlier version for fix rounds)."""
        existing = self.list_versions(project_id)
        n = int(existing[-1][1:]) + 1 if existing else 1
        info = self.get(project_id, f"v{n}")
        info.path.mkdir(parents=True, exist_ok=False)
        src = self.get(project_id, copy_from).path if copy_from else TEMPLATE
        shutil.copytree(src, info.path, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(*_SKIP))
        return info

    def write_meta(self, info: VersionInfo, meta: dict) -> None:
        (info.path / "poc_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    def read_meta(self, info: VersionInfo) -> dict:
        p = info.path / "poc_meta.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}

    def write_file(self, info: VersionInfo, rel: str, content: str) -> None:
        """Write generated code; refuses paths that escape the workspace or touch tooling files."""
        target = (info.path / rel).resolve()
        if info.path.resolve() not in target.parents:
            raise ValueError(f"path escapes sandbox: {rel}")
        top = Path(rel).parts[0]
        if top in {"node_modules", "dist"} or Path(rel).name in {"package.json", "vite.config.js", "postcss.config.js"}:
            raise ValueError(f"not allowed to write: {rel}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
