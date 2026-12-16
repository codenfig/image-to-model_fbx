#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
cd "$ROOT/addon/image_to_model_fbx"
"$BLENDER" --factory-startup --command extension build
# Record the known project root so Blender can find the existing engine.
if [[ -f "$ROOT/TripoSR/run.py" && -x "$ROOT/TripoSR/.venv/bin/python" ]]; then
  "$ROOT/TripoSR/.venv/bin/python" - "$ROOT" <<'CONFIG'
import json, sys
from pathlib import Path
p = Path.home() / ".image2human_fbx.json"
p.write_text(json.dumps({"project_root": sys.argv[1]}, indent=2), encoding="utf-8")
print("Saved local engine location:", sys.argv[1])
CONFIG
fi
