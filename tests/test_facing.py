"""Facing correction uses conservative bilateral shoe depth and preserves rig transforms."""
import sys
import tempfile
from pathlib import Path
import bpy
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import human

def part(center,scale):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=24,location=center)
    obj=bpy.context.object
    obj.scale=scale
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    return obj

addon.register()
try:
    bpy.ops.object.select_all(action="SELECT");bpy.ops.object.delete(use_global=False)
    parts=[part((0,0,1.7),(.25,.2,.3)),part((0,0,1.1),(.25,.15,.4))]
    for sign in (-1,1):
        parts.extend([part((sign*.16,0,.5),(.11,.10,.36)),
                      part((sign*.16,0,.23),(.08,.08,.16)),
                      part((sign*.16,.085,.075),(.10,.18,.075))])
    human.select_only(bpy.context,parts);bpy.ops.object.join()
    mesh=bpy.context.object
    assert human.facing_from_feet([mesh])=="BACKWARD", human.facing_from_feet([mesh])
    assert human.correct_facing(bpy.context,[mesh],"AUTO")=="Auto-corrected using feet"
    assert human.facing_from_feet([mesh])=="FORWARD"
    arm=human.rig(bpy.context,mesh,[])
    relative=arm.matrix_world.inverted() @ mesh.matrix_world
    old_head=arm.data.bones["head"].head_local.copy()
    human.select_only(bpy.context,[mesh])
    assert bpy.ops.image2fbx.flip_facing()=={"FINISHED"}
    assert human.facing_from_feet([mesh])=="BACKWARD"
    now=arm.matrix_world.inverted() @ mesh.matrix_world
    assert max(abs(now[i][j]-relative[i][j]) for i in range(4) for j in range(4))<1e-5
    assert (arm.data.bones["head"].head_local-old_head).length<1e-6
    assert bpy.ops.image2fbx.flip_facing()=={"FINISHED"}
    assert human.facing_from_feet([mesh])=="FORWARD"
    # Confirm the exported character still faces Blender's front after round-trip.
    mesh["image2human"]=True
    with tempfile.TemporaryDirectory() as temp:
        fbx=Path(temp)/"facing.fbx"
        assert bpy.ops.image2fbx.export(filepath=str(fbx))=={"FINISHED"}
        bpy.ops.object.select_all(action="SELECT");bpy.ops.object.delete(use_global=False)
        bpy.ops.import_scene.fbx(filepath=str(fbx))
        imported=[o for o in bpy.context.scene.objects if o.type=="MESH"]
        assert human.facing_from_feet(imported)=="FORWARD"
    print("FACING CORRECTION PASSED")
finally:
    addon.unregister()
