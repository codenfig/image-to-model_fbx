"""Paths and local configuration. No Blender or ML imports required."""
import json
import os
from pathlib import Path

CONFIG_NAME = ".image2human_fbx.json"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
RECORD_SUFFIX = ".license.json"


def venv_python(venv):
    """The interpreter inside a virtual environment, spelled for this OS."""
    return Path(venv) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def runnable(python):
    return Path(python).is_file() and os.access(python, os.X_OK)


def read_config(home=None):
    try:
        config = json.loads((Path(home or Path.home()) / CONFIG_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return {k: v for k, v in config.items() if isinstance(v, str) and v} if isinstance(config, dict) else {}


def find_engine(home=None, project=None):
    home = Path(home or Path.home())
    candidates = [project, os.environ.get("IMAGE2HUMAN_ROOT"), read_config(home).get("project_root"),
                  home / "Documents/Blenders/image_to_3d",
                  home / "Documents/Blenders/image_to_3d/image-to-model_fbx"]
    for root in candidates:
        if not root:
            continue
        root = Path(root).expanduser().absolute()
        engine = root / "TripoSR"
        python = venv_python(engine / ".venv")
        if (engine / "run.py").is_file() and runnable(python):
            pose = venv_python(root / ".pose-venv")
            return engine, python, pose if runnable(pose) else None
    raise FileNotFoundError("TripoSR not found. Run scripts/setup_engine.py from the project, or set paths in Advanced.")


def default_folder(home=None):
    return Path(home or Path.home()) / "Documents/Image2Human FBX"


def output_path(image, home=None, folder=None):
    """A new .fbx path whose sibling files (.glb, .stl, license record) are also free."""
    folder = Path(folder) if folder else default_folder(home)
    folder.mkdir(parents=True, exist_ok=True)
    stem = Path(image).stem + "_character"
    name, i = stem, 2
    while any((folder / (name + suffix)).exists() for suffix in (".fbx", ".glb", ".stl", RECORD_SUFFIX)):
        name = f"{stem}_{i}"
        i += 1
    return folder / (name + ".fbx")


def save_log(text, folder=None, home=None):
    """Keep a failed engine's full output where the user can find it."""
    from datetime import datetime
    logs = (Path(folder) if folder else default_folder(home)) / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    path = logs / (datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".log")
    path.write_text(text, encoding="utf-8")
    return path
