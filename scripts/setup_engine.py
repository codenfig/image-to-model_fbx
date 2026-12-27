#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Install the reconstruction engines on macOS (Intel or Apple Silicon), Linux or Windows.

    python3 scripts/setup_engine.py             TripoSR and pose detection
    python3 scripts/setup_engine.py --pixal3d   Pixal3D, through image-to-3dlab
    python3 scripts/setup_engine.py --check     report what is ready, change nothing

Existing working environments are kept. Every engine gets its own environment; Blender's
Python is never touched. It says what it will download and asks first; --yes skips that.
"""
import argparse
import importlib.util
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENGINE = ROOT / "TripoSR"
TRIPOSR_URL = "https://github.com/VAST-AI-Research/TripoSR.git"
TRIPOSR_COMMIT = "107cefdc244c39106fa830359024f6a2f1c78871"
LAB_URL = "https://github.com/Bingeljell/image-to-3dlab.git"
PYTHONS = ((3, 10), (3, 11))

ADDON = ROOT / "addon/image_to_model_fbx"
sys.path.insert(0, str(ADDON))
_spec = importlib.util.spec_from_file_location("engines", ADDON / "engines.py")
engines = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(engines)
workflow = engines.workflow


def run(*args, cwd=None):
    print("+", " ".join(str(a) for a in args), flush=True)
    subprocess.run([str(a) for a in args], cwd=cwd, check=True)


def works(python, *args, cwd=None):
    return workflow.runnable(python) and subprocess.run(
        [str(python), *args], cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0


def agree(question, yes):
    print(question)
    if yes:
        return
    try:
        answer = input("Continue? [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() not in {"y", "yes"}:
        raise SystemExit("Nothing was changed.")


def need(program, hint):
    found = shutil.which(program)
    if not found:
        raise SystemExit(f"{program} is required. {hint}")
    return found


def make_venv(folder):
    """A Python 3.10 or 3.11 environment: this interpreter, one on the PATH, or one from uv."""
    code = "import sys;print('%d.%d' % sys.version_info[:2])"
    wanted = {"%d.%d" % v for v in PYTHONS}
    for name in (sys.executable, "python3.10", "python3.11",
                 "/usr/local/opt/python@3.10/bin/python3.10", "/opt/homebrew/opt/python@3.10/bin/python3.10"):
        found = shutil.which(name)
        if found and subprocess.run([found, "-c", code], capture_output=True, text=True).stdout.strip() in wanted:
            run(found, "-m", "venv", "--clear", folder)
            return workflow.venv_python(folder)
    uv = shutil.which("uv")
    if not uv:
        raise SystemExit("Python 3.10 or 3.11 is required. Install one of them, or install uv "
                         "(https://docs.astral.sh/uv/), then run this again.")
    run(uv, "venv", "--clear", "--seed", "--python", "3.10", folder)
    return workflow.venv_python(folder)


def triposr_ready():
    python = workflow.venv_python(ENGINE / ".venv")
    return (ENGINE / "run.py").is_file() and works(python, "run.py", "--help", cwd=ENGINE)


def install_triposr():
    if triposr_ready():
        print("TripoSR: the existing working environment is kept.")
        return
    if not (ENGINE / "run.py").is_file():
        git = need("git", "Install Git first.")
        run(git, "clone", "--no-checkout", TRIPOSR_URL, ENGINE)
        run(git, "-C", ENGINE, "checkout", "--detach", TRIPOSR_COMMIT)
    python = make_venv(ENGINE / ".venv")
    run(python, "-m", "pip", "install", "--upgrade", "pip")
    run(python, "-m", "pip", "install", "-r", ROOT / "requirements-triposr.txt")
    site = subprocess.run([str(python), "-c", "import sysconfig;print(sysconfig.get_path('purelib'))"],
                          capture_output=True, text=True, check=True).stdout.strip()
    shutil.copy2(ROOT / "scripts/torchmcubes_cpu/torchmcubes.py", site)
    run(python, "run.py", "--help", cwd=ENGINE)


POSE_TEST = "import mediapipe as mp; assert hasattr(mp.solutions, 'pose')"


def install_pose():
    folder = ROOT / ".pose-venv"
    if works(workflow.venv_python(folder), "-c", POSE_TEST):
        print("Pose detection: the existing working environment is kept.")
        return
    python = make_venv(folder)
    run(python, "-m", "pip", "install", "--upgrade", "pip")
    run(python, "-m", "pip", "install", "--only-binary=:all:", "-r", ROOT / "requirements-pose.txt")
    run(python, "-c", POSE_TEST)


def install_pixal3d(folder, yes):
    if platform.system() == "Darwin" and platform.machine() == "x86_64":
        raise SystemExit("Pixal3D cannot run on an Intel Mac. It needs Apple Silicon, or Linux or Windows with a "
                         "supported graphics card. Use TripoSR on this computer.")
    git, uv = need("git", "Install Git first."), need("uv", "See https://docs.astral.sh/uv/.")
    if not (folder / "scripts/bootstrap_pixal3d.py").is_file():
        run(git, "clone", LAB_URL, folder)
    run(uv, "sync", "--frozen", "--no-dev", "--python", "3.11", cwd=folder)
    python = workflow.venv_python(folder / ".venv")
    # Its own installer names the sizes and licenses, and asks before downloading weights.
    run(python, "scripts/bootstrap_pixal3d.py", *(["--yes"] if yes else []), cwd=folder)
    save(assetfurnace_root=folder)


def save(**values):
    path = Path.home() / workflow.CONFIG_NAME
    config = workflow.read_config()
    config.update({k: str(v) for k, v in values.items()})
    path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print("Saved engine location in", path)


def check():
    print("Computer:", platform.system(), platform.machine())
    ready = triposr_ready()
    print("TripoSR:", "ready" if ready else "not installed")
    print("Pose detection:", "ready" if works(workflow.venv_python(ROOT / ".pose-venv"), "-c", POSE_TEST)
          else "not installed (the rig is fitted from the mesh alone)")
    found = engines.find_assetfurnace()
    print("Pixal3D:", (engines.pixal3d_problem(*found) or f"ready in {found[0]}") if found else "not installed")
    return 0 if ready or found else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--pixal3d", action="store_true", help="install Pixal3D instead of TripoSR")
    parser.add_argument("--pixal3d-folder", type=Path, default=Path.home() / "image-to-3dlab")
    parser.add_argument("--no-pose", action="store_true", help="skip pose detection")
    parser.add_argument("--check", action="store_true", help="report only")
    parser.add_argument("--yes", action="store_true", help="do not ask before downloading")
    args = parser.parse_args()
    if args.check:
        return check()
    if args.pixal3d:
        agree(f"This installs image-to-3dlab in {args.pixal3d_folder} and then runs its Pixal3D setup.", args.yes)
        install_pixal3d(args.pixal3d_folder.expanduser().absolute(), args.yes)
        return 0
    agree("This installs TripoSR" + ("" if args.no_pose else " and MediaPipe Pose") + f" in {ROOT}: up to 6 GB of "
          "packages on Linux, less on macOS and Windows.\nThe first generation downloads TripoSR's weights as well.", args.yes)
    install_triposr()
    if not args.no_pose:
        try:
            install_pose()
        except subprocess.CalledProcessError:
            print("Pose detection could not be installed. Characters still work; rigs are fitted from the mesh alone.")
    save(project_root=ROOT)
    return check()


if __name__ == "__main__":
    os.environ.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")
    try:
        raise SystemExit(main())
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"Setup stopped: this command failed: {' '.join(exc.cmd)}")
