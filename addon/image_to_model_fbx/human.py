"""Geometry and rigging helpers; coordinates assume upright Blender Z, front -Y."""
import math
import bpy
from mathutils import Vector, Euler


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


def rig(context, obj, landmarks):
    if obj.parent or any(m.type == 'ARMATURE' for m in obj.modifiers):
        raise ValueError('Mesh already has a parent or rig')
    if not obj.data.vertices:
        raise ValueError('Empty mesh')
    lo,hi=bounds([obj]); p=joint_positions(lo,hi,landmarks)
    data=bpy.data.armatures.new('Human skeleton')
    arm=bpy.data.objects.new(obj.name+' Rig',data)
    context.collection.objects.link(arm)
    arm.show_in_front=True
    select_only(context,[arm])
    bpy.ops.object.mode_set(mode='EDIT')
    specs=[]
    def bone(name,start,end,parent=None):
        a,b=p[start].copy(),p[end].copy()
        if (b-a).length < .0001:
            b.z += max((hi.z-lo.z)*.01,.0001)
        eb=data.edit_bones.new(name); eb.head=a; eb.tail=b
        if parent: eb.parent=data.edit_bones[parent]
        specs.append((name,a,b))
    try:
        bone('hips','hip','chest'); bone('spine','chest','neck','hips'); bone('head','neck','head','spine')
        for s in ('L','R'):
            bone('shoulder.'+s,'chest','shoulder.'+s,'spine')
            bone('upper_arm.'+s,'shoulder.'+s,'elbow.'+s,'shoulder.'+s)
            bone('forearm.'+s,'elbow.'+s,'wrist.'+s,'upper_arm.'+s)
            bone('hand.'+s,'wrist.'+s,'hand.'+s,'forearm.'+s)
            bone('thigh.'+s,'hip.'+s,'knee.'+s,'hips')
            bone('shin.'+s,'knee.'+s,'ankle.'+s,'thigh.'+s)
            bone('foot.'+s,'ankle.'+s,'toe.'+s,'shin.'+s)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    # Deterministic distance weights work even for disconnected triangle meshes.
    # Not anatomy-aware, and may blend nearby limbs. Inspect and paint weights.
    groups={name:obj.vertex_groups.new(name=name) for name,_,_ in specs}
    eps=max((hi.z-lo.z)*.025,1e-6)
    segments=[(n,a,b-a,(b-a).length_squared) for n,a,b in specs]
    for v in obj.data.vertices:
        q=obj.matrix_world @ v.co
        distances=[]
        for name,a,d,l2 in segments:
            t=max(0.,min(1.,(q-a).dot(d)/l2))
            distances.append(((q-a-d*t).length,name))
        nearest=sorted(distances)[:3]
        weights=[1/(dist+eps)**4 for dist,_ in nearest]
        total=sum(weights)
        for (_,name),w in zip(nearest,weights): groups[name].add([v.index],w/total,'REPLACE')
    matrix=obj.matrix_world.copy(); obj.parent=arm; obj.matrix_world=matrix
    mod=obj.modifiers.new('Humanoid deformation','ARMATURE'); mod.object=arm
    select_only(context,[obj,arm]); return arm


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
