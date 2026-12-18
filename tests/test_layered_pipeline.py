"""End-to-end generation with real CPU ONNX parsing, synthetic engine and mask.

Requires the optional production dependencies in IMAGE2FBX_TEST_PYTHON.
Does not verify accuracy of a pretrained parser or TripoSR.
"""
import math
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace

import bpy
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
import image_to_model_fbx as addon


class BackgroundContext:
    def __init__(self):
        self.window_manager = SimpleNamespace(
            event_timer_add=lambda *a, **k: object(),
            modal_handler_add=lambda *a: None,
            event_timer_remove=lambda *a: None,
        )
    def __getattr__(self, name):
        return getattr(bpy.context, name)


class Job:
    automatic = True
    reuse_source = False
    _process = _timer = _log = _temp = None

    def report(self, level, msg):
        print(level, msg)

    def __getattr__(self, name):
        return getattr(addon.Generate, name).__get__(self, Job)


def ring_obj():
    n = 16
    lines = []
    for j in range(21):
        for i in range(n):
            a = i * 2 * math.pi / n
            lines.append(f"v {.25*math.cos(a)} {.18*math.sin(a)} {j*.09}")
    lines.extend(["vt 0 0", "vt 1 0", "vt 1 1", "vt 0 1"])
    lines.append("f " + " ".join(f"{i+1}/1" for i in reversed(range(n))))
    for j in range(20):
        for i in range(n):
            k = (i+1) % n
            ids = [j*n+i, j*n+k, (j+1)*n+k, (j+1)*n+i]
            lines.append("f " + " ".join(f"{a+1}/{b+1}" for b,a in enumerate(ids)))
    lines.append("f " + " ".join(f"{i+1}/1" for i in range(20*n,21*n)))
    return "\n".join(lines) + "\n"


MODEL_SCRIPT = """
import sys
import numpy as np
from onnx import helper, TensorProto, save
labels=np.full((32,32),11,dtype=np.uint8)
labels[:6]=2
labels[10:17]=4
labels[19:27]=6
data=np.eye(18,dtype=np.float32)[labels].transpose(2,0,1)[None]
logits=helper.make_tensor("constant",TensorProto.FLOAT,data.shape,data.ravel())
graph=helper.make_graph([helper.make_node("Constant",[],["logits"],value=logits)],"fixture",
          [helper.make_tensor_value_info("pixel_values",TensorProto.FLOAT,[1,3,512,512])],
          [helper.make_tensor_value_info("logits",TensorProto.FLOAT,[1,18,32,32])])
save(helper.make_model(graph,opset_imports=[helper.make_opsetid("",13)],ir_version=9),sys.argv[1])
"""

addon.register()
original_output = addon.workflow.output_path
try:
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        engine = root / "TripoSR"
        engine.mkdir()
        source = root / "human.png"
        image = bpy.data.images.new("reference", width=64, height=96)
        image.generated_color = (.55,.3,.2,1)
        image.filepath_raw = str(source)
        image.file_format = "PNG"
        image.save()
        model = root / "fixture.onnx"
        python = os.environ.get("IMAGE2FBX_TEST_PYTHON") or shutil.which("python3")
        subprocess.run([python,"-c",MODEL_SCRIPT,str(model)],check=True,timeout=30)
        (engine / "fixture.obj").write_text(ring_obj())
        (engine / "run.py").write_text(
            "import sys,shutil\nfrom pathlib import Path\n"
            "a=sys.argv[1:]\n"
            "out=Path(a[a.index('--output-dir')+1])/'0'\n"
            "out.mkdir(parents=True)\n"
            "shutil.copyfile(Path(__file__).with_name('fixture.obj'),out/'mesh.obj')\n"
            "shutil.copyfile(a[0],out/'input.png')\n"
            "shutil.copyfile(a[0],out/'texture.png')\n"
        )
        addon.workflow.output_path=lambda image: original_output(image,folder=root/"export")
        s=bpy.context.scene.image2fbx
        s.engine=str(engine)
        s.python=python
        s.quality="FAST"
        s.texture=True
        s.face_detail=0
        s.creation_rig=True
        s.facing="KEEP"
        s.layered=True
        s.production_python=python
        s.schp_model=str(model)
        before=set(bpy.data.objects)
        job=Job()
        job.filepath=str(source)
        ctx=BackgroundContext()
        assert job.execute(ctx)=={"RUNNING_MODAL"},s.status
        seen=set()
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            seen.add(job._stage)
            result=job.modal(ctx,SimpleNamespace(type="TIMER"))
            if result in ({"FINISHED"},{"CANCELLED"}):
                break
            time.sleep(.05)
        else:
            raise AssertionError("Layered pipeline timed out")
        assert result=={"FINISHED"},s.status
        assert "layers" in seen and s.stage==5 and not s.busy
        assert "Layered surfaces skipped" not in s.result_warning,s.result_warning
        meshes=[o for o in bpy.data.objects if o not in before and o.type=="MESH"]
        assert len(meshes)==4,[(o.name,o.get("image2human_item")) for o in meshes]
        assert {o.get("image2human_item") for o in meshes}=={None,"Hair","Upper garment","Trousers"}
        body=next(o for o in meshes if o.get("image2human_layer")=="Body proxy")
        assert len(body.data.materials)==2 and {f.material_index for f in body.data.polygons}=={0,1}
        assert len({m.parent for m in meshes})==1 and body.parent.type=="ARMATURE"
        assert "hair_secondary" in body.parent.data.bones
        fbx=Path(s.last_fbx)
        assert fbx.is_file() and fbx.stat().st_size
        before=set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(fbx))
        imported=[o for o in bpy.data.objects if o not in before]
        assert len([o for o in imported if o.type=="MESH"])==4
        for item in ("Hair","Upper garment","Trousers"):
            assert any(item in o.name for o in imported if o.type=="MESH")
        assert any(o.type=="ARMATURE" and "hair_secondary" in o.data.bones for o in imported)
        print("Layered generation + CPU ONNX + multi-mesh FBX round trip passed")
finally:
    addon.workflow.output_path=original_output
    addon.unregister()
