"""Shared fixtures: drive the real Generate operator without a window."""
import sys
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "addon"))
sys.path.insert(0, str(ROOT / "tests"))

import bpy  # noqa: E402

import image_to_model_fbx as addon  # noqa: E402


class Context:
    window_manager = SimpleNamespace(event_timer_add=lambda *a, **k: object(), modal_handler_add=lambda *a: None,
                                     event_timer_remove=lambda *a: None)

    def __getattr__(self, name):
        return getattr(bpy.context, name)


class Job:
    automatic = True
    reuse_source = True
    _process = _timer = _log = _temp = None

    def report(self, level, message):
        print(level, message)

    def __getattr__(self, name):
        return getattr(addon.Generate, name).__get__(self, Job)


def finish(job, context, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = job.modal(context, SimpleNamespace(type="TIMER"))
        if result in ({"FINISHED"}, {"CANCELLED"}):
            return result
        time.sleep(.05)
    raise AssertionError("The job did not finish in time")


def empty_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)


def picture(path):
    image = bpy.data.images.new("reference", 8, 8)
    image.filepath_raw, image.file_format = str(path), "PNG"
    image.save()
    return path
