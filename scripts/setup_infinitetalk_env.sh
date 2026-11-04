#!/usr/bin/env bash
# Create the isolated InfiniteTalk engine environment (separate from the web
# service). Mirrors upstream README "Installation" at the pinned commit.
# Needs: Python 3.10 at an absolute path, NVIDIA driver, CUDA toolkit with nvcc
# for flash-attn build, and ffmpeg at an absolute path. Large downloads happen.
# The CUDA 12.1 wheels below are what this pinned upstream README documents;
# they are not assumed to support every recent GPU. Run preflight after setup.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENGINE_DIR="${INFINITETALK_ENGINE_DIR:-$ROOT/engines/infinitetalk}"
SRC="${INFINITETALK_SOURCE_DIR:-$ENGINE_DIR/src}"
VENV="$ENGINE_DIR/venv"
PY="${INFINITETALK_BOOTSTRAP_PYTHON:-/usr/bin/python3.10}"
FFMPEG="${INFINITETALK_FFMPEG:-/usr/bin/ffmpeg}"

[ -f "$SRC/requirements.txt" ] || { echo "Run scripts/fetch_infinitetalk_source.py first" >&2; exit 1; }
[[ "$PY" = /* && -x "$PY" ]] || { echo "Set INFINITETALK_BOOTSTRAP_PYTHON to an executable Python 3.10 absolute path" >&2; exit 1; }
[[ "$FFMPEG" = /* && -x "$FFMPEG" ]] || { echo "Set INFINITETALK_FFMPEG to an executable ffmpeg absolute path" >&2; exit 1; }
"$PY" -c 'import sys; assert sys.version_info[:2] == (3, 10), sys.version' || {
  echo "The InfiniteTalk environment requires bootstrap Python 3.10" >&2; exit 1;
}

"$PY" -m venv "$VENV"
"$VENV/bin/python" -m pip install --upgrade pip wheel
"$VENV/bin/python" -m pip install torch==2.4.1 torchvision==0.19.1 torchaudio==2.4.1 \
  --index-url https://download.pytorch.org/whl/cu121
"$VENV/bin/python" -m pip install -U xformers==0.0.28 --index-url https://download.pytorch.org/whl/cu121
"$VENV/bin/python" -m pip install "misaki[en]" ninja psutil packaging wheel
"$VENV/bin/python" -m pip install flash_attn==2.7.4.post1
"$VENV/bin/python" -m pip install \
  -c "$ROOT/engines/infinitetalk/constraints-upstream-cu121.txt" \
  -r "$SRC/requirements.txt"
# Upstream installs librosa via conda; pip equivalent plus the weight downloader.
"$VENV/bin/python" -m pip install librosa huggingface_hub
echo "Engine env ready: $VENV/bin/python"
echo "Next: run the service environment explicitly: $ROOT/.venv/bin/python -m studio_ai_lab.preflight"
