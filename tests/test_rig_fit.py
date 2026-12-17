"""Stylized human geometry regression: oversized head, short legs, arms down."""
import sys
from pathlib import Path
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import human
from mathutils import Vector

def ellipsoid(name, center, scale):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=20,ring_count=12,location=center)
    obj=bpy.context.object
    obj.name=name
    obj.scale=scale
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    return obj

addon.register()
try:
    bpy.ops.object.select_all(action="SELECT");bpy.ops.object.delete(use_global=False)
    parts=[ellipsoid("oversized head",(0,0,1.68),(.41,.33,.38)),
           ellipsoid("neck",(0,0,1.30),(.09,.10,.13)),
           ellipsoid("torso",(0,0,1.02),(.25,.18,.29)),
           ellipsoid("pelvis",(0,0,.72),(.22,.15,.17))]
    for sign in [-1,1]:
        parts.extend([ellipsoid("upper arm",(sign*.31,0,1.03),(.09,.09,.18)),
                      ellipsoid("forearm",(sign*.35,0,.79),(.075,.075,.15)),
                      ellipsoid("hand",(sign*.35,-.015,.63),(.08,.07,.09)),
                      ellipsoid("thigh",(sign*.13,0,.51),(.10,.115,.22)),
                      ellipsoid("shin",(sign*.13,0,.21),(.08,.09,.18)),
                      ellipsoid("shoe",(sign*.13,-.06,.06),(.11,.18,.065))])
    human.select_only(bpy.context,parts)
    bpy.ops.object.join()
    mesh=bpy.context.object
    human.orient(bpy.context,[mesh],(0,0,0),True,0)
    arm=human.rig(bpy.context,mesh,[])
    assert arm["image2human_fit"]=="Mesh silhouette"
    assert len([b for b in arm.data.bones if b.use_deform])==21 and len(arm.data.bones)==30
    bones=arm.data.bones
    lo,hi=human.bounds([mesh])
    # Head/neck should account for exaggerated head size, not standard 8-head anatomy.
    print("Fitted neck",tuple(bones["neck"].head_local),"mesh bounds",tuple(lo),tuple(hi))
    assert 1.12<bones["neck"].head_local.z<1.55
    assert bones["head"].tail_local.z>1.85
    assert bones["thigh.L"].head_local.x>0 and bones["thigh.R"].head_local.x<0
    assert bones["forearm.L"].head_local.x>0.22
    assert bones["forearm.R"].head_local.x<-.22
    assert bones["shin.L"].tail_local.z<bones["shin.L"].head_local.z
    assert bones["toe.L"].tail_local.y<bones["foot.L"].head_local.y
    assert all(b.length>0 for b in bones)
    assert bones["forearm.L"].use_connect and bones["shin.R"].use_connect
    assert all(abs(sum(g.weight for g in v.groups)-1)<1e-5 for v in mesh.data.vertices)
    assert arm["image2human_ik_active"]==4, arm["image2human_ik_active"]
    for b in bones:
        if b.use_deform:
            assert (arm.pose.bones[b.name].head-b.head_local).length<.03, b.name
    ctrl=arm.pose.bones["CTRL_hand.L"]
    old=arm.pose.bones["forearm.L"].tail.copy()
    ctrl.location.z+=.05
    bpy.context.view_layer.update()
    assert (arm.pose.bones["forearm.L"].tail-old).length>.005
    ctrl.location=(0,0,0)
    bpy.context.view_layer.update()
    # Review and rebind after a manual edit.
    human.select_only(bpy.context,[mesh])
    assert bpy.ops.image2fbx.edit_alignment()=={"FINISHED"}
    assert bpy.context.mode=="EDIT_ARMATURE"
    arm.data.edit_bones["forearm.L"].tail.x+=.015
    bpy.ops.object.mode_set(mode="OBJECT")
    assert bpy.ops.image2fbx.rebind_weights()=={"FINISHED"}
    assert all(abs(sum(g.weight for g in v.groups)-1)<1e-5 for v in mesh.data.vertices)
    print("MESH FIT AND REBIND PASSED")
finally:
    addon.unregister()
