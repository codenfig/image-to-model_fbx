"""Check that a wide T-pose cartoon receives balanced horizontal limb joints."""
import sys
from pathlib import Path
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
from image_to_model_fbx import human

def part(center,scale):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16,location=center)
    obj=bpy.context.object
    obj.scale=scale
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    return obj

bpy.ops.object.select_all(action="SELECT");bpy.ops.object.delete(use_global=False)
parts=[part((0,0,1.69),(.29,.24,.34)),part((0,0,1.35),(.095,.10,.13)),
       part((0,0,1.08),(.25,.15,.30)),part((0,0,.78),(.21,.15,.15))]
for side in (-1,1):
    parts.extend([part((side*.42,0,1.24),(.23,.083,.084)),
                  part((side*.72,0,1.24),(.21,.065,.069)),
                  part((side*.96,0,1.24),(.10,.067,.06)),
                  part((side*.13,0,.53),(.10,.10,.24)),
                  part((side*.13,0,.22),(.08,.085,.18)),
                  part((side*.13,-.065,.065),(.11,.17,.065))])
human.select_only(bpy.context,parts)
bpy.ops.object.join()
obj=bpy.context.object
human.orient(bpy.context,[obj],(0,0,0),True,0)
arm=human.rig(bpy.context,obj,[])
print("Fit:",arm["image2human_fit"])
assert "T-pose fit" in arm["image2human_fit"]
bones=arm.data.bones
for name in ("upper_arm","forearm","hand"):
    a,b=bones[name+".L"],bones[name+".R"]
    assert abs(a.head_local.z-b.head_local.z)<.03
    assert abs(a.tail_local.z-b.tail_local.z)<.03
    assert abs(a.head_local.z-a.tail_local.z)<.10
    assert a.tail_local.x>a.head_local.x and b.tail_local.x<b.head_local.x
assert abs(bones["CTRL_root"].head_local.z)<.1
assert abs(bones["chest"].head_local.x)<.03
print("T-POSE FIT PASSED")
