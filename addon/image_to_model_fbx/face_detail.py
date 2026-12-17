"""Reference-guided facial color projection onto an existing UV atlas.

Only front-visible head texels are changed. This is texture enhancement, not
eye geometry reconstruction or a facial animation rig.
"""
from pathlib import Path
import numpy as np
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree


def image_array(image):
    w,h=image.size
    pixels=np.empty(w*h*4,dtype=np.float32)
    image.pixels.foreach_get(pixels)
    return pixels.reshape(h,w,4)


def ramp(x):
    x=np.clip(x,0,1)
    return x*x*(3-2*x)


def foreground(reference):
    """TripoSR input.png is an RGB foreground composited over neutral gray."""
    rgb=reference[:,:,:3]
    bg=np.median(np.concatenate((rgb[0],rgb[-1],rgb[:,0],rgb[:,-1])),axis=0)
    if np.max(bg)-np.min(bg)>.12 or np.max(abs(bg-.5))>.30:
        return None
    mask=np.max(abs(rgb-bg),axis=2)>.095
    y,x=np.where(mask)
    if len(x)<reference.shape[0]*reference.shape[1]*.025:
        return None
    bounds=np.array([x.min(),y.min(),x.max(),y.max()],dtype=float)
    if min(bounds[2:]-bounds[:2])<20: return None
    # Background removal and square framing should leave a margin on each edge.
    if x.min()==0 or y.min()==0 or x.max()==rgb.shape[1]-1 or y.max()==rgb.shape[0]-1:
        return None
    return mask,bounds


def blend_atlas(obj, atlas, reference, head_base, strength):
    """Return (new RGBA pixels, changed count). Never modifies its inputs."""
    info=foreground(reference)
    if info is None: return atlas,0
    mask,box=info
    mesh=obj.data
    world=np.array([tuple(obj.matrix_world @ v.co) for v in mesh.vertices],dtype=np.float64)
    if len(world)<20 or not mesh.uv_layers: return atlas,0
    lo,hi=world.min(axis=0),world.max(axis=0)
    height=hi[2]-lo[2]
    if height<1e-6: return atlas,0
    head_height=hi[2]-head_base
    if not .12*height<head_height<.55*height: return atlas,0
    head=world[world[:,2]>head_base+head_height*.07]
    if len(head)<12: return atlas,0
    hx0,hx1=np.quantile(head[:,0],[.01,.99])
    if hx1-hx0<height*.05: return atlas,0
    # Match the upper foreground/head independently of hand span.
    src_base=box[1]+(head_base-lo[2])/height*(box[3]-box[1])
    y0=int(np.clip(src_base+(box[3]-src_base)*.07,0,len(mask)-1))
    _,xs=np.where(mask[y0:int(box[3])+1])
    if len(xs)<25: return atlas,0
    sx0,sx1=np.quantile(xs,[.01,.99])
    if sx1-sx0<12: return atlas,0
    if (sx1-sx0)/max(box[3]-src_base,1)<.25: return atlas,0
    # A frontal head texture pass only; fade at hairline, jaw and both sides.
    center=(hx0+hx1)/2
    half=(hx1-hx0)/2
    mesh.calc_loop_triangles()
    uv=mesh.uv_layers.active.data
    tree=BVHTree.FromPolygons([Vector(v) for v in world],[tuple(p.vertices) for p in mesh.polygons])
    ah,aw=atlas.shape[:2]
    rh,rw=reference.shape[:2]
    out=atlas.copy()
    changed=np.zeros((ah,aw),dtype=bool)
    margin=max(height,1)
    for tri in mesh.loop_triangles:
        p=world[list(tri.vertices)]
        if p[:,2].max()<head_base or p[:,2].min()>hi[2]: continue
        if p[:,0].min()>hx1 or p[:,0].max()<hx0: continue
        n=np.cross(p[1]-p[0],p[2]-p[0])
        frontal=-n[1]/max(np.linalg.norm(n),1e-12)
        if frontal<.30: continue
        coords=np.array([tuple(uv[i].uv) for i in tri.loops])*[aw,ah]-.5
        low=np.maximum(np.ceil(coords.min(axis=0)).astype(int),0)
        high=np.minimum(np.floor(coords.max(axis=0)).astype(int),[aw-1,ah-1])
        if np.any(high<low): continue
        u,v=np.meshgrid(np.arange(low[0],high[0]+1),np.arange(low[1],high[1]+1))
        a,b=coords[1]-coords[0],coords[2]-coords[0]
        det=a[0]*b[1]-a[1]*b[0]
        if abs(det)<1e-9: continue
        dx,dy=u-coords[0,0],v-coords[0,1]
        t=(dx*b[1]-dy*b[0])/det
        q=(a[0]*dy-a[1]*dx)/det
        good=(t>=-1e-6)&(q>=-1e-6)&(t+q<=1+1e-6)
        if not good.any(): continue
        u,v=u[good],v[good]
        xyz=p[0]+t[good,None]*(p[1]-p[0])+q[good,None]*(p[2]-p[0])
        z=(xyz[:,2]-head_base)/head_height
        edge=np.abs((xyz[:,0]-center)/half)
        weight=(ramp((z-.06)/.18)*ramp((.95-z)/.18)*
                ramp((.88-edge)/.27)*ramp((frontal-.30)/.35)*strength)
        x=(xyz[:,0]-hx0)/(hx1-hx0)*(sx1-sx0)+sx0
        y=src_base+z*(box[3]-src_base)
        valid=(weight>.015)&(x>=0)&(x<rw-1)&(y>=0)&(y<rh-1)
        if not valid.any(): continue
        u,v,xyz,x,y,weight=(i[valid] for i in (u,v,xyz,x,y,weight))
        xx=np.floor(x).astype(int); yy=np.floor(y).astype(int)
        # Avoid copying background or antialiased silhouette edges.
        valid=mask[yy,xx]&mask[yy+1,xx]&mask[yy,xx+1]&mask[yy+1,xx+1]
        if not valid.any(): continue
        u,v,xyz,x,y,weight,xx,yy=(i[valid] for i in (u,v,xyz,x,y,weight,xx,yy))
        # Reject occluded texels, including the rear of ears and hair.
        visible=[]
        for pos in xyz:
            hit=tree.ray_cast(Vector((pos[0],lo[1]-margin,pos[2])),Vector((0,1,0)))[0]
            visible.append(hit is not None and abs(hit.y-pos[1])<height*.005)
        visible=np.asarray(visible,dtype=bool)
        if not visible.any(): continue
        u,v,x,y,weight,xx,yy=(i[visible] for i in (u,v,x,y,weight,xx,yy))
        fx=(x-xx)[:,None];fy=(y-yy)[:,None]
        rgb=(reference[yy,xx,:3]*(1-fx)*(1-fy)+reference[yy,xx+1,:3]*fx*(1-fy)+
             reference[yy+1,xx,:3]*(1-fx)*fy+reference[yy+1,xx+1,:3]*fx*fy)
        # A gross color mismatch is likely wrong registration. Retain original
        # where both the projected and reconstructed colors disagree strongly.
        delta=np.mean(abs(rgb-atlas[v,u,:3]),axis=1)
        weight*=1-.70*ramp((delta-.35)/.35)
        out[v,u,:3]=atlas[v,u,:3]*(1-weight[:,None])+rgb*weight[:,None]
        changed[v,u]=weight>.025
    count=int(changed.sum())
    return (out,count) if count>=16 else (atlas,0)


def enhance(obj, folder, head_base, strength):
    reference_path=Path(folder)/"input.png"
    texture_path=Path(folder)/"texture.png"
    if not reference_path.is_file() or not texture_path.is_file():
        return 0
    if not obj.data.materials: return 0
    mat=obj.data.materials[0]
    if not mat or not mat.use_nodes: return 0
    node=next((n for n in mat.node_tree.nodes if n.type=="TEX_IMAGE" and n.image),None)
    if node is None: return 0
    source=bpy.data.images.load(str(reference_path),check_existing=False)
    enhanced=None
    try:
        pixels,count=blend_atlas(obj,image_array(node.image),image_array(source),head_base,strength)
        if not count: return 0
        enhanced=bpy.data.images.load(str(texture_path),check_existing=False)
        enhanced.pixels.foreach_set(pixels.ravel())
        enhanced.update()
        enhanced.filepath_raw=str(Path(folder)/"face_detail.png")
        enhanced.file_format="PNG"
        enhanced.save()
        enhanced.pack()
        node.image=enhanced
        enhanced=None
        return count
    finally:
        bpy.data.images.remove(source)
        if enhanced is not None: bpy.data.images.remove(enhanced)
