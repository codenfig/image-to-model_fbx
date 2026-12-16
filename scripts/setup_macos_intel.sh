#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
[[ "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]] || { echo "Requires Intel macOS"; exit 1; }
command -v brew >/dev/null
brew install python@3.10
PY="$(brew --prefix python@3.10)/bin/python3.10"
ENGINE="$ROOT/TripoSR"
if [[ ! -d "$ENGINE/.git" ]]; then
  git clone https://github.com/VAST-AI-Research/TripoSR.git "$ENGINE"
fi
"$PY" -m venv "$ENGINE/.venv"
source "$ENGINE/.venv/bin/activate"
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r "$ROOT/requirements-macos-intel.txt" ninja
export CMAKE_PREFIX_PATH="$(python -c 'import torch; print(torch.utils.cmake_prefix_path)')"
python -m pip install --no-build-isolation -c "$ROOT/requirements-macos-intel.txt" -r "$ENGINE/requirements.txt" 'rembg[cpu]'
python -m pip check
python "$ROOT/scripts/check_hardware.py"
echo "Engine Python: $ENGINE/.venv/bin/python"
echo "Engine directory: $ENGINE"
