"""Run: blender -b --factory-startup --python-exit-code 1 --python tests/blender_smoke.py"""
import sys
import tempfile
from pathlib import Path
import bpy
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import human
addon.register()
bpy.ops.object.select_all(action="SELECT")
bpy.ops.object.delete(use_global=False)
with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/"axes.obj"
    p.write_text("v 0 0 0\nv -1 0 0\nv 0 0 1\nf 1 2 3\n")
    bpy.ops.wm.obj_import(filepath=str(p),forward_axis="X",up_axis="Z")
    axis_obj=bpy.context.object
    pts=[axis_obj.matrix_world @ v.co for v in axis_obj.data.vertices]
    assert any(v.y < -.99 for v in pts) and any(v.z > .99 for v in pts),pts
    bpy.data.objects.remove(axis_obj,do_unlink=True)
bpy.ops.mesh.primitive_uv_sphere_add()
obj=bpy.context.object
obj.scale=(.45,.3,1.0)
bpy.context.view_layer.update()
human.orient(bpy.context,[obj],(0,0,0),True,1.8)
lo,hi=human.bounds([obj])
assert abs(lo.z)<1e-5 and abs(hi.z-1.8)<1e-5,(lo,hi)
# A synthetic 33-point detection should alter joint projection.
landmarks=[[.5,.5,0,.9] for _ in range(33)]
for i,x,y in [(11,.7,.3),(12,.3,.3),(23,.6,.55),(24,.4,.55),(25,.6,.76),(26,.4,.76),(27,.6,.95),(28,.4,.95),(13,.85,.5),(14,.15,.5)]:
    landmarks[i]=[x,y,0,.9]
j=human.joint_positions(lo,hi,landmarks)
assert j["elbow.L"].x > j["shoulder.L"].x
assert j["ankle.L"].z < j["hip.L"].z
human.refine([obj],1)
obj["image2human"]=True
obj["pose_json"]="[]"
with tempfile.TemporaryDirectory() as tmp:
    folder=Path(tmp)
    image=bpy.data.images.new("fixture", width=2,height=2)
    image.generated_color=(1,.3,.1,1)
    image.filepath_raw=str(folder/"texture.png");image.file_format="PNG";image.save()
    assert addon.materialize(obj,folder,True)
    assert any(n.type=="TEX_IMAGE" and n.image.packed_file for n in obj.data.materials[0].node_tree.nodes)
    arm=human.rig(bpy.context,obj,[])
    assert len([b for b in arm.data.bones if b.use_deform])==21 and len(arm.data.bones)==30
    assert all(abs(sum(g.weight for g in v.groups)-1)<1e-5 for v in obj.data.vertices)
    assert bpy.ops.image2fbx.pose_controls()=={"FINISHED"}
    bpy.ops.object.mode_set(mode="OBJECT")
    blend=folder/"rigged.blend"
    assert bpy.ops.image2fbx.save_rigged_blend(filepath=str(blend))=={"FINISHED"}
    assert blend.stat().st_size>1000
    # Select only mesh; exporter must include its rig.
    human.select_only(bpy.context,[obj])
    dest=folder/"character.fbx"
    assert bpy.ops.image2fbx.export(filepath=str(dest))=={"FINISHED"}
    assert dest.stat().st_size>1000
    arm_bones=[b.name for b in arm.data.bones if b.use_deform]
    bpy.ops.object.select_all(action="SELECT");bpy.ops.object.delete(use_global=False)
    # Remove the source texture and all loaded images to verify FBX embeds it.
    for img in list(bpy.data.images):
        if img.name not in ("Render Result","Viewer Node"):
            bpy.data.images.remove(img)
    (folder/"texture.png").unlink()
    bpy.ops.import_scene.fbx(filepath=str(dest))
    exported_arm=next(o for o in bpy.context.scene.objects if o.type=="ARMATURE")
    assert all(name in exported_arm.data.bones for name in arm_bones)
    assert "CTRL_elbow.L" not in exported_arm.data.bones
    assert "CTRL_knee.R" not in exported_arm.data.bones
    assert any(o.type=="MESH" and o.data.uv_layers for o in bpy.context.scene.objects)
    assert any(n.type=="TEX_IMAGE" and n.image and n.image.has_data
               for o in bpy.context.scene.objects if o.type=="MESH"
               for mat in o.data.materials if mat and mat.use_nodes
               for n in mat.node_tree.nodes), "FBX embedded texture missing"
addon.unregister()
print("HUMAN EDITION SMOKE TEST PASSED")
