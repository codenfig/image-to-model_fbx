#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build the installable add-on ZIP. Plain Python 3.10+, no Blender needed.

    python3 scripts/build_addon.py        writes dist/image_to_model_fbx-<version>.zip
"""
import importlib.util
import os
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADDON = ROOT / "addon/image_to_model_fbx"


def build(folder=ROOT / "dist"):
    manifest = (ADDON / "blender_manifest.toml").read_text(encoding="utf-8")
    version = re.search(r'^version = "([^"]+)"', manifest, re.M).group(1)
    files = sorted(p for p in ADDON.rglob("*") if p.is_file() and "__pycache__" not in p.parts
                   and p.suffix in {".py", ".toml", ".npz", ".json", ".txt"})
    for needed in ("__init__.py", "motions/walk.npz", "licenses/GPL-3.0.txt", "licenses/Apache-2.0.txt",
                   "licenses/image-to-3dlab-NOTICE.txt"):
        if ADDON / needed not in files:
            raise SystemExit(f"Refusing to build: {needed} is missing")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"image_to_model_fbx-{version}.zip"
    # Write beside the target and swap, so a failed build leaves the last good ZIP alone.
    partial = target.with_suffix(".partial")
    with zipfile.ZipFile(partial, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            info = zipfile.ZipInfo(path.relative_to(ADDON).as_posix(), (2026, 1, 1, 0, 0, 0))
            info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
            archive.writestr(info, path.read_bytes())
    os.replace(partial, target)
    return target


def remember_engine():
    """Tell the add-on where an existing TripoSR install in this folder is."""
    spec = importlib.util.spec_from_file_location("setup_engine", ROOT / "scripts/setup_engine.py")
    setup = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(setup)
    if (setup.ENGINE / "run.py").is_file() and setup.workflow.runnable(setup.workflow.venv_python(setup.ENGINE / ".venv")):
        setup.save(project_root=ROOT)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    print("Built", build())
    remember_engine()
