"""Template adoption, reversible source mesh and bounded garment clearance."""
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import human, layers, template_fit as fit


def ring(name, n, rings, radius, height):
    verts = [(radius*math.cos(i*2*math.pi/n), .8*radius*math.sin(i*2*math.pi/n), j*height/(rings-1))
             for j in range(rings) for i in range(n)]
    faces = [tuple(reversed(range(n)))]
    for j in range(rings-1):
        for i in range(n):
            k = (i+1)%n
            faces.append((j*n+i, j*n+k, (j+1)*n+k, (j+1)*n+i))
    faces.append(tuple(range((rings-1)*n, rings*n)))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def coords(mesh):
    return np.array([tuple(v.co) for v in mesh.vertices])


def weights(mesh, obj):
    return [{obj.vertex_groups[g.group].name:g.weight for g in v.groups} for v in mesh.vertices]


addon.register()
try:
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    ctx = bpy.context
    s = ctx.scene.image2fbx
    body = ring("Original generated", 16, 15, .25, 1.8)
    body["image2human"] = True
    mat = bpy.data.materials.new("Original")
    body.data.materials.append(mat)
    body.data.uv_layers.new(name="Original UV")
    arm = human.rig(ctx, body, [])
    mask = np.zeros((100,80), np.uint8)
    mask[5:95,10:70] = 11
    mask[5:25,10:70] = 2
    mask[34:70,10:70] = 4
    parts = layers.make_layers(ctx, body, mask, .006, .003, False, arm)
    hair = next(p for p in parts if p.get("image2human_layer") == "Hair")
    cloth = next(p for p in parts if p.get("image2human_layer") == "Clothing")
    original = body.data
    original_lo, original_hi = fit.point_bounds(fit.world_vertices(body))
    old_coords, old_weights = coords(original), weights(original, body)
    old_groups = [g.name for g in body.vertex_groups]
    cloth_coords, hair_coords = coords(cloth.data), coords(hair.data)
    template = ring("Template", 24, 17, .20, 1.6)
    template.location = (3, 2, .8)
    template.scale = (1.1, 1.1, 1.1)
    template.data.materials.append(bpy.data.materials.new("Template mesh material"))
    override = bpy.data.materials.new("Template object material")
    template.material_slots[0].link = "OBJECT"
    template.material_slots[0].material = override
    template.data.uv_layers.new(name="Template UV")
    # A morph plus foreign vertex group must be baked into the copy, not
    # into the original shape keys or rig group layout.
    basis = template.shape_key_add(name="Basis")
    shape = template.shape_key_add(name="Morph")
    for v in shape.data:
        v.co.x *= .90
    shape.value = .5
    foreign = template.vertex_groups.new(name="Foreign")
    foreign.add([0,1,2],.7,"REPLACE")
    ctx.view_layer.update()
    template_data = template.data
    template_coords = coords(template_data)
    template_matrix = template.matrix_world.copy()
    s.body_template = template
    s.align_template = True
    human.select_only(ctx, [body])
    # Adoption requires an existing shared rig so the original backup
    # cannot become an unweighted body after rigging the replacement.
    unrigged = ring("Unrigged",16,15,.25,1.8)
    unrigged_parts = layers.make_layers(ctx,unrigged,mask,.006,.003)
    try:
        fit.fit_template(ctx,unrigged,unrigged_parts,template)
    except ValueError as exc:
        assert "Rig the layered character" in str(exc)
    else:
        raise AssertionError("Unrigged template adoption accepted")
    for item in unrigged_parts:
        bpy.data.objects.remove(item,do_unlink=True)
    # Invalid candidate is rejected without a backup or mutation.
    open_mesh = bpy.data.meshes.new("Open template")
    open_mesh.from_pydata([(0,0,0),(1,0,0),(0,1,1)],[],[(0,1,2)])
    open_obj = bpy.data.objects.new("Open template", open_mesh)
    ctx.collection.objects.link(open_obj)
    try:
        fit.fit_template(ctx, body, parts, open_obj)
    except ValueError:
        pass
    else:
        raise AssertionError("Open template was accepted")
    assert body.data == original and fit.BACKUP not in body
    # Manual mode will not silently adopt a template far from the character.
    try:
        fit.fit_template(ctx, body, parts, template, align=False)
    except ValueError:
        pass
    else:
        raise AssertionError("Non-overlapping template accepted")
    assert body.data == original and fit.BACKUP not in body
    # A genuinely aligned manual template is adopted without height scaling.
    template.location = (0,0,0)
    template.scale = (1,1,1)
    ctx.view_layer.update()
    fit.fit_template(ctx, body, parts, template, align=False)
    mlo,mhi = fit.point_bounds(fit.world_vertices(body))
    assert abs(mhi.z-mlo.z-1.6) < 1e-5
    fit.restore_proxy(ctx,body)
    template.matrix_world = template_matrix
    ctx.view_layer.update()
    assert body.data == original and fit.BACKUP not in body
    assert set(p for p in ctx.scene.objects if p.get("image2human_group")) == set(parts)
    # Pose changes must not accidentally bake animation into rest coordinates.
    arm.pose.bones["CTRL_root"].location.z += .1
    ctx.view_layer.update()
    try:
        fit.fit_template(ctx, body, parts, template)
    except ValueError:
        pass
    else:
        raise AssertionError("Posed rig was accepted")
    arm.pose.bones["CTRL_root"].location = (0,0,0)
    ctx.view_layer.update()
    assert bpy.ops.image2fbx.fit_template_body() == {"FINISHED"}
    assert body.data != original and body.get(fit.BACKUP) == original
    assert body.parent == arm and body.get("image2human_layer") == "Body proxy"
    assert len(body.data.vertices) == len(template_data.vertices)
    assert body.data.uv_layers.get("Template UV") and body.data.materials[0] == override
    assert [g.name for g in body.vertex_groups] == old_groups
    assert all(abs(sum(v.values())-1) < 1e-5 for v in weights(body.data, body))
    assert all("Foreign" not in v for v in weights(body.data, body))
    assert template.data == template_data and template.matrix_world == template_matrix
    assert template.data.shape_keys.key_blocks["Morph"].value == .5
    assert template.vertex_groups.get("Foreign")
    assert template.material_slots[0].link == "OBJECT" and template.material_slots[0].material == override
    np.testing.assert_array_equal(coords(template.data), template_coords)
    np.testing.assert_array_equal(coords(cloth.data), cloth_coords)
    np.testing.assert_array_equal(coords(hair.data), hair_coords)
    lo, hi = fit.point_bounds(fit.world_vertices(body))
    assert abs(lo.z-original_lo.z) < 1e-6 and abs(hi.z-original_hi.z) < 1e-5
    # Verify morph was baked, followed by uniform height matching.
    assert abs((hi.x-lo.x)*.5 - .20*.95*(original_hi.z-original_lo.z)/1.6) < 1e-5
    assert set(layers.expand_selection(ctx,[cloth])) == set(parts)
    # Push two vertices under the fitted body: one within cap, one too deep.
    tree, height = fit.closed_body_tree(body)
    inverse = cloth.matrix_world.inverted()
    for index, amount in ((0,.01),(5,.12)):
        point = cloth.matrix_world @ cloth.data.vertices[index].co
        near, normal, _, _ = tree.find_nearest(point)
        cloth.data.vertices[index].co = inverse @ (near-normal*amount)
    cloth.data.update()
    before = coords(cloth.data)
    # A shared garment mesh must not be modified by correction.
    shared = bpy.data.objects.new("Shared garment data",cloth.data)
    ctx.collection.objects.link(shared)
    try:
        fit.clearance_report(body,parts,.006,.03,True)
    except ValueError:
        pass
    else:
        raise AssertionError("Shared garment data was modified")
    bpy.data.objects.remove(shared,do_unlink=True)
    np.testing.assert_array_equal(coords(cloth.data),before)
    report = fit.clearance_report(body,parts,.006,.03,False)
    assert report[0]["inside_vertices"] >= 2
    np.testing.assert_array_equal(coords(cloth.data),before)
    s.clearance = .6
    s.max_clearance_adjustment = 0
    assert bpy.ops.image2fbx.correct_clearance() == {"FINISHED"}
    np.testing.assert_array_equal(coords(cloth.data),before)
    s.max_clearance_adjustment = 3
    assert bpy.ops.image2fbx.inspect_clearance() == {"FINISHED"}
    assert bpy.ops.image2fbx.correct_clearance() == {"FINISHED"}
    result = fit.clearance_report(body,parts,.006,.03,False)[0]
    assert result["inside_vertices"] < report[0]["inside_vertices"]
    assert result["remaining_below_clearance"] >= 1
    movement = np.linalg.norm(coords(cloth.data)[0]-before[0])
    assert .01 < movement <= height*.03+1e-6
    np.testing.assert_array_equal(coords(cloth.data)[5],before[5])
    np.testing.assert_array_equal(coords(hair.data),hair_coords)
    # FBX includes the replacement body and shells, not the user template.
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)/"template.fbx"
        human.select_only(ctx,[cloth])
        assert bpy.ops.image2fbx.export(filepath=str(path)) == {"FINISHED"}
        before_objects = set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(path))
        imported = [o for o in bpy.data.objects if o not in before_objects]
        assert len([o for o in imported if o.type == "MESH"]) == len(parts)
        assert any(o.type=="MESH" and len(o.data.vertices)==len(template_data.vertices) for o in imported)
        assert any(o.type=="ARMATURE" and "hair_secondary" in o.data.bones for o in imported)
        # A persistent backup reference must survive a save/reload and rename.
        original.name = "Renamed proxy backup"
        name = body.name
        saved = str(Path(tmp)/"template.blend")
        bpy.ops.wm.save_as_mainfile(filepath=saved)
        bpy.ops.wm.open_mainfile(filepath=saved)
        body = bpy.data.objects[name]
        assert body[fit.BACKUP].name == "Renamed proxy backup"
        human.select_only(bpy.context,[body])
        assert bpy.ops.image2fbx.restore_body_proxy() == {"FINISHED"}
        assert fit.BACKUP not in body and fit.SOURCE not in body
        assert body.data.uv_layers.get("Original UV")
        assert [g.name for g in body.vertex_groups] == old_groups
        assert weights(body.data,body) == old_weights
        np.testing.assert_array_equal(coords(body.data),old_coords)
    print("TEMPLATE FIT, BOUNDED CLEARANCE AND PERSISTENT RESTORE PASSED")
finally:
    addon.unregister()
