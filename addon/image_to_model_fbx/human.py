"""Geometry and rigging helpers; coordinates assume upright Blender Z, front -Y."""
import math
import bpy
from mathutils import Vector, Euler
from .rig_fit import fit_joints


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


def refine(objects, smoothing):
    for obj in objects:
        for face in obj.data.polygons:
            face.use_smooth = True
        if smoothing:
            mod = obj.modifiers.new('Gentle surface smoothing (UVs retained)', 'SMOOTH')
            mod.factor = 0.25
            mod.iterations = smoothing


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


def skin_weights(obj, arm):
    """Normalize up to four proximity weights; penalize crossing body sides."""
    lo,hi=bounds([obj])
    height=max(hi.z-lo.z,1e-6)
    center=(lo.x+hi.x)/2
    groups={}
    segments=[]
    for b in arm.data.bones:
        if not b.use_deform: continue
        group=obj.vertex_groups.get(b.name) or obj.vertex_groups.new(name=b.name)
        # Remove only this rig's weights; keep unrelated vertex groups.
        if len(obj.data.vertices): group.remove(list(range(len(obj.data.vertices))))
        groups[b.name]=group
        a=arm.matrix_world @ b.head_local
        end=arm.matrix_world @ b.tail_local
        direction=end-a
        segments.append((b.name,a,direction,max(direction.length_squared,1e-12)))
    if not segments: raise ValueError("No deform bones found")
    eps=max(height*.018,1e-6)
    for v in obj.data.vertices:
        q=obj.matrix_world @ v.co
        distances=[]
        for name,a,d,l2 in segments:
            t=max(0.,min(1.,(q-a).dot(d)/l2))
            dist=(q-a-d*t).length
            side = 1 if name.endswith(".L") else -1 if name.endswith(".R") else 0
            if side and (q.x-center)*side < -height*.035:
                dist+=height*.12
            distances.append((dist,name))
        nearest=sorted(distances)[:4]
        weights=[1/(dist+eps)**5 for dist,_ in nearest]
        total=sum(weights)
        kept=[(name,w) for (_,name),w in zip(nearest,weights) if w/total>0.0001]
        total=sum(w for _,w in kept)
        for name,w in kept: groups[name].add([v.index],w/total,'REPLACE')


def rig(context, obj, landmarks):
    if obj.parent or any(m.type == 'ARMATURE' for m in obj.modifiers):
        raise ValueError('Mesh already has a parent or rig')
    if not obj.data.vertices:
        raise ValueError('Empty mesh')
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
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    for b in data.bones:
        b.color.palette="THEME04" if b.name.endswith(".L") else "THEME01" if b.name.endswith(".R") else "THEME03"
    skin_weights(obj,arm)
    matrix=obj.matrix_world.copy(); obj.parent=arm; obj.matrix_world=matrix
    mod=obj.modifiers.new('Humanoid deformation','ARMATURE'); mod.object=arm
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
