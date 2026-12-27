"""Clean-up of reconstructed meshes: weld, drop floating debris, reduce, LODs."""
import bmesh
import bpy
import numpy as np


def components(count, edges):
    """Label connected vertices (pure numpy label propagation with pointer jumping)."""
    label = np.arange(count)
    if not len(edges):
        return label
    a, b = edges[:, 0], edges[:, 1]
    while True:
        la, lb = label[a], label[b]
        low = np.minimum(la, lb)
        new = label.copy()
        np.minimum.at(new, la, low)
        np.minimum.at(new, lb, low)
        while True:
            jumped = new[new]
            if np.array_equal(jumped, new):
                break
            new = jumped
        if np.array_equal(new, label):
            return label
        label = new


def debris_vertices(points, edges, triangles_per_vertex, share=.01, span=.12):
    """Vertices of pieces that are both tiny in area of mesh and small in size.

    Both tests must agree: a sword or a floating accessory has few faces but a real span.
    """
    label = components(len(points), edges)
    unique, piece = np.unique(label, return_inverse=True)
    piece = piece.reshape(-1)
    if len(unique) < 2:
        return np.zeros(len(points), bool)
    size = np.bincount(piece, weights=triangles_per_vertex, minlength=len(unique))
    lo = np.full((len(unique), 3), np.inf)
    hi = np.full((len(unique), 3), -np.inf)
    np.minimum.at(lo, piece, points)
    np.maximum.at(hi, piece, points)
    largest = int(size.argmax())
    reference = np.linalg.norm(hi[largest] - lo[largest])
    junk = (size < share * size[largest]) & (np.linalg.norm(hi - lo, axis=1) < span * reference)
    junk[largest] = False
    return junk[piece]


def tidy(obj):
    """Weld coincident vertices (UVs are per corner, so seams survive) and drop debris.

    Returns the number of loose pieces' vertices removed.
    """
    mesh = obj.data
    if not mesh.polygons:
        return 0
    if mesh.has_custom_normals:
        # Stored normals no longer fit once vertices are merged or moved.
        with bpy.context.temp_override(object=obj, active_object=obj, selected_editable_objects=[obj]):
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
    extent = max(obj.dimensions) / max(max(abs(s) for s in obj.scale), 1e-12)
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=max(extent * 1e-6, 1e-9))
        bm.verts.ensure_lookup_table()
        bm.verts.index_update()
        points = np.array([v.co[:] for v in bm.verts], dtype=np.float64)
        edges = np.array([(e.verts[0].index, e.verts[1].index) for e in bm.edges], dtype=np.int64).reshape(-1, 2)
        weight = np.array([len(v.link_faces) for v in bm.verts], dtype=np.float64)
        junk = debris_vertices(points, edges, weight)
        removed = int(junk.sum())
        if removed:
            bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.flatnonzero(junk)], context="VERTS")
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()
    return removed


def triangle_count(obj):
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def reduce(obj, target):
    """Collapse to about `target` triangles, keeping UVs, materials and skin weights."""
    now = triangle_count(obj)
    if target <= 0 or now <= target:
        return now
    modifier = obj.modifiers.new("Image2Human reduce", "DECIMATE")
    modifier.ratio = target / now
    modifier.use_collapse_triangulate = True
    while obj.modifiers[0] != modifier:  # before any armature deformation
        obj.modifiers.move(len(obj.modifiers) - 1 if obj.modifiers[-1] == modifier else
                           list(obj.modifiers).index(modifier), 0)
    others = [(m, m.show_viewport) for m in obj.modifiers if m != modifier]
    for m, _ in others:
        m.show_viewport = False
    try:
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        new = bpy.data.meshes.new_from_object(evaluated, preserve_all_data_layers=True,
                                              depsgraph=bpy.context.evaluated_depsgraph_get())
    finally:
        obj.modifiers.remove(modifier)
        for m, shown in others:
            m.show_viewport = shown
    old, name = obj.data, obj.data.name
    obj.data = new
    if old.users == 0:
        bpy.data.meshes.remove(old)
    new.name = name
    return triangle_count(obj)


def make_lods(obj, ratios=(.5, .25)):
    """Lighter copies named *_LOD1, *_LOD2 sharing the rig. The caller removes them."""
    copies = []
    for level, ratio in enumerate(ratios, 1):
        copy = obj.copy()
        copy.data = obj.data.copy()
        copy.name = f"{obj.name}_LOD{level}"
        for collection in obj.users_collection:
            collection.objects.link(copy)
        bpy.context.view_layer.update()
        reduce(copy, max(int(triangle_count(obj) * ratio), 4))
        copies.append(copy)
    return copies
