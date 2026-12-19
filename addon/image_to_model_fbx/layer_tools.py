"""Visible and recoverable separation workflows for generated and imported meshes."""
from pathlib import Path
import tempfile
import bpy
import numpy as np
from mathutils import Matrix
from . import human, layers, production_tools

# ATR labels 0–17, plus two manual-only labels 18 (outer garment)
# and 19 (additional accessory). PNG colors are unambiguous RGB bytes.
PALETTE = {
    0:(0,0,0), 1:(128,0,0), 2:(0,0,255), 3:(128,0,255),
    4:(255,0,0), 5:(255,0,128), 6:(0,255,0), 7:(255,128,0),
    8:(0,128,128), 9:(255,255,0), 10:(255,0,255), 11:(255,200,160),
    12:(128,255,0), 13:(0,128,0), 14:(255,128,128), 15:(128,255,255),
    16:(128,64,0), 17:(0,255,255), 18:(0,128,255), 19:(255,255,255),
}


def read_mask(path):
    """Read an indexed .npy or exact-palette RGB PNG, without model dependencies."""
    path=Path(path)
    if not path.is_file():
        raise ValueError("Choose an existing mask PNG or NPY file")
    if path.suffix.lower()==".npy":
        if path.stat().st_size>32_000_000: raise ValueError("Mask file is too large")
        mask=np.load(path,allow_pickle=False)
    elif path.suffix.lower()==".png":
        image=bpy.data.images.load(str(path),check_existing=False)
        try:
            image.colorspace_settings.name="Non-Color"
            w,h=image.size
            if min(w,h)<8 or w*h>4_194_304:
                raise ValueError("Mask must be at least 8 × 8 and no more than 4 million pixels")
            pixels=np.empty(w*h*4,dtype=np.float32)
            image.pixels.foreach_get(pixels)
            rgba=np.rint(np.clip(pixels.reshape(h,w,4)[::-1],0,1)*255).astype(np.uint8)
            rgb=rgba[:,:,:3]
            opaque=rgba[:,:,3]>=128
            mask=np.full((h,w),255,dtype=np.uint8)
            for label,color in PALETTE.items():
                mask[np.all(rgb==color,axis=2)]=label
            mask[~opaque]=0
            if np.any(mask==255):
                raise ValueError("Mask contains unknown colors; use exact flat RGB colors from the documented palette")
        finally:
            bpy.data.images.remove(image)
    else:
        raise ValueError("Mask must be an exact-palette PNG or integer NPY")
    if mask.ndim!=2 or min(mask.shape)<8 or mask.size>4_194_304 or mask.dtype.kind not in "ui" or mask.min()<0 or mask.max()>19:
        raise ValueError("Expected an integer 2D mask with labels 0–19")
    return mask


def settings_regions(s):
    return tuple(value/100 for value in (s.region_hairline,s.region_waist,s.region_shoe_top,s.region_shirt_top,s.region_torso_half))


def separate(context,obj,mode,mask,regions,clearance,thickness,cloth,arm,clean,parser_error="",auto_texture=False):
    """Prefer a semantic mask; AUTO can use guarded T-pose cuts on failure."""
    notes=[]
    if mode in {"AUTO","SCHP","MASK"} and mask is not None:
        try:
            parts=layers.make_layers(context,obj,mask,clearance,thickness,cloth,arm,clean_proxy=clean,
                                     method="Manual mask" if mode=="MASK" else "SCHP")
        except Exception as exc:
            if mode!="AUTO": raise
            parser_error="Semantic separation failed: "+str(exc)
        else:
            notes.append("Separated "+str(len(parts)-1)+" items using "+parts[0]["image2human_layer_method"])
            notes.append("Body remains a covered-surface proxy; inspect hidden geometry")
            if auto_texture and mode!="MASK":
                from . import auto_items
                notes.append(auto_items.split_upper(context,parts))
            return parts,notes
    if mode not in {"AUTO","TPOSE"}:
        raise ValueError(parser_error or "Configured segmentation mask/model unavailable")
    if mode=="AUTO" and parser_error:
        notes.append(parser_error)
    try:
        labels=layers.classify_tpose(obj,*regions)
    except ValueError as exc:
        raise ValueError((parser_error+"; " if parser_error else "")+str(exc)) from exc
    parts=layers.make_layers(context,obj,None,clearance,thickness,cloth,arm,clean_proxy=clean,
                             face_labels=labels,method="Approximate T-pose regions")
    notes.append("Separated "+str(len(parts)-1)+" items using approximate T-pose regions; adjust boundaries or use a mask for accurate items")
    notes.append("Body remains a covered-surface proxy; inspect hidden geometry")
    if auto_texture:
        from . import auto_items
        notes.append(auto_items.split_upper(context,parts))
    return parts,notes


def current_group(context):
    meshes=[o for o in getattr(context,"selected_objects",[]) if o.type=="MESH"]
    arms=[o for o in getattr(context,"selected_objects",[]) if o.type=="ARMATURE"]
    if not meshes and len(arms)==1:
        meshes=[o for o in context.scene.objects if o.type=="MESH" and o.parent==arms[0] and o.get("image2human_group")]
    groups={o.get("image2human_group") for o in meshes}
    if len(groups)!=1 or None in groups:
        return []
    parts=layers.expand_selection(context,meshes)
    return sorted(parts,key=lambda o:(o.get("image2human_layer")!="Body proxy",o.get("image2human_label",0),o.name))


def verify_existing(context):
    s=context.scene.image2fbx
    if context.mode!="OBJECT" or s.busy:
        raise ValueError("Switch to Object Mode and wait for generation")
    meshes=[o for o in context.selected_objects if o.type=="MESH"]
    if len(meshes)!=1: raise ValueError("Select exactly one unseparated character mesh")
    obj=meshes[0]
    if obj.get("image2human_group"): raise ValueError("This character is already separated; use the layer list")
    arm_mods=[m for m in obj.modifiers if m.type=="ARMATURE"]
    if len(arm_mods)>1 or (arm_mods and not arm_mods[0].object) or any(m.type!="ARMATURE" for m in obj.modifiers):
        raise ValueError("Use a mesh with at most one armature modifier; apply other geometry modifiers first")
    arm=arm_mods[0].object if arm_mods else None
    if obj.parent and obj.parent!=arm:
        raise ValueError("Use an unparented mesh or a mesh parented to its armature")
    if arm and arm.data.pose_position!="REST":
        identity=Matrix.Identity(4)
        if any(abs(p.matrix_basis[i][j]-identity[i][j])>1e-5 for p in arm.pose.bones for i in range(4) for j in range(4)):
            raise ValueError("Clear poses or switch to Rest Position before separating")
    return obj,arm


class SeparateExisting(bpy.types.Operator):
    bl_idname="image2fbx.separate_existing"
    bl_label="Separate selected character"
    bl_description="Create independent editable pieces from one existing character in its rest pose"
    bl_options={"REGISTER","UNDO"}

    def execute(self,context):
        s=context.scene.image2fbx
        try:
            obj,arm=verify_existing(context)
            mode=s.layer_source; mask=None; error=""
            if mode=="MASK":
                mask=read_mask(bpy.path.abspath(s.layer_mask))
            elif mode in {"AUTO","SCHP"}:
                try:
                    if s.input_mode=="SHEET":
                        raise ValueError("Select the original single-character reference, not a sheet")
                    source=Path(bpy.path.abspath(s.image))
                    model=Path(bpy.path.abspath(s.schp_model))
                    if not s.image or not source.is_file() or not s.schp_model or not model.is_file():
                        raise ValueError("Set the matching source image and local SCHP model")
                    with tempfile.TemporaryDirectory() as tmp:
                        out=Path(tmp)/"mask.npy"
                        production_tools.worker(s,"parse",source,out,model)
                        mask=read_mask(out)
                except Exception as exc:
                    error="SCHP unavailable: "+str(exc)
            hair_arm=arm if arm and arm.data.bones.get("head") else None
            parts,notes=separate(context,obj,mode,mask,settings_regions(s),s.clearance/100,s.thickness/100,
                                 s.cloth_physics,hair_arm,s.clean_body_proxy,error,s.auto_texture_items)
            if arm and hair_arm is None: notes.append("Original rig has no head bone; hair retains original weights")
            human.select_only(context,[parts[0]])
            s.last_fbx=""
            s.batch_files=""
            s.batch_done=0
            s.batch_total=1
            notes.append("Export Selected FBX to save these pieces; the previous FBX is unchanged")
            s.status="Separated: "+", ".join(o.get("image2human_item",o.get("image2human_layer","")) for o in parts)
            s.result_warning="; ".join(notes)
            s.job_state="WARNING"
            self.report({"WARNING"},s.result_warning)
            return {"FINISHED"}
        except Exception as exc:
            # Do not let a failed request look like a successful separated model.
            s.status="NOT SEPARATED: "+str(exc)
            s.result_warning=s.status
            s.job_state="ERROR"
            self.report({"ERROR"},s.status)
            return {"CANCELLED"}


class SelectLayer(bpy.types.Operator):
    bl_idname="image2fbx.select_layer"
    bl_label="Select item"
    item:bpy.props.StringProperty()
    isolate:bpy.props.BoolProperty(default=False)
    def execute(self,context):
        try:
            parts=current_group(context)
            if not parts: raise ValueError("Select one layered character")
            target=[p for p in parts if p.name==self.item] if self.item else parts
            if not target: raise ValueError("Layer no longer available")
            for obj in target: obj.hide_set(False)
            if self.isolate and self.item:
                for obj in parts:
                    obj.hide_set(obj not in target)
            human.select_only(context,target)
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}


def draw_options(layout,s,wrap,width):
    layout.prop(s,"layer_source")
    if s.layer_source in {"AUTO","SCHP"}:
        layout.prop(s,"production_python")
        layout.prop(s,"schp_model")
    if s.layer_source=="MASK":
        layout.prop(s,"layer_mask")
        wrap(layout,"Choose a label-mask PNG or NPY aligned to the original front image.",width)
    if s.layer_source in {"AUTO","TPOSE"}:
        layout.prop(s,"show_region_controls")
        if s.show_region_controls:
            for name in ("region_hairline","region_shirt_top","region_waist","region_shoe_top","region_torso_half"):
                layout.prop(s,name)
        wrap(layout,"T-pose fallback estimates five regions without a model; inspect cuts.",width)
    if s.layer_source!="MASK":
        layout.prop(s,"auto_texture_items")
        if s.auto_texture_items:
            wrap(layout,"Experimental: split strongly contrasting upper-garment colors; inspect the result.",width)
    for name in ("clearance","thickness","clean_body_proxy","cloth_physics"):
        layout.prop(s,name)


def draw_items(layout,context,s,wrap,width):
    box=layout.box()
    box.label(text="Separate character items",icon="OUTLINER_OB_MESH")
    box.enabled=not s.busy and context.mode=="OBJECT"
    parts=current_group(context)
    if parts:
        box.label(text=f"{len(parts)} independent mesh objects",icon="CHECKMARK")
        cols=box.column(align=True)
        for obj in parts:
            row=cols.row()
            name=obj.get("image2human_item",obj.get("image2human_layer","Item"))
            op=row.operator("image2fbx.select_layer",text=name,icon="MESH_DATA")
            op.item=obj.name
            isolate=row.operator("image2fbx.select_layer",text="",icon="HIDE_OFF")
            isolate.item=obj.name
            isolate.isolate=True
        box.operator("image2fbx.select_layer",text="Show and select all items").item=""
        wrap(box,"Select an item or click its eye to isolate it. The proxy may still have the clothed silhouette.",width)
    else:
        if not s.layered:
            draw_options(box,s,wrap,width)
        box.operator("image2fbx.separate_existing",icon="MOD_EXPLODE")
        wrap(box,"Select one generated mesh in Object Mode; separation does not rerun reconstruction.",width)

classes=(SeparateExisting,SelectLayer)
