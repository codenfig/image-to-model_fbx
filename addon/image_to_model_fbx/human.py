"""Geometry and rigging helpers; coordinates assume upright Blender Z, front -Y."""
import math
import bpy
import numpy as np
from mathutils import Vector, Euler
from .rig_fit import fit_joints
from .surface import polish
from . import controls


def select_only(context, objects):
    if context.mode != 'OBJECT':
        raise ValueError('Switch to Object Mode first')
    for obj in context.selected_objects:
        obj.select_set(False)
    for obj in objects:
        obj.select_set(True)
    context.view_layer.objects.active = objects[0]


def bounds(objects):
    points = [obj.matrix_world @ Vector(c) for obj in objects for c in obj.bound_box]
    return (Vector(tuple(min(p[i] for p in points) for i in range(3))),
            Vector(tuple(max(p[i] for p in points) for i in range(3))))


def orient(context, objects, angles, ground=True, height=0):
    if any(o.parent or any(m.type == 'ARMATURE' for m in o.modifiers) for o in objects):
        raise ValueError('Orient the mesh before rigging')
    select_only(context, objects)
    lo, hi = bounds(objects)
    center = (lo + hi) / 2
    rot = Euler(tuple(math.radians(v) for v in angles), 'XYZ').to_matrix().to_4x4()
    from mathutils import Matrix
    for obj in objects:
        obj.matrix_world = Matrix.Translation(center) @ rot @ Matrix.Translation(-center) @ obj.matrix_world
    context.view_layer.update()
    lo, hi = bounds(objects)
    if height > 0:
        if hi.z - lo.z < 1e-6:
            raise ValueError('Cannot normalize a flat mesh')
        factor = height / (hi.z - lo.z)
        for obj in objects:
            obj.matrix_world = Matrix.Translation(lo) @ Matrix.Scale(factor, 4) @ Matrix.Translation(-lo) @ obj.matrix_world
        context.view_layer.update()
    if ground:
        lo, hi = bounds(objects)
        delta = Vector((-(lo.x + hi.x)/2, -(lo.y + hi.y)/2, -lo.z))
        for obj in objects:
            obj.location += delta
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    context.view_layer.update()


def facing_from_feet(objects):
    """Conservative depth cue: both shoes must extend beyond both ankles.

    Blender's front view faces the model from -Y. Returns "FORWARD",
    "BACKWARD", or "UNKNOWN" (no reliable bilateral cue).
    """
    samples=np.array([tuple(obj.matrix_world @ v.co) for obj in objects for v in obj.data.vertices])
    if len(samples)<40: return "UNKNOWN"
    lo,hi=samples.min(axis=0),samples.max(axis=0)
    h=hi[2]-lo[2]
    if h<1e-6: return "UNKNOWN"
    z=(samples[:,2]-lo[2])/h
    center=(lo[0]+hi[0])/2
    shift=[]
    for sign in (-1,1):
        side=(samples[:,0]-center)*sign>h*.012
        foot=samples[side & (z>.012) & (z<.078),1]
        ankle=samples[side & (z>.10) & (z<.17),1]
        if min(len(foot),len(ankle))<8: return "UNKNOWN"
        f=np.quantile(foot,[.05,.95])
        a=np.quantile(ankle,[.05,.95])
        if (f[1]-f[0]) < (a[1]-a[0])*1.18: return "UNKNOWN"
        shift.append(float((f.mean()-a.mean())/h))
    if min(shift)>.018: return "BACKWARD"
    if max(shift)<-.018: return "FORWARD"
    return "UNKNOWN"


def correct_facing(context, objects, mode):
    direction=facing_from_feet(objects) if mode=="AUTO" else mode
    if direction in {"BACKWARD","REVERSE"}:
        orient(context,objects,(0,0,180),False,0)
        return "Reversed" if mode=="REVERSE" else "Auto-corrected using feet"
    return "Forward by foot cue" if direction=="FORWARD" else ("Unverified; default axes retained" if mode=="AUTO" else "Source orientation retained")


def flip_character(context):
    """Rotate the whole selected character as one unit; keep rig/mesh relative transforms."""
    from mathutils import Matrix
    if context.mode!="OBJECT": raise ValueError("Switch to Object Mode first")
    selected=list(context.selected_objects)
    if not selected: raise ValueError("Select one character")
    meshes=[o for o in selected if o.type=="MESH"]
    has_rig=any(o.type=="ARMATURE" for o in selected) or any(
        o.parent and o.parent.type=="ARMATURE" or any(m.type=="ARMATURE" and m.object for m in o.modifiers)
        for o in meshes)
    if has_rig:
        arm,linked=selected_rig(context)
        if any(o not in linked and o!=arm for o in selected):
            raise ValueError("Select only one character, not unrelated objects")
        parts=linked
        roots=[arm]+[o for o in linked if o.parent!=arm]
        if arm.parent or any(o.parent for o in roots if o!=arm):
            raise ValueError("Use an unparented character rig")
    else:
        if len(meshes)!=1 or len(selected)!=1 or meshes[0].parent:
            raise ValueError("Select exactly one unparented human mesh")
        parts=roots=meshes
    lo,hi=bounds(parts); center=(lo+hi)/2
    turn=Matrix.Translation(center) @ Matrix.Rotation(math.pi,4,"Z") @ Matrix.Translation(-center)
    matrices=[o.matrix_world.copy() for o in roots]
    for o,matrix in zip(roots,matrices):
        o.matrix_world=turn @ matrix
    context.view_layer.update()
    select_only(context,parts)
    return parts


def refine(objects, smoothing):
    for obj in objects:
        for face in obj.data.polygons:
            face.use_smooth = True
        polish(obj.data,smoothing)


def joint_positions(lo, hi, landmarks):
    # Image landmarks estimate a frontal projection, not registered 3D anatomy.
    width, depth, height = hi - lo
    if min(width, height) <= 1e-6:
        raise ValueError('Mesh has no usable height or width')
    def point(x, z):
        return Vector((lo.x + width*x, (lo.y+hi.y)/2, lo.z+height*z))
    defaults = {'hip': (.5,.47), 'chest':(.5,.69), 'neck':(.5,.78), 'head':(.5,.96)}
    for side, sign in [('L',1),('R',-1)]:
        defaults.update({f'shoulder.{side}':(.5+sign*.19,.70), f'elbow.{side}':(.5+sign*.28,.52),
                         f'wrist.{side}':(.5+sign*.32,.40), f'hand.{side}':(.5+sign*.33,.35),
                         f'hip.{side}':(.5+sign*.10,.47), f'knee.{side}':(.5+sign*.11,.25),
                         f'ankle.{side}':(.5+sign*.11,.06), f'toe.{side}':(.5+sign*.11,.015)})
    if len(landmarks) == 33:
        a = landmarks
        # Visible landmark bounds are padded for hair and shoe tips.
        visible = [p for p in a if p[3] >= .45]
        left, right = min(p[0] for p in visible), max(p[0] for p in visible)
        top, bottom = min(p[1] for p in visible), max(p[1] for p in visible)
        dx, dy = max(right-left,.01), max(bottom-top,.01)
        def uv(i):
            p = a[i]
            return (.5 + .9*(p[0]-(left+right)/2)/dx, .05+.83*(bottom-p[1])/dy)
        def midpoint(i,j):
            p,q=uv(i),uv(j)
            return ((p[0]+q[0])/2,(p[1]+q[1])/2)
        defaults.update(hip=midpoint(23,24), chest=midpoint(11,12), neck=midpoint(11,12))
        defaults['neck'] = (defaults['chest'][0], min(.91, defaults['chest'][1]+.065))
        for side, indices in [('L',(11,13,15,19,23,25,27,31)),('R',(12,14,16,20,24,26,28,32))]:
            for name,i in zip(('shoulder','elbow','wrist','hand','hip','knee','ankle','toe'),indices):
                if a[i][3] >= .45:
                    defaults[f'{name}.{side}']=uv(i)
    return {k:point(*v) for k,v in defaults.items()}


MAX_INFLUENCES = 4


def proximity_weights(obj, arm, bones):
    """[vertices, bones] weights from bone distance; penalizes crossing body sides."""
    points=np.empty(len(obj.data.vertices)*3)
    obj.data.vertices.foreach_get("co",points)
    world=np.array(obj.matrix_world)
    points=points.reshape(-1,3)@world[:3,:3].T+world[:3,3]
    lo,hi=bounds([obj])
    height=max(hi.z-lo.z,1e-6)
    center=(lo.x+hi.x)/2
    distances=np.empty((len(points),len(bones)))
    for i,b in enumerate(bones):
        a=np.array(arm.matrix_world @ b.head_local)
        d=np.array(arm.matrix_world @ b.tail_local)-a
        t=np.clip((points-a)@d/max(d@d,1e-12),0,1)
        distances[:,i]=np.linalg.norm(points-a-t[:,None]*d,axis=1)
        side=1 if b.name.endswith(".L") else -1 if b.name.endswith(".R") else 0
        if side:
            distances[(points[:,0]-center)*side < -height*.035,i]+=height*.12
    return 1/(distances+max(height*.018,1e-6))**5


def heat_weights(context, obj, arm, bones):
    """Blender's bone-heat weights as [vertices, bones], or None if they do not solve.

    Runs on a throwaway copy, so a failure leaves the character untouched.
    """
    copy=obj.copy(); copy.data=obj.data.copy()
    copy.vertex_groups.clear(); copy.modifiers.clear(); copy.parent=None
    copy.matrix_world=obj.matrix_world.copy()
    context.collection.objects.link(copy)
    selected=list(context.selected_objects); active=context.view_layer.objects.active
    try:
        select_only(context,[copy,arm])
        context.view_layer.objects.active=arm
        bpy.ops.object.parent_set(type="ARMATURE_AUTO")
        column={copy.vertex_groups[b.name].index:i for i,b in enumerate(bones) if b.name in copy.vertex_groups}
        table=np.zeros((len(copy.data.vertices),len(bones)))
        for v in copy.data.vertices:
            for g in v.groups:
                if g.group in column: table[v.index,column[g.group]]=g.weight
        # Every bone must have found some skin, and nearly every vertex a bone.
        if (table.sum(axis=1)>1e-4).mean()<.98 or not (table.max(axis=0)>.05).all():
            return None
        return table
    except RuntimeError:
        return None
    finally:
        data=copy.data
        bpy.data.objects.remove(copy,do_unlink=True)
        bpy.data.meshes.remove(data)
        for o in context.selected_objects: o.select_set(False)
        for o in selected: o.select_set(True)
        context.view_layer.objects.active=active


def skin_weights(obj, arm, context=None):
    """Up to four normalized weights a vertex. Bone heat when it solves, else proximity."""
    bones=[b for b in arm.data.bones if b.use_deform]
    if not bones: raise ValueError("No deform bones found")
    table=proximity_weights(obj,arm,bones)
    method="Proximity"
    heat=heat_weights(context,obj,arm,bones) if context else None
    if heat is not None:
        solved=heat.sum(axis=1)>1e-4
        table[solved]=heat[solved]
        method="Bone heat"
    top=np.argsort(-table,axis=1,kind="stable")[:,:MAX_INFLUENCES]
    kept=np.take_along_axis(table,top,axis=1)
    kept/=kept.sum(axis=1,keepdims=True)
    kept[kept<=1e-4]=0
    kept/=kept.sum(axis=1,keepdims=True)
    everything=list(range(len(obj.data.vertices)))
    groups=[]
    for b in bones:
        group=obj.vertex_groups.get(b.name) or obj.vertex_groups.new(name=b.name)
        # Replace only this rig's weights; keep unrelated vertex groups.
        group.remove(everything)
        groups.append(group)
    for index,(columns,values) in enumerate(zip(top.tolist(),kept.tolist())):
        for column,value in zip(columns,values):
            if value: groups[column].add([index],value,"REPLACE")
    obj["image2human_weights"]=method
    return method


def rig(context, obj, landmarks):
    if obj.parent or any(m.type == 'ARMATURE' for m in obj.modifiers):
        raise ValueError('Mesh already has a parent or rig')
    if not obj.data.vertices:
        raise ValueError('Empty mesh')
    before=set(bpy.data.objects)
    try:
        return _build_rig(context,obj,landmarks)
    except Exception:
        # Do not leave half a skeleton in the user's scene.
        for left in set(bpy.data.objects)-before:
            bpy.data.objects.remove(left,do_unlink=True)
        raise


def _build_rig(context, obj, landmarks):
    lo,hi=bounds([obj])
    p,source=fit_joints(obj,lo,hi,landmarks,joint_positions(lo,hi,landmarks))
    # Low-quality/non-surface fallback still supports the extended bone chain.
    p.setdefault("spine_mid",(p["hip"]+p["chest"])/2)
    p.setdefault("head_base",(p["neck"]+p["head"])*.5)
    for s in ("L","R"):
        p.setdefault("ball."+s,(p["ankle."+s]+p["toe."+s])/2)
    data=bpy.data.armatures.new('Human skeleton')
    arm=bpy.data.objects.new(obj.name+' Rig',data)
    context.collection.objects.link(arm)
    arm.show_in_front=True
    data.display_type='OCTAHEDRAL'
    arm["image2human_fit"]=source
    select_only(context,[arm])
    bpy.ops.object.mode_set(mode='EDIT')
    def bone(name,start,end,parent=None):
        a,b=p[start].copy(),p[end].copy()
        if (b-a).length < .0001:
            b.z += max((hi.z-lo.z)*.01,.0001)
        eb=data.edit_bones.new(name); eb.head=a; eb.tail=b
        if parent:
            eb.parent=data.edit_bones[parent]
            eb.use_connect=(eb.head-eb.parent.tail).length<1e-5
        if abs((b-a).normalized().dot(Vector((0,1,0))))<.98:
            eb.align_roll(Vector((0,1,0)))
    try:
        bone('hips','hip','spine_mid')
        bone('spine','spine_mid','chest','hips')
        bone('chest','chest','neck','spine')
        bone('neck','neck','head_base','chest')
        bone('head','head_base','head','neck')
        for s in ('L','R'):
            bone('clavicle.'+s,'chest','shoulder.'+s,'chest')
            bone('upper_arm.'+s,'shoulder.'+s,'elbow.'+s,'clavicle.'+s)
            bone('forearm.'+s,'elbow.'+s,'wrist.'+s,'upper_arm.'+s)
            bone('hand.'+s,'wrist.'+s,'hand.'+s,'forearm.'+s)
            bone('thigh.'+s,'hip.'+s,'knee.'+s,'hips')
            bone('shin.'+s,'knee.'+s,'ankle.'+s,'thigh.'+s)
            bone('foot.'+s,'ankle.'+s,'ball.'+s,'shin.'+s)
            bone('toe.'+s,'ball.'+s,'toe.'+s,'foot.'+s)
        controls.create_edit_controls(data,max(hi.z-lo.z,1e-6))
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    controls.decorate(arm)
    skin_weights(obj,arm,context)
    matrix=obj.matrix_world.copy(); obj.parent=arm; obj.matrix_world=matrix
    mod=obj.modifiers.new('Humanoid deformation','ARMATURE'); mod.object=arm
    mod.use_deform_preserve_volume=True
    controls.setup_constraints(context,arm,max(hi.z-lo.z,1e-6))
    obj["image2human_fit"]=source
    select_only(context,[obj,arm]); return arm


def selected_rig(context):
    meshes=[o for o in context.selected_objects if o.type=="MESH"]
    arms=[o for o in context.selected_objects if o.type=="ARMATURE"]
    for mesh in meshes:
        arms.extend(m.object for m in mesh.modifiers if m.type=="ARMATURE" and m.object)
        if mesh.parent and mesh.parent.type=="ARMATURE": arms.append(mesh.parent)
    arms=list(set(arms))
    if len(arms)!=1: raise ValueError("Select exactly one character or armature")
    arm=arms[0]
    linked=[o for o in context.scene.objects if o.type=="MESH" and any(m.type=="ARMATURE" and m.object==arm for m in o.modifiers)]
    if not linked: raise ValueError("No mesh bound to this armature")
    return arm,linked


def arrange_sheet(context, groups):
    """Space completed characters on the ground without moving unrelated objects.

    Export each character before applying the scene-only lineup.
    """
    if not groups:
        return
    context.view_layer.update()
    all_bounds=[bounds(g) for g in groups]
    max_width=max(hi.x-lo.x for lo,hi in all_bounds)
    max_depth=max(hi.y-lo.y for lo,hi in all_bounds)
    max_height=max(hi.z-lo.z for lo,hi in all_bounds)
    spacing_x=max(max_width*1.35,max_height*.75,.1)
    spacing_y=max(max_depth*1.35,max_height*.55,.1)
    for i,(group,(lo,hi)) in enumerate(zip(groups,all_bounds)):
        target_x=(i%2-.5)*spacing_x
        target_y=(.5-i//2)*spacing_y
        delta=Vector((target_x-(lo.x+hi.x)/2,target_y-(lo.y+hi.y)/2,0))
        roots={obj.parent if obj.parent and obj.parent.type=="ARMATURE" else obj for obj in group}
        for obj in roots:
            obj.location += delta
    context.view_layer.update()
