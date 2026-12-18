#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYTHON="${PYTHON:-python3.10}"
"$PYTHON" -c 'import sys,platform; assert sys.version_info[:2]==(3,10), "Use Python 3.10"; print(platform.platform())'
"$PYTHON" -m venv "$ROOT/.production-venv"
P="$ROOT/.production-venv/bin/python"
"$P" -m pip install --only-binary=:all: -r "$ROOT/requirements-production-intel.txt"
if [[ "${INSTALL_REMBG:-0}" == 1 ]]; then
  "$P" -m pip install --only-binary=:all: -r "$ROOT/requirements-production-intel.txt" 'rembg==2.0.59'
fi
"$P" -m pip check
"$P" -c 'import onnxruntime as o, trimesh, xatlas; assert "CPUExecutionProvider" in o.get_available_providers(); print("CPU production dependencies import successfully")'
echo "Production Python: $P"
