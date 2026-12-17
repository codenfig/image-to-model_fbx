#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BLENDER="${BLENDER:-/Applications/Blender.app/Contents/MacOS/Blender}"
ADDON="$ROOT/addon/image_to_model_fbx"
cd "$ADDON"
# Stage the new archive so a failed build leaves the previous working ZIP intact.
STAGE="$(mktemp -d "$ROOT/addon/.image2fbx-build.XXXXXX")"
trap 'rm -rf -- "$STAGE"' EXIT
"$BLENDER" --factory-startup --command extension build --output-dir "$STAGE"
shopt -s nullglob
archives=("$STAGE"/image_to_model_fbx-*.zip)
if [[ ${#archives[@]} -ne 1 || ! -s "${archives[0]}" ]]; then
  echo "Build did not produce exactly one nonempty add-on ZIP." >&2
  exit 1
fi
latest="$ADDON/${archives[0]##*/}"
mv -f -- "${archives[0]}" "$latest"
# Remove only older versioned archives of this add-on, not user exports or other ZIPs.
for old in "$ADDON"/image_to_model_fbx-*.zip; do
  if [[ "$old" != "$latest" && "${old##*/}" =~ ^image_to_model_fbx-[0-9]+\.[0-9]+\.[0-9]+([-+][[:alnum:].+-]+)?\.zip$ ]]; then
    rm -- "$old"
    echo "Removed old build: ${old##*/}"
  fi
done
echo "Latest build: $latest"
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
