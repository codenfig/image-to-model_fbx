"""Exercise the real one-click operator with a deterministic fake TripoSR subprocess.

Run with Blender in background. No AI weights or real human image required.
"""
import shutil
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
import image_to_model_fbx as addon

# Only the GUI timer scheduling is substituted. The subprocess, import, rig,
# texture packing, exporter and generation state transitions are real.
class BackgroundContext:
    def __init__(self):
        self.window_manager=SimpleNamespace(event_timer_add=lambda *a,**k: object(),
                                            modal_handler_add=lambda *a: None,
                                            event_timer_remove=lambda *a: None)
    def __getattr__(self,name):
        return getattr(bpy.context,name)

class Job:
    automatic=True
    reuse_source=False
    _process=None
    _timer=None
    _log=None
    _temp=None
    def report(self,level,msg):
        print(level, msg)
    def __getattr__(self,name):
        return getattr(addon.Generate,name).__get__(self,Job)

FIXTURE="""v -0.3 -0.3 0
v 0.3 -0.3 0
v 0.3 0.3 0
v -0.3 0.3 0
v -0.3 -0.3 1.8
v 0.3 -0.3 1.8
v 0.3 0.3 1.8
v -0.3 0.3 1.8
vt 0 0
vt 1 0
vt 1 1
vt 0 1
f 1/1 4/2 3/3 2/4
f 5/1 6/2 7/3 8/4
f 1/1 2/2 6/3 5/4
f 2/1 3/2 7/3 6/4
f 3/1 4/2 8/3 7/4
f 4/1 1/2 5/3 8/4
"""

addon.register()
original_output=addon.workflow.output_path
try:
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        engine=root/"TripoSR"
        engine.mkdir()
        img=bpy.data.images.new("test input",width=4,height=4)
        img.generated_color=(.6,.2,.1,1)
        source=root/"human.png"
        img.filepath_raw=str(source)
        img.file_format="PNG"
        img.save()
        (engine/"run.py").write_text(
            "import sys,shutil,json\nfrom pathlib import Path\n"
            "a=sys.argv[1:]\n"
            "out=Path(a[a.index('--output-dir')+1])/'0'\n"
            "out.mkdir(parents=True)\n"
            "Path(__file__).with_name('args.json').write_text(json.dumps(a))\n"
            "out.joinpath('mesh.obj').write_text("+repr(FIXTURE)+")\n"
            "if '--bake-texture' in a: shutil.copyfile(a[0],out/'texture.png')\n"
        )
        addon.workflow.output_path=lambda image: original_output(image,folder=root/"export")
        settings=bpy.context.scene.image2fbx
        settings.layered=False
        settings.engine=str(engine)
        settings.python=shutil.which("python3")
        settings.quality="DETAIL"
        settings.texture=True
        settings.creation_rig=True
        assert bpy.ops.image2fbx.select_source(filepath=str(source))=={"FINISHED"}
        assert not settings.busy and not (engine/"args.json").exists()
        job=Job()
        job.reuse_source=True
        job.filepath=""
        ctx=BackgroundContext()
        assert job.invoke(ctx,None)=={"RUNNING_MODAL"}, settings.status
        assert settings.busy and settings.stage==2
        assert addon._preview_path==str(source)
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            result=job.modal(ctx,SimpleNamespace(type="TIMER"))
            if result in ({"FINISHED"},{"CANCELLED"}): break
            time.sleep(.05)
        else: raise AssertionError("Fixture timed out")
        assert result=={"FINISHED"}, settings.status
        assert settings.stage==5 and not settings.busy
        assert settings.job_state=="WARNING" and "mesh-fitted rig is approximate" in settings.result_warning
        fbx=Path(settings.last_fbx)
        assert fbx.is_file() and fbx.stat().st_size>0
        import json
        args=json.loads((engine/"args.json").read_text())
        assert args[args.index("--mc-resolution")+1]=="256"
        assert args[args.index("--texture-resolution")+1]=="2048"
        assert "--bake-texture" in args
        assert any(o.type=="ARMATURE" for o in bpy.context.scene.objects)
        # The user may turn off rig and texture, and reuse the selected source.
        settings.quality="FAST"
        settings.creation_rig=False
        settings.texture=False
        settings.layer_source="SCHP"
        settings.layered=True  # Missing optional parser must retain the legacy result.
        second=Job();second.filepath=str(source)
        assert second.execute(ctx)=={"RUNNING_MODAL"}
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            result=second.modal(ctx,SimpleNamespace(type="TIMER"))
            if result in ({"FINISHED"},{"CANCELLED"}): break
            time.sleep(.05)
        else: raise AssertionError("Second fixture timed out")
        assert result=={"FINISHED"},settings.status
        assert "Layered surfaces skipped:" in settings.result_warning
        settings.layered=False
        assert fbx.exists() and Path(settings.last_fbx)!=fbx
        args=json.loads((engine/"args.json").read_text())
        assert args[args.index("--mc-resolution")+1]=="64"
        assert "--bake-texture" not in args
        mesh=bpy.context.selected_objects[0]
        assert mesh.type=="MESH" and not any(m.type=="ARMATURE" for m in mesh.modifiers)
        # Four image tiles are processed and exported independently.
        settings.input_mode="SHEET"
        settings.creation_rig=True
        settings.texture=True
        before=set(bpy.data.objects)
        batch=Job();batch.reuse_source=True;batch.filepath=""
        assert batch.invoke(ctx,None)=={"RUNNING_MODAL"}
        deadline=time.monotonic()+40
        while time.monotonic()<deadline:
            result=batch.modal(ctx,SimpleNamespace(type="TIMER"))
            if result in ({"FINISHED"},{"CANCELLED"}): break
            time.sleep(.05)
        else: raise AssertionError("Batch fixture timed out")
        assert result=={"FINISHED"},settings.status
        assert settings.batch_total==4 and settings.batch_done==4
        paths=[Path(f) for f in json.loads(settings.batch_files)]
        assert len(set(paths))==4 and all(p.is_file() and p.stat().st_size for p in paths)
        assert [p.stem for p in paths]==[f"human_{c}_character" for c in "ABCD"]
        created=[o for o in bpy.data.objects if o not in before and o.type=="MESH"]
        assert len(created)==4
        assert len({o.parent for o in created if o.parent and o.parent.type=="ARMATURE"})==4
        centers=[(addon.human.bounds([o])[0]+addon.human.bounds([o])[1])/2 for o in created]
        assert len({(round(v.x,2),round(v.y,2)) for v in centers})==4
        assert len(bpy.context.selected_objects)==4
        settings.input_mode="SINGLE"
        # Cancel a running local process and verify the job is released.
        (engine/"run.py").write_text("import time; time.sleep(60)\n")
        cancelled=Job(); cancelled.filepath=str(source)
        assert cancelled.execute(ctx)=={"RUNNING_MODAL"}
        assert cancelled.modal(ctx,SimpleNamespace(type="ESC"))=={"CANCELLED"}
        assert not settings.busy and settings.job_state=="CANCELLED"
        assert cancelled._process.poll() is not None
        # A nonzero backend exit is reported without a success file.
        (engine/"run.py").write_text("raise SystemExit(3)\n")
        failed=Job(); failed.filepath=str(source)
        assert failed.execute(ctx)=={"RUNNING_MODAL"}
        failed._process.wait(timeout=10)
        assert failed.modal(ctx,SimpleNamespace(type="TIMER"))=={"CANCELLED"}
        assert not settings.busy and settings.job_state=="ERROR" and not settings.last_fbx
        print("ONE-CLICK CREATION PIPELINE PASSED")
finally:
    addon.workflow.output_path=original_output
    addon.unregister()
