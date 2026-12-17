"""Blender registration and draw contract smoke (does not require a display)."""
import ast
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
                return SimpleNamespace()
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
    assert settings.quality=="BALANCED" and settings.creation_rig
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
    settings.image="/tmp/character.webp"
    addon.Panel.draw(panel,context)
finally:
    addon.unregister()
print("STUDIO PANEL CONTRACT PASSED")
