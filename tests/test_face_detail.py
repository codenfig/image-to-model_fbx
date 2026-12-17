"""CPU texture projection: facial detail on front, unchanged rear geometry/UVs."""
import sys
import tempfile
from pathlib import Path
from mathutils import Vector
import bpy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import face_detail

def sphere(center,scale):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40,ring_count=24,location=center)
    obj=bpy.context.object
    obj.scale=scale
    bpy.ops.object.transform_apply(location=False,rotation=False,scale=True)
    return obj

def save_png(name, pixels, path):
    h,w=pixels.shape[:2]
    img=bpy.data.images.new(name,width=w,height=h,alpha=True)
    img.pixels.foreach_set(pixels.astype(np.float32).ravel())
    img.filepath_raw=str(path);img.file_format="PNG";img.save()
    bpy.data.images.remove(img)

addon.register()
try:
    bpy.ops.object.select_all(action="SELECT");bpy.ops.object.delete(use_global=False)
    # Separate head and body UV islands with sphere head mapped into upper atlas.
    body=sphere((0,0,.65),(.27,.2,.65))
    head=sphere((0,0,1.65),(.37,.28,.35))
    for v in head.data.uv_layers.active.data: v.uv.y=.5+v.uv.y*.5
    for v in body.data.uv_layers.active.data: v.uv.y*=.5
    addon.human.select_only(bpy.context,[body,head]);bpy.ops.object.join()
    obj=bpy.context.object
    bpy.context.view_layer.update()
    # TripoSR's prepared image is composited against gray; visible eyes are
    # represented by black/white patches on a plausible head color.
    n=256
    yy,xx=np.mgrid[:n,:n]
    ref=np.ones((n,n,4),dtype=np.float32);ref[:,:,:3]=.5
    bodymask=((xx-128)/36)**2+((yy-86)/70)**2<1
    headmask=((xx-128)/49)**2+((yy-192)/40)**2<1
    ref[bodymask,:3]=(.18,.29,.52);ref[headmask,:3]=(.77,.53,.38)
    for eye in (111,145):
        white=((xx-eye)/10)**2+((yy-195)/7)**2<1
        iris=((xx-eye)/4)**2+((yy-195)/5)**2<1
        ref[white,:3]=.96;ref[iris,:3]=.025
    atlas=np.ones((256,256,4),dtype=np.float32);atlas[:,:,:3]=(.77,.53,.38)
    before_uv=[tuple(v.uv) for v in obj.data.uv_layers.active.data]
    coords=[tuple(v.co) for v in obj.data.vertices]
    out,count=face_detail.blend_atlas(obj,atlas,ref,1.30,.95)
    print("Changed texels:",count)
    assert count>100
    assert np.any(out[128:,:,:3]<.30),"Dark eye detail missing"
    assert np.max(abs(out[:128]-atlas[:128]))<.0001,"Body atlas altered"
    assert np.array_equal(out[:,:,3],atlas[:,:,3])
    # Find UVs of back-facing head triangles, assert atlas samples unchanged.
    obj.data.calc_loop_triangles()
    for tri in obj.data.loop_triangles:
        p=[obj.matrix_world @ obj.data.vertices[i].co for i in tri.vertices]
        if min(v.z for v in p)<1.40 or (p[1]-p[0]).cross(p[2]-p[0]).y<=.00001: continue
        uv=sum((obj.data.uv_layers.active.data[i].uv for i in tri.loops),start=Vector((0,0)))/3
        x,y=min(255,int(uv.x*256)),min(255,int(uv.y*256))
        assert np.max(abs(out[y,x]-atlas[y,x]))<.0001
    assert before_uv==[tuple(v.uv) for v in obj.data.uv_layers.active.data]
    assert coords==[tuple(v.co) for v in obj.data.vertices]
    invalid=ref.copy();invalid[:,:,:3]=.5
    assert face_detail.blend_atlas(obj,atlas,invalid,1.30,1)[1]==0
    with tempfile.TemporaryDirectory() as tmp:
        folder=Path(tmp)
        save_png("reference",ref,folder/"input.png")
        save_png("atlas",atlas,folder/"texture.png")
        assert addon.materialize(obj,folder,True)
        assert face_detail.enhance(obj,folder,1.30,.95)>100
        node=next(n for n in obj.data.materials[0].node_tree.nodes if n.type=="TEX_IMAGE")
        assert node.image.packed_file and (folder/"face_detail.png").is_file()
        obj["image2human"]=True
        addon.human.select_only(bpy.context,[obj])
        fbx=folder/"character.fbx"
        assert bpy.ops.image2fbx.export(filepath=str(fbx))=={"FINISHED"}
        bpy.ops.object.select_all(action="SELECT");bpy.ops.object.delete(use_global=False)
        for img in list(bpy.data.images):
            if img.name not in ("Render Result","Viewer Node"): bpy.data.images.remove(img)
        for path in folder.glob("*.png"): path.unlink()
        bpy.ops.import_scene.fbx(filepath=str(fbx))
        imported=next(n.image for o in bpy.context.scene.objects if o.type=="MESH"
                      for m in o.data.materials if m and m.use_nodes
                      for n in m.node_tree.nodes if n.type=="TEX_IMAGE" and n.image and n.image.has_data)
        loaded=face_detail.image_array(imported)
        assert np.min(loaded[128:,:,:3])<.30, "Enhanced eye color lost in FBX"
    print("FACIAL DETAIL PASSED")
finally:
    addon.unregister()
