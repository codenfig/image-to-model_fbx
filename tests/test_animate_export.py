"""Arm tracing, moves, engine bone names, LODs, GLB and STL on a smooth A-pose character."""
import struct
import tempfile
from pathlib import Path

from helpers import addon, bpy, empty_scene
import humanoid
import numpy as np
from image_to_model_fbx import animate, exporter, human, mesh_clean

addon.register()
empty_scene()
context = bpy.context
obj = humanoid.build("A")
arm = human.rig(context, obj, [])

# The 0.7 fitter put an A-pose's wrists inside the thighs.
assert "traced arms" in arm["image2human_fit"], arm["image2human_fit"]
for name, expected in {"upper_arm.L": (.13, 1.38), "forearm.L": (.33, 1.16), "hand.L": (.50, .96)}.items():
    head = arm.data.bones[name].head_local
    assert np.hypot(head.x - expected[0], head.z - expected[1]) < .07, (name, head[:])
names = {g.index: g.name for g in obj.vertex_groups}
for v in obj.data.vertices:
    assert len(v.groups) <= 4 and abs(sum(g.weight for g in v.groups) - 1) < 1e-4
    if v.co.z < .75:
        assert not any(names[g.group].startswith(("hand", "forearm")) and g.weight > .05 for g in v.groups)

assert len(animate.presets()) == 30
for info in animate.presets():
    assert (animate.CLIPS / f"{info['id']}.npz").is_file()

rest = {b.name: b.matrix_local.copy() for b in arm.data.bones}
for move in ("walk", "run_b", "jump", "sit_b"):
    report = animate.add(context, arm, [obj], move)
    assert report["penetration"] < .005, (move, report)
    if report["loop"]:
        assert report["loop_gap"] < .05 and report["travel"] < .01, (move, report)
assert animate.moves(arm) == ["walk", "run_b", "jump", "sit_b"]
animate.add(context, arm, [obj], "walk")  # replaces, never duplicates
assert sorted(animate.moves(arm)) == ["jump", "run_b", "sit_b", "walk"]


def posed(bone):
    context.view_layer.update()
    return np.array(arm.pose.bones[bone].tail)


# The left foot must really swing, and the played move is the last one asked for.
animate.play(context, arm, "walk")
track = []
for frame in range(1, context.scene.frame_end + 1):
    context.scene.frame_set(frame)
    track.append(posed("foot.L"))
assert np.ptp(np.array(track)[:, 1]) > .3
animate.pose_mode(context, arm)
assert np.linalg.norm(posed("foot.L") - np.array(arm.data.bones["foot.L"].tail_local)) < .03
assert arm.pose.bones["shin.L"].constraints["Image2Human IK"].influence == 1

fps = context.scene.render.fps
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    before = {o.name for o in bpy.data.objects}, {b.name for b in arm.data.bones}, len(bpy.data.meshes)
    for preset, hips, shoulder in (("UNITY", "Hips", "LeftUpperArm"), ("UNREAL", "pelvis", "upperarm_l"),
                                   ("MIXAMO", "mixamorig:Hips", "mixamorig:LeftArm")):
        for kind in (".fbx", ".glb"):
            exporter.character(context, [obj], tmp / f"{preset}{kind}", bones=preset, lods=True)
        # Nothing about the user's scene may change.
        assert before == ({o.name for o in bpy.data.objects}, {b.name for b in arm.data.bones}, len(bpy.data.meshes))
        assert all(arm.data.bones[n].matrix_local == m for n, m in rest.items())
        assert all(t.mute for t in animate.tracks(arm)) and context.scene.render.fps == fps
    exporter.stl(context, [obj], tmp / "print.stl", 150)
    data = (tmp / "print.stl").read_bytes()
    count = struct.unpack_from("<I", data, 80)[0]
    corners = np.frombuffer(data[84:], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), count=count)["v"].reshape(-1, 3)
    assert abs(np.ptp(corners[:, 2]) - 150) < .1 and abs(corners[:, 2].min()) < .01

    for preset, hips, shoulder in (("UNITY", "Hips", "LeftUpperArm"), ("UNREAL", "pelvis", "upperarm_l"),
                                   ("MIXAMO", "mixamorig:Hips", "mixamorig:LeftArm")):
        for kind in (".fbx", ".glb"):
            empty_scene()
            for action in list(bpy.data.actions):
                bpy.data.actions.remove(action)
            (bpy.ops.import_scene.fbx if kind == ".fbx" else bpy.ops.import_scene.gltf)(filepath=str(tmp / f"{preset}{kind}"))
            back = next(o for o in context.scene.objects if o.type == "ARMATURE")
            assert hips in back.data.bones and shoulder in back.data.bones, (preset, kind)
            # 4.2's GLB importer appends the rig name to every clip.
            clips = {a.name.split("|")[-1].split("_Humanoid")[0] for a in bpy.data.actions}
            assert {"walk", "run", "jump", "sit"} <= clips, (preset, kind, clips)
            levels = {o.name.split("_")[-1]: mesh_clean.triangle_count(o) for o in context.scene.objects
                      if o.type == "MESH" and "_LOD" in o.name}
            assert levels["LOD0"] > levels["LOD1"] > levels["LOD2"] > 0, levels

# Debris goes, a separate real part stays, and seams survive the weld.
empty_scene()
body = humanoid.build("T")
corner_uvs = len(body.data.uv_layers[0].data)
parts = [body]
for size, x in ((.008, .5), (.25, .9)):
    bpy.ops.mesh.primitive_cube_add(size=size, location=(x, .6, 1.2))
    parts.append(context.object)
human.select_only(context, parts)
context.view_layer.objects.active = body
bpy.ops.object.join()
assert mesh_clean.tidy(body) == 8
assert max(v.co.x for v in body.data.vertices) > 1  # the sword-sized part
assert len(body.data.uv_layers[0].data) >= corner_uvs
assert abs(mesh_clean.reduce(body, 5000) - 5000) < 200 and body.data.uv_layers

# A failed rig leaves nothing behind.
objects = set(bpy.data.objects)
original = human.skin_weights
human.skin_weights = lambda *a: (_ for _ in ()).throw(RuntimeError("boom"))
try:
    human.rig(context, body, [])
    raise AssertionError("expected a failure")
except RuntimeError:
    pass
finally:
    human.skin_weights = original
assert objects == set(bpy.data.objects)
addon.unregister()
print("MOVES AND EXPORT PASSED")
