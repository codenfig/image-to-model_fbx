"""Explicit, optional adapters. No installation, network access or operator calls on import."""
import platform
import bpy

# IDs verified in the upstream sources; each tool retains its own UI, context
# requirements and undo behavior. These are not interchangeable rig pipelines.
TOOLS = (
    ("MPFB2", "mpfb.create_human", "Create template human", False),
    ("GBH Tool", "gbh.hair_to_armature", "Rig selected GBH hair", False),
    ("QRemeshify", "qremeshify.remesh", "Quad remesh (changes topology/UVs)", True),
    ("Mesh Data Transfer", "object.transfer_mesh_data", "Transfer configured mesh data", True),
    ("Rigger", "rigger.fit_markers", "Fit Rigger markers", False),
    ("Rigger", "rigger.quick_rig", "Quick rig configured skeleton", False),
    ("Rig Bridge", "rig_bridge.detect", "Detect selected skeleton", False),
    ("Rig Bridge", "rig_bridge.auto_rig", "Build modular control rig", False),
    ("VRM Add-on", "export_scene.vrm", "Export VRM (validate avatar first)", False),
)

def intel_mac():
    return platform.system() == "Darwin" and platform.machine().lower() in {"x86_64", "amd64"}

def operator_status(identifier, excludes_intel=False):
    if excludes_intel and intel_mac():
        return "Not supported by upstream Intel Mac manifest", None
    namespace, method = identifier.split(".")
    try:
        op = getattr(getattr(bpy.ops, namespace), method)
        op.get_rna_type()  # getattr alone returns a proxy for nonexistent operators
        return ("Ready" if op.poll() else "Select/configure required objects"), op
    except (AttributeError, RuntimeError, KeyError):
        return "Install and enable upstream add-on", None

def draw(layout, busy):
    box = layout.box()
    box.label(text="Optional production tools")
    box.enabled = not busy
    box.label(text="Use on a saved copy; each tool has its own setup.")
    for name, identifier, label, excludes in TOOLS:
        status, op = operator_status(identifier, excludes)
        row = box.row()
        row.label(text=name)
        row.operator_context="INVOKE_DEFAULT"
        if op is not None:
            row.operator(identifier, text=label)
        else:
            row.label(text=status)
