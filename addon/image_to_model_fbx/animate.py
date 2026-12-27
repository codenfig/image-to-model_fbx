"""Ready-made moves for the fitted rig, using the clips and maths of image-to-3dlab.

Moves are baked onto the deform bones. The IK controls are switched off while a move
plays and can be switched back on for hand posing.
"""
import json
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

from . import arm_clearance, motion_core as core

CLIPS = Path(__file__).with_name("motions")
CLIP_FPS = 30
LOOPING = ("walk", "run", "sneak", "strafe")
SOLE_SAMPLES = 160
SKIN_SAMPLES = 3000
ROLES = {"hips": "Hips", "spine": "Spine2", "chest": "Chest", "neck": "Neck1", "head": "Head"}
for _side, _name in (("L", "Left"), ("R", "Right")):
    ROLES.update({f"clavicle.{_side}": f"{_name}Shoulder", f"upper_arm.{_side}": f"{_name}Arm",
                  f"forearm.{_side}": f"{_name}ForeArm", f"hand.{_side}": f"{_name}Hand",
                  f"thigh.{_side}": f"{_name}Leg", f"shin.{_side}": f"{_name}Shin",
                  f"foot.{_side}": f"{_name}Foot", f"toe.{_side}": f"{_name}ToeBase"})


def presets():
    return json.loads((CLIPS / "presets.json").read_text(encoding="utf-8"))["presets"]


def clip_name(move):
    """The name a game sees: `run_b` was a second take and is simply `run`."""
    aliases = json.loads((CLIPS / "presets.json").read_text(encoding="utf-8")).get("aliases", {})
    return move[:-2] if move.endswith("_b") and aliases.get(move[:-2]) == move else move


def preset(move):
    found = next((p for p in presets() if p["id"] == move), None)
    if found is None:
        raise ValueError(f"Unknown move: {move}")
    return found


def skeleton(arm):
    """Deform bones in armature space, parents first, as the retargeting maths wants them."""
    missing = [name for name in ROLES if name not in arm.data.bones]
    if missing:
        raise ValueError("This rig is not an Image2Human rig; missing " + ", ".join(missing[:3]))
    parents = {}
    for name in ROLES:
        parent = arm.data.bones[name].parent
        parents[name] = parent.name if parent and parent.name in ROLES else None
    order = [name for name, parent in parents.items() if parent is None]
    if order != ["hips"]:
        raise ValueError("The rig's body bones must form one chain from the hips")
    for name in order:
        order.extend(child for child, parent in parents.items() if parent == name)
    rest = {name: np.array(arm.data.bones[name].matrix_local) for name in order}
    tails = {name: np.array(arm.data.bones[name].tail_local) for name in order}
    return rest, parents, order, tails


def skin(arm, meshes, order):
    """Vertices in armature space with their weights on the body bones."""
    inverse = np.array(arm.matrix_world.inverted())
    points, weights = [], []
    for mesh in meshes:
        to_arm = inverse @ np.array(mesh.matrix_world)
        names = {g.index: g.name for g in mesh.vertex_groups if g.name in ROLES}
        flat = np.empty(len(mesh.data.vertices) * 3)
        mesh.data.vertices.foreach_get("co", flat)
        points.append(flat.reshape(-1, 3) @ to_arm[:3, :3].T + to_arm[:3, 3])
        weights.extend({names[g.group]: g.weight for g in v.groups if g.group in names and g.weight > 0}
                       for v in mesh.data.vertices)
    return (np.concatenate(points) if points else np.zeros((0, 3))), weights


def soles(points, weights, floor, height):
    """An even sample of the lowest skin that the feet move, per side."""
    chosen = []
    for side in ("L", "R"):
        feet = (f"foot.{side}", f"toe.{side}")
        mine = np.array([i for i, w in enumerate(weights) if sum(w.get(b, 0) for b in feet) > .5], dtype=int)
        mine = mine[points[mine, 2] < floor + .06 * height] if len(mine) else mine
        if len(mine) > SOLE_SAMPLES:
            mine = mine[np.linspace(0, len(mine) - 1, SOLE_SAMPLES).astype(int)]
        chosen.extend(mine)
    kept = []
    for i in chosen:
        pair = {b: w for b, w in weights[i].items() if b.startswith(("foot", "toe"))}
        total = sum(pair.values())
        kept.append({b: w / total for b, w in pair.items()})
    return points[chosen], kept


def frames_for(arm, meshes, move, in_place=None, arm_spread=0.):
    """Pose frames for one move. Same order of passes as image-to-3dlab's retargeter."""
    info = preset(move)
    rest, parents, order, tails = skeleton(arm)
    heads = {name: matrix[:3, 3] for name, matrix in rest.items()}
    up = core.Z_UP
    frame = np.stack([[1., 0, 0], [0, 0, 1.], [0, -1., 0]], axis=1)  # left, up, forward
    axes = core.soma_to_rig_axes(frame)
    turns, joints, hips = core.load_motion(CLIPS / f"{move}.npz")
    points, weights = skin(arm, meshes, order)
    if not len(points):
        raise ValueError("No skinned mesh on this rig")
    floor, top = float(points[:, 2].min()), float(points[:, 2].max())
    height = top - floor
    if height <= 0:
        raise ValueError("The character has no height")
    ankle_floor = min(float(heads[b] @ up) for b in heads)
    scale = float(heads["hips"] @ up - ankle_floor) / core.soma_hip_height(joints[None])
    align = core.rest_alignment(parents, heads, ROLES, axes, core.soma_tpose(turns[:1], joints[None]))
    frames = list(core.retarget_pose_frames(rest, parents, order, ROLES, axes, turns, hips, scale,
                                            align, frame, arm_spread))
    step = max(1, len(points) // SKIN_SAMPLES)
    sample = [i for i in range(0, len(points), step) if weights[i]]
    owners = [max(weights[i], key=weights[i].get) for i in sample]
    proxy = arm_clearance.build_proxy(ROLES, points[sample], owners,
                                      {b: (heads[b], tails[b]) for b in order}, height)
    if proxy is not None:
        core.clear_arms(frames, rest, parents, order, tails, proxy)
    travelling = list(frames)
    if info.get("in_place", False) if in_place is None else in_place:
        frames = core.in_place_frames(frames, up)
    sole_points, sole_weights = soles(points, weights, floor, height)

    def track(some):
        if len(sole_points):
            return core.skin_track(some, rest, parents, order, sole_points, sole_weights)
        return core._foot_track(some, rest, parents, order, tails, ROLES, up)

    whole = info.get("loop") is False
    loop = whole or bool(info.get("loop", move.startswith(LOOPING)))
    if loop:
        start, end, _ = core.loop_trim(frames, rest, parents, order, up, height, keep_whole=whole,
                                       moving=core.moving_frames(travelling, height, up))
        frames = frames[start:end]
    if len(sole_points):
        frames = core.tip_feet_out_of_floor(frames, rest, parents, order, tails, ROLES, floor,
                                            sole_points, sole_weights, up)
    frames = core.ground_frames(frames, rest, parents, order, tails, ROLES, floor, up, track=track(frames))
    if loop:
        gap = core.loop_gap(frames, rest, parents, order, height, up)
        frames = core.blend_loop(frames, 0, len(frames), core.seam_blend_frames(gap, height), up=up)
        if whole:
            frames = core.trim_duplicate_tail(frames, rest, parents, order, height, up)
    frames = core.plant_feet(frames, rest, parents, order, tails, ROLES, floor, height, up)
    frames = core.lift_above_floor(frames, rest, parents, order, tails, ROLES, floor, up, track=track(frames))
    report = {"frames": len(frames), "loop": loop, "height": height,
              "penetration": core.penetration(track(frames), floor, height, up),
              "loop_gap": core.loop_gap(frames, rest, parents, order, height, up),
              "travel": core.horizontal_travel(frames, up) / height}
    return frames, report


def set_ik(arm, on):
    """Switch the calibrated IK on or off; limbs whose fit was unsafe stay in FK."""
    for pose_bone in arm.pose.bones:
        for constraint in pose_bone.constraints:
            if constraint.name in {"Image2Human IK", "Image2Human Control Rotation"}:
                if "image2human_ik" not in pose_bone:
                    pose_bone["image2human_ik"] = constraint.influence
                constraint.influence = pose_bone["image2human_ik"] if on else 0.


def reset_pose(arm):
    for pose_bone in arm.pose.bones:
        pose_bone.matrix_basis = Matrix.Identity(4)


def move_of(track):
    """The move a track holds, or None when it is not one of ours."""
    action = track.strips[0].action if len(track.strips) else None
    return action.get("image2human_move") if action else None


def tracks(arm):
    data = arm.animation_data
    return [t for t in data.nla_tracks if move_of(t)] if data else []


def moves(arm):
    return [move_of(t) for t in tracks(arm)]


def remove(arm, move=None):
    """Remove one move, or all of them, and only what this add-on made."""
    data = arm.animation_data
    if not data:
        return
    for track in tracks(arm):
        if move is None or move_of(track) == move:
            actions = {strip.action for strip in track.strips if strip.action}
            if data.action in actions:
                data.action = None
            data.nla_tracks.remove(track)
            for action in actions:
                if action.users == 0:
                    bpy.data.actions.remove(action)


def add(context, arm, meshes, move, in_place=None, arm_spread=0., speed=None):
    """Bake one move onto the rig as its own muted NLA track, and play it."""
    info = preset(move)
    frames, report = frames_for(arm, meshes, move, in_place, arm_spread)
    rest, parents, order, _ = skeleton(arm)
    remove(arm, move)
    set_ik(arm, False)
    reset_pose(arm)
    data = arm.animation_data_create()
    action = bpy.data.actions.new(clip_name(move))
    action["image2human_move"] = move
    data.action = action
    render = context.scene.render
    # Key at the scene's own frame rate instead of changing it.
    pace = (speed or info.get("speed", 1.)) * CLIP_FPS / (render.fps / render.fps_base)
    for name in order:
        arm.pose.bones[name].rotation_mode = "QUATERNION"
    previous = {}
    for index, (world, root) in enumerate(frames, start=1):
        at = core.key_frame(index, pace)
        for name, matrix in core.pose_basis(rest, parents, order, world, root).items():
            bone = arm.pose.bones[name]
            basis = Matrix(matrix.tolist())
            turn = basis.to_quaternion()
            if name in previous and previous[name].dot(turn) < 0:
                turn.negate()  # keep neighbouring keys on the short way round
            previous[name] = turn
            bone.rotation_quaternion = turn
            bone.keyframe_insert("rotation_quaternion", frame=at, group=name)
            if parents[name] is None:
                bone.location = basis.to_translation()
                bone.keyframe_insert("location", frame=at, group=name)
    track = data.nla_tracks.new()
    track.name = clip_name(move)
    strip = track.strips.new(clip_name(move), 1, action)
    strip.name = clip_name(move)
    track.mute = True
    report["end"] = int(np.ceil(core.key_frame(len(frames), pace)))
    action["image2human_end"] = report["end"]
    play(context, arm, move)
    return report


def play(context, arm, move):
    track = next((t for t in tracks(arm) if move_of(t) == move), None)
    if track is None:
        raise ValueError(f"{move} is not on this character")
    set_ik(arm, False)
    strip = track.strips[0]
    data = arm.animation_data
    data.action = strip.action
    if hasattr(data, "action_slot") and strip.action_slot:  # Blender 4.4+
        data.action_slot = strip.action_slot
    context.scene.frame_start = 1
    context.scene.frame_end = int(strip.action["image2human_end"])
    context.scene.frame_set(1)


def pose_mode(context, arm):
    """Back to the rest pose with working IK controls. The moves stay on the rig."""
    if arm.animation_data:
        arm.animation_data.action = None
    reset_pose(arm)
    set_ik(arm, True)
    context.view_layer.update()
