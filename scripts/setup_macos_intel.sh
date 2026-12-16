#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
[[ "$(uname -s)" == Darwin && "$(uname -m)" == x86_64 ]] || { echo "Requires Intel macOS"; exit 1; }
command -v brew >/dev/null
export HOMEBREW_NO_INSTALL_CLEANUP=1
export HOMEBREW_NO_AUTO_UPDATE=1
if ! brew list --versions python@3.10 >/dev/null; then
  brew install python@3.10
fi
PY="$(brew --prefix python@3.10)/bin/python3.10"
ENGINE="$ROOT/TripoSR"
if [[ ! -d "$ENGINE/.git" ]]; then
  git clone https://github.com/VAST-AI-Research/TripoSR.git "$ENGINE"
fi
if [[ -x "$ENGINE/.venv/bin/python" ]] && (cd "$ENGINE" && .venv/bin/python run.py --help >/dev/null); then
  echo "Existing working TripoSR environment retained."
else
  "$PY" -m venv "$ENGINE/.venv"
  source "$ENGINE/.venv/bin/activate"
  python -m pip install --upgrade pip setuptools wheel
  python -m pip install -r "$ROOT/requirements-macos-intel.txt" ninja scikit-build-core pybind11 packaging pathspec --only-binary=llvmlite,numba
  export CMAKE_PREFIX_PATH="$(python -c 'import torch; print(torch.utils.cmake_prefix_path)')"
  export CMAKE_BUILD_PARALLEL_LEVEL=4
  python -m pip install --no-build-isolation -c "$ROOT/requirements-macos-intel.txt" -r "$ENGINE/requirements.txt" 'rembg[cpu]' --only-binary=llvmlite,numba
  python -m pip check
fi
"$ENGINE/.venv/bin/python" "$ROOT/scripts/check_hardware.py"
echo "TripoSR Python: $ENGINE/.venv/bin/python"
echo "TripoSR directory: $ENGINE"
echo "To enable detection, run bash scripts/setup_pose_macos_intel.sh"
