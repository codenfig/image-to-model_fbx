"""Blender registration and draw contract smoke (does not require a display)."""
import tempfile
import sys
from pathlib import Path
from types import SimpleNamespace
import bpy

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"addon"))
import image_to_model_fbx as addon

class Layout:
    def __init__(self):
        self.calls=[]
    def __getattr__(self,name):
        def call(*args,**kwargs):
            if name=="operator":
                assert args[0].startswith("image2fbx.")
                op=SimpleNamespace()
                self.calls.append((args[0],kwargs.get("text"),op))
                return op
            if name=="prop":
                assert hasattr(args[0],args[1]), args
            if "icon" in kwargs:
                assert kwargs["icon"] in icons, kwargs["icon"]
            return self
        return call

icons={item.identifier for item in bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items}
addon.register()
try:
    settings=bpy.context.scene.image2fbx
    assert not settings.auto_texture_items
    assert settings.quality=="BALANCED" and settings.creation_rig and settings.smoothing==3
    assert settings.preview_material and settings.facing=="AUTO" and abs(settings.face_detail-.8)<1e-6
    space=SimpleNamespace(shading=SimpleNamespace(type="SOLID"),overlay=SimpleNamespace(show_bones=True))
    area=SimpleNamespace(type="VIEW_3D",spaces=SimpleNamespace(active=space),tag_redraw=lambda:None)
    preview_ctx=SimpleNamespace(screen=SimpleNamespace(areas=[area]))
    addon.show_textured(preview_ctx,clean=True)
    assert space.shading.type=="MATERIAL" and not space.overlay.show_bones
    addon.show_skeleton(preview_ctx)
    assert space.overlay.show_bones
    assert addon.QUALITY["BALANCED"]==(128,"1024")
    panel=SimpleNamespace(layout=Layout())
    context=SimpleNamespace(scene=bpy.context.scene, region=SimpleNamespace(width=320), mode="OBJECT")
    for state in ("IDLE","RUNNING","DONE","WARNING","ERROR","CANCELLED"):
        settings.job_state=state
        settings.busy=state=="RUNNING"
        settings.status="Testing status"
        settings.stage=2
        settings.result_warning="Pose not verified"
        settings.advanced=True
        addon.Panel.draw(panel,context)
    settings.busy=False
    settings.layered=True
    settings.production_tools=True
    addon.Panel.draw(panel,context)
    settings.refine_items=True
    panel.layout.calls.clear()
    addon.Panel.draw(panel,context)
    assert any(name=="image2fbx.apply_marked_items" for name,_,_ in panel.layout.calls)
    context.mode="EDIT_MESH"
    context.edit_object=bpy.context.object
    panel.layout.calls.clear()
    addon.Panel.draw(panel,context)
    assert any(name=="image2fbx.grow_texture_selection" for name,_,_ in panel.layout.calls)
    assert any(name=="image2fbx.mark_item_faces" for name,_,_ in panel.layout.calls)
    context.edit_object["image2human_layer"]="Clothing"
    panel.layout.calls.clear()
    addon.Panel.draw(panel,context)
    assert any(name=="image2fbx.suggest_contrast" for name,_,_ in panel.layout.calls)
    del context.edit_object["image2human_layer"]
    context.mode="OBJECT"
    settings.refine_items=False
    settings.layered=False
    settings.production_tools=False
    settings.advanced=False
    settings.image=""
    panel.layout.calls.clear()
    addon.Panel.draw(panel,context)
    assert any(name=="image2fbx.select_source" and label=="Add Image" for name,label,op in panel.layout.calls)
    assert not any(name=="image2fbx.generate" for name,label,op in panel.layout.calls)
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/"reference.png"
        image=bpy.data.images.new("test reference",width=4,height=4)
        image.filepath_raw=str(path);image.file_format="PNG";image.save()
        before=set(bpy.context.scene.objects)
        assert bpy.ops.image2fbx.select_source(filepath=str(path))=={"FINISHED"}
        assert settings.image==str(path) and not settings.busy
        assert settings.job_state=="IDLE" and settings.stage==0 and not settings.last_fbx
        assert before==set(bpy.context.scene.objects)
        assert addon._preview_path==str(path)
        panel.layout.calls.clear()
        addon.Panel.draw(panel,context)
        assert any(name=="image2fbx.select_source" and label=="Change Image" for name,label,op in panel.layout.calls)
        gen=[op for name,label,op in panel.layout.calls if name=="image2fbx.generate" and label=="GENERATE Model"]
        assert len(gen)==1 and gen[0].automatic and gen[0].reuse_source
finally:
    addon.unregister()
print("STUDIO PANEL CONTRACT PASSED")
