"""Isolation: these tests set environment variables (LLM_MOCK, IDEA2POC_DB, POC_VERSIONS_DIR, ...) at import time.
Running them in the same pytest process as other people's tests would leak those settings into their tests,
so in the parent process each file runs in a subprocess and only the result is reported."""
import os
import subprocess
import sys
from pathlib import Path

import pytest

_CHILD = "AI_ENG_TEST_CHILD"
_REPO = Path(__file__).resolve().parents[4]


def pytest_pycollect_makemodule(module_path, parent):
    """Parent process: replace the normal Module collector (which would import the module and set env) with a subprocess run."""
    if os.environ.get(_CHILD):
        return None
    return _IsolatedFile.from_parent(parent, path=module_path)


class _IsolatedFile(pytest.File):
    def collect(self):
        item = _IsolatedItem.from_parent(self, name=f"{self.path.name}[isolated]")
        if "e2e" in self.path.name:  # real build / screenshots, slow: follows backend/pyproject.toml's -m 'not slow'; run with -m slow
            item.add_marker(pytest.mark.slow)
        yield item


class _IsolatedItem(pytest.Item):
    def runtest(self):
        # force offline: even with a real key in .env, tests never spend free quota (load_dotenv does not override variables already set)
        env = {**os.environ, _CHILD: "1", "PYTHONPATH": str(_REPO), "LLM_MOCK": "1", "LLM_RPM": "0"}
        p = subprocess.run([sys.executable, "-m", "pytest", str(self.path), "-q", "-p", "no:warnings", "-p", "no:cacheprovider"],
                           cwd=_REPO, env=env, capture_output=True, text=True, timeout=900)
        if p.returncode not in (0, 5):  # 5 = no tests (all skipped)
            raise AssertionError(p.stdout[-4000:] + p.stderr[-2000:])

    def reportinfo(self):
        return self.path, 0, self.name
