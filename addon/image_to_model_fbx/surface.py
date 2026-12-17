"""UV-safe surface finishing: two-pass Taubin smoothing, seam aware."""
import numpy as np


def polish(mesh, iterations):
    """Smooth positions in place; retain topology, UV loops and attributes.

    Equal-position atlas seam vertices are treated as one sample so they do not
    diverge. True open boundaries are pinned. Limit total motion to 0.6% of the
    bounding-box diagonal; negative second pass reduces shrinkage.
    """
    count=len(mesh.vertices)
    if iterations<=0 or count<3 or not mesh.edges: return
    raw=np.empty(count*3,dtype=np.float64)
    mesh.vertices.foreach_get("co",raw)
    raw=raw.reshape(-1,3)
    extent=float(np.linalg.norm(np.ptp(raw,axis=0)))
    if not np.isfinite(extent) or extent<1e-10: return
    tol=max(extent*1e-7,1e-10)
    keys=np.round((raw-raw.min(axis=0))/tol).astype(np.int64)
    _,inverse=np.unique(keys,axis=0,return_inverse=True)
    inverse=inverse.reshape(-1)
    n=int(inverse.max())+1
    base=np.zeros((n,3),dtype=np.float64)
    np.add.at(base,inverse,raw)
    nums=np.bincount(inverse,minlength=n)
    base/=nums[:,None]
    flat=np.empty(len(mesh.edges)*2,dtype=np.int32)
    mesh.edges.foreach_get("vertices",flat)
    edges=np.sort(inverse[flat.reshape(-1,2)],axis=1)
    unique,edge_index=np.unique(edges,axis=0,return_inverse=True)
    edge_index=edge_index.reshape(-1)
    # Face incidence across duplicate UV seam edges determines real boundary.
    loop_edges=np.empty(len(mesh.loops),dtype=np.int32)
    mesh.loops.foreach_get("edge_index",loop_edges)
    incidents=np.bincount(edge_index[loop_edges],minlength=len(unique))
    boundary=np.zeros(n,dtype=bool)
    border=unique[incidents!=2]
    if len(border): boundary[border.reshape(-1)]=True
    adj=unique[unique[:,0]!=unique[:,1]]
    if not len(adj): return
    a,b=adj[:,0],adj[:,1]
    degree=np.bincount(np.concatenate((a,b)),minlength=n)
    valid=(degree>0)&~boundary
    points=base.copy()
    for _ in range(int(iterations)):
        for amount in (.4,-.42):
            neighbors=np.zeros_like(points)
            np.add.at(neighbors,a,points[b]);np.add.at(neighbors,b,points[a])
            delta=neighbors[valid]/degree[valid,None]-points[valid]
            points[valid]+=amount*delta
    delta=points-base
    lengths=np.linalg.norm(delta,axis=1)
    factor=np.minimum(1,(extent*.006)/np.maximum(lengths,1e-12))
    polished=raw+delta[inverse]*factor[inverse,None]
    mesh.vertices.foreach_set("co",polished.astype(np.float32).ravel())
    mesh.update()
