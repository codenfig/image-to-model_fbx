"""Manual face labels, UV guided selection, exact shell partition and FBX export."""
import math
import sys
import tempfile
from pathlib import Path
import bpy
import bmesh
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import human, layers, layer_tools, item_refine as refine


def ring():
    n=24; rings=15
    verts=[(.25*math.cos(2*math.pi*i/n),.18*math.sin(2*math.pi*i/n),j*1.8/(rings-1))
           for j in range(rings) for i in range(n)]
    faces=[list(reversed(range(n)))]
    for j in range(rings-1):
        for i in range(n):
            k=(i+1)%n
            faces.append((j*n+i,j*n+k,(j+1)*n+k,(j+1)*n+i))
    faces.append(list(range((rings-1)*n,rings*n)))
    mesh=bpy.data.meshes.new("Fused")
    mesh.from_pydata(verts,[],faces);mesh.update()
    obj=bpy.data.objects.new("Fused",mesh);bpy.context.collection.objects.link(obj)
    obj["image2human"]=True
    mat=bpy.data.materials.new("Baked atlas")
    mat.use_nodes=True
    image=bpy.data.images.new("Test baked color",width=16,height=16,alpha=True)
    pixels=np.ones((16,16,4),np.float32)
    pixels[:,:8,:3]=(.04,.55,.55)
    pixels[:,8:,:3]=(.84,.7,.48)
    image.pixels.foreach_set(pixels.ravel());image.update();image.pack()
    node=mat.node_tree.nodes.new("ShaderNodeTexImage");node.image=image
    bsdf=mat.node_tree.nodes.get("Principled BSDF")
    mat.node_tree.links.new(node.outputs["Color"],bsdf.inputs["Base Color"])
    mesh.materials.append(mat)
    uv=mesh.uv_layers.new(name="Baked")
    for face in mesh.polygons:
        u=.23 if face.center.x>=0 else .77
        for i,index in enumerate(face.loop_indices):
            a=i*math.tau/max(3,len(face.loop_indices))
            uv.data[index].uv=(u+.025*math.cos(a),.5+.025*math.sin(a))
    return obj,mat


def edit_selection(obj,predicate):
    bm=bmesh.from_edit_mesh(obj.data)
    faces=[f for f in bm.faces if predicate(f)]
    refine.replace_selection(obj,bm,faces)
    return len(faces)


def count_selected(obj):
    return len(refine.selected_faces(bmesh.from_edit_mesh(obj.data)))


def signatures(mesh):
    return {tuple(sorted(tuple(round(float(x),6) for x in mesh.vertices[i].co)
                         for i in p.vertices)) for p in mesh.polygons}


def cancel(callable):
    try:
        return callable()=={"CANCELLED"}
    except RuntimeError:
        return True


addon.register()
try:
    for obj in list(bpy.data.objects): bpy.data.objects.remove(obj,do_unlink=True)
    ctx=bpy.context;s=ctx.scene.image2fbx
    body,mat=ring()
    arm=human.rig(ctx,body,[])
    human.select_only(ctx,[body])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="FACE")
    # Mark exact face labels directly on original mesh, no image parser.
    s.refine_label="2"
    hair_count=edit_selection(body,lambda f:f.calc_center_median().z>1.55)
    assert hair_count>4
    assert bpy.ops.image2fbx.mark_item_faces()=={"FINISHED"}
    s.refine_label="4"
    top_count=edit_selection(body,lambda f:.65<f.calc_center_median().z<1.28)
    assert top_count>40
    assert bpy.ops.image2fbx.mark_item_faces()=={"FINISHED"}
    # One-face accessories are valid for explicit manual labels.
    s.refine_label="19"
    bm=bmesh.from_edit_mesh(body.data)
    one=next(f for f in bm.faces if .3<f.calc_center_median().z<.5)
    refine.replace_selection(body,bm,[one])
    assert bpy.ops.image2fbx.mark_item_faces()=={"FINISHED"}
    # Clear and reapply the tiny accessory label without changing its geometry.
    s.refine_label="0"
    assert bpy.ops.image2fbx.mark_item_faces()=={"FINISHED"}
    s.refine_label="19"
    assert bpy.ops.image2fbx.select_marked_faces()=={"FINISHED"}
    assert count_selected(body)==0
    bm=bmesh.from_edit_mesh(body.data)
    one=next(f for f in bm.faces if .3<f.calc_center_median().z<.5)
    refine.replace_selection(body,bm,[one])
    assert bpy.ops.image2fbx.mark_item_faces()=={"FINISHED"}
    # Select item labels for review.
    s.refine_label="4"
    assert bpy.ops.image2fbx.select_marked_faces()=={"FINISHED"}
    assert count_selected(body)==top_count
    s.refine_label="2"
    assert bpy.ops.image2fbx.select_marked_faces()=={"FINISHED"}
    assert count_selected(body)==hair_count
    bpy.ops.object.mode_set(mode="OBJECT")
    attr=body.data.attributes[refine.LABEL_ATTRIBUTE]
    assert attr.domain=="FACE" and attr.data_type=="INT"
    assert bpy.ops.image2fbx.apply_marked_items()=={"FINISHED"}
    group=layer_tools.current_group(ctx)
    names={p.get("image2human_item") for p in group}
    assert names=={None,"Hair","Upper garment","Accessory"},names
    upper=next(p for p in group if p.get("image2human_item")=="Upper garment")
    accessory=next(p for p in group if p.get("image2human_item")=="Accessory")
    assert len(upper.data.polygons)==top_count and len(accessory.data.polygons)==1
    assert len(group)==4 and all(o.parent==arm for o in group)
    assert "hair_secondary" in arm.data.bones

    # Use the texture itself to pick the teal half of the existing upper layer.
    human.select_only(ctx,[upper])
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_mode(type="FACE")
    bm=bmesh.from_edit_mesh(upper.data)
    uv=bm.loops.layers.uv.active
    teal=[f for f in bm.faces if sum(loop[uv].uv.x for loop in f.loops)/len(f.loops)<.5]
    assert len(teal)>10 and len(teal)<len(bm.faces)
    seed=teal[len(teal)//2]
    # Hide one teal face to verify that growth does not select hidden geometry.
    hidden=teal[0] if teal[0]!=seed else teal[-1]
    hidden.hide_set(True)
    refine.replace_selection(upper,bm,[seed])
    s.refine_color_tolerance=.08
    assert bpy.ops.image2fbx.grow_texture_selection()=={"FINISHED"}
    assert count_selected(upper)==len(teal)-1 and not hidden.select
    hidden.hide_set(False)
    assert bpy.ops.image2fbx.grow_texture_selection()=={"FINISHED"}
    assert count_selected(upper)==len(teal)
    # Full-face split must fail and leave the original unchanged.
    bpy.ops.mesh.select_all(action="SELECT")
    s.refine_name="Vest"
    assert cancel(lambda:bpy.ops.image2fbx.split_selected_item())
    assert ctx.mode=="EDIT_MESH"
    edit_selection(upper,lambda f:sum(loop[bmesh.from_edit_mesh(upper.data).loops.layers.uv.active].uv.x for loop in f.loops)/len(f.loops)<.5)
    # Snapshot geometry in object mode, then return with the same selection.
    bpy.ops.object.mode_set(mode="OBJECT")
    original=signatures(upper.data)
    original_count=len(upper.data.polygons)
    bpy.ops.object.mode_set(mode="EDIT")
    assert bpy.ops.image2fbx.split_selected_item()=={"FINISHED"}
    vest=ctx.object
    assert vest!=upper and vest.get("image2human_item")=="Vest"
    assert len(vest.data.polygons)+len(upper.data.polygons)==original_count
    assert signatures(vest.data).isdisjoint(signatures(upper.data))
    assert signatures(vest.data)|signatures(upper.data)==original
    assert vest.data!=upper.data and vest.parent==upper.parent==arm
    assert vest.data.uv_layers.get("Baked") and upper.data.uv_layers.get("Baked")
    assert vest.data.materials[0]==mat and upper.data.materials[0]==mat
    assert any(m.type=="SOLIDIFY" for m in vest.modifiers)
    assert all(abs(sum(g.weight for g in v.groups if g.weight>0)-1)<1e-5
               for o in (vest,upper) for v in o.data.vertices)
    # Rename the remaining upper layer to Shirt; group export still includes all.
    human.select_only(ctx,[upper]);s.refine_name="Shirt"
    assert bpy.ops.image2fbx.rename_layer_item()=={"FINISHED"}
    assert upper.get("image2human_item")=="Shirt"
    assert len(layer_tools.current_group(ctx))==5
    assert "previous file is unchanged" in s.result_warning
    with tempfile.TemporaryDirectory() as tmp:
        destination=Path(tmp)/"refined.fbx"
        human.select_only(ctx,[vest])
        assert bpy.ops.image2fbx.export(filepath=str(destination))=={"FINISHED"}
        before=set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(destination))
        imported=[o for o in bpy.data.objects if o not in before]
        meshes=[o for o in imported if o.type=="MESH"]
        assert len(meshes)==5
        assert any("Vest" in o.name for o in meshes) and any("Shirt" in o.name for o in meshes)
        assert any(o.type=="ARMATURE" and "hair_secondary" in o.data.bones for o in imported)
    print("MANUAL LABELS, TEXTURE GROW, EXACT FACE PARTITION AND FBX ROUND TRIP PASSED")
finally:
    addon.unregister()
