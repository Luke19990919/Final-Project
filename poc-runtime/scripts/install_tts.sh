#!/usr/bin/env bash
# One command to install the offline TTS used to pre-synthesise AI replies (CPU only). Everything lands in poc-runtime/.deps/tts
# (git-ignored); nothing is added to the backend's dependencies and no model is committed. Disable at runtime: TTS_ENGINE=browser.
#   bash poc-runtime/scripts/install_tts.sh              # Mandarin (Breeze2-VITS) + Taiwanese (Guā-hâng)
#   TTS_NAN_ENGINE=mms bash poc-runtime/scripts/install_tts.sh   # ... with Meta MMS (CC BY-NC) instead of Guā-hâng for Taiwanese
# Guā-hâng: Ryanjelly/gua-hang-taigi-tts at a PINNED commit; every downloaded file is checked against scripts/guahang.lock.json (sha256).
#   Its own venv (torch CPU, pinned) is created at .deps/tts/guahang-venv, or point TTS_GUAHANG_PYTHON at an existing venv.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DEST="${TTS_HOME:-$ROOT/.deps/tts}"
NAN="${TTS_NAN_ENGINE:-guahang}"
mkdir -p "${DEST}"
command -v uv >/dev/null || { echo "需要 uv（https://docs.astral.sh/uv/）"; exit 1; }

# 1) base venv: Mandarin engine (sherpa-onnx) + taibun (Taiwanese text checks) + huggingface_hub
[ -x "${DEST}/venv/bin/python" ] || uv venv "${DEST}/venv" --python 3.12 -q
uv pip install -q --python "${DEST}/venv/bin/python" sherpa-onnx huggingface_hub taibun
"${DEST}/venv/bin/python" - "${DEST}" <<'PY'
import sys
from huggingface_hub import snapshot_download
d = sys.argv[1]
snapshot_download("MediaTek-Research/Breeze2-VITS-onnx", local_dir=f"{d}/breeze2-vits")
print("國語模型 ready:", f"{d}/breeze2-vits")
PY

# 2) Taiwanese engine
if [ "${NAN}" = "mms" ]; then
  "${DEST}/venv/bin/python" - "${DEST}" <<'PY'
import sys
from huggingface_hub import snapshot_download
d = sys.argv[1]
snapshot_download("csukuangfj/vits-mms-nan", local_dir=f"{d}/vits-mms-nan", allow_patterns=["model.onnx", "tokens.txt", "config.json", "README.md", "*.json"])
print("台語模型（MMS，CC BY-NC 4.0，僅供非商業）ready:", f"{d}/vits-mms-nan")
PY
elif [ "${NAN}" = "guahang" ]; then
  GPY="${TTS_GUAHANG_PYTHON:-${DEST}/guahang-venv/bin/python}"
  if [ ! -x "${GPY}" ]; then
    uv venv "${DEST}/guahang-venv" --python 3.12 -q
    EXTRA=""; [ "$(uname -s)" = "Linux" ] && EXTRA="--extra-index-url https://download.pytorch.org/whl/cpu"
    # shellcheck disable=SC2086
    uv pip install -q --python "${DEST}/guahang-venv/bin/python" ${EXTRA} torch==2.11.0 numpy==2.4.6 soundfile==0.14.0 numba==0.68.1 safetensors==0.8.0
    GPY="${DEST}/guahang-venv/bin/python"
  else
    echo "使用既有的 Guā-hâng venv：${GPY}"
  fi
  "${DEST}/venv/bin/python" - "${DEST}/gua-hang" "${ROOT}/scripts/guahang.lock.json" <<'PY'
import hashlib, json, os, sys
from huggingface_hub import snapshot_download
dest, lockf = sys.argv[1], sys.argv[2]
lock = json.load(open(lockf, encoding="utf-8"))
snapshot_download(lock["repo"], revision=lock["revision"], local_dir=dest, allow_patterns=list(lock["files"]))   # only the locked files (no c1 weights, samples, assets)
bad = []
for rel, want in lock["files"].items():
    p = os.path.join(dest, rel)
    got = hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.exists(p) else "(missing)"
    if got != want:
        bad.append((rel, got[:12], want[:12]))
if bad:
    print("sha256 核對失敗：", bad); sys.exit(2)
print(f"外行 Guā-hâng ready（commit {lock['revision'][:7]}，{len(lock['files'])} 個檔案 sha256 皆相符）:", dest)
PY
  "${GPY}" -c "import torch, numpy, soundfile, numba, safetensors; print('guahang venv OK, torch', torch.__version__)"
else
  echo "未知的 TTS_NAN_ENGINE=${NAN}（可用 guahang｜mms）"; exit 1
fi
echo "TTS 安裝完成：${DEST}（驗證：cd poc-runtime && python -m pocrt.tts --check）"
