"""Fused T-pose fixture: split without ONNX, independently select, mask and export."""
import struct
import zlib
import sys
import tempfile
import shutil
import time
from pathlib import Path
from types import SimpleNamespace
import bpy
import numpy as np

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
import image_to_model_fbx as addon
from image_to_model_fbx import human, layers, layer_tools


def silhouette():
    """One closed connected grid-extruded T-pose silhouette."""
    n=48
    cells=set()
    for j in range(n):
        for i in range(n):
            x=(i+.5)/n-.5
            z=(j+.5)/n
            head=z>=.78 and abs(x)<=.145
            neck=.72<=z<.80 and abs(x)<=.06
            torso=.44<=z<.78 and abs(x)<=.15
            arms=.65<=z<=.745 and abs(x)<=.49
            pelvis=.40<=z<.48 and abs(x)<=.145
            legs=.11<=z<.44 and .035<=abs(x)<=.145
            feet=z<.13 and .022<=abs(x)<=.16
            if head or neck or torso or arms or pelvis or legs or feet:
                cells.add((i,j))
    verts=[]; faces=[]; index={}
    def vertex(i,j,k):
        key=(i,j,k)
        if key not in index:
            index[key]=len(verts)
            verts.append((i/n-.5,-.065 if k==0 else .065,j/n))
        return index[key]
    for i,j in sorted(cells):
        corners=[(i,j),(i+1,j),(i+1,j+1),(i,j+1)]
        front=[vertex(*c,0) for c in corners]
        back=[vertex(*c,1) for c in corners]
        faces.extend([front,list(reversed(back))])
        for k,adj in enumerate([(i,j-1),(i+1,j),(i,j+1),(i-1,j)]):
            if adj not in cells:
                nxt=(k+1)%4
                faces.append([front[nxt],front[k],back[k],back[nxt]])
    return verts,faces


def make_body(name):
    verts,faces=silhouette()
    mesh=bpy.data.meshes.new(name)
    mesh.from_pydata(verts,[],faces);mesh.update()
    body=bpy.data.objects.new(name,mesh)
    bpy.context.collection.objects.link(body)
    body["image2human"]=True
    mat=bpy.data.materials.new(name+" texture")
    mesh.materials.append(mat)
    uv=mesh.uv_layers.new(name="Baked")
    for loop in uv.data: loop.uv=(.2,.8)
    return body


def png(path,rgb):
    h,w,_=rgb.shape
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,h,8,2,0,0,0))+
                     chunk(b"IDAT",zlib.compress(b"".join(b"\0"+row.tobytes() for row in rgb)))+chunk(b"IEND",b""))


class BackgroundContext:
    def __init__(self):
        self.window_manager=SimpleNamespace(event_timer_add=lambda *a,**k: object(),
            modal_handler_add=lambda *a: None,modal_handler_remove=lambda *a:None,
            event_timer_remove=lambda *a: None)
    def __getattr__(self,name): return getattr(bpy.context,name)


class Job:
    automatic=True; reuse_source=False
    _process=_timer=_log=_temp=None
    def report(self,level,msg): print(level,msg)
    def __getattr__(self,name): return getattr(addon.Generate,name).__get__(self,Job)


def verify_parts(parts):
    expected={"Hair","Upper garment","Trousers","Left shoe","Right shoe"}
    assert len(parts)==6,[(p.name,p.get("image2human_item")) for p in parts]
    assert {o.get("image2human_item") for o in parts if o.get("image2human_item")}==expected
    assert len({o.data for o in parts})==6
    assert all(o.get("image2human_layer_method")=="Approximate T-pose regions" for o in parts)
    assert all(o.get("image2human") for o in parts)
    assert len({o.parent for o in parts})==1
    assert "hair_secondary" in parts[0].parent.data.bones


addon.register()
original_output=addon.workflow.output_path
try:
    for o in list(bpy.data.objects): bpy.data.objects.remove(o,do_unlink=True)
    ctx=bpy.context; s=ctx.scene.image2fbx
    assert s.layered and s.layer_source=="AUTO"
    body=make_body("Fused character")
    # A uniformly scaled, translated existing character is also supported.
    body.scale=(1.7,1.7,1.7);body.location=(.4,.2,.1)
    ctx.view_layer.update()
    arm=human.rig(ctx,body,[])
    human.select_only(ctx,[body])
    s.last_fbx="/previous/fused.fbx"
    assert bpy.ops.image2fbx.separate_existing()=={"FINISHED"}
    assert not s.last_fbx and "Export Selected FBX" in s.result_warning
    parts=layer_tools.current_group(ctx)
    verify_parts(parts)
    assert all(o.data.uv_layers.get("Baked") for o in parts)
    cloth=next(o for o in parts if o.get("image2human_item")=="Upper garment")
    thick=next(m for m in cloth.modifiers if m.type=="SOLIDIFY")
    assert abs(thick.thickness-.003)<1e-5 # world height 1.7, local height 1
    assert len(body.data.materials)==2
    for item in parts[1:]:
        assert item.parent==arm and item.data!=body.data
    hair=next(o for o in parts if o.get("image2human_item")=="Hair")
    assert bpy.ops.image2fbx.select_layer(item=hair.name)=={"FINISHED"}
    assert ctx.selected_objects==[hair]
    assert bpy.ops.image2fbx.select_layer(item="")=={"FINISHED"}
    assert set(ctx.selected_objects)==set(parts)
    # Selecting one item still exports the complete group.
    assert bpy.ops.image2fbx.select_layer(item=hair.name,isolate=True)=={"FINISHED"}
    assert all(o.hide_get()==(o!=hair) for o in parts)
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp); dest=root/"pieces.fbx"
        assert bpy.ops.image2fbx.export(filepath=str(dest))=={"FINISHED"}
        assert all(o.hide_get()==(o!=hair) for o in parts)
        assert bpy.ops.image2fbx.select_layer(item="")=={"FINISHED"}
        assert not any(o.hide_get() for o in parts)
        before=set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=str(dest))
        imported=[o for o in bpy.data.objects if o not in before]
        assert len([o for o in imported if o.type=="MESH"])==6
        assert any(o.type=="ARMATURE" and "hair_secondary" in o.data.bones for o in imported)
        # Manual exact-palette masks add distinctions beyond ATR upper clothing.
        manual=make_body("Manually labelled")
        label=np.full((96,96),14,dtype=np.uint8)
        label[:12]=2
        label[:4]=1
        label[13:24,35:61]=11
        label[15:18,37:59]=3
        label[25:50,34:48]=4
        label[25:50,48:62]=18
        label[48:55,50:58]=16
        label[55:82]=6
        label[82:,:48]=10
        label[82:,48:]=9
        palette=np.array([layer_tools.PALETTE[i] for i in range(20)],dtype=np.uint8)
        mask=root/"labels.png"
        png(mask,palette[label])
        np.testing.assert_array_equal(layer_tools.read_mask(mask),label)
        s.layer_source="MASK";s.layer_mask=str(mask);s.auto_texture_items=True
        human.select_only(ctx,[manual])
        assert bpy.ops.image2fbx.separate_existing()=={"FINISHED"}
        names={o.get("image2human_item") for o in layer_tools.current_group(ctx)}
        assert {"Upper garment","Outer garment","Hair","Hat","Glasses","Bag","Left shoe","Right shoe","Trousers"}<=names,names
        assert "Texture contrast" not in s.result_warning
        s.auto_texture_items=False
        # An arms-down/box-like mesh must be rejected rather than silently cut.
        bpy.ops.mesh.primitive_cube_add(size=1)
        bad=ctx.object;bad.name="Not a T-pose"
        bad.scale=(.2,.15,1)
        s.layer_source="TPOSE"
        try:
            result=bpy.ops.image2fbx.separate_existing()
        except RuntimeError:
            result={"CANCELLED"}
        assert result=={"CANCELLED"} and "NOT SEPARATED" in s.result_warning
        assert not bad.get("image2human_group")

        # End-to-end default AUTO generation with no external model:
        # the engine fixture returns a connected OBJ, not pre-separated parts.
        source=root/"reference.png"
        png(source,np.full((64,64,3),200,dtype=np.uint8))
        engine=root/"TripoSR";engine.mkdir()
        verts,faces=silhouette()
        # Automatic importer uses source forward X/up Z; write inverse
        # axis conversion (Blender target forward -Y/up Z).
        (engine/"fixture.obj").write_text("\n".join(
            [f"v {-y} {x} {z}" for x,y,z in verts]+["f "+" ".join(str(i+1) for i in f) for f in faces])+"\n")
        (engine/"run.py").write_text("import sys,shutil\nfrom pathlib import Path\na=sys.argv[1:]\n"
            "out=Path(a[a.index('--output-dir')+1])/'0'\nout.mkdir(parents=True)\n"
            "shutil.copyfile(Path(__file__).with_name('fixture.obj'),out/'mesh.obj')\n"
            "shutil.copyfile(a[0],out/'input.png')\n")
        addon.workflow.output_path=lambda image: original_output(image,folder=root/"export")
        s.engine=str(engine);s.python=shutil.which("python3")
        s.layer_source="AUTO";s.layered=True;s.production_python="";s.schp_model=""
        s.quality="FAST";s.texture=False;s.face_detail=0;s.creation_rig=True;s.facing="KEEP"
        s.smoothing=0
        before=set(bpy.data.objects)
        job=Job();job.filepath=str(source)
        bg=BackgroundContext()
        assert job.execute(bg)=={"RUNNING_MODAL"},s.status
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            result=job.modal(bg,SimpleNamespace(type="TIMER"))
            if result in ({"FINISHED"},{"CANCELLED"}):break
            time.sleep(.05)
        else: raise AssertionError("Generation timed out")
        assert result=={"FINISHED"} and "NOT SEPARATED" not in s.result_warning,s.result_warning
        generated=[o for o in bpy.data.objects if o not in before and o.type=="MESH"]
        verify_parts(generated)
        original_upper_faces=next(len(o.data.polygons) for o in generated if o.get("image2human_item")=="Upper garment")
        assert Path(s.last_fbx).is_file()
        # Opt-in automatic contrast refinement during a second real add-on
        # generation job. The fixture engine bakes two coherent colors into
        # its UV atlas; no manual seed selection or parser model is supplied.
        pixels=np.empty((32,32,3),dtype=np.uint8)
        pixels[:,:16]=(25,180,180);pixels[:,16:]=(240,190,130)
        png(engine/"texture.png",pixels)
        lines=[f"v {-y} {x} {z}" for x,y,z in verts]
        # Distinct UV corners for every polygon; each face samples the color
        # of its body-side panel.
        tex=[]; face_lines=[]
        for f in faces:
            u=.25 if sum(verts[i][0] for i in f)/len(f)<0 else .75
            indices=[]
            for k,index in enumerate(f):
                tex.append(f"vt {u+(.015 if k in (1,2) else -.015)} {.5+(.015 if k>=2 else -.015)}")
                indices.append(f"{index+1}/{len(tex)}")
            face_lines.append("f "+" ".join(indices))
        (engine/"fixture.obj").write_text("\n".join(lines+tex+face_lines)+"\n")
        with (engine/"run.py").open("a") as fp:
            fp.write("shutil.copyfile(Path(__file__).with_name('texture.png'),out/'texture.png')\n")
        s.texture=True;s.auto_texture_items=True;s.cloth_physics=False
        s.face_detail=0
        before=set(bpy.data.objects)
        job=Job();job.filepath=str(source)
        assert job.execute(bg)=={"RUNNING_MODAL"},s.status
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            result=job.modal(bg,SimpleNamespace(type="TIMER"))
            if result in ({"FINISHED"},{"CANCELLED"}):break
            time.sleep(.05)
        else: raise AssertionError("Contrast generation timed out")
        assert result=={"FINISHED"},s.result_warning
        generated=[o for o in bpy.data.objects if o not in before and o.type=="MESH"]
        names={o.get("image2human_item") for o in generated}
        assert len(generated)==7 and "Upper garment B" in names,(names,s.result_warning)
        assert "Texture contrast split upper garment" in s.result_warning
        panels=[o for o in generated if o.get("image2human_texture_candidate")]
        assert len(panels)==2 and all(o.data.uv_layers.active for o in panels)
        assert panels[0].data!=panels[1].data and panels[0].parent==panels[1].parent
        assert sum(len(o.data.polygons) for o in panels)==original_upper_faces
        assert Path(s.last_fbx).is_file()
        before=set(bpy.data.objects)
        bpy.ops.import_scene.fbx(filepath=s.last_fbx)
        imported=[o for o in bpy.data.objects if o not in before and o.type=="MESH"]
        assert len(imported)==7 and any("Upper garment B" in o.name for o in imported)
        print("OPT-IN AUTOMATIC CONTRAST GENERATION AND MULTI-MESH FBX ROUND TRIP PASSED")
        print("T-POSE RECOVERY, MANUAL ACCESSORIES, INDIVIDUAL SELECTION AND DEFAULT GENERATION PASSED")
finally:
    addon.workflow.output_path=original_output
    addon.unregister()
