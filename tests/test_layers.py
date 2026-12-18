"""Blender regression: masks, independent layers, weights, physics flags, FBX round trip."""
import math
import tempfile
import sys
from pathlib import Path
import bpy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import layers, production_tools, integrations, human

addon.register()
try:
    assert not bpy.context.scene.image2fbx.layered
    for o in list(bpy.data.objects): bpy.data.objects.remove(o,do_unlink=True)
    # Capped ring mesh representing a stylized silhouette (not a real human).
    n=16; verts=[]; faces=[]
    for j in range(11):
        for i in range(n):
            a=i*2*math.pi/n
            verts.append((.25*math.cos(a),.18*math.sin(a),j*.18))
    faces.append(tuple(reversed(range(n))))
    for j in range(10):
        for i in range(n):
            k=(i+1)%n
            faces.append((j*n+i,j*n+k,(j+1)*n+k,(j+1)*n+i))
    faces.append(tuple(range(10*n,11*n)))
    mesh=bpy.data.meshes.new("fixture");mesh.from_pydata(verts,[],faces);mesh.update()
    obj=bpy.data.objects.new("Fixture",mesh);bpy.context.collection.objects.link(obj)
    obj["image2human"]=True
    uv=mesh.uv_layers.new(name="Baked")
    for i,loop in enumerate(uv.data): loop.uv=(.25,.75)
    mat=bpy.data.materials.new("Fixture material");mesh.materials.append(mat)
    arm=human.rig(bpy.context,obj,[])
    mask=np.zeros((100,80),dtype=np.uint8)
    mask[5:95,10:70]=11
    mask[5:25,10:70]=2
    mask[34:55,10:70]=4
    mask[60:80,10:70]=6
    mask[85:95,10:70]=9
    labels=layers.classify(obj,mask)
    assert (labels==2).sum()>4 and (labels==4).sum()>4
    try: layers.make_layers(bpy.context,obj,np.zeros((100,80),dtype=np.uint8),.005,.003,False,arm)
    except ValueError: pass
    else: raise AssertionError("Empty segmentation must fail safely")
    assert not obj.get("image2human_group")
    parts=layers.make_layers(bpy.context,obj,mask,.008,.004,True,arm)
    assert len(parts)==5
    hair=next(p for p in parts if p.get("image2human_layer")=="Hair")
    cloth=next(p for p in parts if p.get("image2human_item")=="Upper garment")
    pants=next(p for p in parts if p.get("image2human_item")=="Trousers")
    shoe=next(p for p in parts if p.get("image2human_item")=="Left shoe")
    assert all(p.get("image2human_layer")=="Clothing" for p in (cloth,pants,shoe))
    assert [p["image2human_atr_class"] for p in (cloth,pants,shoe)]==[4,6,9]
    assert any(m.type=="CLOTH" for m in pants.modifiers)
    assert not any(m.type=="CLOTH" for m in shoe.modifiers)
    assert len(obj.data.materials)==2
    assert all(f.material_index==int(labels[f.index] in (2,4,6,9)) for f in mesh.polygons)
    assert all(len(p.data.materials)==1 for p in parts[1:])
    assert all(p.parent==arm for p in parts)
    assert "hair_secondary" in arm.data.bones
    assert "hair_secondary" not in obj.vertex_groups
    assert len(hair.data.polygons)<len(mesh.polygons)
    assert all(p.data.uv_layers.get("Baked") for p in parts)
    assert all(p.data.materials[0]==mat for p in parts)
    for v in hair.data.vertices:
        assert abs(sum(g.weight for g in v.groups)-1)<1e-5
        assert {hair.vertex_groups[g.group].name for g in v.groups}<={"hair_secondary","head"}
    assert any(g.weight>.8 for v in hair.data.vertices for g in v.groups if hair.vertex_groups[g.group].name=="hair_secondary")
    solid=next(m for m in cloth.modifiers if m.type=="SOLIDIFY")
    assert abs(solid.thickness-.004*1.8)<1e-5
    assert any(m.type=="COLLISION" for m in obj.modifiers)
    cm=next(m for m in cloth.modifiers if m.type=="CLOTH")
    assert cm.settings.vertex_group_mass=="Garment pins"
    assert cm.collision_settings.use_self_collision
    # Rest-pose clearance should be positive on this regular convex fixture.
    from mathutils.bvhtree import BVHTree
    tree=BVHTree.FromPolygons([v.co for v in obj.data.vertices],[list(f.vertices) for f in obj.data.polygons])
    assert min(tree.find_nearest(v.co)[3] for v in cloth.data.vertices)>.003*1.8
    # Hair control must actually move hair and leave the body unaffected.
    def evaluated_coords(o):
        e=o.evaluated_get(bpy.context.evaluated_depsgraph_get())
        return np.array([tuple(v.co) for v in e.data.vertices])
    bpy.context.view_layer.update()
    before_hair=evaluated_coords(hair);before_body=evaluated_coords(obj)
    bone=arm.pose.bones["hair_secondary"];bone.rotation_mode="XYZ";bone.rotation_euler.x=.3
    bpy.context.view_layer.update()
    assert np.max(np.abs(evaluated_coords(hair)-before_hair))>.001
    np.testing.assert_allclose(evaluated_coords(obj),before_body,atol=1e-6)
    bone.rotation_euler.x=0
    bpy.context.view_layer.update()
    human.select_only(bpy.context,[obj])
    assert set(layers.expand_selection(bpy.context,[obj]))==set(parts)
    with tempfile.TemporaryDirectory() as tmp:
        file=Path(tmp)/"layers.fbx"
        assert bpy.ops.image2fbx.export(filepath=str(file))=={"FINISHED"}
        assert cm.show_viewport and cm.show_render
        before=set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(file))
        imported=[p for p in bpy.data.objects if p not in before]
        assert len([p for p in imported if p.type=="MESH"])==5
        assert any(p.type=="ARMATURE" and "hair_secondary" in p.data.bones for p in imported)
    # Opt-out maintains the original material assignments.
    clone=bpy.data.objects.new("Untextured",bpy.data.meshes.new("Clean fixture"))
    bpy.context.collection.objects.link(clone)
    clone.data.from_pydata(verts,[],faces);clone.data.update()
    layers.make_layers(bpy.context,clone,mask,.005,.003,clean_proxy=False)
    assert len(clone.data.materials)==0
    # Material-free geometry still retains its visible, unassigned faces.
    empty=bpy.data.objects.new("Untextured clean",bpy.data.meshes.new("Empty material fixture"))
    bpy.context.collection.objects.link(empty)
    empty.data.from_pydata(verts,[],faces);empty.data.update()
    empty_labels=layers.classify(empty,mask)
    layers.make_layers(bpy.context,empty,mask,.005,.003)
    assert len(empty.data.materials)==2 and empty.data.materials[0] is None
    assert all(f.material_index==int(empty_labels[f.index] in (2,4,6,9)) for f in empty.data.polygons)
    status,op=integrations.operator_status("not_a_real_addon.nonexistent")
    assert op is None
    # xatlas loop mapping is tested with an intentionally reversed triangle.
    m=bpy.data.meshes.new("triangle");m.from_pydata([(0,0,0),(1,0,0),(0,1,0)],[],[(0,1,2)])
    tri=bpy.data.objects.new("triangle",m);bpy.context.collection.objects.link(tri)
    old=m.uv_layers.new(name="Baked")
    new=production_tools.add_uv(tri,np.array([2,0,1]),np.array([[0,1,2]]),np.array([[0,1],[0,0],[1,0]]))
    assert new.name=="Production UV" and m.uv_layers.active.name=="Baked"
    assert tuple(new.data[1].uv)==(1.,0.)
    print("Layered geometry, skin and FBX regression passed")
finally: addon.unregister()
