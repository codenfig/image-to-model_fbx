"""Write characters to FBX, GLB and STL with engine bone names, moves and LODs."""
from contextlib import contextmanager
from pathlib import Path

import bpy
from mathutils import Matrix

from . import animate, mesh_clean


def _names(body, limb):
    table = dict(body)
    for side, word in (("L", 0), ("R", 1)):
        table.update({f"{bone}.{side}": name[word] for bone, name in limb.items()})
    return table


def _pair(pattern):
    return pattern.format("Left"), pattern.format("Right")


def _suffix(name):
    return name + "_l", name + "_r"


BONE_NAMES = {
    "BLENDER": {},
    "UNITY": _names({"CTRL_root": "Root", "hips": "Hips", "spine": "Spine", "chest": "Chest", "neck": "Neck", "head": "Head"},
                    {"clavicle": _pair("{}Shoulder"), "upper_arm": _pair("{}UpperArm"),
                     "forearm": _pair("{}LowerArm"), "hand": _pair("{}Hand"), "thigh": _pair("{}UpperLeg"),
                     "shin": _pair("{}LowerLeg"), "foot": _pair("{}Foot"), "toe": _pair("{}Toes")}),
    "UNREAL": _names({"CTRL_root": "root", "hips": "pelvis", "spine": "spine_01", "chest": "spine_02", "neck": "neck_01", "head": "head"},
                     {"clavicle": _suffix("clavicle"), "upper_arm": _suffix("upperarm"),
                      "forearm": _suffix("lowerarm"), "hand": _suffix("hand"), "thigh": _suffix("thigh"),
                      "shin": _suffix("calf"), "foot": _suffix("foot"), "toe": _suffix("ball")}),
    "MIXAMO": _names({"CTRL_root": "Root", "hips": "mixamorig:Hips", "spine": "mixamorig:Spine", "chest": "mixamorig:Spine1",
                      "neck": "mixamorig:Neck", "head": "mixamorig:Head"},
                     {"clavicle": _pair("mixamorig:{}Shoulder"), "upper_arm": _pair("mixamorig:{}Arm"),
                      "forearm": _pair("mixamorig:{}ForeArm"), "hand": _pair("mixamorig:{}Hand"),
                      "thigh": _pair("mixamorig:{}UpLeg"), "shin": _pair("mixamorig:{}Leg"),
                      "foot": _pair("mixamorig:{}Foot"), "toe": _pair("mixamorig:{}ToeBase")}),
}


def rigs_of(meshes):
    rigs = []
    for obj in meshes:
        for arm in [m.object for m in obj.modifiers if m.type == "ARMATURE"] + [obj.parent]:
            if arm and arm.type == "ARMATURE" and arm not in rigs:
                rigs.append(arm)
    return rigs


@contextmanager
def _bone_names(rigs, preset):
    """Rename for the export only. Blender carries weights, constraints and keys along."""
    table = BONE_NAMES[preset]
    done = []
    try:
        for arm in rigs:
            for old, new in table.items():
                bone = arm.data.bones.get(old)
                if bone and new != old and new not in arm.data.bones:
                    bone.name = new
                    done.append((arm, old, new))
        yield
    finally:
        for arm, old, new in reversed(done):
            arm.data.bones[new].name = old


@contextmanager
def _moves(context, rigs, wanted):
    """Expose this add-on's muted tracks to the exporter, or hide all motion."""
    scene = context.scene
    saved = scene.frame_start, scene.frame_end, scene.frame_current
    state = []
    for arm in rigs:
        data = arm.animation_data
        ours = animate.tracks(arm)
        state.append((arm, data.action if data else None, getattr(data, "action_slot", None) if data else None,
                      [(t, t.mute) for t in data.nla_tracks] if data else [],
                      {b.name: b.matrix_basis.copy() for b in arm.pose.bones},
                      arm.data.pose_position))
        if data and ours:
            data.action = None
            animate.reset_pose(arm)
            for track in data.nla_tracks:
                track.mute = not (wanted and track in ours)
    if wanted:
        ends = [int(s.action["image2human_end"]) for arm in rigs for t in animate.tracks(arm) for s in t.strips]
        if ends:
            scene.frame_start, scene.frame_end = 1, max(ends)
    try:
        yield
    finally:
        for arm, action, slot, muted, pose, _ in state:
            for track, mute in muted:
                track.mute = mute
            for name, matrix in pose.items():
                arm.pose.bones[name].matrix_basis = matrix
            if action:
                arm.animation_data.action = action
                if slot:
                    arm.animation_data.action_slot = slot
        scene.frame_start, scene.frame_end = saved[:2]
        scene.frame_set(saved[2])


@contextmanager
def _lods(meshes, wanted):
    copies, renamed = [], []
    try:
        if wanted:
            for obj in meshes:
                copies.extend(mesh_clean.make_lods(obj))
                renamed.append((obj, obj.name))
                obj.name += "_LOD0"
        yield copies
    finally:
        for copy in copies:
            data = copy.data
            bpy.data.objects.remove(copy, do_unlink=True)
            if data.users == 0:
                bpy.data.meshes.remove(data)
        for obj, name in renamed:
            obj.name = name


@contextmanager
def _selection(context, objects):
    before, active = list(context.selected_objects), context.view_layer.objects.active
    for obj in before:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    context.view_layer.objects.active = objects[0]
    try:
        yield
    finally:
        for obj in list(context.selected_objects):
            obj.select_set(False)
        for obj in before:
            obj.select_set(True)
        context.view_layer.objects.active = active


def _written(path, result):
    path = Path(path)
    if result != {"FINISHED"} or not path.is_file() or not path.stat().st_size:
        raise RuntimeError(f"Blender did not write {path.name}")
    return path


def character(context, meshes, path, *, bones="BLENDER", with_moves=True, lods=False):
    """One FBX or GLB, chosen by the file's extension, with textures inside."""
    path = Path(path)
    if path.suffix.lower() not in {".fbx", ".glb"}:
        raise ValueError("Characters export as .fbx or .glb")
    rigs = rigs_of(meshes)
    animated = with_moves and any(animate.tracks(arm) for arm in rigs)
    with _lods(meshes, lods) as copies, _bone_names(rigs, bones), _moves(context, rigs, animated), \
            _selection(context, list(meshes) + copies + rigs):
        if path.suffix.lower() == ".fbx":
            result = bpy.ops.export_scene.fbx(
                filepath=str(path), use_selection=True, object_types={"MESH", "ARMATURE"},
                axis_forward="-Z", axis_up="Y", path_mode="COPY", embed_textures=True, add_leaf_bones=False,
                use_armature_deform_only=True, mesh_smooth_type="FACE",
                # Unity otherwise shows a scale of 100 on the imported character.
                apply_scale_options="FBX_SCALE_ALL" if bones == "UNITY" else "FBX_SCALE_NONE",
                bake_anim=animated, bake_anim_use_all_bones=True, bake_anim_use_nla_strips=True,
                bake_anim_use_all_actions=False, bake_anim_force_startend_keying=True,
                bake_anim_simplify_factor=0)
        else:
            result = bpy.ops.export_scene.gltf(
                filepath=str(path), export_format="GLB", use_selection=True, export_yup=True,
                export_def_bones=True, export_animations=animated, export_animation_mode="NLA_TRACKS",
                export_influence_nb=4)
    return _written(path, result)


def stl(context, meshes, path, height_mm=150.):
    """The posed surface, sized in millimetres and standing on zero, for a slicer."""
    depsgraph = context.evaluated_depsgraph_get()
    copies = []
    try:
        for obj in meshes:
            data = bpy.data.meshes.new_from_object(obj.evaluated_get(depsgraph), depsgraph=depsgraph)
            data.transform(obj.matrix_world)
            if obj.matrix_world.determinant() < 0:
                data.flip_normals()
            copy = bpy.data.objects.new("print", data)
            context.scene.collection.objects.link(copy)
            copies.append(copy)
        corners = [v.co for c in copies for v in c.data.vertices]
        low = [min(p[i] for p in corners) for i in range(3)]
        high = [max(p[i] for p in corners) for i in range(3)]
        if high[2] - low[2] <= 0:
            raise ValueError("The character has no height")
        middle = Matrix.Translation((-(low[0] + high[0]) / 2, -(low[1] + high[1]) / 2, -low[2]))
        for copy in copies:
            copy.data.transform(Matrix.Scale(height_mm / (high[2] - low[2]), 4) @ middle)
        with _selection(context, copies):
            result = bpy.ops.wm.stl_export(filepath=str(path), export_selected_objects=True,
                                           global_scale=1, use_scene_unit=False)
        return _written(path, result)
    finally:
        for copy in copies:
            data = copy.data
            bpy.data.objects.remove(copy, do_unlink=True)
            bpy.data.meshes.remove(data)
