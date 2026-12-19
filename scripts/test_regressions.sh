#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
BLENDER="${BLENDER:-blender}"
PYTHON="${PYTHON:-python3}"
"$PYTHON" -m compileall -q addon scripts tests
for script in scripts/*.sh; do bash -n "$script"; done
for test in test_workflow test_sheet_worker test_production_worker; do
  "$PYTHON" "tests/$test.py"
done
for test in blender_smoke test_creation_pipeline test_face_detail test_facing test_rig_fit test_studio_panel test_surface test_t_pose test_layers test_template_fit test_separation_recovery test_item_refine test_auto_items; do
  "$BLENDER" -b --factory-startup --python-exit-code 1 --python "tests/$test.py"
done
if [[ "${TEST_PRODUCTION_DEPS:-0}" == 1 ]]; then
  "$PYTHON" tests/test_production_dependencies.py
  IMAGE2FBX_TEST_PYTHON="$(command -v "$PYTHON")" "$BLENDER" -b --factory-startup --python-exit-code 1 --python tests/test_layered_pipeline.py
fi

if [[ "${TEST_REMBG:-0}" == 1 ]]; then
  "$PYTHON" tests/test_rembg_dependency.py
fi
