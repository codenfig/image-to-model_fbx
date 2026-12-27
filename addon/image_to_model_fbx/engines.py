"""Reconstruction engines: where they live, how to run them, what their licenses allow.

No Blender or ML imports. Engines always run as separate processes in their own
Python environments; nothing from them is loaded into Blender.
"""
import json
import os
import signal
import subprocess
from pathlib import Path

try:
    from . import workflow
except ImportError:  # imported on its own by the tests
    import workflow

TRIPOSR = "TRIPOSR"
PIXAL3D = "PIXAL3D"
LABELS = {TRIPOSR: "TripoSR", PIXAL3D: "Pixal3D"}
ASSETFURNACE_URL = "https://github.com/Bingeljell/image-to-3dlab"


def executable(folder, name):
    return Path(folder) / (name + (".exe" if os.name == "nt" else ""))


def find_assetfurnace(override=None, home=None):
    """Return (root, python) of an image-to-3dlab install that has Pixal3D built, else None."""
    home = Path(home or Path.home())
    roots = [override, os.environ.get("ASSETFURNACE_ROOT"), workflow.read_config(home).get("assetfurnace_root"),
             home / "image-to-3dlab"]
    for root in roots:
        if not root:
            continue
        root = Path(root).expanduser().absolute()
        python = workflow.venv_python(root / ".venv")
        if ((root / "scripts/pixal3d_generate.py").is_file() and workflow.runnable(python)
                and executable(root / "vendor/pixal3d-cpp/build", "trellis-cli").is_file()):
            return root, python
    return None


def pixal3d_problem(root, python, back=False, timeout=60):
    """Ask the install itself whether it can run. Returns None when ready."""
    code = ("import sys,json;sys.path.insert(0,'scripts');import pixal3d_generate as p;"
            "print('READY='+json.dumps(p.multiview_readiness(p.CLI,p.MV_MODELS)['ready'] if " + repr(bool(back)) +
            " else p.readiness()['ready']))")
    try:
        done = subprocess.run([str(python), "-c", code], cwd=str(root), capture_output=True, text=True,
                              timeout=timeout, **quiet())
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"Pixal3D could not be checked: {exc}"
    if "READY=true" in done.stdout:
        return None
    if "READY=false" in done.stdout:
        return ("Front + back needs Pixal3D's multi-view weights: run scripts/bootstrap_pixal3d.py --multiview"
                if back else "Pixal3D weights are missing: run scripts/bootstrap_pixal3d.py")
    return "Pixal3D environment is broken: " + (done.stderr.strip().splitlines() or ["no output"])[-1]


def triposr_command(python, engine, image, output, resolution, texture=None, device="cuda:0"):
    # run.py itself falls back to the CPU when CUDA is not available.
    args = [str(python), str(Path(engine) / "run.py"), str(image), "--device", device,
            "--output-dir", str(output), "--mc-resolution", str(resolution), "--model-save-format", "obj"]
    if texture:
        args += ["--bake-texture", "--texture-resolution", str(texture)]
    return args


def pixal3d_command(python, root, image, output, seed=42, back=None):
    args = [str(python), str(Path(root) / "scripts/pixal3d_generate.py"), str(image), str(output),
            "--seed", str(seed)]
    if back:
        args += ["--back", str(back)]
    return args


def quiet():
    """Popen options that stop Windows from flashing a console."""
    return {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def spawn(args, cwd, log):
    """Start an engine in its own process group, so stopping it also stops its children."""
    options = quiet() if os.name == "nt" else {"start_new_session": True}
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    # Blender's own Python settings must not leak into the engine environments.
    for name in ("PYTHONHOME", "PYTHONPATH"):
        env.pop(name, None)
    return subprocess.Popen(args, cwd=str(cwd), stdout=log, stderr=subprocess.STDOUT,
                            stdin=subprocess.DEVNULL, env=env, **options)


def stop(process):
    """Kill a running engine with everything it started. Pixal3D's work happens in a child."""
    if process is None or process.poll() is not None:
        return
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, **quiet())
        else:
            os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        pass
    if process.poll() is None:
        process.kill()
    process.wait()


def engine_record(output):
    """The license record Pixal3D wrote beside its model, if any."""
    path = Path(output).with_name(Path(output).stem + ".provenance.json")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
