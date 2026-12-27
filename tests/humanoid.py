"""A smooth textured A-pose or T-pose humanoid for tests. Faces -Y, 1.8 m tall."""
import bpy
import numpy as np
from mathutils import Vector


def _limb(points, radius):
    for a, b in zip(points, points[1:]):
        a, b = Vector(a), Vector(b)
        bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=radius, depth=(b - a).length, location=(a + b) / 2,
                                            rotation=(b - a).to_track_quat("Z", "Y").to_euler())
        for end in (a, b):
            bpy.ops.mesh.primitive_uv_sphere_add(segments=20, ring_count=12, radius=radius, location=end)


def build(pose="A", voxel=.018):
    before = set(bpy.data.objects)
    _limb([(0, 0, .95), (0, 0, 1.12), (0, 0, 1.32)], .135)
    _limb([(0, 0, 1.40), (0, 0, 1.52)], .055)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=.125, location=(0, -.01, 1.675))
    for side in (1, -1):
        arm = ([(.13, 0, 1.38), (.33, .01, 1.16), (.50, -.01, .96), (.56, -.02, .89)] if pose == "A" else
               [(.13, 0, 1.38), (.42, .01, 1.38), (.68, 0, 1.38), (.80, 0, 1.38)])
        _limb([(x * side, y, z) for x, y, z in arm], .048)
        _limb([(.10 * side, 0, .92), (.115 * side, -.01, .50), (.12 * side, .02, .10)], .072)
        _limb([(.12 * side, .02, .055), (.125 * side, -.15, .05)], .05)
    parts = [o for o in bpy.data.objects if o not in before]
    for obj in bpy.context.selected_objects:
        obj.select_set(False)
    for obj in parts:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.join()
    obj = bpy.context.object
    obj.name = "Humanoid"
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    obj.data.remesh_voxel_size = voxel
    bpy.ops.object.voxel_remesh()
    points = np.empty(len(obj.data.vertices) * 3)
    obj.data.vertices.foreach_get("co", points)
    points = points.reshape(-1, 3)
    layer = obj.data.uv_layers.new(name="UVMap")
    corners = np.empty(len(obj.data.loops), dtype=np.int32)
    obj.data.loops.foreach_get("vertex_index", corners)
    low, size = points.min(0), np.ptp(points, axis=0)
    flat = (points[corners][:, [0, 2]] - low[[0, 2]]) / size[[0, 2]]
    layer.data.foreach_set("uv", flat.astype(np.float32).ravel())
    image = bpy.data.images.new("Humanoid texture", 128, 128)
    v, u = np.mgrid[0:128, 0:128] / 127
    pixels = np.ones((128, 128, 4), np.float32)
    pixels[..., :3] = np.where(v[..., None] > .84, (.85, .6, .45), np.where(v[..., None] > .5, (.2, .4, .75), (.25, .22, .3)))
    pixels[..., :3] *= (.8 + .2 * ((u * 24).astype(int) % 2))[..., None]
    image.pixels.foreach_set(pixels.ravel())
    image.pack()
    material = bpy.data.materials.new("Humanoid")
    material.use_nodes = True
    node = material.node_tree.nodes.new("ShaderNodeTexImage")
    node.image = image
    material.node_tree.links.new(node.outputs["Color"], material.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
    obj.data.materials.clear()
    obj.data.materials.append(material)
    obj["image2human"] = True
    return obj
