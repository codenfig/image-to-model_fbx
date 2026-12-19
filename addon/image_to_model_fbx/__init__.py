bl_info = {"name": "Image to Model FBX: Human Edition", "author": "codenfig",
           "version": (0, 8, 5), "blender": (4, 2, 0),
           "location": "View3D > Sidebar > Image2FBX", "category": "Import-Export"}

import json
import subprocess
import tempfile
import time
import textwrap
from pathlib import Path
import bpy
import bpy.utils.previews
from . import human, workflow, face_detail, layers, integrations, production_tools, template_fit, layer_tools, item_refine, auto_items

AXES = [(a,a.replace("NEGATIVE_", "-"),"") for a in
        ("X","Y","Z","NEGATIVE_X","NEGATIVE_Y","NEGATIVE_Z")]

QUALITY = {
    "FAST": (64, "512"),
    "BALANCED": (128, "1024"),
    "DETAIL": (256, "2048"),
}
_previews = None
_preview_path = None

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
    height: bpy.props.FloatProperty(name="Height (0 = preserve)", min=0, max=10, default=0)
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
    layered: bpy.props.BoolProperty(name="Separate hair & clothing",default=True,description="Generate separate meshes when semantic or guarded T-pose segmentation succeeds; disable for original single-mesh output")
    layer_source: bpy.props.EnumProperty(name="Separation method", items=[
        ("AUTO","Auto (AI / T-pose fallback)","Try local SCHP, otherwise approximate regions for frontal T-poses"),
        ("SCHP","AI segmentation (SCHP)","Require a configured local ATR ONNX model; report failure instead of guessing"),
        ("TPOSE","T-pose regions (no AI model)","Approximate hair, torso, trousers and shoes using adjustable world-height boundaries"),
        ("MASK","Manual label mask","Use an aligned RGB palette PNG or integer NPY, including custom outer garment and accessory labels"),
    ],default="AUTO")
    auto_texture_items: bpy.props.BoolProperty(name="Auto split contrasting upper garment",default=False,description="Experimental color-panel split after semantic/T-pose separation; ambiguous cases are retained")
    refine_items: bpy.props.BoolProperty(name="Manual item refinement",default=False)
    refine_color_tolerance: bpy.props.FloatProperty(name="Color tolerance",min=0,max=1,default=.12,subtype="FACTOR")
    refine_label: bpy.props.EnumProperty(name="Mark as",items=item_refine.LABEL_ITEMS,default="4")
    refine_name: bpy.props.StringProperty(name="New item name",default="Vest",maxlen=64)
    layer_mask: bpy.props.StringProperty(name="Label mask",subtype="FILE_PATH")
    show_region_controls: bpy.props.BoolProperty(name="Adjust region boundaries",default=False)
    region_hairline: bpy.props.FloatProperty(name="Hairline (% height)",min=65,max=98,default=87)
    region_shirt_top: bpy.props.FloatProperty(name="Shirt top (% height)",min=45,max=90,default=76)
    region_waist: bpy.props.FloatProperty(name="Waist (% height)",min=25,max=75,default=47)
    region_shoe_top: bpy.props.FloatProperty(name="Shoe top (% height)",min=3,max=35,default=12)
    region_torso_half: bpy.props.FloatProperty(name="Torso half-width (% height)",min=4,max=35,default=15)
    production_python: bpy.props.StringProperty(name="Production Python",subtype="FILE_PATH")
    schp_model: bpy.props.StringProperty(name="Local SCHP ATR ONNX",subtype="FILE_PATH")
    rembg_models: bpy.props.StringProperty(name="Local U2net model directory",subtype="DIR_PATH")
    clearance: bpy.props.FloatProperty(name="Garment clearance (% height)",min=0,max=3,default=.6)
    thickness: bpy.props.FloatProperty(name="Garment thickness (% height)",min=0,max=2,default=.3)
    clean_body_proxy: bpy.props.BoolProperty(name="Clean covered body texture",default=True,description="Replace texture only under extracted hair and clothes with an approximate neutral or face-sampled material")
    cloth_physics: bpy.props.BoolProperty(name="Optional native cloth simulation",default=False)
    body_template: bpy.props.PointerProperty(name="Body template",type=bpy.types.Object,poll=lambda self,obj: obj.type=="MESH")
    align_template: bpy.props.BoolProperty(name="Match height and center",default=True,description="Uniformly scale and align template to reconstructed body; disable for manually aligned templates")
    max_clearance_adjustment: bpy.props.FloatProperty(name="Max correction (% height)",min=0,max=10,default=3)
    production_tools: bpy.props.BoolProperty(name="Production tools",default=False)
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
        engine, python = path(s.engine), path(s.python)
        if not (s.engine and s.python and python.is_file() and (engine/"run.py").is_file()):
            try:
                engine, python, detected_pose = workflow.find_engine()
                s.engine, s.python = str(engine), str(python)
                if detected_pose:
                    s.pose_python = str(detected_pose)
            except FileNotFoundError as exc:
                s.status = str(exc)
                self.report({"ERROR"}, str(exc))
                return {"CANCELLED"}
        forward, up = (s.forward,s.up)
        if forward[-1] == up[-1]:
            self.report({"ERROR"}, "Forward and up must be different axes")
            return {"CANCELLED"}
        pose_python=path(s.pose_python)
        if not (s.pose_python and pose_python.is_file()):
            candidate=engine.parent / ".pose-venv/bin/python"
            if candidate.is_file():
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
        if s.layered and s.layer_source=="MASK" and s.input_mode=="SHEET":
            self.report({"ERROR"},"Manual mask separation requires a single character image")
            return {"CANCELLED"}
        self._scene=context.scene
        resolution, texres = QUALITY[s.quality] if self.automatic else (s.resolution,s.texture_resolution)
        self._config = dict(image=image,python=python,engine=engine,pose_python=pose_python,
                            manual=manual,resolution=resolution,baked=s.texture,texres=texres,face_detail=s.face_detail,
                            forward=forward,up=up,rotation=tuple(s.rotation),facing=s.facing,
                            ground=s.ground,height=s.height,smoothing=s.smoothing,
                            auto_rig=s.creation_rig if self.automatic else s.auto_rig, automatic=self.automatic,
                            has_pose=bool(s.pose_python and pose_python.is_file()), sheet=s.input_mode=="SHEET")
        self._config.update(layered=s.layered,layer_source=s.layer_source,layer_mask=path(s.layer_mask) if s.layer_mask else None,regions=layer_tools.settings_regions(s),production_python=path(s.production_python) if s.production_python else None,
                            schp_model=path(s.schp_model) if s.schp_model else None,
                            clearance=s.clearance/100,thickness=s.thickness/100,cloth=s.cloth_physics,clean_proxy=s.clean_body_proxy,auto_texture=s.auto_texture_items)
        s.last_fbx=""
        s.batch_files=""
        s.batch_done=0
        s.batch_total=4 if self._config["sheet"] else 1
        s.result_warning=""
        s.job_state="RUNNING"
        s.started_at=time.monotonic()
        s.stage=1
        s.pose_state="PENDING"
        self._landmarks=[]
        s.busy=True
        try:
            self._temp=tempfile.TemporaryDirectory(prefix="image2human_")
            self._root=Path(self._temp.name)
            self._log=open(self._root/"engine.log","w+")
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
        self._layer_warning=""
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
        self._process=subprocess.Popen(args,cwd=str(cwd),stdout=self._log,stderr=subprocess.STDOUT)

    def start_reconstruction(self):
        self._scene.image2fbx.stage=2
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
        if event.type=="ESC":
            self.cancel(context); return {"CANCELLED"}
        if event.type=="TIMER":
            for area in context.screen.areas if context.screen else []:
                if area.type=="VIEW_3D": area.tag_redraw()
        if event.type!="TIMER" or self._process.poll() is None:
            return {"PASS_THROUGH"}
        try:
            if context.scene != self._scene:
                raise RuntimeError("Return to the original scene and restart")
            if self._stage=="split":
                files=[self._root/"tiles"/("character_"+label+".png") for label in "ABCD"]
                if self._process.returncode or not all(f.is_file() for f in files):
                    self._log.seek(0)
                    raise RuntimeError(self._log.read()[-1000:] or "Could not split character sheet")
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
                    self._log.seek(0)
                    raise RuntimeError("No reliable full-body pose. Use a clear front-facing human or manual confirmation. "+self._log.read()[-400:])
                else:
                    self._scene.image2fbx.pose_state="FALLBACK"
                    self.report({"WARNING"},"Pose detection unavailable; using manual human confirmation")
                self.start_reconstruction()
                return {"RUNNING_MODAL"}
            c=self._config; mesh=self._output/"0"/"mesh.obj"
            if self._stage=="reconstruction":
                if self._process.returncode or not mesh.is_file():
                    self._log.seek(0); raise RuntimeError(self._log.read()[-1000:] or "No mesh generated")
                if c.get("layered") and c["layer_source"] in {"AUTO","SCHP"}:
                    prepared=mesh.parent/"input.png"
                    py=c["production_python"]; model=c["schp_model"]
                    if py and py.is_file() and model and model.is_file() and prepared.is_file():
                        try:
                            self.start("Parsing hair and clothing on CPU",[str(py),str(Path(__file__).with_name("production_worker.py")),
                                       "parse",str(prepared),str(self._output/"layers.npy"),str(model)],self._output)
                            self._stage="layers"
                            return {"RUNNING_MODAL"}
                        except OSError as exc:
                            self._layer_warning="SCHP worker could not start: "+str(exc)
                    else:
                        self._layer_warning="SCHP unavailable: configure Production Python, local model and prepared reference"
            elif self._stage=="layers" and (self._process.returncode or not (self._output/"layers.npy").is_file()):
                self._layer_warning="SCHP parsing failed"
            if not mesh.is_file(): raise RuntimeError("No mesh generated")
            if context.mode!="OBJECT":
                raise RuntimeError("Switch to Object Mode before generating")
            self._scene.image2fbx.stage=3
            self._scene.image2fbx.status="Importing mesh and preparing character"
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
            mode=c["facing"]
            if mode=="AUTO" and any(abs(v)>1e-6 for v in c["rotation"]):
                mode="KEEP"
            facing=human.correct_facing(context,objects,mode)
            for obj in objects: obj["image2human_facing"]=facing
            human.refine(objects,c["smoothing"])
            warnings=[]
            if mode=="AUTO" and facing.startswith("Unverified"):
                warnings.append("Facing not verified; inspect front view or Flip Facing")
            if c["baked"] and not texture_ok: warnings.append("Baked texture/UV unavailable")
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
            if c["baked"] and texture_ok and c["face_detail"]>0 and len(objects)==1:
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
            if c.get("layered"):
                if len(objects)!=1 or any(abs(v)>1e-6 for v in c["rotation"]):
                    warnings.append("Layered surfaces skipped: NOT SEPARATED — requires one upright front-facing mesh")
                else:
                    try:
                        mask=None
                        mode=c["layer_source"]
                        parser_error=self._layer_warning
                        if mode=="MASK":
                            if not c["layer_mask"]: raise ValueError("Choose a label mask")
                            mask=layer_tools.read_mask(c["layer_mask"])
                        elif mode in {"AUTO","SCHP"} and not parser_error:
                            try:
                                mask=layer_tools.read_mask(self._output/"layers.npy")
                            except Exception as exc:
                                parser_error="SCHP mask unavailable: "+str(exc)
                        objects, notes=layer_tools.separate(context,objects[0],mode,mask,c["regions"],
                            c["clearance"],c["thickness"],c["cloth"],arm if rigged else None,c["clean_proxy"],parser_error,c["auto_texture"])
                        warnings.extend(notes)
                        if not any(o.get("image2human_layer")=="Hair" for o in objects):
                            warnings.append("No hair region detected")
                        if not any(o.get("image2human_layer")=="Clothing" for o in objects):
                            warnings.append("No clothing region detected")
                    except Exception as exc:
                        warnings.append("Layered surfaces skipped: NOT SEPARATED — "+str(exc))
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
                        obj.name=f"Character {'ABCD'[self._index]}"+(" "+obj.get("image2human_item",obj["image2human_layer"]) if obj.get("image2human_layer") else (f" Part {n+1}" if len(objects)>1 else ""))
                        if obj.parent and obj.parent.type=="ARMATURE":
                            obj.parent.name=f"Character {'ABCD'[self._index]} Rig"
                dest=workflow.output_path(target)
                human.select_only(context,objects)
                result=bpy.ops.image2fbx.export(filepath=str(dest))
                if result != {"FINISHED"} or not dest.is_file() or dest.stat().st_size == 0:
                    raise RuntimeError("Character imported, but automatic FBX export failed. Use Advanced to export manually.")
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
            human.orient(context,layers.expand_selection(context,objects),tuple(s.rotation),s.ground,s.height)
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
            if not objects: raise ValueError("Select exactly one character")
            objects=layers.expand_selection(context,objects)
            bodies=[o for o in objects if o.get("image2human_layer")=="Body proxy"]
            if len(objects)!=1 and (len(bodies)!=1 or len({o.get("image2human_group") for o in objects})!=1):
                raise ValueError("Select exactly one mesh or layered character")
            obj=bodies[0] if bodies else objects[0]
            if any(o.parent or any(m.type=="ARMATURE" for m in o.modifiers) for o in objects):
                raise ValueError("Character is already parented or rigged")
            if not obj.get("image2human") and not context.scene.image2fbx.manual:
                raise ValueError("Confirm this is a human before rigging an external mesh")
            landmarks=json.loads(obj.get("pose_json","[]"))
            arm=human.rig(context,obj,landmarks)
            if len(objects)>1:
                layers.bind_parts(context,obj,objects,arm)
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
            if "CTRL_root" in arm.data.bones:
                human.controls.refresh(context,arm)
            for mesh in meshes:
                if mesh.get("image2human_layer")=="Hair" and "hair_secondary" in arm.data.bones:
                    layers.hair_weights(mesh,arm)
                else:
                    human.skin_weights(mesh,arm)
            human.select_only(context,meshes+[arm])
            self.report({"INFO"},"Weights recalculated. Inspect deformation in Pose Mode.")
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
        meshes=layers.expand_selection(context,meshes)
        disabled=[]
        hidden=[]
        try:
            # The item inspector can hide layers for visual inspection;
            # temporarily reveal them so group exports remain complete.
            for obj in meshes:
                if obj.hide_get():
                    hidden.append(obj)
                    obj.hide_set(False)
            # FBX transports the rest garment plus skin weights and thickness,
            # not Blender's live cloth cache. Keep simulations in native BLEND.
            for obj in meshes:
                for mod in obj.modifiers:
                    if mod.type in {"CLOTH","COLLISION"}:
                        disabled.append((mod,mod.show_viewport,mod.show_render))
                        mod.show_viewport=False
                        mod.show_render=False
            export_objects=set(meshes)
            for obj in meshes:
                export_objects.update(m.object for m in obj.modifiers if m.type=="ARMATURE" and m.object)
                if obj.parent and obj.parent.type=="ARMATURE": export_objects.add(obj.parent)
            human.select_only(context,list(export_objects))
            bpy.ops.export_scene.fbx(filepath=bpy.path.ensure_ext(self.filepath,".fbx"),use_selection=True,
                                     object_types={"MESH","ARMATURE"},axis_forward="-Z",axis_up="Y",
                                     path_mode="COPY",embed_textures=True,add_leaf_bones=False,bake_anim=False,use_armature_deform_only=True)
        except Exception as exc:
            self.report({"ERROR"},str(exc));return {"CANCELLED"}
        finally:
            for mod,viewport,render in disabled:
                mod.show_viewport=viewport
                mod.show_render=render
            human.select_only(context,selection)
            context.view_layer.objects.active=active
            for obj in hidden:
                obj.hide_set(True)
        return {"FINISHED"}

class OpenOutput(bpy.types.Operator):
    bl_idname="image2fbx.open_output"
    bl_label="Open FBX folder"
    def execute(self,context):
        last=context.scene.image2fbx.last_fbx
        folder=Path(last).parent if last else Path.home()/"Documents/Image2Human FBX"
        if not folder.is_dir():
            self.report({"ERROR"},"No output folder yet; generate a character first")
            return {"CANCELLED"}
        bpy.ops.wm.path_open(filepath=str(folder))
        return {"FINISHED"}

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
        header.label(text="v0.8.5")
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
        choose=source.row()
        choose.enabled=not s.busy
        choose.scale_y=1.3
        choose.operator("image2fbx.select_source", text="Change Image" if has_image else "Add Image", icon="FILE_FOLDER")
        quality=layout.box()
        quality.label(text="Creation settings",icon="PREFERENCES")
        col=quality.column()
        col.enabled=not s.busy
        col.prop(s,"quality",expand=True)
        res,tex=QUALITY[s.quality]
        col.label(text=f"Mesh {res} / Texture {tex}" if s.texture else f"Mesh {res} / Vertex colors")
        col.prop(s,"texture")
        if s.texture:
            col.prop(s,"face_detail",slider=True)
        col.prop(s,"preview_material")
        col.prop(s,"creation_rig")
        col.prop(s,"ground")
        col.prop(s,"facing")
        col.prop(s,"smoothing",slider=True)
        col.prop(s,"layered")
        if s.layered:
            layer_tools.draw_options(col,s,wrap_label,width)
        if s.quality=="DETAIL":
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
            status.label(text="Esc to cancel",icon="X")
        elif s.job_state in {"DONE","WARNING"}:
            status.label(text=f"{s.batch_done}/{s.batch_total} exported" if s.batch_total>1 else ("Export complete" if s.last_fbx else "Character created"),icon="CHECKMARK")
            if s.result_warning:
                wrap_label(status,s.result_warning,width,icon="ERROR")
        elif s.job_state in {"ERROR","CANCELLED"}:
            wrap_label(status,s.status,width,icon="ERROR" if s.job_state=="ERROR" else "CANCEL")
        elif s.status:
            wrap_label(status,s.status,width,icon="INFO")
        else:
            status.label(text="Ready • Local CPU",icon="CHECKMARK")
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
        tools.operator("image2fbx.export",text="Export Selected FBX",icon="EXPORT")
        layer_tools.draw_items(layout,context,s,wrap_label,width)
        item_refine.draw(layout,context,s,wrap_label,width)
        layout.prop(s,"production_tools",toggle=True)
        if s.production_tools:
            extra=layout.box()
            extra.enabled=not s.busy
            extra.prop(s,"production_python")
            extra.prop(s,"rembg_models")
            extra.operator("image2fbx.remove_background")
            extra.operator("image2fbx.mesh_quality")
            extra.operator("image2fbx.production_uv")
            extra.separator()
            extra.label(text="Template body & garment fit")
            extra.prop(s,"body_template")
            extra.prop(s,"align_template")
            extra.operator("image2fbx.fit_template_body")
            extra.operator("image2fbx.restore_body_proxy")
            extra.prop(s,"clearance")
            extra.prop(s,"max_clearance_adjustment")
            extra.operator("image2fbx.inspect_clearance")
            extra.operator("image2fbx.correct_clearance")
            integrations.draw(layout,s.busy)
        layout.prop(s,"advanced",toggle=True,icon="TRIA_DOWN" if s.advanced else "TRIA_RIGHT")
        if s.advanced:
            col=layout.box().column()
            col.enabled=not s.busy
            col.label(text="Engine paths",icon="CONSOLE")
            for name in ("image","python","engine","pose_python","manual"):
                col.prop(s,name)
            col.label(text="Orientation & scale")
            for name in ("forward","up","rotation","height"):
                col.prop(s,name)
            col.label(text="Custom generation")
            for name in ("resolution","texture_resolution","auto_rig"):
                col.prop(s,name)
            if s.input_mode=="SINGLE": col.operator("image2fbx.generate",text="Generate Custom Mesh").automatic=False

classes=(Settings,TexturedPreview,SelectSource,Generate,FlipFacing,Orient,Rig,EditAlignment,RebindWeights,PoseControls,SaveRiggedBlend,Export,OpenOutput,Panel)+production_tools.classes+template_fit.classes+layer_tools.classes+item_refine.classes+auto_items.classes
def register():
    global _previews
    _previews=bpy.utils.previews.new()
    for cls in classes: bpy.utils.register_class(cls)
    bpy.types.Scene.image2fbx=bpy.props.PointerProperty(type=Settings)
def unregister():
    global _previews, _preview_path
    if _previews is not None:
        bpy.utils.previews.remove(_previews)
        _previews=None
        _preview_path=None
    del bpy.types.Scene.image2fbx
    for cls in reversed(classes): bpy.utils.unregister_class(cls)
