"""Automatic texture-panel selection: acceptance, abstention and no mutation on failure."""
import sys
from pathlib import Path
import numpy as np
import bpy
import bmesh
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import auto_items, item_refine, human

TEAL=(.04,.55,.55)
CREAM=(.84,.7,.48)


def rejected(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError("Expected ambiguity to be rejected")


def grid():
    n=16
    verts=[(i/n,0,j/n) for j in range(n+1) for i in range(n+1)]
    faces=[(j*(n+1)+i,j*(n+1)+i+1,(j+1)*(n+1)+i+1,(j+1)*(n+1)+i)
           for j in range(n) for i in range(n)]
    mesh=bpy.data.meshes.new("Panel")
    mesh.from_pydata(verts,[],faces);mesh.update()
    obj=bpy.data.objects.new("Panel",mesh)
    bpy.context.collection.objects.link(obj)
    obj["image2human_group"]="test"
    obj["image2human_layer"]="Clothing"
    obj["image2human_item"]="Upper garment"
    img=bpy.data.images.new("Panels",width=16,height=16,alpha=True)
    pixels=np.ones((16,16,4),np.float32)
    pixels[:,:8,:3]=TEAL;pixels[:,8:,:3]=CREAM
    img.pixels.foreach_set(pixels.ravel());img.update()
    mat=bpy.data.materials.new("UV image");mat.use_nodes=True
    tex=mat.node_tree.nodes.new("ShaderNodeTexImage");tex.image=img
    mat.node_tree.links.new(tex.outputs["Color"],mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"])
    mesh.materials.append(mat)
    mesh.uv_layers.new(name="Baked")
    return obj


def uv_pattern(obj,pattern):
    # Edit UVs in Object Mode, then rebuild BMesh for detection.
    uv=obj.data.uv_layers.active
    for p in obj.data.polygons:
        u=.25 if pattern(p.index%16,p.index//16) else .75
        for i,j in enumerate(p.loop_indices):
            uv.data[j].uv=(u+(.01 if i in (1,2) else -.01),.5+(.01 if i>=2 else -.01))


addon.register()
try:
    # Pure color statistics: deterministic, area-weighted; reject even a
    # high-face-count accent if its actual surface area is tiny.
    colors=np.array([TEAL]*64+[CREAM]*64)
    areas=np.ones(128)
    labels,shares=auto_items.cluster(colors,areas)
    labels2,shares2=auto_items.cluster(colors,areas)
    assert np.array_equal(labels,labels2) and np.array_equal(shares,shares2)
    assert np.all(labels[:64]==labels[0]) and np.all(labels[64:]!=labels[0])
    rejected(lambda:auto_items.cluster(np.tile(TEAL,(128,1)),areas))
    rejected(lambda:auto_items.cluster(np.array([(.15,.15,.15)]*64+[(.8,.8,.8)]*64),areas))
    rejected(lambda:auto_items.cluster(colors,np.r_[np.ones(64),np.full(64,.01)]))
    gradient=np.linspace(np.array(TEAL),np.array(CREAM),128)
    rejected(lambda:auto_items.cluster(gradient,areas))

    obj=grid()
    # A strongly contrasting quarter-width connected panel is auto selected.
    uv_pattern(obj,lambda i,j:i<4)
    human.select_only(bpy.context,[obj]);bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="FACE")
    bpy.ops.mesh.select_all(action="DESELECT")
    assert bpy.ops.image2fbx.suggest_contrast()=={"FINISHED"}
    bm=bmesh.from_edit_mesh(obj.data)
    selected=item_refine.selected_faces(bm)
    assert len(selected)==64
    assert all(f.calc_center_median().x<.25 for f in selected)
    assert len(bm.faces)==256
    # Hidden faces cause abstention, preserving the pre-existing selection.
    face=next(f for f in bm.faces if not f.select)
    face.hide_set(True)
    count=len(item_refine.selected_faces(bm))
    assert bpy.ops.image2fbx.suggest_contrast()=={"CANCELLED"}
    assert len(item_refine.selected_faces(bm))==count
    face.hide_set(False)
    bpy.ops.object.mode_set(mode="OBJECT")
    # Same histogram, different topology: a checkerboard is not a panel.
    uv_pattern(obj,lambda i,j:(i+j)%2==0)
    bpy.ops.object.mode_set(mode="EDIT")
    bm=bmesh.from_edit_mesh(obj.data)
    before={f.index for f in item_refine.selected_faces(bm)}
    assert bpy.ops.image2fbx.suggest_contrast()=={"CANCELLED"}
    assert {f.index for f in item_refine.selected_faces(bm)}==before
    bpy.ops.object.mode_set(mode="OBJECT")

    # Optional post-process accepts the clean pattern and partitions exactly;
    # no selection/status changes during generation.
    uv_pattern(obj,lambda i,j:i<4)
    parts=[obj]
    s=bpy.context.scene.image2fbx;s.last_fbx="/previous/result.fbx"
    cloth=obj.modifiers.new("Cloth preview","CLOTH")
    msg=auto_items.split_upper(bpy.context,parts)
    assert len(parts)==1 and "disable cloth" in msg,msg
    obj.modifiers.remove(cloth)
    msg=auto_items.split_upper(bpy.context,parts)
    assert len(parts)==2 and "split upper garment" in msg,msg
    assert parts[1]["image2human_item"]=="Upper garment B"
    assert parts[1]["image2human_layer_method"]=="Texture contrast candidate"
    assert all(o.get("image2human_texture_candidate") for o in parts)
    assert sorted(len(o.data.polygons) for o in parts)==[64,192]
    assert parts[0].data!=parts[1].data
    assert parts[0].data.uv_layers.active and parts[1].data.uv_layers.active
    assert s.last_fbx=="/previous/result.fbx"
    # Second run cannot create extra cuts on a uniform remainder.
    msg=auto_items.split_upper(bpy.context,parts)
    assert len(parts)==2 and "kept upper garment intact" in msg,msg
    print("AUTOMATIC CONTRAST, AREA WEIGHTS, GRADIENT/CHECKERBOARD/HIDDEN REJECTION PASSED")
finally:
    if bpy.context.mode!="OBJECT": bpy.ops.object.mode_set(mode="OBJECT")
    addon.unregister()
