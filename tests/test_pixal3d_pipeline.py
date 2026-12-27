"""The Pixal3D route and failure handling, with a stand-in for its script. No weights needed."""
import json
import os
import sys
import tempfile
from pathlib import Path

from helpers import Context, Job, addon, bpy, empty_scene, finish, picture
import humanoid
from image_to_model_fbx import engines, exporter, mesh_clean, workflow

SCRIPT = '''
import sys, json, shutil
from pathlib import Path
CLI = MV_MODELS = None
def readiness(): return {"ready": True}
def multiview_readiness(a, b): return {"ready": True}
if __name__ == "__main__":
    here = Path(__file__).parent
    (here / "args.json").write_text(json.dumps(sys.argv[1:]))
    if (here / "fail").exists():
        print("[3/6] Shape\\nout of memory"); raise SystemExit(1)
    shutil.copyfile(here / "model.glb", sys.argv[2])
    Path(sys.argv[2]).with_name("model.provenance.json").write_text(json.dumps(
        {"license": {"name": "MIT + DINOv3"}, "input": {"path": "/private"}}))
'''
addon.register()
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    addon.output_folder = lambda: tmp / "out"
    lab = tmp / "lab"
    python = workflow.venv_python(lab / ".venv")
    python.parent.mkdir(parents=True)
    os.symlink(sys.executable, python)
    cli = engines.executable(lab / "vendor/pixal3d-cpp/build", "trellis-cli")
    cli.parent.mkdir(parents=True)
    cli.touch()
    (lab / "scripts").mkdir()
    (lab / "scripts/pixal3d_generate.py").write_text(SCRIPT)
    empty_scene()
    exporter.character(bpy.context, [humanoid.build("A", voxel=.012)], lab / "scripts/model.glb")
    empty_scene()
    os.environ["ASSETFURNACE_ROOT"] = str(lab)
    settings = bpy.context.scene.image2fbx
    settings.image = str(picture(tmp / "hero.png"))
    settings.back_image = str(picture(tmp / "back.png"))
    settings.triangle_budget, settings.starter_moves, settings.height = 9000, True, 2.
    settings.engine_choice, settings.seed, settings.bone_names, settings.export_glb = "AUTO", 9, "UNITY", True
    context, job = Context(), Job()
    assert job.invoke(context, None) == {"RUNNING_MODAL"}, settings.status
    assert finish(job, context) == {"FINISHED"}, settings.status
    args = json.loads((lab / "scripts/args.json").read_text())
    assert args[0] == str(tmp / "hero.png") and args[2:] == ["--seed", "9", "--back", str(tmp / "back.png")], args
    character = bpy.context.selected_objects[0]
    assert character.name == "hero" and character["image2human_engine"] == "PIXAL3D"
    heights = [v.co.z for v in character.data.vertices]
    assert abs(max(heights) - min(heights) - 2) < .02 and mesh_clean.triangle_count(character) < 9200
    assert character["image2human_facing"].startswith("Source orientation")
    toes = character.parent.data.bones["toe.L"]
    assert toes.tail_local.y < toes.head_local.y, "must face -Y"
    fbx = Path(settings.last_fbx)
    assert fbx.parent == tmp / "out" and fbx.with_suffix(".glb").is_file()
    record = json.loads(fbx.with_name(fbx.stem + workflow.RECORD_SUFFIX).read_text())
    assert record["engine"] == "PIXAL3D" and record["moves"] == ["idle", "walk", "run_b"]
    assert record["engine_record"] == {"license": {"name": "MIT + DINOv3"}} and len(record["outputs"]) == 2

    # Fresh names never overwrite, and an engine failure keeps its whole log.
    assert workflow.output_path("hero.png", folder=tmp / "out").stem == "hero_character_2"
    (lab / "scripts/fail").touch()
    failed = Job()
    assert failed.invoke(context, None) == {"RUNNING_MODAL"}
    assert finish(failed, context) == {"CANCELLED"} and settings.job_state == "ERROR"
    assert "out of memory" in settings.status, settings.status
    logs = list((tmp / "out/logs").iterdir())
    assert len(logs) == 1 and "[3/6] Shape" in logs[0].read_text()

    # A named engine that is missing is an error; it never silently becomes another one.
    settings.engine_choice = "PIXAL3D"
    os.environ["ASSETFURNACE_ROOT"] = str(tmp / "nowhere")
    os.environ["HOME"] = str(tmp)
    assert Job().invoke(context, None) == {"CANCELLED"} and "Pixal3D not found" in settings.status

    # The Cancel button.
    engine = tmp / "TripoSR"
    engine.mkdir()
    (engine / "run.py").write_text("import time; print('Running model', flush=True); time.sleep(60)\n")
    settings.engine_choice, settings.engine, settings.python = "TRIPOSR", str(engine), sys.executable
    slow = Job()
    assert slow.invoke(context, None) == {"RUNNING_MODAL"}
    bpy.ops.image2fbx.cancel()
    assert finish(slow, context) == {"CANCELLED"} and settings.job_state == "CANCELLED"
    assert slow._process.poll() is not None and not addon._processes

    # No OpenGL: baking fails, the run repeats without it and says so.
    (engine / "run.py").write_text(
        "import sys\nfrom pathlib import Path\na=sys.argv\n"
        "print('INFO - Baking texture ...',flush=True)\n"
        "if '--bake-texture' in a: raise SystemExit('cannot open display')\n"
        "o=Path(a[a.index('--output-dir')+1])/'0'; o.mkdir(parents=True,exist_ok=True)\n"
        "c=[(x,y,z) for x in (0,.4) for y in (0,.3) for z in (0,1.8)]\n"
        "f=[(1,2,4,3),(5,7,8,6),(1,5,6,2),(3,4,8,7),(1,3,7,5),(2,6,8,4)]\n"
        "o.joinpath('mesh.obj').write_text(''.join('v %g %g %g .5 .2 .1\\n'%p for p in c)+''.join('f %d %d %d %d\\n'%q for q in f))\n")
    settings.starter_moves = settings.creation_rig = False
    retry = Job()
    assert retry.invoke(context, None) == {"RUNNING_MODAL"}
    assert finish(retry, context) == {"FINISHED"}, settings.status
    assert "OpenGL" in settings.result_warning, settings.result_warning
addon.unregister()
print("PIXAL3D PIPELINE PASSED")
