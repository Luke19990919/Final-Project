#!/usr/bin/env bash
# One command to install the offline Chinese TTS used to pre-synthesise AI replies (Breeze2-VITS via sherpa-onnx, CPU only).
#   bash poc-runtime/scripts/install_tts.sh        # ~150 MB download, nothing is added to the backend's dependencies
# Everything lands in poc-runtime/.deps/tts (git-ignored). Disable at runtime with TTS_ENGINE=browser.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${TTS_HOME:-$ROOT/.deps/tts}"
mkdir -p "$DEST"
command -v uv >/dev/null || { echo "需要 uv（https://docs.astral.sh/uv/）"; exit 1; }
[ -x "$DEST/venv/bin/python" ] || uv venv "$DEST/venv" --python 3.12 -q
uv pip install -q --python "$DEST/venv/bin/python" sherpa-onnx huggingface_hub
"$DEST/venv/bin/python" - "$DEST/breeze2-vits" <<'PY'
import sys
from huggingface_hub import snapshot_download
snapshot_download("MediaTek-Research/Breeze2-VITS-onnx", local_dir=sys.argv[1])
print("model ready:", sys.argv[1])
PY
"$DEST/venv/bin/python" -c "import sherpa_onnx; print('sherpa-onnx', sherpa_onnx.__version__)"
echo "TTS 安裝完成：${DEST}（驗證：python -m pocrt.tts --check）"
