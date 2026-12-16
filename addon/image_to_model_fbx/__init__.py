bl_info = {"name": "Image to Model FBX: Human Edition", "author": "codenfig",
           "version": (0, 2, 0), "blender": (4, 2, 0),
           "location": "View3D > Sidebar > Image2FBX", "category": "Import-Export"}

import json
import subprocess
import tempfile
from pathlib import Path
import bpy
from . import human

AXES = [(a,a.replace("NEGATIVE_", "-"),"") for a in
        ("X","Y","Z","NEGATIVE_X","NEGATIVE_Y","NEGATIVE_Z")]

class Settings(bpy.types.PropertyGroup):
    image: bpy.props.StringProperty(name="Full-body image", subtype="FILE_PATH")
    python: bpy.props.StringProperty(name="TripoSR Python", subtype="FILE_PATH")
    engine: bpy.props.StringProperty(name="TripoSR directory", subtype="DIR_PATH")
    pose_python: bpy.props.StringProperty(name="Pose Python", subtype="FILE_PATH")
    manual: bpy.props.BoolProperty(name="I confirm this is one human", description="Manual fallback for stylized humans when pose detection fails; not a detection result", default=False)
    resolution: bpy.props.IntProperty(name="Mesh resolution", default=128, min=64, max=256)
    texture: bpy.props.BoolProperty(name="Bake texture", default=True)
    texture_resolution: bpy.props.EnumProperty(name="Texture size", items=[(str(n),str(n),"") for n in (512,1024,2048)], default="1024")
    forward: bpy.props.EnumProperty(name="OBJ forward axis", items=AXES, default="X")
    up: bpy.props.EnumProperty(name="Source up", items=AXES, default="Z")
    rotation: bpy.props.FloatVectorProperty(name="Correction XYZ (degrees)", size=3, default=(0,0,0))
    ground: bpy.props.BoolProperty(name="Center on ground", default=True)
    height: bpy.props.FloatProperty(name="Height (0 = preserve)", min=0, max=10, default=0)
    smoothing: bpy.props.IntProperty(name="Gentle smoothing iterations", min=0, max=5, default=1)
    auto_rig: bpy.props.BoolProperty(name="Experimental auto-rig", default=False)
    busy: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"})
    status: bpy.props.StringProperty(default="", options={"SKIP_SAVE"})

def path(value):
    return Path(bpy.path.abspath(value)).expanduser().absolute()

def materialize(obj, folder, baked):
    texture = folder / "texture.png"
    if baked and texture.is_file() and obj.data.uv_layers:
        img = bpy.data.images.load(str(texture), check_existing=False)
        img.pack()
        mat = bpy.data.materials.new("Human texture")
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = img
        mat.node_tree.links.new(node.outputs["Color"], mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"])
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        for face in obj.data.polygons:
            face.material_index = 0
        return True
    for mat in obj.data.materials:
        if mat and mat.use_nodes:
            for node in mat.node_tree.nodes:
                if node.type == "TEX_IMAGE" and node.image and node.image.source == "FILE":
                    node.image.pack()
    if obj.data.color_attributes:
        colors = obj.data.color_attributes
        mat = bpy.data.materials.new("Human vertex colors")
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeVertexColor")
        node.layer_name = colors[0].name
        mat.node_tree.links.new(node.outputs["Color"], mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"])
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    return False

class Generate(bpy.types.Operator):
    bl_idname = "image2fbx.generate"
    bl_label = "Generate human character"
    _process = None
    _timer = None
    _log = None
    _temp = None

    def execute(self, context):
        s = context.scene.image2fbx
        if s.busy or context.mode != "OBJECT":
            self.report({"ERROR"}, "Wait for the current job or switch to Object Mode")
            return {"CANCELLED"}
        image, python, engine = map(path,(s.image,s.python,s.engine))
        if not all((s.image,s.python,s.engine)) or not image.is_file() or not python.is_file() or not (engine/"run.py").is_file():
            self.report({"ERROR"}, "Select valid image, TripoSR Python and engine folder")
            return {"CANCELLED"}
        if s.forward[-1] == s.up[-1]:
            self.report({"ERROR"}, "Forward and up must be different axes")
            return {"CANCELLED"}
        pose_python=path(s.pose_python)
        if not (s.pose_python and pose_python.is_file()) and not s.manual:
            self.report({"ERROR"}, "Configure Pose Python or explicitly confirm a human")
            return {"CANCELLED"}
        self._scene=context.scene
        self._config = dict(image=image,python=python,engine=engine,pose_python=pose_python,
                            manual=s.manual,resolution=s.resolution,baked=s.texture,texres=s.texture_resolution,
                            forward=s.forward,up=s.up,rotation=tuple(s.rotation),ground=s.ground,height=s.height,
                            smoothing=s.smoothing,auto_rig=s.auto_rig)
        self._landmarks=[]
        s.busy=True
        try:
            self._temp=tempfile.TemporaryDirectory(prefix="image2human_")
            self._output=Path(self._temp.name)
            self._log=open(self._output/"engine.log","w+")
            if s.pose_python and pose_python.is_file():
                self.start("Detecting full-body pose", [str(pose_python),str(Path(__file__).with_name("pose_worker.py")),str(image),str(self._output/"pose.json")],self._output)
                self._stage="pose"
            else:
                self.start_reconstruction()
            self._timer=context.window_manager.event_timer_add(.5,window=context.window)
            context.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        except Exception as exc:
            return self.fail(context,exc)

    def start(self,status,args,cwd):
        self._scene.image2fbx.status=status
        self._log.seek(0); self._log.truncate(); self._log.flush()
        self._process=subprocess.Popen(args,cwd=str(cwd),stdout=self._log,stderr=subprocess.STDOUT)

    def start_reconstruction(self):
        c=self._config
        args=[str(c["python"]),str(c["engine"]/"run.py"),str(c["image"]),"--device","cpu",
              "--output-dir",str(self._output),"--mc-resolution",str(c["resolution"]),"--model-save-format","obj"]
        if c["baked"]: args += ["--bake-texture","--texture-resolution",c["texres"]]
        self.start("Reconstructing human on CPU",args,c["engine"])
        self._stage="reconstruction"

    def cleanup(self,context):
        if self._process and self._process.poll() is None:
            self._process.kill(); self._process.wait()
        if self._timer:
            context.window_manager.event_timer_remove(self._timer)
            self._timer=None
        if self._log: self._log.close(); self._log=None
        if self._temp: self._temp.cleanup(); self._temp=None
        self._scene.image2fbx.busy=False

    def fail(self,context,exc):
        self._scene.image2fbx.status=str(exc)[-350:]
        self.report({"ERROR"},str(exc)[-1000:])
        self.cleanup(context)
        return {"CANCELLED"}

    def cancel(self,context):
        self._scene.image2fbx.status="Cancelled"
        self.cleanup(context)

    def modal(self,context,event):
        if event.type=="ESC":
            self.cancel(context); return {"CANCELLED"}
        if event.type!="TIMER" or self._process.poll() is None:
            return {"PASS_THROUGH"}
        try:
            if context.scene != self._scene:
                raise RuntimeError("Return to the original scene and restart")
            if self._stage=="pose":
                file=self._output/"pose.json"
                result=json.loads(file.read_text()) if self._process.returncode==0 and file.is_file() else {}
                if result.get("detected"):
                    self._landmarks=result["landmarks"]
                elif not self._config["manual"]:
                    self._log.seek(0)
                    raise RuntimeError("No reliable full-body pose. Use a clear front-facing human or manual confirmation. "+self._log.read()[-400:])
                else:
                    self.report({"WARNING"},"Pose detection unavailable; using manual human confirmation")
                self.start_reconstruction()
                return {"RUNNING_MODAL"}
            c=self._config; mesh=self._output/"0"/"mesh.obj"
            if self._process.returncode or not mesh.is_file():
                self._log.seek(0); raise RuntimeError(self._log.read()[-1000:] or "No mesh generated")
            if context.mode!="OBJECT":
                raise RuntimeError("Switch to Object Mode before generating")
            before=set(bpy.data.objects)
            bpy.ops.wm.obj_import(filepath=str(mesh),forward_axis=c["forward"],up_axis=c["up"])
            objects=[o for o in bpy.data.objects if o not in before and o.type=="MESH"]
            if not objects: raise RuntimeError("No mesh imported")
            texture_ok=True
            for obj in objects:
                texture_ok=materialize(obj,mesh.parent,c["baked"]) and texture_ok
                obj["image2human"]=True
                obj["pose_json"]=json.dumps(self._landmarks)
                obj["pose_source"]="MediaPipe" if self._landmarks else "Manual human confirmation"
            human.orient(context,objects,c["rotation"],c["ground"],c["height"])
            human.refine(objects,c["smoothing"])
            warnings=[]
            if c["baked"] and not texture_ok: warnings.append("Baked texture/UV unavailable")
            if c["auto_rig"]:
                if len(objects)!=1: warnings.append("Join mesh parts before rigging")
                else:
                    try: human.rig(context,objects[0],self._landmarks)
                    except Exception as exc: warnings.append("Rig failed: "+str(exc))
            self._scene.image2fbx.status="Generated human"+(" | "+"; ".join(warnings) if warnings else "")
            self.report({"WARNING"} if warnings else {"INFO"},self._scene.image2fbx.status)
            self.cleanup(context)
            return {"FINISHED"}
        except Exception as exc:
            return self.fail(context,exc)

class Orient(bpy.types.Operator):
    bl_idname="image2fbx.orient"
    bl_label="Apply orientation / ground"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            s=context.scene.image2fbx
            objects=[o for o in context.selected_objects if o.type=="MESH"]
            if not objects: raise ValueError("Select an unrigged mesh")
            human.orient(context,objects,tuple(s.rotation),s.ground,s.height)
            s.rotation=(0,0,0)
        except Exception as exc:
            self.report({"ERROR"},str(exc)); return {"CANCELLED"}
        return {"FINISHED"}

class Rig(bpy.types.Operator):
    bl_idname="image2fbx.rig"
    bl_label="Create experimental humanoid rig"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            objects=[o for o in context.selected_objects if o.type=="MESH"]
            if len(objects)!=1: raise ValueError("Select exactly one mesh")
            obj=objects[0]
            if not obj.get("image2human") and not context.scene.image2fbx.manual:
                raise ValueError("Confirm this is a human before rigging an external mesh")
            landmarks=json.loads(obj.get("pose_json","[]"))
            human.rig(context,obj,landmarks)
            self.report({"WARNING"},"Approximate rig; inspect bone placement and weights")
        except Exception as exc:
            self.report({"ERROR"},str(exc)); return {"CANCELLED"}
        return {"FINISHED"}

class Export(bpy.types.Operator):
    bl_idname="image2fbx.export"
    bl_label="Export human FBX"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    def invoke(self,context,event):
        self.filepath="character.fbx"
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self,context):
        meshes=[o for o in context.selected_objects if o.type=="MESH"]
        if not meshes or context.mode!="OBJECT":
            self.report({"ERROR"},"Select a human mesh in Object Mode"); return {"CANCELLED"}
        if any(not o.get("image2human") for o in meshes) and not context.scene.image2fbx.manual:
            self.report({"ERROR"},"Confirm external meshes are human before export"); return {"CANCELLED"}
        selection=list(context.selected_objects); active=context.view_layer.objects.active
        try:
            export_objects=set(meshes)
            for obj in meshes:
                export_objects.update(m.object for m in obj.modifiers if m.type=="ARMATURE" and m.object)
                if obj.parent and obj.parent.type=="ARMATURE": export_objects.add(obj.parent)
            human.select_only(context,list(export_objects))
            bpy.ops.export_scene.fbx(filepath=bpy.path.ensure_ext(self.filepath,".fbx"),use_selection=True,
                                     object_types={"MESH","ARMATURE"},axis_forward="-Z",axis_up="Y",
                                     path_mode="COPY",embed_textures=True,add_leaf_bones=False,bake_anim=False)
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}
        finally:
            human.select_only(context,selection)
            context.view_layer.objects.active=active
        return {"FINISHED"}

class Panel(bpy.types.Panel):
    bl_label="Image2Human FBX"
    bl_idname="VIEW3D_PT_image2fbx"
    bl_space_type="VIEW_3D"
    bl_region_type="UI"
    bl_category="Image2FBX"
    def draw(self,context):
        s=context.scene.image2fbx; layout=self.layout
        col=layout.column();col.enabled=not s.busy
        for name in ("image","python","engine","pose_python","manual","resolution","texture"):
            col.prop(s,name)
        if s.texture: col.prop(s,"texture_resolution")
        col.label(text="Orientation and refinement")
        for name in ("forward","up","rotation","ground","height","smoothing","auto_rig"):
            col.prop(s,name)
        col.operator("image2fbx.generate")
        col.operator("image2fbx.orient")
        col.operator("image2fbx.rig")
        col.operator("image2fbx.export")
        if s.busy: layout.label(text="Esc cancels generation")
        if s.status: layout.label(text=s.status[:100])

classes=(Settings,Generate,Orient,Rig,Export,Panel)
def register():
    for cls in classes: bpy.utils.register_class(cls)
    bpy.types.Scene.image2fbx=bpy.props.PointerProperty(type=Settings)
def unregister():
    del bpy.types.Scene.image2fbx
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
