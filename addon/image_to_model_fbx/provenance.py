"""Write what an exported character was made with, and under which licenses.

This is a record, not legal advice. Only engines whose licenses permit commercial
output are integrated. Hunyuan3D is left out on purpose: its community license does
not cover the EU, the UK or South Korea.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

VERSION = "0.9.0"
DINOV3_LIMITS = ("The DINOv3 License allows commercial use but bans military, nuclear, espionage, gun and "
                 "illegal-weapon uses, and use that breaks sanctions or export rules.")
COMPONENTS = {
    "TRIPOSR": [
        {"name": "TripoSR", "purpose": "3D reconstruction (code and weights)", "license": "MIT",
         "url": "https://github.com/VAST-AI-Research/TripoSR"},
        {"name": "rembg / U-2-Net", "purpose": "background removal", "license": "MIT code, Apache-2.0 model",
         "url": "https://github.com/danielgatis/rembg"},
    ],
    "PIXAL3D": [
        {"name": "Pixal3D (pixal3d.cpp)", "purpose": "3D reconstruction (code and flow weights)", "license": "MIT",
         "url": "https://github.com/raven38/pixal3d.cpp"},
        {"name": "DINOv3 encoder", "purpose": "image conditioning", "license": "DINOv3 License",
         "url": "https://ai.meta.com/resources/models-and-libraries/dinov3-license/", "conditions": [DINOV3_LIMITS]},
    ],
}
POSE = {"name": "MediaPipe Pose", "purpose": "pose detection", "license": "Apache-2.0",
        "url": "https://github.com/google-ai-edge/mediapipe"}
MOTION = {"name": "Kimodo motion clips from image-to-3dlab", "purpose": "animation",
          "license": "NVIDIA Open Model License (NVIDIA claims no ownership of outputs)",
          "url": "https://github.com/Bingeljell/image-to-3dlab"}


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def record(source, outputs, engine, *, rights=False, pose=False, moves=(), settings=None,
           warnings=(), engine_record=None):
    known = engine in COMPONENTS
    parts = list(COMPONENTS.get(engine, []))
    if pose:
        parts.append(POSE)
    if moves:
        parts.append(MOTION)
    data = {
        "schema_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "made_with": {"name": "Image to Model FBX", "version": VERSION,
                      "url": "https://github.com/codenfig/image-to-model_fbx"},
        "input": {"file": Path(source).name if source else None,
                  "sha256": sha256(source) if source and Path(source).is_file() else None,
                  "rights": "confirmed by user" if rights else "not confirmed"},
        "outputs": [{"file": Path(p).name, "sha256": sha256(p)} for p in outputs],
        "engine": engine,
        "model_licenses_allow_commercial_use": True if known else "unknown",
        "components": parts,
        "moves": list(moves),
        "settings": settings or {},
        "warnings": list(warnings),
        "note": "Covers the tools used. Rights in the reference image, and in any person, character or "
                "brand it shows, are yours to clear.",
    }
    if engine_record:
        # Drop local paths: this file is meant to travel with the asset.
        data["engine_record"] = {k: engine_record[k] for k in ("license", "components") if k in engine_record}
    return data


def write(path, data):
    path = Path(path)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path
