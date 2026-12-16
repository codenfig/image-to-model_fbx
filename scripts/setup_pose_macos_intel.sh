#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
[[ "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]] || { echo "Requires Intel macOS"; exit 1; }
PY="$(brew --prefix python@3.10)/bin/python3.10"
[[ -x "$PY" ]] || { echo "Install python@3.10 first"; exit 1; }
"$PY" -m venv "$ROOT/.pose-venv"
P="$ROOT/.pose-venv/bin/python"
"$P" -m pip install --only-binary=:all: -r "$ROOT/requirements-pose-macos-intel.txt"
"$P" -m pip check
"$P" -c 'import mediapipe as mp; print("MediaPipe",mp.__version__); assert hasattr(mp.solutions,"pose")'
echo "Pose Python: $P"
