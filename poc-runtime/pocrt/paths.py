from pathlib import Path
import os

ROOT = Path(__file__).resolve().parent.parent          # poc-runtime/
TEMPLATE = ROOT / "template"
DEPS_DIR = ROOT / ".deps"                              # shared node_modules (installed once)
VERSIONS_DIR = Path(os.environ.get("POC_VERSIONS_DIR", ROOT / "versions"))
PREVIEW_HOST = "127.0.0.1"
PREVIEW_PORT = int(os.environ.get("POC_PREVIEW_PORT", "4173"))
