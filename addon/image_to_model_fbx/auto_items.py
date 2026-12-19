"""Conservative, CPU-only suggestions for contrasting visible garment regions.

Not a garment-instance segmentation model: colors cannot establish whether two
regions are separate garments. Require coherent nontrivial regions and abstain
on ambiguity. No dependencies besides Blender's BMesh and bundled NumPy.
"""
from collections import deque
import numpy as np
import bpy
import bmesh
from . import item_refine

MAX_FACES = 120_000
MIN_FACES = 16
MIN_SHARE = .15
MIN_CONTRAST = .30  # Euclidean RGB in [0, 1]
MIN_CHROMA = .14    # reject brightness-only/shadow differences


def cluster(colors, areas):
    """Deterministic area-weighted two-color partition with rejection gates."""
    colors=np.asarray(colors,dtype=np.float64)
    areas=np.asarray(areas,dtype=np.float64)
    if colors.shape!=(len(areas),3) or len(areas)<2*MIN_FACES:
        raise ValueError("Not enough detailed faces for two substantial regions")
    if not np.isfinite(colors).all() or not np.isfinite(areas).all() or np.any(areas<=0):
        raise ValueError("Invalid texture samples or degenerate faces")
    mean=np.average(colors,axis=0,weights=areas)
    a=colors[np.argmax(np.sum((colors-mean)**2,axis=1))]
    b=colors[np.argmax(np.sum((colors-a)**2,axis=1))]
    centers=np.stack((a,b))
    for _ in range(16):
        d=np.sum((colors[:,None,:]-centers[None,:,:])**2,axis=2)
        labels=np.argmin(d,axis=1)
        if np.any(np.bincount(labels,minlength=2)<MIN_FACES):
            raise ValueError("No two substantial texture regions")
        new=np.stack([np.average(colors[labels==i],axis=0,weights=areas[labels==i]) for i in (0,1)])
        if np.max(abs(new-centers))<1e-5:
            centers=new
            break
        centers=new
    d=np.linalg.norm(colors[:,None,:]-centers[None,:,:],axis=2)
    labels=np.argmin(d,axis=1)
    total=areas.sum()
    shares=np.bincount(labels,weights=areas,minlength=2)/total
    if np.any(shares<MIN_SHARE) or np.any(np.bincount(labels,minlength=2)<MIN_FACES):
        raise ValueError("One color region is too small")
    delta=centers[0]-centers[1]
    contrast=np.linalg.norm(delta)
    if contrast<MIN_CONTRAST or np.linalg.norm(delta-delta.mean())<MIN_CHROMA:
        raise ValueError("No strong chromatic contrast; color or lighting alone is ambiguous")
    # Most surface area in each region must be near its own center, with a
    # meaningful margin from the other. Continuous gradients fail this test.
    residual=d[np.arange(len(labels)),labels]
    margin=np.abs(d[:,0]-d[:,1])
    for i in (0,1):
        region=labels==i
        good=region & (residual<=min(.16,contrast*.32)) & (margin>=contrast*.35)
        if areas[good].sum()<.90*areas[region].sum():
            raise ValueError("Colors vary continuously or have ambiguous boundaries")
    return labels,shares


def coherent(faces, labels, areas):
    """Reject scattered islands: most area must form at most two connected panels."""
    by_face={f:i for i,f in enumerate(faces)}
    for color in (0,1):
        remaining={i for i,v in enumerate(labels) if v==color}
        total=float(areas[list(remaining)].sum())
        components=[]
        while remaining:
            i=remaining.pop()
            queue=deque([i])
            area=0.
            while queue:
                j=queue.popleft()
                area+=areas[j]
                for edge in faces[j].edges:
                    for neighbor in edge.link_faces:
                        k=by_face.get(neighbor)
                        if k in remaining:
                            remaining.remove(k)
                            queue.append(k)
            components.append(area)
        components.sort(reverse=True)
        if components[0]<.60*total or sum(components[:2])<.90*total:
            raise ValueError("Colors form scattered patches, not coherent garment panels")


def candidate(obj,bm):
    """Return candidate BMFace handles without modifying selection or geometry."""
    if obj.get("image2human_layer")!="Clothing":
        raise ValueError("Select an existing clothing layer")
    if len(bm.faces)>MAX_FACES:
        raise ValueError("Automatic contrast detection supports up to 120,000 faces per item")
    faces=list(bm.faces)
    if any(f.hide for f in faces):
        raise ValueError("Reveal all faces before automatic contrast detection")
    if len(faces)<2*MIN_FACES:
        raise ValueError("Not enough detailed faces for two substantial regions")
    sampler=item_refine.TextureSampler(obj,bm)
    areas=np.asarray([f.calc_area() for f in faces],dtype=np.float64)
    colors=np.asarray([sampler.color(f) for f in faces],dtype=np.float64)
    labels,shares=cluster(colors,areas)
    coherent(faces,labels,areas)
    # Deterministically select the smaller panel. It is a candidate, not
    # necessarily the outer garment or vest.
    return [f for f,label in zip(faces,labels) if label==int(np.argmin(shares))]


def split_upper(context,parts):
    """Optional generation pass; preserve the first split if this pass abstains."""
    obj=next((o for o in parts if o.get("image2human_item")=="Upper garment"),None)
    if obj is None:
        return "Texture contrast skipped: no upper garment region"
    if any(m.type=="CLOTH" for m in obj.modifiers):
        return "Texture contrast skipped: disable cloth while splitting, then review pins"
    bm=bmesh.new()
    try:
        bm.from_mesh(obj.data)
        bm.faces.index_update()
        selected={f.index for f in candidate(obj,bm)}
    except Exception as exc:
        return "Texture contrast kept upper garment intact: "+str(exc)
    finally:
        bm.free()
    try:
        part=item_refine.split_selected(context,obj,selected,"Upper garment B",
                                        method="Texture contrast candidate",notify=False)
    except Exception as exc:
        return "Texture contrast kept upper garment intact: "+str(exc)
    obj["image2human_texture_candidate"]=True
    part["image2human_texture_candidate"]=True
    parts.append(part)
    return "Texture contrast split upper garment into 2 visible color panels; inspect and rename (not confirmed separate garments)"


class SuggestContrast(bpy.types.Operator):
    bl_idname="image2fbx.suggest_contrast"
    bl_label="Detect contrasting garment panel"
    bl_description="Select a coherent contrasting region for review; does not split or name it automatically"
    bl_options={"REGISTER","UNDO"}

    def execute(self,context):
        try:
            obj,bm=item_refine.edit_mesh(context)
            faces=candidate(obj,bm)
            item_refine.replace_selection(obj,bm,faces)
            self.report({"INFO"},f"Selected {len(faces)} candidate faces; inspect and refine before splitting")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"WARNING"},"No automatic candidate: "+str(exc))
            return {"CANCELLED"}


classes=(SuggestContrast,)
