bl_info = {"name": "Image to Model FBX: Human Edition", "author": "codenfig",
           "version": (0, 9, 0), "blender": (4, 2, 0),
           "location": "View3D > Sidebar > Image2FBX", "category": "Import-Export"}

import atexit
import json
import tempfile
import time
import textwrap
from pathlib import Path
import bpy
import bpy.utils.previews
from . import animate, engines, exporter, face_detail, human, mesh_clean, provenance, workflow

AXES = [(a,a.replace("NEGATIVE_", "-"),"") for a in
        ("X","Y","Z","NEGATIVE_X","NEGATIVE_Y","NEGATIVE_Z")]

QUALITY = {
    "FAST": (64, "512"),
    "BALANCED": (128, "1024"),
    "DETAIL": (256, "2048"),
}
STARTER_MOVES = ("idle", "walk", "run_b")
MOVE_ITEMS = [(p["id"], p["label"], f'{p["seconds"]:g} seconds') for p in animate.presets()]
_previews = None
_preview_path = None
_processes = set()

def stop_all(*_):
    """Never leave an engine running after its Blender session, file or add-on is gone."""
    while _processes:
        engines.stop(_processes.pop())

@bpy.app.handlers.persistent
def before_load(*_):
    stop_all()

def preferences():
    addon = bpy.context.preferences.addons.get(__package__)
    return addon.preferences if addon else None

def output_folder():
    prefs = preferences()
    return path(prefs.output_folder) if prefs and prefs.output_folder else None

class Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__
    output_folder: bpy.props.StringProperty(name="Output folder", subtype="DIR_PATH", description="Empty: Documents/Image2Human FBX")
    assetfurnace: bpy.props.StringProperty(name="image-to-3dlab folder", subtype="DIR_PATH", description="An AssetFurnace (image-to-3dlab) install with Pixal3D set up. Empty: look in the usual places")
    def draw(self, context):
        self.layout.prop(self, "output_folder")
        self.layout.prop(self, "assetfurnace")

def load_source_preview(image):
    global _preview_path
    if _previews is None:
        return
    if _preview_path == str(image) and "source" in _previews:
        return
    _previews.clear()
    _preview_path = str(image)
    try:
        _previews.load("source", str(image), "IMAGE")
    except Exception:
        pass

def wrap_label(layout, text, width, icon=None):
    for i, line in enumerate(textwrap.wrap(str(text), width=max(15,width), break_long_words=True)):
        if i == 0 and icon:
            layout.label(text=line, icon=icon)
        else:
            layout.label(text=line)

class Settings(bpy.types.PropertyGroup):
    image: bpy.props.StringProperty(name="Full-body image", subtype="FILE_PATH")
    python: bpy.props.StringProperty(name="TripoSR Python", subtype="FILE_PATH")
    engine: bpy.props.StringProperty(name="TripoSR directory", subtype="DIR_PATH")
    pose_python: bpy.props.StringProperty(name="Pose Python", subtype="FILE_PATH")
    engine_choice: bpy.props.EnumProperty(name="Engine", items=[
        ("AUTO","Automatic","Pixal3D when it is installed and ready, otherwise TripoSR"),
        ("TRIPOSR","TripoSR","Fast, runs on any computer including Intel Macs"),
        ("PIXAL3D","Pixal3D","Higher quality through image-to-3dlab. Needs Apple Silicon, or an NVIDIA or AMD graphics card"),
    ],default="AUTO")
    back_image: bpy.props.StringProperty(name="Back view (optional)",subtype="FILE_PATH",description="Pixal3D only: a picture of the same character from behind")
    seed: bpy.props.IntProperty(name="Seed",default=42,min=0,description="Pixal3D only: another seed gives another result")
    force_cpu: bpy.props.BoolProperty(name="Run TripoSR on CPU only",default=False,description="Use this if the graphics card runs out of memory")
    manual: bpy.props.BoolProperty(name="I confirm this is one human", description="Manual fallback for stylized humans when pose detection fails; not a detection result", default=False)
    resolution: bpy.props.IntProperty(name="Mesh resolution", default=128, min=64, max=256)
    texture: bpy.props.BoolProperty(name="Bake texture", default=True)
    face_detail: bpy.props.FloatProperty(name="Facial detail",description="Blend the aligned front reference into the baked head texture; 0 disables",min=0,max=1,default=.8,subtype="FACTOR")
    preview_material: bpy.props.BoolProperty(name="Show textured result", default=True,description="Switch to Material Preview after successful generation")
    texture_resolution: bpy.props.EnumProperty(name="Texture size", items=[(str(n),str(n),"") for n in (512,1024,2048)], default="1024")
    facing: bpy.props.EnumProperty(name="Facing direction",items=[
        ("AUTO","Auto","Use bilateral shoe/ankle depth when confident; otherwise retain source orientation"),
        ("KEEP","Keep","Retain default OBJ axes and manual rotation"),
        ("REVERSE","Reverse","Apply a further 180-degree turn before rigging"),
    ],default="AUTO")
    forward: bpy.props.EnumProperty(name="OBJ forward axis", items=AXES, default="X")
    up: bpy.props.EnumProperty(name="Source up", items=AXES, default="Z")
    rotation: bpy.props.FloatVectorProperty(name="Correction XYZ (degrees)", size=3, default=(0,0,0))
    ground: bpy.props.BoolProperty(name="Center on ground", default=True)
    height: bpy.props.FloatProperty(name="Height in meters", description="Finished height. 0 keeps the engine's own size", min=0, max=100, default=1.8)
    triangle_budget: bpy.props.IntProperty(name="Triangle budget", description="Reduce heavier meshes to about this many triangles. 0 keeps all of them", min=0, max=5000000, default=60000)
    export_glb: bpy.props.BoolProperty(name="Also save GLB", default=False)
    export_lods: bpy.props.BoolProperty(name="Include LODs", description="Add lighter copies at 50% and 25% of the triangles", default=False)
    bone_names: bpy.props.EnumProperty(name="Bone names", items=[
        ("BLENDER","Blender","hips, upper_arm.L"),("UNITY","Unity Humanoid","Hips, LeftUpperArm"),
        ("UNREAL","Unreal","pelvis, upperarm_l"),("MIXAMO","Mixamo","mixamorig:Hips, mixamorig:LeftArm"),
    ],default="BLENDER")
    starter_moves: bpy.props.BoolProperty(name="Add idle, walk and jog", description="Animate the character as part of generation", default=False)
    move: bpy.props.EnumProperty(name="Move", items=MOVE_ITEMS, default="walk")
    arm_spread: bpy.props.FloatProperty(name="Arm spread", description="Degrees to hold hanging arms away from a bulky body", min=0, max=30, default=0)
    print_height: bpy.props.FloatProperty(name="Print height (mm)", min=5, max=2000, default=150)
    rights_confirmed: bpy.props.BoolProperty(name="I may use this image commercially", description="Written into the license record saved beside each export", default=False)
    cancel_requested: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"})
    progress: bpy.props.StringProperty(default="", options={"SKIP_SAVE"})
    smoothing: bpy.props.IntProperty(name="Surface polish", description="UV-safe surface smoothing without changing mesh topology", min=0, max=5, default=3)
    auto_rig: bpy.props.BoolProperty(name="Experimental auto-rig", default=False)
    input_mode: bpy.props.EnumProperty(name="Input", items=[
        ("SINGLE","Single human","One full-body reference"),
        ("SHEET","4-character sheet","Split a 2 by 2 grid into four independent humans"),
    ],default="SINGLE")
    sheet_margins: bpy.props.FloatVectorProperty(name="Outer margins L,T,R,B (%)", size=4, min=0,max=40,default=(0,0,0,0))
    sheet_gaps: bpy.props.FloatVectorProperty(name="Center gaps X,Y (%)",size=2,min=0,max=30,default=(0,0))
    batch_total: bpy.props.IntProperty(default=1,options={"SKIP_SAVE"})
    batch_done: bpy.props.IntProperty(default=0,options={"SKIP_SAVE"})
    batch_files: bpy.props.StringProperty(default="",options={"SKIP_SAVE"})
    quality: bpy.props.EnumProperty(name="Quality", items=[
        ("FAST","Fast","64 mesh / 512 texture"),
        ("BALANCED","Balanced","128 mesh / 1024 texture"),
        ("DETAIL","Detail","256 mesh / 2048 texture; slower on CPU"),
    ], default="BALANCED")
    creation_rig: bpy.props.BoolProperty(name="Humanoid rig", default=True, description="Generate fitted body bones, skin weights and calibrated IK controls")
    stage: bpy.props.IntProperty(default=0, options={"SKIP_SAVE"})
    job_state: bpy.props.StringProperty(default="IDLE", options={"SKIP_SAVE"})
    pose_state: bpy.props.StringProperty(default="PENDING", options={"SKIP_SAVE"})
    started_at: bpy.props.FloatProperty(default=0, options={"SKIP_SAVE"})
    result_warning: bpy.props.StringProperty(default="", options={"SKIP_SAVE"})
    advanced: bpy.props.BoolProperty(name="Advanced settings", default=False)
    last_fbx: bpy.props.StringProperty(name="Last saved FBX", default="", options={"SKIP_SAVE"})
    busy: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"})
    status: bpy.props.StringProperty(default="", options={"SKIP_SAVE"})

def path(value):
    return Path(bpy.path.abspath(value)).expanduser().absolute()

def flatten(context, created):
    """Reduce an imported GLB to plain meshes with applied transforms; return the meshes."""
    meshes = [o for o in created if o.type == "MESH"]
    for obj in meshes:
        world = obj.matrix_world.copy()
        obj.parent = None
        obj.matrix_world = world
        if obj.data.users > 1:
            obj.data = obj.data.copy()
    for obj in created:
        if obj.type != "MESH":
            bpy.data.objects.remove(obj, do_unlink=True)
    if len(meshes) > 1:
        human.select_only(context, meshes)
        bpy.ops.object.join()
        meshes = [context.view_layer.objects.active]
    if meshes:
        human.select_only(context, meshes)
        bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
        for mat in meshes[0].data.materials:
            for node in mat.node_tree.nodes if mat and mat.node_tree else ():
                if node.type == "TEX_IMAGE" and node.image and not node.image.packed_file:
                    node.image.pack()
    return meshes

def materialize(obj, folder, baked):
    texture = folder / "texture.png"
    if baked and texture.is_file() and obj.data.uv_layers:
        img = bpy.data.images.load(str(texture), check_existing=False)
        img.pack()
        mat = bpy.data.materials.new("Human texture")
        mat.use_nodes = True
        node = mat.node_tree.nodes.new("ShaderNodeTexImage")
        node.image = img
        mat.node_tree.nodes.active = node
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

def show_textured(context, clean=False):
    """Use the actual imported colors instead of the default gray solid display."""
    screen=getattr(context,"screen",None)
    if screen is None: return
    for area in screen.areas:
        if area.type!="VIEW_3D": continue
        space=area.spaces.active
        space.shading.type="MATERIAL"
        if clean: space.overlay.show_bones=False
        area.tag_redraw()


def show_skeleton(context):
    screen=getattr(context,"screen",None)
    if screen:
        for area in screen.areas:
            if area.type=="VIEW_3D":
                area.spaces.active.overlay.show_bones=True
                area.tag_redraw()


class TexturedPreview(bpy.types.Operator):
    bl_idname="image2fbx.textured_preview"
    bl_label="Textured Preview"
    bl_description="Show imported colors and textures in Material Preview without bones"
    def execute(self,context):
        show_textured(context,clean=True)
        return {"FINISHED"}


def valid_source(value):
    if not value:
        return False
    image=path(value)
    return image.is_file() and image.suffix.lower() in workflow.IMAGE_EXTENSIONS


class SelectSource(bpy.types.Operator):
    bl_idname="image2fbx.select_source"
    bl_label="Add Image"
    bl_description="Choose a human reference image without starting reconstruction"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    filter_glob: bpy.props.StringProperty(default="*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff", options={"HIDDEN"})

    def invoke(self,context,event):
        if context.scene.image2fbx.busy:
            self.report({"WARNING"},"Wait for the current generation to finish")
            return {"CANCELLED"}
        if context.scene.image2fbx.image:
            self.filepath=context.scene.image2fbx.image
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self,context):
        s=context.scene.image2fbx
        if s.busy:
            self.report({"WARNING"},"Wait for the current generation to finish")
            return {"CANCELLED"}
        if not valid_source(self.filepath):
            self.report({"ERROR"},"Choose a valid PNG, JPG, WEBP, BMP or TIFF image")
            return {"CANCELLED"}
        image=path(self.filepath)
        load_source_preview(image)
        s.image=str(image)
        s.last_fbx=""
        s.batch_files=""
        s.batch_done=0
        s.result_warning=""
        s.stage=0
        s.pose_state="PENDING"
        s.job_state="IDLE"
        s.status="Image added. Click GENERATE Model when ready."
        if context.screen:
            for area in context.screen.areas:
                if area.type=="VIEW_3D": area.tag_redraw()
        return {"FINISHED"}


def pick_engine(s):
    """(engine id, folder, python). Automatic falls back to TripoSR; a named engine does not."""
    if s.engine_choice != "TRIPOSR":
        prefs = preferences()
        found = engines.find_assetfurnace(prefs.assetfurnace if prefs else None)
        if s.back_image and found and not path(s.back_image).is_file():
            raise ValueError("The back view image does not exist")
        problem = engines.pixal3d_problem(*found, back=bool(s.back_image)) if found else (
            "Pixal3D not found. Install it with scripts/setup_engine.py --pixal3d, then set its folder in the add-on preferences")
        if not problem:
            if s.input_mode == "SHEET" and s.back_image:
                raise ValueError("A back view works with a single human, not a character sheet")
            return (engines.PIXAL3D, *found)
        if s.engine_choice == "PIXAL3D":
            raise FileNotFoundError(problem)
    engine, python = path(s.engine), path(s.python)
    if not (s.engine and s.python and python.is_file() and (engine/"run.py").is_file()):
        engine, python, detected_pose = workflow.find_engine()
        s.engine, s.python = str(engine), str(python)
        if detected_pose:
            s.pose_python = str(detected_pose)
    return engines.TRIPOSR, engine, python


class Generate(bpy.types.Operator):
    bl_idname = "image2fbx.generate"
    bl_label = "GENERATE Model"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH", options={"SKIP_SAVE"})
    filter_glob: bpy.props.StringProperty(default="*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.tif;*.tiff", options={"HIDDEN"})
    automatic: bpy.props.BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})
    reuse_source: bpy.props.BoolProperty(default=False, options={"HIDDEN", "SKIP_SAVE"})
    _process = None
    _timer = None
    _log = None
    _temp = None

    def invoke(self, context, event):
        if self.automatic:
            if context.scene.image2fbx.busy or context.mode != "OBJECT":
                self.report({"ERROR"}, "Wait for the current job or switch to Object Mode")
                return {"CANCELLED"}
            if self.reuse_source:
                self.filepath = context.scene.image2fbx.image
                return self.execute(context)
            if context.scene.image2fbx.image:
                self.filepath = context.scene.image2fbx.image
            context.window_manager.fileselect_add(self)
            return {"RUNNING_MODAL"}
        return self.execute(context)

    def execute(self, context):
        s = context.scene.image2fbx
        if s.busy or context.mode != "OBJECT":
            self.report({"ERROR"}, "Wait for the current job or switch to Object Mode")
            return {"CANCELLED"}
        if self.automatic:
            if not self.reuse_source:
                s.image = self.filepath
            if not s.image:
                self.report({"ERROR"}, "Choose one full-body human image")
                return {"CANCELLED"}
        image = path(s.image)
        if not s.image or not image.is_file() or image.suffix.lower() not in workflow.IMAGE_EXTENSIONS:
            self.report({"ERROR"}, "Choose a valid PNG, JPG, WEBP, BMP or TIFF image")
            return {"CANCELLED"}
        load_source_preview(image)
        try:
            engine_id, engine, python = pick_engine(s)
        except (FileNotFoundError, ValueError) as exc:
            s.status = str(exc)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        back = path(s.back_image) if engine_id == engines.PIXAL3D and s.back_image else None
        forward, up = (s.forward,s.up)
        if forward[-1] == up[-1]:
            self.report({"ERROR"}, "Forward and up must be different axes")
            return {"CANCELLED"}
        pose_python=path(s.pose_python)
        if not (s.pose_python and pose_python.is_file()):
            candidate=workflow.venv_python(engine.parent / ".pose-venv")
            if workflow.runnable(candidate):
                s.pose_python=str(candidate)
                pose_python=candidate
        # The one-click button explicitly asks for a human image. Treat selection
        # as user confirmation, not verified detection. Cartoon failures fall back.
        manual = self.automatic or s.manual
        if not (s.pose_python and pose_python.is_file()) and not manual:
            self.report({"ERROR"}, "Configure Pose Python or explicitly confirm a human")
            return {"CANCELLED"}
        if s.input_mode=="SHEET" and not self.automatic:
            self.report({"ERROR"},"Use GENERATE Model for character sheets")
            return {"CANCELLED"}
        self._scene=context.scene
        resolution, texres = QUALITY[s.quality] if self.automatic else (s.resolution,s.texture_resolution)
        self._config = dict(image=image,python=python,engine=engine,pose_python=pose_python,
                            manual=manual,resolution=resolution,baked=s.texture,texres=texres,face_detail=s.face_detail,
                            forward=forward,up=up,rotation=tuple(s.rotation),facing=s.facing,
                            ground=s.ground,height=s.height,smoothing=s.smoothing,
                            auto_rig=s.creation_rig if self.automatic else s.auto_rig, automatic=self.automatic,
                            has_pose=bool(s.pose_python and pose_python.is_file()), sheet=s.input_mode=="SHEET",
                            engine_id=engine_id, back=back, seed=s.seed, device="cpu" if s.force_cpu else "cuda:0",
                            budget=s.triangle_budget, bones=s.bone_names, lods=s.export_lods, glb=s.export_glb,
                            moves=STARTER_MOVES if s.starter_moves and self.automatic else (),
                            arm_spread=s.arm_spread, rights=s.rights_confirmed)
        s.last_fbx=""
        s.batch_files=""
        s.batch_done=0
        s.batch_total=4 if self._config["sheet"] else 1
        s.result_warning=""
        s.job_state="RUNNING"
        s.cancel_requested=False
        s.progress=""
        s.started_at=time.monotonic()
        s.stage=1
        s.pose_state="PENDING"
        self._landmarks=[]
        s.busy=True
        try:
            self._temp=tempfile.TemporaryDirectory(prefix="image2human_")
            self._root=Path(self._temp.name)
            self._log=open(self._root/"engine.log","w+",encoding="utf-8",errors="replace")
            self._source=image
            self._groups=[]
            self._warnings=[]
            self._files=[]
            self._index=0
            self._jobs=[image]
            if self._config["sheet"]:
                self._stage="split"
                s.stage=0
                self.start("Splitting image sheet", [str(python),str(Path(__file__).with_name("sheet_worker.py")),
                           str(image),str(self._root/"tiles"),"--margins",*[str(v) for v in s.sheet_margins],
                           "--gaps",*[str(v) for v in s.sheet_gaps]],engine)
            else:
                self.start_character()
            self._timer=context.window_manager.event_timer_add(.5,window=context.window)
            context.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        except Exception as exc:
            return self.fail(context,exc)

    def start_character(self):
        c=self._config
        c["image"]=self._jobs[self._index]
        self._output=self._root/f"job_{self._index}"
        self._output.mkdir()
        self._landmarks=[]
        self._untextured=False
        s=self._scene.image2fbx
        s.stage=1
        s.pose_state="PENDING"
        if c["has_pose"]:
            self.start("Detecting full-body pose",[str(c["pose_python"]),str(Path(__file__).with_name("pose_worker.py")),str(c["image"]),str(self._output/"pose.json")],self._output)
            self._stage="pose"
        else:
            s.pose_state="SKIPPED"
            self.start_reconstruction()

    def start(self,status,args,cwd):
        self._scene.image2fbx.status=status
        self._log.seek(0); self._log.truncate(); self._log.flush()
        self._scene.image2fbx.progress=""
        self._process=engines.spawn(args,cwd,self._log)
        _processes.add(self._process)

    def log_text(self):
        self._log.flush()
        return (self._root/"engine.log").read_text(encoding="utf-8",errors="replace")

    def engine_error(self,fallback):
        """Save the whole log before the temporary folder goes, and say where it is."""
        text=self.log_text().strip()
        if not text: return RuntimeError(fallback)
        saved=workflow.save_log(text,output_folder())
        return RuntimeError(f"{fallback}: {text.splitlines()[-1][-200:]} (full log: {saved})")

    def start_reconstruction(self):
        self._scene.image2fbx.stage=2
        c=self._config
        label=engines.LABELS[c["engine_id"]]
        if c["engine_id"]==engines.PIXAL3D:
            args=engines.pixal3d_command(c["python"],c["engine"],c["image"],self._output/"model.glb",c["seed"],c["back"])
        else:
            args=engines.triposr_command(c["python"],c["engine"],c["image"],self._output,c["resolution"],
                                         c["texres"] if c["baked"] and not self._untextured else None,c["device"])
        self.start(f"Reconstructing human with {label}",args,c["engine"])
        self._stage="reconstruction"

    def cleanup(self,context):
        engines.stop(self._process)
        _processes.discard(self._process)
        if self._timer:
            context.window_manager.event_timer_remove(self._timer)
            self._timer=None
        if self._log: self._log.close(); self._log=None
        if self._temp: self._temp.cleanup(); self._temp=None
        self._scene.image2fbx.busy=False

    def fail(self,context,exc):
        self._scene.image2fbx.job_state="ERROR"
        self._scene.image2fbx.status=str(exc)[-350:]
        self.report({"ERROR"},str(exc)[-1000:])
        self.cleanup(context)
        return {"CANCELLED"}

    def cancel(self,context):
        self._scene.image2fbx.job_state="CANCELLED"
        self._scene.image2fbx.status="Cancelled"
        self.cleanup(context)

    def modal(self,context,event):
        if event.type=="ESC" or self._scene.image2fbx.cancel_requested:
            self.cancel(context); return {"CANCELLED"}
        if event.type=="TIMER":
            lines=[line.strip() for line in self.log_text()[-4000:].splitlines() if line.strip()]
            self._scene.image2fbx.progress=lines[-1][:160] if lines else ""
            for area in context.screen.areas if context.screen else []:
                if area.type=="VIEW_3D": area.tag_redraw()
        if event.type!="TIMER" or self._process.poll() is None:
            return {"PASS_THROUGH"}
        _processes.discard(self._process)
        try:
            if context.scene != self._scene:
                raise RuntimeError("Return to the original scene and restart")
            if self._stage=="split":
                files=[self._root/"tiles"/("character_"+label+".png") for label in "ABCD"]
                if self._process.returncode or not all(f.is_file() for f in files):
                    raise self.engine_error("Could not split character sheet")
                self._jobs=files
                self.start_character()
                return {"RUNNING_MODAL"}
            if self._stage=="pose":
                file=self._output/"pose.json"
                result=json.loads(file.read_text()) if self._process.returncode==0 and file.is_file() else {}
                if result.get("detected"):
                    self._landmarks=result["landmarks"]
                    self._scene.image2fbx.pose_state="DETECTED"
                elif not self._config["manual"]:
                    raise self.engine_error("No reliable full-body pose. Use a clear front-facing human or manual confirmation")
                else:
                    self._scene.image2fbx.pose_state="FALLBACK"
                    self.report({"WARNING"},"Pose detection unavailable; using manual human confirmation")
                self.start_reconstruction()
                return {"RUNNING_MODAL"}
            c=self._config
            pixal=c["engine_id"]==engines.PIXAL3D
            mesh=self._output/"model.glb" if pixal else self._output/"0"/"mesh.obj"
            if self._process.returncode or not mesh.is_file():
                if not pixal and c["baked"] and not self._untextured and "Baking texture" in self.log_text():
                    # Baking needs OpenGL, which remote and virtual machines may lack.
                    workflow.save_log(self.log_text(),output_folder())
                    self._untextured=True
                    self.start_reconstruction()
                    return {"RUNNING_MODAL"}
                raise self.engine_error(f"{engines.LABELS[c['engine_id']]} did not produce a mesh")
            if context.mode!="OBJECT":
                raise RuntimeError("Switch to Object Mode before generating")
            self._scene.image2fbx.stage=3
            self._scene.image2fbx.status="Importing mesh and preparing character"
            before=set(bpy.data.objects)
            if pixal: bpy.ops.import_scene.gltf(filepath=str(mesh))
            else: bpy.ops.wm.obj_import(filepath=str(mesh),forward_axis=c["forward"],up_axis=c["up"])
            created=[o for o in bpy.data.objects if o not in before]
            objects=flatten(context,created) if pixal else [o for o in created if o.type=="MESH"]
            if not objects: raise RuntimeError("No mesh imported")
            baked=c["baked"] and not pixal and not self._untextured
            texture_ok=True
            for obj in objects:
                if not pixal: texture_ok=materialize(obj,mesh.parent,baked) and texture_ok
                mesh_clean.tidy(obj)
                obj["image2human"]=True
                obj["image2human_engine"]=c["engine_id"]
                obj.name=obj.data.name=self._source.stem
                obj["pose_json"]=json.dumps(self._landmarks)
                obj["pose_source"]="MediaPipe" if self._landmarks else "Manual human confirmation"
            human.orient(context,objects,c["rotation"],c["ground"],c["height"])
            mode=c["facing"]
            # Pixal3D models have a known front; only TripoSR's needs guessing.
            if mode=="AUTO" and (pixal or any(abs(v)>1e-6 for v in c["rotation"])):
                mode="KEEP"
            facing=human.correct_facing(context,objects,mode)
            for obj in objects: obj["image2human_facing"]=facing
            if c["budget"]:
                for obj in objects: mesh_clean.reduce(obj,max(c["budget"]//len(objects),100))
            human.refine(objects,c["smoothing"])
            warnings=[]
            if mode=="AUTO" and facing.startswith("Unverified"):
                warnings.append("Facing not verified; inspect front view or Flip Facing")
            if self._untextured: warnings.append("Texture baking failed (it needs OpenGL); colors are stored on vertices, which many game engines ignore")
            elif baked and not texture_ok: warnings.append("Baked texture/UV unavailable")
            rigged=False
            arm=None
            if c["auto_rig"]:
                if len(objects)!=1: warnings.append("Join mesh parts before rigging")
                else:
                    try:
                        arm=human.rig(context,objects[0],self._landmarks)
                        rigged=True
                        if arm.get("image2human_ik_active",0)<4:
                            warnings.append("Some limb IK unavailable; use FK for those limbs")
                    except Exception as exc: warnings.append("Rig failed: "+str(exc))
            if baked and texture_ok and c["face_detail"]>0 and len(objects)==1:
                obj=objects[0]
                try:
                    if not (mesh.parent/"input.png").is_file():
                        warnings.append("Facial detail skipped; prepared reference missing")
                    else:
                        self._scene.image2fbx.status="Enhancing front facial texture"
                        if arm is not None:
                            head_base=(arm.matrix_world @ arm.data.bones["head"].head_local).z
                        else:
                            lo,hi=human.bounds([obj])
                            joints,_=human.fit_joints(obj,lo,hi,self._landmarks,human.joint_positions(lo,hi,self._landmarks))
                            head_base=joints.get("head_base",joints["neck"]).z
                        count=face_detail.enhance(obj,mesh.parent,head_base,c["face_detail"])
                        obj["image2human_face_texels"]=count
                        if not count: warnings.append("Facial detail skipped; reference alignment not reliable")
                except Exception as exc:
                    warnings.append("Facial detail skipped: "+str(exc))
            added=[]
            if arm is not None:
                for move in c["moves"]:
                    self._scene.image2fbx.status="Adding move: "+move
                    try:
                        animate.add(context,arm,objects,move,arm_spread=c["arm_spread"])
                        added.append(move)
                    except Exception as exc: warnings.append(f"Move {move} failed: {exc}")
            elif c["moves"]: warnings.append("Moves need a rig; none were added")
            if c["automatic"]:
                if not self._landmarks and rigged:
                    warnings.append("Pose not verified; mesh-fitted rig is approximate")
                if not self._landmarks and not rigged:
                    warnings.append("Pose not verified; human confirmed by user")
                self._scene.image2fbx.stage=4
                self._scene.image2fbx.status="Saving FBX"
                target=self._source.with_name(self._source.stem+"_"+("ABCD"[self._index])+".png") if c["sheet"] else c["image"]
                if c["sheet"]:
                    for n,obj in enumerate(objects):
                        obj.name=f"Character {'ABCD'[self._index]}"+(f" Part {n+1}" if len(objects)>1 else "")
                        obj.data.name=obj.name
                        if obj.parent and obj.parent.type=="ARMATURE":
                            obj.parent.name=f"Character {'ABCD'[self._index]} Rig"
                folder=output_folder()
                dest=workflow.output_path(target,**({"folder":folder} if folder else {}))
                human.select_only(context,objects)
                saved=[]
                try:
                    for kind in (".fbx",".glb") if c["glb"] else (".fbx",):
                        saved.append(exporter.character(context,objects,dest.with_suffix(kind),bones=c["bones"],lods=c["lods"]))
                except Exception as exc:
                    raise RuntimeError(f"The character was created but could not be saved ({exc}). It is still in the scene; try Export Selected") from exc
                provenance.write(dest.with_name(dest.stem+workflow.RECORD_SUFFIX),provenance.record(
                    c["image"] if c["sheet"] else self._source,saved,c["engine_id"],rights=c["rights"],
                    pose=bool(self._landmarks),moves=added,warnings=warnings,
                    engine_record=engines.engine_record(mesh) if pixal else None,
                    settings={"triangles":sum(mesh_clean.triangle_count(o) for o in objects),"height_m":round(c["height"],3),
                              "bone_names":c["bones"],"skin_weights":objects[0].get("image2human_weights"),
                              **({"seed":c["seed"]} if pixal else {"mesh_resolution":c["resolution"]})}))
                self._scene.image2fbx.last_fbx=str(dest)
                self._files.append(str(dest))
                self._scene.image2fbx.batch_files=json.dumps(self._files)
                self._scene.image2fbx.batch_done=len(self._files)
                self._scene.image2fbx.status="FBX saved: "+dest.name+(" | "+"; ".join(warnings) if warnings else "")
            else:
                self._scene.image2fbx.status="Generated human"+(" | "+"; ".join(warnings) if warnings else "")
            if c["sheet"]:
                self._groups.append(objects)
                human.arrange_sheet(context,self._groups)
                self._warnings.extend(f"Character {'ABCD'[self._index]}: {w}" for w in warnings)
                self._index+=1
                if self._index<len(self._jobs):
                    self.start_character()
                    return {"RUNNING_MODAL"}
                human.select_only(context,[obj for group in self._groups for obj in group])
                warnings=self._warnings
                self._scene.image2fbx.status=f"{len(self._files)}/4 characters exported"
            if self._scene.image2fbx.preview_material:
                show_textured(context)
            front_view(context,[o for group in self._groups for o in group] if c["sheet"] else objects)
            self._scene.image2fbx.result_warning="; ".join(warnings)
            self._scene.image2fbx.job_state="WARNING" if warnings else "DONE"
            self._scene.image2fbx.stage=5
            self.report({"WARNING"} if warnings else {"INFO"},self._scene.image2fbx.status)
            self.cleanup(context)
            return {"FINISHED"}
        except Exception as exc:
            return self.fail(context,exc)

def front_view(context, objects):
    """Show the front orthographic view of generated character(s)."""
    from mathutils import Quaternion
    from math import pi
    if not objects: return
    lo,hi=human.bounds(objects)
    screen=getattr(context,"screen",None)
    if not screen: return
    for area in screen.areas:
        if area.type!="VIEW_3D": continue
        region=area.spaces.active.region_3d
        if region is None: continue
        region.view_rotation=Quaternion((1,0,0),pi/2)
        region.view_perspective="ORTHO"
        region.view_location=(lo+hi)/2
        region.view_distance=max((hi-lo).length*1.4,.1)
        area.tag_redraw()


class FlipFacing(bpy.types.Operator):
    bl_idname="image2fbx.flip_facing"
    bl_label="Flip Facing 180°"
    bl_description="Turn one selected character and its rig together without rebuilding"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            meshes=human.flip_character(context)
            front_view(context,meshes)
            self.report({"INFO"},"Character turned 180 degrees. Export Selected FBX to save corrected facing.")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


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
            self.report({"WARNING"},"Mesh-fitted rig; inspect bone placement and weights")
        except Exception as exc:
            self.report({"ERROR"},str(exc)); return {"CANCELLED"}
        return {"FINISHED"}

class EditAlignment(bpy.types.Operator):
    bl_idname="image2fbx.edit_alignment"
    bl_label="Edit Bone Alignment"
    bl_description="Show a single selected character's bones in Edit Mode"
    def execute(self,context):
        try:
            if context.mode!="OBJECT": raise ValueError("Switch to Object Mode first")
            arm,meshes=human.selected_rig(context)
            human.select_only(context,[arm])
            arm.show_in_front=True
            show_skeleton(context)
            arm.data.display_type="OCTAHEDRAL"
            bpy.ops.object.mode_set(mode="EDIT")
            self.report({"INFO"},"Adjust joints, then return to Object Mode and recalculate weights")
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class RebindWeights(bpy.types.Operator):
    bl_idname="image2fbx.rebind_weights"
    bl_label="Recalculate Skin Weights"
    bl_description="Refit IK controls and replace deform weights after rest-bone edits; review existing poses"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        try:
            if context.mode!="OBJECT": raise ValueError("Return to Object Mode first")
            arm,meshes=human.selected_rig(context)
            human.select_only(context,[arm])
            stale=animate.moves(arm)
            animate.remove(arm)
            if "CTRL_root" in arm.data.bones:
                human.controls.refresh(context,arm)
            for mesh in meshes:
                human.skin_weights(mesh,arm,context)
            human.select_only(context,meshes+[arm])
            self.report({"WARNING"} if stale else {"INFO"},"Weights recalculated. Inspect deformation in Pose Mode."
                        +(" Moves were made for the old joints and were removed: "+", ".join(stale) if stale else ""))
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}


class PoseControls(bpy.types.Operator):
    bl_idname="image2fbx.pose_controls"
    bl_label="Pose Character"
    bl_description="Select the fitted armature and enter Pose Mode to use the hand, foot and root controls"
    def execute(self,context):
        try:
            arm,_=human.selected_rig(context)
            human.select_only(context,[arm])
            animate.pose_mode(context,arm)
            show_skeleton(context)
            bpy.ops.object.mode_set(mode="POSE")
            bpy.ops.pose.select_all(action="DESELECT")
            self.report({"INFO"},"Move CTRL_hand / CTRL_foot, or pose deform bones for FK limbs")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class SaveRiggedBlend(bpy.types.Operator):
    bl_idname="image2fbx.save_rigged_blend"
    bl_label="Save Rigged Blender File"
    bl_description="Save a copy of the full scene including native IK controls and packed textures"
    check_existing: bpy.props.BoolProperty(default=True,options={"HIDDEN"})
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    def invoke(self,context,event):
        last=context.scene.image2fbx.last_fbx
        self.filepath=str(Path(last).with_suffix(".blend")) if last else "character.blend"
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self,context):
        try:
            return bpy.ops.wm.save_as_mainfile(filepath=bpy.path.ensure_ext(self.filepath,".blend"),copy=True)
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class CancelJob(bpy.types.Operator):
    bl_idname="image2fbx.cancel"
    bl_label="Cancel"
    bl_description="Stop the running generation"
    def execute(self,context):
        context.scene.image2fbx.cancel_requested=True
        return {"FINISHED"}


class AddMove(bpy.types.Operator):
    bl_idname="image2fbx.add_move"
    bl_label="Add Move"
    bl_description="Animate the selected character with the chosen move"
    bl_options={"REGISTER","UNDO"}
    def execute(self,context):
        s=context.scene.image2fbx
        try:
            if context.mode!="OBJECT": raise ValueError("Switch to Object Mode first")
            arm,meshes=human.selected_rig(context)
            report=animate.add(context,arm,meshes,s.move,arm_spread=s.arm_spread)
            self.report({"INFO"},f"{s.move} added, {report['end']} frames. Press Space to play")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class PlayMove(bpy.types.Operator):
    bl_idname="image2fbx.play_move"
    bl_label="Show Move"
    bl_description="Make this the move that plays in the viewport"
    move: bpy.props.StringProperty()
    def execute(self,context):
        try:
            animate.play(context,human.selected_rig(context)[0],self.move)
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class RemoveMove(bpy.types.Operator):
    bl_idname="image2fbx.remove_move"
    bl_label="Remove Move"
    bl_options={"REGISTER","UNDO"}
    move: bpy.props.StringProperty()
    def execute(self,context):
        try:
            arm,_=human.selected_rig(context)
            animate.remove(arm,self.move)
            if not arm.animation_data or not arm.animation_data.action: animate.pose_mode(context,arm)
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"},str(exc))
            return {"CANCELLED"}


class Export(bpy.types.Operator):
    bl_idname="image2fbx.export"
    bl_label="Export Character"
    bl_description="Save the selected character as FBX, GLB or STL with its license record"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    kind: bpy.props.EnumProperty(name="Format",items=[(".fbx","FBX",""),(".glb","GLB",""),(".stl","STL (3D print)","")],default=".fbx",options={"SKIP_SAVE"})
    check_existing: bpy.props.BoolProperty(default=True,options={"HIDDEN"})
    def invoke(self,context,event):
        self.filepath="character"+self.kind
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self,context):
        s=context.scene.image2fbx
        meshes=[o for o in context.selected_objects if o.type=="MESH"]
        if not meshes and any(o.type=="ARMATURE" for o in context.selected_objects):
            try: meshes=human.selected_rig(context)[1]
            except ValueError: pass
        if not meshes or context.mode!="OBJECT":
            self.report({"ERROR"},"Select a human mesh in Object Mode"); return {"CANCELLED"}
        if any(not o.get("image2human") for o in meshes) and not s.manual:
            self.report({"ERROR"},"Confirm external meshes are human before export"); return {"CANCELLED"}
        try:
            dest=path(bpy.path.ensure_ext(self.filepath,self.kind))
            if self.kind==".stl": exporter.stl(context,meshes,dest,s.print_height)
            else: exporter.character(context,meshes,dest,bones=s.bone_names,lods=s.export_lods)
            moves=[m for arm in exporter.rigs_of(meshes) for m in animate.moves(arm)] if self.kind!=".stl" else []
            provenance.write(dest.with_name(dest.stem+workflow.RECORD_SUFFIX),provenance.record(
                None,[dest],meshes[0].get("image2human_engine","external mesh"),rights=s.rights_confirmed,
                pose=meshes[0].get("pose_source")=="MediaPipe",moves=moves))
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}
        self.report({"INFO"},"Saved "+dest.name)
        return {"FINISHED"}

class OpenOutput(bpy.types.Operator):
    bl_idname="image2fbx.open_output"
    bl_label="Open FBX folder"
    def execute(self,context):
        last=context.scene.image2fbx.last_fbx
        folder=Path(last).parent if last else output_folder() or workflow.default_folder()
        if not folder.is_dir():
            self.report({"ERROR"},"No output folder yet; generate a character first")
            return {"CANCELLED"}
        bpy.ops.wm.path_open(filepath=str(folder))
        return {"FINISHED"}

def draw_moves(context,layout):
    s=context.scene.image2fbx
    box=layout.box()
    box.label(text="Moves",icon="ANIM")
    col=box.column(align=True)
    col.enabled=not s.busy and context.mode=="OBJECT"
    col.prop(s,"move")
    col.prop(s,"arm_spread")
    col.operator("image2fbx.add_move",icon="ADD")
    obj=getattr(context,"object",None)
    arm=obj if obj and obj.type=="ARMATURE" else obj.find_armature() if obj and obj.type=="MESH" else None
    labels={item[0]:item[1] for item in MOVE_ITEMS}
    for move in animate.moves(arm) if arm else ():
        row=col.row(align=True)
        row.operator("image2fbx.play_move",text=labels.get(move,move),icon="PLAY").move=move
        row.operator("image2fbx.remove_move",text="",icon="X").move=move


class Panel(bpy.types.Panel):
    bl_label="Human Character Studio"
    bl_idname="VIEW3D_PT_image2fbx"
    bl_space_type="VIEW_3D"
    bl_region_type="UI"
    bl_category="Image2FBX"
    def draw(self,context):
        s=context.scene.image2fbx
        layout=self.layout
        width=max(18,int(context.region.width/8)-5)
        header=layout.row()
        header.label(text="Image2Human FBX",icon="OUTLINER_OB_ARMATURE")
        header.label(text="v"+provenance.VERSION)
        source=layout.box()
        source.label(text="Source image",icon="IMAGE_DATA")
        mode=source.column()
        mode.enabled=not s.busy
        mode.prop(s,"input_mode",expand=True)
        if s.input_mode=="SHEET":
            wrap_label(mode,"One human in each quadrant: A top left, B top right, C bottom left, D bottom right.",width)
            mode.prop(s,"sheet_margins")
            mode.prop(s,"sheet_gaps")
        has_image=valid_source(s.image)
        if has_image:
            if _previews is not None and _preview_path==str(path(s.image)) and "source" in _previews:
                preview=source.row()
                preview.alignment="CENTER"
                preview.template_icon(icon_value=_previews["source"].icon_id,scale=6)
            wrap_label(source,Path(s.image).name,width)
        else:
            wrap_label(source,"Choose a full-body human or cartoon image.",width)
        source.prop(s,"rights_confirmed")
        choose=source.row()
        choose.enabled=not s.busy
        choose.scale_y=1.3
        choose.operator("image2fbx.select_source", text="Change Image" if has_image else "Add Image", icon="FILE_FOLDER")
        quality=layout.box()
        quality.label(text="Creation settings",icon="PREFERENCES")
        col=quality.column()
        col.enabled=not s.busy
        col.prop(s,"engine_choice")
        if s.engine_choice!="TRIPOSR" and s.input_mode=="SINGLE":
            col.prop(s,"back_image")
        if s.engine_choice!="PIXAL3D":
            if s.engine_choice=="AUTO": col.label(text="With TripoSR:")
            col.row().prop(s,"quality",expand=True)
            res,tex=QUALITY[s.quality]
            col.label(text=f"Mesh {res} / Texture {tex}" if s.texture else f"Mesh {res} / Vertex colors")
            col.prop(s,"texture")
            if s.texture:
                col.prop(s,"face_detail",slider=True)
        col.prop(s,"height")
        col.prop(s,"triangle_budget")
        col.prop(s,"preview_material")
        col.prop(s,"creation_rig")
        if s.creation_rig: col.prop(s,"starter_moves")
        col.prop(s,"ground")
        col.prop(s,"facing")
        col.prop(s,"smoothing",slider=True)
        saving=layout.box()
        saving.label(text="Export settings",icon="EXPORT")
        col=saving.column()
        col.enabled=not s.busy
        col.prop(s,"bone_names")
        col.prop(s,"export_glb")
        col.prop(s,"export_lods")
        if s.quality=="DETAIL" and s.engine_choice!="PIXAL3D":
            wrap_label(quality,"High detail takes longer on Intel CPU.",width,icon="INFO")
        if has_image:
            actions=layout.column(align=True)
            actions.enabled=not s.busy and context.mode=="OBJECT"
            row=actions.row()
            row.scale_y=2.0
            op=row.operator("image2fbx.generate",text="GENERATE 4 Models" if s.input_mode=="SHEET" else "GENERATE Model",icon="PLAY")
            op.automatic=True
            op.reuse_source=True
            if context.mode!="OBJECT":
                layout.label(text="Switch to Object Mode to generate",icon="INFO")
        status=layout.box()
        status.label(text="Processing",icon="TIME")
        if s.busy:
            elapsed=max(0,int(time.monotonic()-s.started_at))
            status.label(text=f"Running • {elapsed//60}m {elapsed%60:02d}s")
            if s.batch_total>1:
                status.label(text=f"{s.batch_done}/{s.batch_total} exported")
                if s.stage==0: status.label(text="Splitting reference sheet",icon="IMAGE_DATA")
            for step,label in [(1,"Pose detection"),(2,"3D reconstruction"),(3,"Mesh, textures & rig"),(4,"FBX export")]:
                if step==1 and s.pose_state in {"SKIPPED","FALLBACK"}:
                    status.label(text="Pose: mesh fitting fallback",icon="INFO")
                else:
                    status.label(text=label,icon="CHECKMARK" if s.stage>step else ("TIME" if s.stage==step else "RADIOBUT_OFF"))
            wrap_label(status,s.status,width)
            if s.progress: wrap_label(status,s.progress,width)
            status.operator("image2fbx.cancel",icon="X")
        elif s.job_state in {"DONE","WARNING"}:
            status.label(text=f"{s.batch_done}/{s.batch_total} exported" if s.batch_total>1 else ("Export complete" if s.last_fbx else "Character created"),icon="CHECKMARK")
            if s.result_warning:
                wrap_label(status,s.result_warning,width,icon="ERROR")
        elif s.job_state in {"ERROR","CANCELLED"}:
            wrap_label(status,s.status,width,icon="ERROR" if s.job_state=="ERROR" else "CANCEL")
        elif s.status:
            wrap_label(status,s.status,width,icon="INFO")
        else:
            status.label(text="Ready",icon="CHECKMARK")
        result=layout.box()
        result.label(text="Output & character tools",icon="FILE_3D")
        if s.batch_total>1 and s.batch_done:
            result.label(text=f"{s.batch_done} individual FBX files",icon="CHECKMARK")
            for saved in json.loads(s.batch_files or "[]"):
                wrap_label(result,Path(saved).name,width,icon="FILE_TICK")
        elif s.last_fbx:
            f=Path(s.last_fbx)
            wrap_label(result,f.name,width,icon="FILE_TICK")
            try:
                result.label(text=f"{f.stat().st_size/1048576:.2f} MB")
            except OSError:
                result.label(text="File unavailable",icon="ERROR")
        result.operator("image2fbx.open_output",icon="FILE_FOLDER")
        result.operator("image2fbx.textured_preview",icon="MATERIAL")
        tools=result.column(align=True)
        tools.enabled=not s.busy and context.mode=="OBJECT"
        tools.operator("image2fbx.flip_facing",icon="ORIENTATION_GLOBAL")
        tools.operator("image2fbx.orient",icon="ORIENTATION_GLOBAL")
        tools.operator("image2fbx.rig",text="Create Fitted Humanoid Rig",icon="ARMATURE_DATA")
        tools.operator("image2fbx.pose_controls",icon="POSE_HLT")
        tools.operator("image2fbx.save_rigged_blend",icon="FILE_BLEND")
        tools.operator("image2fbx.edit_alignment",icon="EDITMODE_HLT")
        tools.operator("image2fbx.rebind_weights",icon="MOD_VERTEX_WEIGHT")
        row=tools.row(align=True)
        for kind,label in ((".fbx","FBX"),(".glb","GLB"),(".stl","STL")):
            row.operator("image2fbx.export",text="Export "+label).kind=kind
        tools.prop(s,"print_height")
        draw_moves(context,layout)
        layout.prop(s,"advanced",toggle=True,icon="TRIA_DOWN" if s.advanced else "TRIA_RIGHT")
        if s.advanced:
            col=layout.box().column()
            col.enabled=not s.busy
            col.label(text="Engine paths",icon="CONSOLE")
            for name in ("image","python","engine","pose_python","manual","force_cpu","seed"):
                col.prop(s,name)
            col.label(text="Orientation & scale")
            for name in ("forward","up","rotation"):
                col.prop(s,name)
            col.label(text="Custom generation")
            for name in ("resolution","texture_resolution","auto_rig"):
                col.prop(s,name)
            if s.input_mode=="SINGLE": col.operator("image2fbx.generate",text="Generate Custom Mesh").automatic=False

classes=(Preferences,Settings,TexturedPreview,SelectSource,Generate,FlipFacing,Orient,Rig,EditAlignment,RebindWeights,PoseControls,SaveRiggedBlend,CancelJob,AddMove,PlayMove,RemoveMove,Export,OpenOutput,Panel)
def register():
    global _previews
    _previews=bpy.utils.previews.new()
    for cls in classes: bpy.utils.register_class(cls)
    bpy.types.Scene.image2fbx=bpy.props.PointerProperty(type=Settings)
    bpy.app.handlers.load_pre.append(before_load)
    atexit.register(stop_all)
def unregister():
    global _previews, _preview_path
    stop_all()
    atexit.unregister(stop_all)
    if before_load in bpy.app.handlers.load_pre: bpy.app.handlers.load_pre.remove(before_load)
    if _previews is not None:
        bpy.utils.previews.remove(_previews)
        _previews=None
        _preview_path=None
    del bpy.types.Scene.image2fbx
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
