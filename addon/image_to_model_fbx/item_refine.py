"""Edit-mode face labels and texture-guided refinement of existing mesh layers.

This deliberately uses visible mesh faces and their baked UV colors, not inferred
hidden garments. All edits are local; no model, network or extra dependencies.
"""
from collections import deque
import math
import bpy
import bmesh
import numpy as np
from . import human, layers, layer_tools

LABEL_ATTRIBUTE = "image2fbx_manual_label"
MAX_FACES = 500_000
MAX_IMAGE_PIXELS = 16_777_216
LABEL_ITEMS = [(str(i), name, "") for i,name in sorted({
    0:"Unassigned / skin", 2:"Hair", 11:"Face (skin sample)", **layers.GARMENT_ITEMS
}.items())]


def edit_mesh(context):
    if context.scene.image2fbx.busy or context.mode!="EDIT_MESH" or not context.edit_object:
        raise ValueError("Select one mesh and enter Edit Mode")
    obj=context.edit_object
    if len(context.objects_in_mode_unique_data)!=1:
        raise ValueError("Edit one mesh at a time")
    if obj.data.users!=1 or obj.data.shape_keys or obj.library or obj.data.library:
        raise ValueError("Use a local single-user mesh without shape keys")
    if not context.tool_settings.mesh_select_mode[2]:
        raise ValueError("Switch to Face Select mode (3) first")
    bm=bmesh.from_edit_mesh(obj.data)
    if len(bm.faces)>MAX_FACES:
        raise ValueError("Use a mesh with at most 500,000 faces")
    return obj,bm


def selected_faces(bm):
    return [f for f in bm.faces if f.select and not f.hide]


def update_selection(obj,bm):
    bm.select_flush_mode()
    bmesh.update_edit_mesh(obj.data,loop_triangles=False,destructive=False)


def replace_selection(obj,bm,faces):
    for f in bm.faces: f.select_set(False)
    for e in bm.edges: e.select_set(False)
    for v in bm.verts: v.select_set(False)
    for f in faces:
        if not f.hide: f.select_set(True)
    bm.select_history.clear()
    update_selection(obj,bm)


def label_layer(obj,bm,create=False):
    attribute=obj.data.attributes.get(LABEL_ATTRIBUTE)
    if attribute and (attribute.domain!="FACE" or attribute.data_type!="INT"):
        raise ValueError("Manual label attribute has an incompatible type")
    layer=bm.faces.layers.int.get(LABEL_ATTRIBUTE)
    if not layer and create:
        layer=bm.faces.layers.int.new(LABEL_ATTRIBUTE)
    return layer


def mark_selected(obj,bm,label):
    if obj.get("image2human_group"):
        raise ValueError("This mesh already has layers; split an existing item instead")
    if str(label) not in {item[0] for item in LABEL_ITEMS}:
        raise ValueError("Unknown item label")
    if not selected_faces(bm): raise ValueError("Select faces to mark")
    layer=label_layer(obj,bm,True)
    # Creating a BMesh custom-data layer can invalidate prior face handles.
    faces=selected_faces(bm)
    for f in faces: f[layer]=int(label)
    bmesh.update_edit_mesh(obj.data,loop_triangles=False,destructive=False)
    return len(faces)


def select_label(obj,bm,label):
    layer=label_layer(obj,bm)
    if not layer: raise ValueError("No manual labels; mark selected faces first")
    faces=[f for f in bm.faces if not f.hide and f[layer]==int(label)]
    replace_selection(obj,bm,faces)
    return len(faces)


class TextureSampler:
    """Read one directly connected base-color UV image per seeded material."""
    def __init__(self,obj,bm):
        self.obj=obj
        self.bm=bm
        self.materials={}
        self.images={}
        self.total_pixels=0
        self.colors={}

    def material(self,index):
        if index in self.materials:
            return self.materials[index]
        slots=self.obj.material_slots
        mat=slots[index].material if index<len(slots) else None
        if not mat or not mat.use_nodes:
            raise ValueError("Seed face needs a baked UV image connected to Base Color")
        candidates=[]
        for node in mat.node_tree.nodes:
            if node.type!="BSDF_PRINCIPLED": continue
            base=node.inputs.get("Base Color")
            if base and base.is_linked:
                linked=base.links[0].from_node
                if linked.type=="TEX_IMAGE" and linked.image:
                    candidates.append(linked)
        if len(set(candidates))!=1:
            raise ValueError("Use one image texture directly connected to Principled Base Color")
        node=candidates[0]
        uv=self.bm.loops.layers.uv.active
        vector=node.inputs.get("Vector")
        if vector and vector.is_linked:
            link=vector.links[0]
            if link.from_node.type=="UVMAP":
                uv=self.bm.loops.layers.uv.get(link.from_node.uv_map) if link.from_node.uv_map else uv
            elif not (link.from_node.type=="TEX_COORD" and link.from_socket.name=="UV"):
                raise ValueError("Texture selection needs direct UV coordinates (no mapping nodes)")
        if not uv: raise ValueError("Seed face needs an active UV map")
        image=node.image
        if image.source not in {"FILE","GENERATED"}:
            raise ValueError("Load a regular baked image (no UDIM or movie)")
        if image not in self.images:
            # Blender may lazily load a packed file image. Access dimensions
            # before checking for a missing buffer.
            w,h=image.size
            if not w or not h or image.channels!=4 or self.total_pixels+w*h>MAX_IMAGE_PIXELS:
                raise ValueError("Use RGBA baked images totaling at most 16 million pixels")
            arr=np.empty(w*h*4,dtype=np.float32)
            if len(image.pixels)!=len(arr):
                raise ValueError("Baked image pixel buffer unavailable")
            image.pixels.foreach_get(arr)
            self.images[image]=arr.reshape(h,w,4)
            self.total_pixels+=w*h
        value=(uv,self.images[image],node.extension)
        self.materials[index]=value
        return value

    def color(self,face):
        if face in self.colors: return self.colors[face]
        uv,arr,extension=self.material(face.material_index)
        coords=np.array([tuple(loop[uv].uv) for loop in face.loops],dtype=np.float64)
        center=coords.mean(axis=0)
        # Sample interior points, not UV-border pixels that often contain padding.
        samples=np.vstack((center,center*.7+coords*.3))
        if extension=="REPEAT":
            samples%=1.
        elif extension=="EXTEND":
            samples=np.clip(samples,0.,1.)
        elif extension=="CLIP":
            if not ((samples>=0)&(samples<=1)).all():
                raise ValueError("Seed region has clipped UVs")
        else:
            raise ValueError("Unsupported image texture extension; use Repeat or Extend")
        h,w=arr.shape[:2]
        xy=np.clip((samples*[w,h]).astype(int),[0,0],[w-1,h-1])
        pixels=arr[xy[:,1],xy[:,0]]
        if not np.isfinite(pixels).all() or np.any(pixels[:,3]<.5):
            raise ValueError("Seed region contains transparent or nonfinite texture samples")
        color=np.clip(np.median(pixels[:,:3],axis=0),0,1)
        self.colors[face]=color
        return color


def grow_color(obj,bm,tolerance):
    """Flood connected faces sufficiently similar to original seed colors.

    Compare to seed colors, not adjacent face colors, to avoid gradual drift
    through a color gradient. Never cross a material boundary or hidden face.
    """
    if not 0<=tolerance<=1: raise ValueError("Invalid color tolerance")
    seeds=selected_faces(bm)
    if not seeds or len(seeds)>128:
        raise ValueError("Select one to 128 seed faces, not the whole garment")
    sampler=TextureSampler(obj,bm)
    colors={}
    for face in seeds:
        colors.setdefault(face.material_index,[]).append(sampler.color(face))
    colors={index:np.asarray(values) for index,values in colors.items()}
    accepted=set(seeds)
    seen=set(seeds)
    queue=deque(seeds)
    threshold=tolerance*math.sqrt(3)
    while queue:
        face=queue.popleft()
        for edge in face.edges:
            for neighbor in edge.link_faces:
                if neighbor in seen or neighbor.hide or neighbor.material_index!=face.material_index: continue
                seen.add(neighbor)
                if neighbor.material_index not in colors: continue
                try:
                    color=sampler.color(neighbor)
                except ValueError:
                    continue
                if np.min(np.linalg.norm(colors[neighbor.material_index]-color,axis=1))<=threshold+1e-6:
                    accepted.add(neighbor)
                    queue.append(neighbor)
    replace_selection(obj,bm,accepted)
    return len(accepted)


def dirty_export(settings,message):
    settings.last_fbx=""
    settings.batch_files=""
    settings.batch_done=0
    settings.batch_total=1
    settings.job_state="WARNING"
    settings.status=message
    settings.result_warning=message+"; Export Selected FBX to save; the previous file is unchanged"


def apply_marked(context):
    obj,arm=layer_tools.verify_existing(context)
    attr=obj.data.attributes.get(LABEL_ATTRIBUTE)
    if not attr or attr.domain!="FACE" or attr.data_type!="INT":
        raise ValueError("No face labels. Mark selected faces in Edit Mode first")
    labels=np.empty(len(attr.data),dtype=np.int32)
    attr.data.foreach_get("value",labels)
    labels_present=set(map(int,np.unique(labels)))
    if labels_present-{int(item[0]) for item in LABEL_ITEMS}:
        raise ValueError("Invalid face labels; clear unknown values")
    items=(labels_present & set(layers.GARMENT_ITEMS)) | (labels_present & {2})
    if not items: raise ValueError("Mark at least one hair or clothing item")
    if any(np.count_nonzero(labels==k)>=len(labels)*.9 for k in items):
        raise ValueError("An item covers nearly the whole mesh; keep the body as unassigned")
    s=context.scene.image2fbx
    hair_arm=arm if arm and arm.data.bones.get("head") else None
    parts=layers.make_layers(context,obj,None,s.clearance/100,s.thickness/100,s.cloth_physics,
                             hair_arm,clean_proxy=s.clean_body_proxy,face_labels=labels,
                             method="Manual face labels",min_faces=1)
    human.select_only(context,[parts[0]])
    message=f"Created {len(parts)-1} marked items; original body remains a covered-surface proxy"
    if arm and hair_arm is None:
        message+="; hair retains original rig weights"
    dirty_export(s,message)
    return parts


def valid_name(context,obj,name):
    name=name.strip()
    if not name or len(name)>64:
        raise ValueError("Enter an item name of 1–64 characters")
    group=obj.get("image2human_group")
    if any(o!=obj and o.get("image2human_group")==group and
           str(o.get("image2human_item","")).casefold()==name.casefold() for o in context.scene.objects):
        raise ValueError("Another item in this character already has that name")
    return name


def split_selected(context,obj,selected,name,method="Manual face split",notify=True):
    """Partition an existing shell into two meshes without copying any faces twice."""
    if not obj.get("image2human_group") or obj.get("image2human_layer") not in {"Hair","Clothing"}:
        raise ValueError("Select a hair or clothing layer, not the body proxy")
    if obj.data.users!=1 or obj.data.shape_keys or obj.library or obj.data.library:
        raise ValueError("Use a local single-user mesh without shape keys")
    if any(m.type not in {"ARMATURE","CLOTH","SOLIDIFY"} for m in obj.modifiers):
        raise ValueError("Apply unsupported topology modifiers before splitting")
    if any(m.type=="CLOTH" and m.point_cache.is_baked for m in obj.modifiers):
        raise ValueError("Free the garment's baked cloth cache before splitting")
    name=valid_name(context,obj,name)
    if name.casefold()==str(obj.get("image2human_item","")).casefold():
        raise ValueError("New item needs a different name from its source")
    count=len(obj.data.polygons)
    selected=set(selected)
    if not selected or not selected.issubset(range(count)) or len(selected)==count:
        raise ValueError("Select some, but not all, faces of the layer")
    old_mesh=obj.data
    chosen=remainder=None
    new_mesh=None
    committed=False
    try:
        chosen=layers.extract(context,obj,selected,name)
        remainder=layers.extract(context,obj,set(range(count))-selected,"remainder")
        new_mesh=remainder.data
        if len(chosen.data.polygons)+len(new_mesh.polygons)!=count:
            raise RuntimeError("Face partition did not preserve the original count")
        chosen["image2human_item"]=name
        chosen["image2human_layer_method"]=method
        obj.data=new_mesh
        committed=True
    finally:
        if remainder is not None:
            bpy.data.objects.remove(remainder,do_unlink=True)
        if not committed:
            if obj.data!=old_mesh: obj.data=old_mesh
            if chosen is not None:
                data=chosen.data
                bpy.data.objects.remove(chosen,do_unlink=True)
                if data.users==0: bpy.data.meshes.remove(data)
            if new_mesh is not None and new_mesh.users==0: bpy.data.meshes.remove(new_mesh)
    if old_mesh.users==0: bpy.data.meshes.remove(old_mesh)
    if notify:
        chosen.hide_set(False)
        human.select_only(context,[chosen])
        dirty_export(context.scene.image2fbx,f"Created {name}; {count} faces partitioned into two independent objects")
    return chosen


class GrowColor(bpy.types.Operator):
    bl_idname="image2fbx.grow_texture_selection"
    bl_label="Grow by baked texture color"
    bl_description="Expand from selected seed faces to connected faces with similar UV image colors"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            obj,bm=edit_mesh(context)
            n=grow_color(obj,bm,context.scene.image2fbx.refine_color_tolerance)
            self.report({"INFO"},f"Selected {n} connected texture-matched faces")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}


class MarkFaces(bpy.types.Operator):
    bl_idname="image2fbx.mark_item_faces"
    bl_label="Mark selected faces"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            obj,bm=edit_mesh(context)
            n=mark_selected(obj,bm,int(context.scene.image2fbx.refine_label))
            self.report({"INFO"},f"Marked {n} faces")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}


class SelectMarked(bpy.types.Operator):
    bl_idname="image2fbx.select_marked_faces"
    bl_label="Select marked faces"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            obj,bm=edit_mesh(context)
            n=select_label(obj,bm,int(context.scene.image2fbx.refine_label))
            self.report({"INFO"},f"Selected {n} labelled faces")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}


class ApplyLabels(bpy.types.Operator):
    bl_idname="image2fbx.apply_marked_items"
    bl_label="Separate marked items"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            parts=apply_marked(context)
            self.report({"WARNING"},f"Created {len(parts)-1} independent items; inspect the body proxy")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}


class SplitItem(bpy.types.Operator):
    bl_idname="image2fbx.split_selected_item"
    bl_label="Split selected faces as new item"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            obj,bm=edit_mesh(context)
            if not obj.get("image2human_group") or obj.get("image2human_layer") not in {"Hair","Clothing"}:
                raise ValueError("Select a hair or clothing layer, not the body proxy")
            faces=selected_faces(bm)
            if not faces or len(faces)==len(bm.faces):
                raise ValueError("Select some, but not all, faces of this item")
            name=valid_name(context,obj,context.scene.image2fbx.refine_name)
            bpy.ops.object.mode_set(mode="OBJECT")
            try:
                selected={f.index for f in obj.data.polygons if f.select and not f.hide}
                part=split_selected(context,obj,selected,name)
            except Exception:
                human.select_only(context,[obj])
                bpy.ops.object.mode_set(mode="EDIT")
                raise
            self.report({"INFO"},"Created "+part["image2human_item"]+"; original FBX unchanged")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}


class RenameItem(bpy.types.Operator):
    bl_idname="image2fbx.rename_layer_item"
    bl_label="Rename selected item"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            if context.mode!="OBJECT" or context.scene.image2fbx.busy:
                raise ValueError("Switch to Object Mode")
            items=[o for o in context.selected_objects if o.type=="MESH"]
            if len(items)!=1 or not items[0].get("image2human_group") or items[0].get("image2human_layer") not in {"Hair","Clothing"}:
                raise ValueError("Select one hair or clothing item")
            obj=items[0]
            name=valid_name(context,obj,context.scene.image2fbx.refine_name)
            group=layer_tools.current_group(context)
            body=next(o for o in group if o.get("image2human_layer")=="Body proxy")
            obj["image2human_item"]=name
            obj.name=body.name+" "+name
            dirty_export(context.scene.image2fbx,"Renamed item to "+name)
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}


def draw(layout,context,s,wrap,width):
    layout.prop(s,"refine_items",toggle=True)
    if not s.refine_items: return
    box=layout.box()
    box.label(text="Refine item boundaries")
    box.enabled=not s.busy
    if context.mode=="EDIT_MESH":
        box.prop(s,"refine_color_tolerance",slider=True)
        box.operator("image2fbx.grow_texture_selection")
        obj=getattr(context,"edit_object",None)
        if obj and obj.get("image2human_layer") in {"Hair","Clothing"}:
            if obj.get("image2human_layer")=="Clothing":
                box.operator("image2fbx.suggest_contrast")
            box.prop(s,"refine_name")
            box.operator("image2fbx.split_selected_item")
            wrap(box,"Select faces to split; the remainder stays on the original item.",width)
        elif obj and not obj.get("image2human_group"):
            box.prop(s,"refine_label")
            box.operator("image2fbx.mark_item_faces")
            box.operator("image2fbx.select_marked_faces")
            wrap(box,"Mark hair and each garment; return to Object Mode to separate them.",width)
        else:
            wrap(box,"Select an unseparated mesh or an existing clothing/hair layer.",width)
    elif context.mode=="OBJECT":
        box.operator("image2fbx.apply_marked_items")
        box.prop(s,"refine_name")
        box.operator("image2fbx.rename_layer_item")
        wrap(box,"Enter Edit Mode and Face Select (3) to mark or split precise regions.",width)
    else:
        wrap(box,"Switch to Object Mode or mesh Edit Mode.",width)


classes=(GrowColor,MarkFaces,SelectMarked,ApplyLabels,SplitItem,RenameItem)
