"""One-image workflow paths. No Blender or ML imports required."""
import json
import os
from pathlib import Path

CONFIG_NAME = ".image2human_fbx.json"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}


def find_engine(home=None, project=None):
    home = Path(home or Path.home())
    candidates = []
    if project:
        candidates.append(Path(project).expanduser())
    if os.environ.get("IMAGE2HUMAN_ROOT"):
        candidates.append(Path(os.environ["IMAGE2HUMAN_ROOT"]).expanduser())
    try:
        config = json.loads((home / CONFIG_NAME).read_text(encoding="utf-8"))
        if isinstance(config, dict) and isinstance(config.get("project_root"), str) and config["project_root"]:
            candidates.append(Path(config["project_root"]).expanduser())
    except (OSError, ValueError, TypeError):
        pass
    candidates.extend([home / "Documents/Blenders/image_to_3d",
                       home / "Documents/Blenders/image_to_3d/image-to-model_fbx"])
    for root in candidates:
        root = root.absolute()
        engine = root / "TripoSR"
        python = engine / ".venv/bin/python"
        if (engine / "run.py").is_file() and python.is_file() and os.access(python, os.X_OK):
            pose = root / ".pose-venv/bin/python"
            return engine, python, pose if pose.is_file() and os.access(pose, os.X_OK) else None
    raise FileNotFoundError("TripoSR not found. Run scripts/build_addon.sh from the project, or set paths in Advanced.")


def output_path(image, home=None, folder=None):
    folder = Path(folder) if folder else Path(home or Path.home()) / "Documents/Image2Human FBX"
    folder.mkdir(parents=True, exist_ok=True)
    stem = Path(image).stem + "_character"
    dest = folder / (stem + ".fbx")
    i = 2
    while dest.exists():
        dest = folder / (f"{stem}_{i}.fbx")
        i += 1
    return dest
