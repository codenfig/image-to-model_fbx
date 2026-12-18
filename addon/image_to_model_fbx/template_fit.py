"""Non-destructive user-template adoption and bounded rest-mesh garment fitting.

No model assets or MPFB2 internals are bundled. Templates must already have
matching proportions, facing and pose; height alignment is not anatomical inference.
"""
import math
import bpy
import bmesh
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from . import human, layers

BACKUP = "image2fbx_proxy_backup"
SOURCE = "image2fbx_template_source"
MAX_VERTICES = 500_000


def selected_body(context):
    if context.mode != "OBJECT" or context.scene.image2fbx.busy:
        raise ValueError("Wait for generation and switch to Object Mode")
    meshes = [o for o in context.selected_objects if o.type == "MESH"]
    groups = {o.get("image2human_group") for o in meshes} - {None}
    if len(groups) != 1 or any(not o.get("image2human_group") for o in meshes):
        raise ValueError("Select one layered character (not the template)")
    parts = layers.expand_selection(context, meshes)
    bodies = [o for o in parts if o.get("image2human_layer") == "Body proxy"]
    if len(bodies) != 1:
        raise ValueError("Select a layered character with one body mesh")
    return bodies[0], parts


def rest_armature(body, parts):
    """Accept an unrigged group or one rig with cleared transforms/rest position."""
    arms = set()
    for obj in parts:
        mods = [m for m in obj.modifiers if m.type == "ARMATURE"]
        if len(mods) > 1 or any(m.object is None for m in mods):
            raise ValueError("Each layer must use at most one valid armature")
        arm = mods[0].object if mods else None
        if obj.parent and obj.parent != arm:
            raise ValueError("Layer has an unsupported parent")
        arms.add(arm)
    if len(arms) != 1:
        raise ValueError("All layers must use the same rig, or be unrigged")
    arm = arms.pop()
    if arm is not None and arm.type != "ARMATURE":
        raise ValueError("Invalid character rig")
    if arm and arm.data.pose_position != "REST":
        identity = Matrix.Identity(4)
        if any(abs(p.matrix_basis[i][j]-identity[i][j]) > 1e-5
               for p in arm.pose.bones for i in range(4) for j in range(4)):
            raise ValueError("Clear pose transforms or switch the rig to Rest Position first")
    return arm


def world_vertices(obj):
    return [obj.matrix_world @ v.co for v in obj.data.vertices]


def point_bounds(points):
    if not points or not all(math.isfinite(x) for p in points for x in p):
        raise ValueError("Mesh has no finite vertices")
    lo = Vector([min(p[i] for p in points) for i in range(3)])
    hi = Vector([max(p[i] for p in points) for i in range(3)])
    if min(hi-lo) < 1e-6:
        raise ValueError("Expected a nondegenerate full-body mesh")
    return lo, hi


def closed_body_tree(obj):
    """Reject open, inconsistent or inward-wound surfaces before signed queries."""
    mesh = obj.data
    if not mesh.polygons or len(mesh.vertices) > MAX_VERTICES:
        raise ValueError("Body must have faces and at most 500,000 vertices")
    points = world_vertices(obj)
    lo, hi = point_bounds(points)
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.transform(obj.matrix_world)
        if any(not e.is_manifold or not e.is_contiguous for e in bm.edges):
            raise ValueError("Body is not a closed consistently wound surface; repair it first")
        if any(not v.link_faces for v in bm.verts) or any(f.calc_area() < 1e-12 for f in bm.faces):
            raise ValueError("Body contains loose vertices or degenerate faces")
        # Check every closed component, not just total volume (which can
        # conceal a smaller inward-facing component inside a larger one).
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        unseen = set(bm.faces)
        while unseen:
            first = unseen.pop()
            stack = [first]
            origin = first.verts[0].co.copy()
            volume = 0.
            while stack:
                face = stack.pop()
                a, b, c = (v.co-origin for v in face.verts)
                volume += a.dot(b.cross(c))/6.
                for edge in face.edges:
                    for neighbor in edge.link_faces:
                        if neighbor in unseen:
                            unseen.remove(neighbor)
                            stack.append(neighbor)
            if not math.isfinite(volume) or volume <= 1e-15:
                raise ValueError("Every body component must have outward normals and positive volume")
    finally:
        bm.free()
    return BVHTree.FromPolygons(points, [list(p.vertices) for p in mesh.polygons]), hi.z-lo.z


def fit_template(context, body, parts, template, align=True):
    """Bake an evaluated unrigged template into the existing body object.

    Store the previous Mesh as an ID reference (survives save/reopen and rename).
    Keep the body's group, rig, collision modifier and object transform intact.
    """
    arm = rest_armature(body, parts)
    if arm is None:
        raise ValueError("Rig the layered character before adopting a template")
    if body.get(BACKUP) is not None:
        raise ValueError("Restore the original proxy before fitting another template")
    if template is None or template.type != "MESH" or template in parts:
        raise ValueError("Choose a separate mesh template")
    if template.get("image2human_group") or template.library:
        raise ValueError("Use a local standalone template, not another layered character")
    if any(m.type == "ARMATURE" for m in template.modifiers) or (template.parent and template.parent.type == "ARMATURE"):
        raise ValueError("Use an unrigged template in the same rest pose as the generated character")
    if body.library or body.data.library or any(m.type not in {"ARMATURE", "COLLISION"} for m in body.modifiers):
        raise ValueError("Body has unsupported modifiers or linked data; work on a local copy")
    if any(slot.link != "DATA" for slot in body.material_slots):
        raise ValueError("Set the generated body's material slots to Data before replacement")
    required = {b.name for b in arm.data.bones if b.use_deform and b.name != "hair_secondary"}
    if not required.issubset({g.name for g in body.vertex_groups}):
        raise ValueError("Recalculate skin weights before fitting a template")

    context.view_layer.update()
    lo, hi = point_bounds(world_vertices(body))
    old = body.data
    candidate = None
    mesh = None
    committed = False
    try:
        depsgraph = context.evaluated_depsgraph_get()
        evaluated = template.evaluated_get(depsgraph)
        if len(evaluated.data.vertices) > MAX_VERTICES or not evaluated.data.polygons:
            raise ValueError("Template must have faces and at most 500,000 evaluated vertices")
        evaluated_matrix = evaluated.matrix_world.copy()
        materials = [slot.material.original if slot.material else None for slot in evaluated.material_slots]
        mesh = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True, depsgraph=depsgraph)
        # Bake object-level material overrides into the new mesh slots.
        for i, material in enumerate(materials):
            if i < len(mesh.materials):
                mesh.materials[i] = material
        mesh.name = template.name + " fitted mesh"
        # Copy object group definitions before removing all template weights.
        # The adopted mesh then uses exactly the original body's group indices.
        candidate = template.copy()
        candidate.data = mesh
        context.collection.objects.link(candidate)
        candidate.parent = None
        candidate.constraints.clear()
        candidate.modifiers.clear()
        candidate.animation_data_clear()
        candidate.vertex_groups.clear()
        for g in body.vertex_groups:
            candidate.vertex_groups.new(name=g.name)
        points = [evaluated_matrix @ v.co for v in mesh.vertices]
        tlo, thi = point_bounds(points)
        scale = (hi.z-lo.z)/(thi.z-tlo.z) if align else 1.
        origin = Vector(((tlo.x+thi.x)/2, (tlo.y+thi.y)/2, tlo.z))
        target = Vector(((lo.x+hi.x)/2, (lo.y+hi.y)/2, lo.z))
        inverse = body.matrix_world.inverted()
        for vertex, point in zip(mesh.vertices, points):
            vertex.co = inverse @ (target+(point-origin)*scale if align else point)
        candidate.matrix_world = body.matrix_world.copy()
        mesh.update()
        context.view_layer.update()
        closed_body_tree(candidate)
        if not align:
            nlo, nhi = point_bounds(world_vertices(candidate))
            h = hi.z-lo.z
            if (nhi.z-nlo.z < .5*h or nhi.z-nlo.z > 1.5*h or
                ((nhi+nlo)/2-(hi+lo)/2).length > .35*h):
                raise ValueError("Manually aligned template does not overlap the character")
        human.skin_weights(candidate, arm)
        # Keep template UVs, materials and baked shape-key/modifier appearance.
        # Do not change original object group definitions, or the backup weights.
        body[BACKUP] = old
        body[SOURCE] = template.name
        body.data = mesh
        committed = True
    finally:
        if candidate is not None:
            bpy.data.objects.remove(candidate, do_unlink=True)
        if not committed:
            if body.data != old:
                body.data = old
            for key in (BACKUP, SOURCE):
                if key in body:
                    del body[key]
            if mesh is not None and mesh.users == 0:
                bpy.data.meshes.remove(mesh)
    context.view_layer.update()
    return body


def restore_proxy(context, body):
    old = body.get(BACKUP)
    if not isinstance(old, bpy.types.Mesh):
        raise ValueError("This body has no saved original proxy")
    # The backup Mesh owns its original vertex group definitions and weights.
    current = body.data
    body.data = old
    del body[BACKUP]
    if SOURCE in body:
        del body[SOURCE]
    if current.users == 0:
        bpy.data.meshes.remove(current)
    context.view_layer.update()


def clearance_report(body, parts, gap_fraction, max_fraction, correct=False):
    """Signed nearest-surface vertex inspection in world/rest coordinates.

    Include inward Solidify thickness, cap movement, and count residual issues.
    This is not full triangle intersection detection or dynamic collision solving.
    """
    rest_armature(body, parts)
    tree, height = closed_body_tree(body)
    if not (0 <= gap_fraction <= .03 and 0 <= max_fraction <= .10):
        raise ValueError("Clearance or correction limit is outside the supported range")
    gap, cap = gap_fraction*height, max_fraction*height
    tolerance = max(height*1e-6, 1e-8)
    garments = [o for o in parts if o.get("image2human_layer") == "Clothing"]
    if not garments:
        raise ValueError("No clothing layers found")
    items = []
    changes = []
    for obj in garments:
        if not obj.data.vertices or len(obj.data.vertices) > MAX_VERTICES:
            raise ValueError("Garment must have 1–500,000 vertices")
        if correct and (obj.library or obj.data.library or obj.data.users > 1 or obj.data.shape_keys):
            raise ValueError("Make garment mesh data single-user, local and free of shape keys before correcting")
        inv = obj.matrix_world.inverted()
        points = world_vertices(obj)
        if not all(math.isfinite(x) for p in points for x in p):
            raise ValueError("Garment contains nonfinite coordinates")
        scale = max(obj.matrix_world.to_scale())
        inward = sum(abs(m.thickness) * (1.-math.copysign(1.,m.thickness)*m.offset)*.5*scale
                     for m in obj.modifiers if m.type == "SOLIDIFY" and m.show_viewport)
        target = gap + inward
        before = inside = corrected = remaining = 0
        minimum = minimum_after = math.inf
        max_move = 0.
        for i, point in enumerate(points):
            near, normal, _, _ = tree.find_nearest(point)
            if near is None:
                raise ValueError("Body surface query failed")
            distance = (point-near).dot(normal) - inward
            minimum = min(minimum, distance)
            if distance < -tolerance:
                inside += 1
            if distance < gap-tolerance:
                before += 1
                dest = near + normal*target
                movement = (dest-point).length
                if correct and cap > 0 and movement <= cap:
                    # Recheck after the move; a nearby second surface may block it.
                    other, other_normal, _, _ = tree.find_nearest(dest)
                    if other is not None and (dest-other).dot(other_normal)-inward >= gap-tolerance:
                        changes.append((obj, i, inv @ dest))
                        corrected += 1
                        max_move = max(max_move, movement)
                        minimum_after = min(minimum_after, (dest-other).dot(other_normal)-inward)
                        continue
                remaining += 1
            minimum_after = min(minimum_after, distance)
        items.append(dict(name=obj.name, vertices=len(points), inside_vertices=inside, below_clearance=before,
                          corrected_vertices=corrected, remaining_below_clearance=remaining,
                          min_signed_gap_before_world=float(minimum), min_signed_gap_after_world=float(minimum_after),
                          max_displacement_world=float(max_move), target_gap_world=float(gap)))
    # Apply only after all meshes validate; do not partially correct a group.
    for obj, index, position in changes:
        obj.data.vertices[index].co = position
    if changes:
        for obj in garments:
            obj.data.update()
    return items


def status_report(operator, context, correct=False):
    try:
        body, parts = selected_body(context)
        s = context.scene.image2fbx
        items = clearance_report(body, parts, s.clearance/100, s.max_clearance_adjustment/100, correct)
        import json
        report = bpy.data.texts.new(body.name + " Garment clearance")
        report.write(json.dumps(dict(method="rest-mesh signed vertex distance; not triangle intersection or cloth simulation",
                                     items=items), indent=2))
        remaining = sum(i["remaining_below_clearance"] for i in items)
        moved = sum(i["corrected_vertices"] for i in items)
        operator.report({"WARNING"} if remaining else {"INFO"},
                        f"{moved} vertices corrected; {remaining} below clearance. Report: {report.name}")
        return {"FINISHED"}
    except Exception as exc:
        operator.report({"ERROR"}, str(exc))
        return {"CANCELLED"}


class FitTemplateBody(bpy.types.Operator):
    bl_idname = "image2fbx.fit_template_body"
    bl_label = "Fit selected template body"
    bl_description = "Adopt a fitted copy of an unrigged template; retain the original proxy for restoration"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            body, parts = selected_body(context)
            s = context.scene.image2fbx
            fit_template(context, body, parts, s.body_template, s.align_template)
            self.report({"WARNING"}, "Template adopted with its own UV/materials. Review pose, fit, weights and garment clearance.")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class RestoreProxy(bpy.types.Operator):
    bl_idname = "image2fbx.restore_body_proxy"
    bl_label = "Restore original body proxy"
    bl_description = "Restore the original mesh; garment edits are not reverted"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            body, parts = selected_body(context)
            rest_armature(body, parts)
            restore_proxy(context, body)
            self.report({"INFO"}, "Original proxy restored. Garment edits were retained.")
            return {"FINISHED"}
        except Exception as exc:
            self.report({"ERROR"}, str(exc))
            return {"CANCELLED"}


class InspectClearance(bpy.types.Operator):
    bl_idname = "image2fbx.inspect_clearance"
    bl_label = "Inspect garment clearance"

    def execute(self, context):
        return status_report(self, context)


class CorrectClearance(bpy.types.Operator):
    bl_idname = "image2fbx.correct_clearance"
    bl_label = "Correct garment clearance (bounded)"
    bl_description = "Move offending rest-mesh garment vertices by at most the configured limit; report any remaining issues"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        return status_report(self, context, correct=True)


classes = (FitTemplateBody, RestoreProxy, InspectClearance, CorrectClearance)
