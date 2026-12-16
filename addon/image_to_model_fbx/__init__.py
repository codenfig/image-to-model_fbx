bl_info = {"name": "Image to Model FBX", "author": "codenfig", "version": (0, 1, 0), "blender": (4, 2, 0), "location": "View3D > Sidebar > Image2FBX", "category": "Import-Export"}

import bpy
import subprocess
import tempfile
from pathlib import Path

class Settings(bpy.types.PropertyGroup):
    image: bpy.props.StringProperty(name="Image", subtype="FILE_PATH")
    python: bpy.props.StringProperty(name="Engine Python", subtype="FILE_PATH")
    engine: bpy.props.StringProperty(name="TripoSR directory", subtype="DIR_PATH")
    resolution: bpy.props.IntProperty(name="Mesh resolution", default=128, min=64, max=256)
    texture: bpy.props.BoolProperty(name="Bake texture", default=True)

class Generate(bpy.types.Operator):
    bl_idname = "image2fbx.generate"
    bl_label = "Generate 3D Mesh"
    _process = None
    _timer = None

    def execute(self, context):
        s = context.scene.image2fbx
        image, python, engine = [Path(bpy.path.abspath(p)).expanduser() for p in (s.image, s.python, s.engine)]
        if not all((s.image, s.python, s.engine)) or not image.is_file() or not python.is_file() or not (engine / "run.py").is_file():
            self.report({"ERROR"}, "Select an image, engine Python and TripoSR directory")
            return {"CANCELLED"}
        self._temp = tempfile.TemporaryDirectory(prefix="image2fbx_")
        self._output = Path(self._temp.name)
        self._texture = s.texture
        args = [str(python), str(engine / "run.py"), str(image), "--device", "cpu", "--output-dir", str(self._output), "--mc-resolution", str(s.resolution), "--model-save-format", "obj"]
        if s.texture:
            args += ["--bake-texture", "--texture-resolution", "1024"]
        try:
            self._log = open(self._output / "engine.log", "w+")
            self._process = subprocess.Popen(args, cwd=str(engine), stdout=self._log, stderr=subprocess.STDOUT)
        except OSError as exc:
            self.cleanup(context)
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        self._timer = context.window_manager.event_timer_add(0.5, window=context.window)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def cleanup(self, context):
        if self._timer:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        if getattr(self, "_log", None):
            self._log.close()
        if getattr(self, "_temp", None):
            self._temp.cleanup()

    def modal(self, context, event):
        if event.type == "ESC":
            self._process.kill()
            self._process.wait()
            self.cleanup(context)
            return {"CANCELLED"}
        if event.type != "TIMER" or self._process.poll() is None:
            return {"PASS_THROUGH"}
        try:
            mesh = self._output / "0" / "mesh.obj"
            if self._process.returncode or not mesh.is_file():
                self._log.seek(0)
                raise RuntimeError(self._log.read()[-1200:] or "No mesh produced")
            before = set(bpy.data.objects)
            bpy.ops.wm.obj_import(filepath=str(mesh))
            objects = [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
            if not objects:
                raise RuntimeError("No mesh imported")
            texture = mesh.parent / "texture.png"
            if self._texture and texture.is_file():
                img = bpy.data.images.load(str(texture), check_existing=False)
                img.pack()
                mat = bpy.data.materials.new("Generated texture")
                mat.use_nodes = True
                nodes = mat.node_tree.nodes
                tex = nodes.new("ShaderNodeTexImage")
                tex.image = img
                mat.node_tree.links.new(tex.outputs["Color"], nodes.get("Principled BSDF").inputs["Base Color"])
                for obj in objects:
                    obj.data.materials.clear()
                    obj.data.materials.append(mat)
            else:
                for obj in objects:
                    colors = obj.data.color_attributes
                    if colors:
                        mat = bpy.data.materials.new("Generated vertex colors")
                        mat.use_nodes = True
                        node = mat.node_tree.nodes.new("ShaderNodeVertexColor")
                        node.layer_name = colors[0].name
                        mat.node_tree.links.new(node.outputs["Color"], mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"])
                        obj.data.materials.clear()
                        obj.data.materials.append(mat)
            self.report({"INFO"}, "Mesh generated; inspect geometry before rigging")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        finally:
            self.cleanup(context)

class Export(bpy.types.Operator):
    bl_idname = "image2fbx.export"
    bl_label = "Export Selected FBX"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")
    def invoke(self, context, event):
        self.filepath = "character.fbx"
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}
    def execute(self, context):
        if not any(o.type == "MESH" for o in context.selected_objects):
            self.report({"ERROR"}, "Select a mesh and its armature if present")
            return {"CANCELLED"}
        try:
            bpy.ops.export_scene.fbx(filepath=bpy.path.ensure_ext(self.filepath, ".fbx"), use_selection=True, path_mode="COPY", embed_textures=True, add_leaf_bones=False)
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}
        return {"FINISHED"}

class Panel(bpy.types.Panel):
    bl_label = "Image to Model FBX"
    bl_idname = "VIEW3D_PT_image2fbx"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Image2FBX"
    def draw(self, context):
        s = context.scene.image2fbx
        for name in ("image", "python", "engine", "resolution", "texture"):
            self.layout.prop(s, name)
        self.layout.operator("image2fbx.generate")
        self.layout.label(text="Esc cancels generation")
        self.layout.operator("image2fbx.export")

classes = (Settings, Generate, Export, Panel)
def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.image2fbx = bpy.props.PointerProperty(type=Settings)
def unregister():
    del bpy.types.Scene.image2fbx
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
