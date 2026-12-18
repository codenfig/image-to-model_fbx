"""Opt-in mesh QA and UV tools using a separate Python worker."""
import json
import subprocess
import tempfile
from pathlib import Path
import bpy
import numpy as np

def worker(settings, action, src, dest, *extra):
    python=Path(bpy.path.abspath(settings.production_python)).expanduser()
    if not settings.production_python or not python.is_file():
        raise ValueError("Configure Production Python in Creation settings")
    args=[str(python),str(Path(__file__).with_name("production_worker.py")),action,str(src),str(dest),*map(str,extra)]
    proc=subprocess.run(args,capture_output=True,text=True,timeout=180)
    if proc.returncode or not Path(dest).is_file():
        raise RuntimeError(proc.stderr[-600:] or "Worker did not produce output")

def add_uv(obj,mapping,indices,uv):
    """Map xatlas islands to original triangle loops without changing topology or active UV."""
    if any(len(f.vertices)!=3 for f in obj.data.polygons):
        raise ValueError("xatlas requires triangles; triangulate a copy first")
    by_face={}
    for tri in indices:
        original=tuple(int(mapping[i]) for i in tri)
        key=tuple(sorted(original))
        if len(set(original))!=3 or key in by_face:
            raise ValueError("Duplicate or degenerate xatlas face")
        by_face[key]={v:uv[i] for v,i in zip(original,tri)}
    assignments=[]
    for p in obj.data.polygons:
        coords=by_face.pop(tuple(sorted(p.vertices)),None)
        if coords is None: raise ValueError("xatlas changed triangle topology")
        assignments.extend((i,coords[obj.data.loops[i].vertex_index]) for i in p.loop_indices)
    if by_face: raise ValueError("xatlas returned extra triangles")
    active=obj.data.uv_layers.active
    layer=obj.data.uv_layers.new(name="Production UV",do_init=False)
    for i,value in assignments:
        layer.data[i].uv=value
    if active is not None: obj.data.uv_layers.active=active
    return layer

class MeshQuality(bpy.types.Operator):
    bl_idname="image2fbx.mesh_quality"
    bl_label="Validate mesh (Trimesh)"
    def execute(self,context):
        return mesh_job(self,context,"inspect")

class ProductionUV(bpy.types.Operator):
    bl_idname="image2fbx.production_uv"
    bl_label="Generate secondary UV (xatlas)"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        return mesh_job(self,context,"unwrap")

def mesh_job(operator,context,action):
    try:
        if context.scene.image2fbx.busy or context.mode!="OBJECT":
            raise ValueError("Wait for generation and switch to Object Mode")
        objs=[o for o in context.selected_objects if o.type=="MESH"]
        if len(objs)!=1: raise ValueError("Select exactly one mesh")
        obj=objs[0]; mesh=obj.data
        if action=="unwrap" and any(len(p.vertices)!=3 for p in mesh.polygons):
            raise ValueError("Triangulate a copy before xatlas")
        mesh.calc_loop_triangles()
        vertices=np.array([tuple(v.co) for v in mesh.vertices],dtype=np.float32)
        faces=np.array([tuple(t.vertices) for t in mesh.loop_triangles],dtype=np.int32)
        if not len(faces): raise ValueError("Mesh has no faces")
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"mesh.npz"; dest=Path(tmp)/("report.json" if action=="inspect" else "uv.npz")
            np.savez(source,vertices=vertices,faces=faces)
            worker(context.scene.image2fbx,action,source,dest)
            if action=="inspect":
                msg=json.dumps(json.loads(dest.read_text()),indent=2)
                report=bpy.data.texts.new(obj.name+" QA")
                report.write(msg)
                operator.report({"INFO"},"Mesh QA saved to Blender Text Editor: "+report.name)
            else:
                with np.load(dest,allow_pickle=False) as d:
                    layer=add_uv(obj,d["mapping"],d["indices"],d["uv"])
                operator.report({"INFO"},"Created "+layer.name+"; bake textures before switching to it")
        return {"FINISHED"}
    except Exception as exc:
        operator.report({"ERROR"},str(exc));return {"CANCELLED"}

class RemoveBackground(bpy.types.Operator):
    bl_idname="image2fbx.remove_background"
    bl_label="Remove reference background (Rembg)"
    filepath:bpy.props.StringProperty(subtype="FILE_PATH")
    def invoke(self,context,event):
        s=context.scene.image2fbx
        if not s.image: return {"CANCELLED"}
        self.filepath=str(Path(bpy.path.abspath(s.image)).with_name(Path(s.image).stem+"_cutout.png"))
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self,context):
        s=context.scene.image2fbx
        try:
            if s.busy: raise ValueError("Wait for generation")
            if not s.rembg_models: raise ValueError("Configure local U2net model directory")
            dest=Path(bpy.path.ensure_ext(bpy.path.abspath(self.filepath),".png"))
            if dest.exists(): raise FileExistsError("Choose a new output filename")
            worker(s,"background",Path(bpy.path.abspath(s.image)),dest,Path(bpy.path.abspath(s.rembg_models)))
            return bpy.ops.image2fbx.select_source(filepath=str(dest))
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}

classes=(MeshQuality,ProductionUV,RemoveBackground)
