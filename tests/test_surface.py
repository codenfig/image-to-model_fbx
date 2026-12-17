"""Check bounded geometry smoothing without changing UVs or topology."""
import sys
from pathlib import Path
import bpy
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"addon"))
from image_to_model_fbx import human

bpy.ops.mesh.primitive_uv_sphere_add(segments=32,ring_count=16)
obj=bpy.context.object
mesh=obj.data
mesh.vertices[50].co *= 1.12
before=np.array([tuple(v.co) for v in mesh.vertices])
uv=[tuple(x.uv) for x in mesh.uv_layers.active.data]
faces=[tuple(p.vertices) for p in mesh.polygons]
human.refine([obj],3)
after=np.array([tuple(v.co) for v in mesh.vertices])
motion=np.linalg.norm(after-before,axis=1)
assert np.isfinite(after).all()
assert motion.max()>1e-4
assert motion.max()<=.006*np.linalg.norm(np.ptp(before,axis=0))+1e-6
assert uv==[tuple(x.uv) for x in mesh.uv_layers.active.data]
assert faces==[tuple(p.vertices) for p in mesh.polygons]
assert all(p.use_smooth for p in mesh.polygons)
# A split, closed tetrahedron has duplicate atlas seam vertices, not open boundaries.
m=bpy.data.meshes.new("split tetrahedron")
corners=[(0,0,0),(1,0,0),(0,1,0),(0,0,1)]
triangles=[(0,2,1),(0,1,3),(0,3,2),(1,2,3)]
verts=[corners[i] for t in triangles for i in t]
m.from_pydata(verts,[],[(i,i+1,i+2) for i in range(0,12,3)])
human.polish(m,3)
for i in range(4):
    copies=[m.vertices[j].co for j,v in enumerate(verts) if v==corners[i]]
    assert all((c-copies[0]).length<1e-7 for c in copies)
# Open triangle boundary must stay fixed.
m=bpy.data.meshes.new("open triangle")
m.from_pydata(corners[:3],[],[(0,1,2)])
human.polish(m,3)
assert [tuple(v.co) for v in m.vertices]==corners[:3]
print("SURFACE POLISH PASSED")
