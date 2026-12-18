"""Experimental mask-projected surface layers, not inferred hidden anatomy."""
import uuid
import bpy
import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from . import human

GARMENT_ITEMS = {
    4: "Upper garment", 5: "Skirt", 6: "Trousers", 7: "Dress",
    8: "Belt", 9: "Left shoe", 10: "Right shoe", 17: "Scarf",
}
GARMENTS = tuple(GARMENT_ITEMS)
CLOTH_ITEMS = {4, 5, 6, 7, 17}


def proxy_color(obj, labels):
    """Approximate a covered surface color from visible face samples, if available.

    No inferred skin texture or anatomy. Preserve the source atlas and UVs.
    """
    mesh = obj.data
    indices = np.flatnonzero(labels == 11)
    samples = []
    uv = mesh.uv_layers.active
    if uv and len(indices):
        for i in indices[np.linspace(0, len(indices)-1, min(64, len(indices)), dtype=int)]:
            face = mesh.polygons[int(i)]
            mat = mesh.materials[face.material_index] if face.material_index < len(mesh.materials) else None
            if not mat or not mat.use_nodes:
                continue
            node = next((n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
            if not node or not node.image.has_data:
                continue
            try:
                image = node.image
                w, h = image.size
                if not w or not h or image.channels != 4:
                    continue
                u, v = np.mean([tuple(uv.data[j].uv) for j in face.loop_indices], axis=0)
                x = min(w-1, max(0, int(u*w)))
                y = min(h-1, max(0, int(v*h)))
                color = tuple(image.pixels[4*(y*w+x):4*(y*w+x)+4])
                if len(color) == 4 and color[3] > .5 and np.isfinite(color).all():
                    samples.append(color[:3])
            except (ValueError, RuntimeError, IndexError, OverflowError):
                continue
    rgb = np.clip(np.median(samples, axis=0), 0, 1) if samples else (.35, .35, .35)
    return (*map(float, rgb), 1.)

def classify(obj, mask):
    """Orthographic mapping by full foreground bounds; unseen back is inferred.
    Class 0/background remains on the original body. Require plausible coverage.
    """
    if mask.ndim != 2 or min(mask.shape) < 8 or mask.dtype.kind not in "ui" or mask.min() < 0 or mask.max() > 17:
        raise ValueError("Expected an ATR integer label mask")
    ys, xs = np.nonzero(mask)
    if len(xs) < 30 or np.ptp(xs) < 4 or np.ptp(ys) < 4:
        raise ValueError("SCHP detected no usable foreground")
    lo, hi = human.bounds([obj])
    if not obj.data.polygons or min(hi.x-lo.x, hi.z-lo.z) < 1e-6:
        raise ValueError("Degenerate character bounds")
    centers = np.array([tuple(obj.matrix_world @ p.center) for p in obj.data.polygons])
    x = np.clip(np.rint(xs.min() + (centers[:,0]-lo.x)/(hi.x-lo.x)*np.ptp(xs)).astype(int),0,mask.shape[1]-1)
    y = np.clip(np.rint(ys.min() + (hi.z-centers[:,2])/(hi.z-lo.z)*np.ptp(ys)).astype(int),0,mask.shape[0]-1)
    return mask[y,x]

def extract(context, src, selected, name):
    """Clone selected polygons while preserving loop UVs, attributes and weights."""
    obj = src.copy()
    obj.data = src.data.copy()
    context.collection.objects.link(obj)
    obj.name = src.name + " " + name
    bm = bmesh.new()
    try:
        bm.from_mesh(obj.data)
        bm.faces.ensure_lookup_table()
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.index not in selected], context="FACES")
        bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
        bm.to_mesh(obj.data)
        obj.data.update()
    except Exception:
        bpy.data.objects.remove(obj, do_unlink=True)
        raise
    finally:
        bm.free()
    return obj

def add_hair_bone(context, arm, hair):
    if "hair_secondary" in arm.data.bones:
        return
    lo,hi = human.bounds([hair])
    human.select_only(context,[arm])
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        head=arm.data.edit_bones["head"]
        inv=arm.matrix_world.inverted()
        b=arm.data.edit_bones.new("hair_secondary")
        b.head=inv @ Vector(((lo.x+hi.x)/2,(lo.y+hi.y)/2,hi.z))
        b.tail=inv @ Vector(((lo.x+hi.x)/2,(lo.y+hi.y)/2,lo.z))
        if (b.head-b.tail).length < 1e-5:
            b.tail.z -= .01
        b.parent=head
        b.use_deform=True
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")

def hair_weights(obj, arm):
    lo,hi=human.bounds([obj])
    span=max(hi.z-lo.z,1e-6)
    ids=list(range(len(obj.data.vertices)))
    for bone in arm.data.bones:
        g=obj.vertex_groups.get(bone.name)
        if g: g.remove(ids)
    head=obj.vertex_groups.get("head") or obj.vertex_groups.new(name="head")
    hair=obj.vertex_groups.get("hair_secondary") or obj.vertex_groups.new(name="hair_secondary")
    for v in obj.data.vertices:
        z=(obj.matrix_world @ v.co).z
        w=min(1.,max(0.,(hi.z-z)/span))
        if w < 1: head.add([v.index],1-w,"REPLACE")
        if w > 0: hair.add([v.index],w,"REPLACE")

def make_layers(context, src, mask, clearance, thickness, cloth=False, arm=None, clean_proxy=True):
    """Keep a full proxy underneath, extract visible shells, and offset outward.
    Width values are fractions of overall height, allowing normalized/unscaled inputs.
    """
    if src.get("image2human_group"): raise ValueError("Character already has layers")
    labels=classify(src,mask)
    groups=[(2,"Hair",np.flatnonzero(labels==2))]
    groups.extend((class_id,item,np.flatnonzero(labels==class_id)) for class_id,item in GARMENT_ITEMS.items())
    groups=[(class_id,name,idx) for class_id,name,idx in groups if len(idx)>=4 and len(idx)<len(labels)*.9]
    if not groups:
        raise ValueError("No reliable hair or garment region; original mesh retained")
    lo,hi=human.bounds([src]); h=hi.z-lo.z
    parts=[]
    original_coords=[v.co.copy() for v in src.data.vertices]
    had_hair=arm is not None and "hair_secondary" in arm.data.bones
    collision=None
    proxy_mat=None
    original_slots=len(src.data.materials)
    original_indices=[f.material_index for f in src.data.polygons]
    uid=uuid.uuid4().hex
    try:
        for class_id,name,idx in groups:
            part=extract(context,src,set(idx.tolist()),name)
            parts.append(part)
            part["image2human_layer"]="Hair" if class_id==2 else "Clothing"
            part["image2human_item"]=name
            part["image2human_atr_class"]=class_id
            part["image2human_group"]=uid
            if class_id==2:
                normals=[v.normal.copy() for v in part.data.vertices]
                for v,normal in zip(part.data.vertices,normals):
                    v.co += normal * (h*.003)
                part.data.update()
                if arm is not None:
                    add_hair_bone(context,arm,part)
                    hair_weights(part,arm)
            else:
                # Offset from the original body along surface normals; nearest
                # surface check provides bounded rest-pose clearance correction.
                points=[v.co.copy() for v in src.data.vertices]
                faces=[list(p.vertices) for p in src.data.polygons]
                tree=BVHTree.FromPolygons(points,faces)
                gap=h*clearance; thick=h*thickness
                normals=[v.normal.copy() for v in part.data.vertices]
                for v,normal in zip(part.data.vertices,normals):
                    v.co += normal * (gap+thick)
                    near,normal,_,dist=tree.find_nearest(v.co)
                    if near is not None and (v.co-near).dot(normal)<gap+thick:
                        v.co=near+normal*(gap+thick)
                part.data.update()
                if cloth and class_id in CLOTH_ITEMS:
                    pin=part.vertex_groups.new(name="Garment pins")
                    top=max(v.co.z for v in part.data.vertices)
                    bot=min(v.co.z for v in part.data.vertices)
                    pinned=[v.index for v in part.data.vertices if v.co.z>=top-(top-bot)*.10]
                    if pinned: pin.add(pinned,1.,"REPLACE")
                    mod=part.modifiers.new("Optional cloth","CLOTH")
                    mod.settings.vertex_group_mass=pin.name
                    mod.collision_settings.use_self_collision=True
                if thick>0:
                    mod=part.modifiers.new("Clothing thickness","SOLIDIFY")
                    mod.thickness=thick; mod.offset=-1
        # Keep closed source topology for collision; retract interior vertices
        # beneath extracted regions to reduce z-fighting, not invent anatomy.
        # At semantic boundaries keep the original positions.
        covered=np.zeros(len(labels),dtype=bool)
        for _,_,idx in groups: covered[idx]=True
        use=np.zeros(len(src.data.vertices),dtype=np.int32)
        total=np.zeros_like(use)
        for face in src.data.polygons:
            for i in face.vertices:
                total[i]+=1
                use[i]+=int(covered[face.index])
        if any(any(m.type=="CLOTH" for m in p.modifiers) for p in parts):
            collision=src.modifiers.new("Body collision","COLLISION")
        normals=[v.normal.copy() for v in src.data.vertices]
        for v,n in zip(src.data.vertices,normals):
            if total[v.index] and use[v.index]==total[v.index]:
                v.co -= n * min(h*.008,h*max(clearance,.003))
        if clean_proxy:
            color = proxy_color(src, labels)
            proxy_mat = bpy.data.materials.new("Covered body proxy")
            proxy_mat.diffuse_color = color
            proxy_mat.use_nodes = True
            proxy_mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = color
            # An untextured source has no original material slot. Reserve it
            # so the newly added proxy material is never applied to visible faces.
            if not original_slots:
                src.data.materials.append(None)
            src.data.materials.append(proxy_mat)
            slot = len(src.data.materials)-1
            for face in src.data.polygons:
                if covered[face.index]:
                    face.material_index = slot
        src.data.update()
    except Exception:
        for p in parts:
            mesh=p.data
            bpy.data.objects.remove(p,do_unlink=True)
            if mesh.users==0: bpy.data.meshes.remove(mesh)
        while len(src.data.materials)>original_slots:
            src.data.materials.pop(index=len(src.data.materials)-1)
        for face,index in zip(src.data.polygons,original_indices):
            face.material_index=index
        if proxy_mat and proxy_mat.users==0:
            bpy.data.materials.remove(proxy_mat)
        for vertex,position in zip(src.data.vertices,original_coords): vertex.co=position
        src.data.update()
        if collision: src.modifiers.remove(collision)
        if arm is not None and not had_hair and "hair_secondary" in arm.data.bones:
            human.select_only(context,[arm])
            bpy.ops.object.mode_set(mode="EDIT")
            try: arm.data.edit_bones.remove(arm.data.edit_bones["hair_secondary"])
            finally: bpy.ops.object.mode_set(mode="OBJECT")
        raise
    src["image2human_group"]=uid
    src["image2human_layer"]="Body proxy"
    src.name += " Body"
    return [src]+parts

def expand_selection(context, meshes):
    groups={m.get("image2human_group") for m in meshes}-{None}
    return list(dict.fromkeys(list(meshes)+[o for o in context.scene.objects if o.type=="MESH" and o.get("image2human_group") in groups]))

def bind_parts(context,body,parts,arm):
    """Bind shells generated without an armature to the newly fitted body rig."""
    for obj in parts:
        if obj!=body:
            if obj.get("image2human_layer")=="Hair":
                add_hair_bone(context,arm,obj)
                hair_weights(obj,arm)
            else:
                human.skin_weights(obj,arm)
            matrix=obj.matrix_world.copy()
            obj.parent=arm;obj.matrix_world=matrix
            mod=obj.modifiers.new("Humanoid deformation","ARMATURE")
            mod.object=arm;mod.use_deform_preserve_volume=True
        else:
            mod=next(m for m in obj.modifiers if m.type=="ARMATURE" and m.object==arm)
        # Evaluate armature before collision, cloth and thickness.
        human.select_only(context,[obj])
        bpy.ops.object.modifier_move_to_index(modifier=mod.name,index=0)
    human.select_only(context,parts+[arm])
