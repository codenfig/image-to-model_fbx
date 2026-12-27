"""Blender-native hand/foot IK and pole controls for the fitted body rig."""
import math
from mathutils import Vector
import bpy

LIMBS=(("upper_arm","forearm","hand","elbow"),("thigh","shin","foot","knee"))


def create_edit_controls(data, height):
    """Called in armature Edit Mode after deform bone construction."""
    eb=data.edit_bones
    root=eb.get("CTRL_root") or eb.new("CTRL_root")
    hip=eb["hips"].head.copy()
    ground=min(eb["toe.L"].tail.z,eb["toe.R"].tail.z)
    root.head=Vector((hip.x,hip.y,ground-height*.025))
    root.tail=root.head+Vector((0,0,height*.10))
    root.use_deform=False
    eb["hips"].parent=root
    for side in ("L","R"):
        for proximal,distal,end,pole in LIMBS:
            a=eb[proximal+"."+side]; b=eb[distal+"."+side]; tip=eb[end+"."+side]
            name="CTRL_"+end+"."+side
            target=eb.get(name) or eb.new(name)
            target.head=tip.head.copy();target.tail=tip.tail.copy();target.roll=tip.roll
            target.parent=root;target.use_deform=False
            axis=b.tail-a.head
            bend=b.head-a.head
            perp=bend-axis*(bend.dot(axis)/max(axis.length_squared,1e-12))
            if perp.length<height*.005:
                direction=Vector((0,-1 if pole=="knee" else 1,0))
                perp=direction-axis*(direction.dot(axis)/max(axis.length_squared,1e-12))
            if perp.length<1e-8: perp=Vector((1,0,0))
            name="CTRL_"+pole+"."+side
            p=eb.get(name) or eb.new(name)
            p.head=b.head+perp.normalized()*height*.30
            p.tail=p.head+Vector((0,0,height*.065))
            p.parent=root;p.use_deform=False


def setup_constraints(context, arm, height):
    """Calibrate pole angles to minimize rest-pose drift; disable unsafe fits."""
    active=0
    for side in ("L","R"):
        for proximal,distal,end,pole in LIMBS:
            pb=arm.pose.bones[distal+"."+side]
            goal=arm.data.bones[distal+"."+side].head_local.copy()
            endpoint=arm.data.bones[distal+"."+side].tail_local.copy()
            ik=pb.constraints.new("IK")
            ik.name="Image2Human IK"
            ik.target=arm;ik.subtarget="CTRL_"+end+"."+side
            ik.pole_target=arm;ik.pole_subtarget="CTRL_"+pole+"."+side
            ik.chain_count=2;ik.use_stretch=False
            def score(angle):
                ik.pole_angle=angle
                context.view_layer.update()
                return (pb.head-goal).length_squared+(pb.tail-endpoint).length_squared
            candidates=[-math.pi+i*math.tau/16 for i in range(16)]
            best=min(candidates,key=score)
            for step in (math.pi/16,math.pi/64,math.pi/256):
                best=min((best-step,best,best+step),key=score)
            error=math.sqrt(score(best))
            # A near-straight or inconsistent chain can solve unpredictably.
            # Use FK for that limb rather than distort a generated rest pose.
            good=error<=max(height*.012,1e-5)
            ik.influence=1.0 if good else 0.0
            rot=arm.pose.bones[end+"."+side].constraints.new("COPY_ROTATION")
            rot.name="Image2Human Control Rotation"
            rot.target=arm;rot.subtarget="CTRL_"+end+"."+side
            rot.owner_space="POSE";rot.target_space="POSE"
            rot.influence=ik.influence
            if good: active+=1
            context.view_layer.update()
    arm["image2human_ik_active"]=active
    return active


def decorate(arm):
    deform=arm.data.collections.new("Deform Skeleton")
    controls=arm.data.collections.new("IK Controls")
    for b in arm.data.bones:
        if b.use_deform:
            deform.assign(b)
            b.color.palette="THEME04" if b.name.endswith(".L") else "THEME01" if b.name.endswith(".R") else "THEME03"
        else:
            controls.assign(b)
            b.color.palette="THEME06"
    arm.show_in_front=True

def refresh(context, arm):
    """Refit existing controls after explicit rest-bone edits."""
    if "CTRL_root" not in arm.data.bones:
        return
    for pb in arm.pose.bones:
        for constraint in list(pb.constraints):
            if constraint.name in {"Image2Human IK", "Image2Human Control Rotation"}:
                pb.constraints.remove(constraint)
        if "image2human_ik" in pb: del pb["image2human_ik"]
        if pb.name.startswith("CTRL_"):
            from mathutils import Matrix
            pb.matrix_basis=Matrix.Identity(4)
    points=[p.z for b in arm.data.bones if b.use_deform for p in (b.head_local,b.tail_local)]
    height=max(max(points)-min(points),1e-6)
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        create_edit_controls(arm.data,height)
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    setup_constraints(context,arm,height)
