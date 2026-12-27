"""Approximate anatomical fitting to a front-facing human mesh."""
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from . import arm_trace


class Silhouette:
    def __init__(self, obj, lo, hi, nx=80, nz=100):
        self.lo,self.hi=lo,hi
        self.width,self.depth,self.height=hi-lo
        vertices=[obj.matrix_world @ v.co for v in obj.data.vertices]
        polygons=[tuple(p.vertices) for p in obj.data.polygons]
        self.tree=BVHTree.FromPolygons(vertices,polygons)
        self.nx,self.nz=nx,nz
        self.rows=[]
        for iz in range(nz):
            z=(iz+.5)/nz
            row=[]
            for ix in range(nx):
                x=(ix+.5)/nx
                if self.depth_at(x,z) is not None: row.append(x)
            self.rows.append(row)

    def depth_at(self,x,z):
        wx=self.lo.x+self.width*x; wz=self.lo.z+self.height*z
        margin=max(self.height,self.width,1)
        front=self.tree.ray_cast(Vector((wx,self.lo.y-margin,wz)),Vector((0,1,0)))[0]
        back=self.tree.ray_cast(Vector((wx,self.hi.y+margin,wz)),Vector((0,-1,0)))[0]
        if front is None or back is None: return None
        return front.y,back.y

    def row(self,z):
        return self.rows[max(0,min(self.nz-1,int(z*self.nz)))]

    def span(self,z):
        r=self.row(z)
        return (r[-1]-r[0]) if len(r)>1 else 0

    def side_center(self,z,sign,outer=False):
        r=[x for x in self.row(z) if (x-.5)*sign>0]
        if not r: return .5+sign*.12
        if outer:
            # Separate silhouette islands (hands/arms) when visible; otherwise
            # use the outer edge of the half silhouette.
            if sign<0: r.reverse()
            island=[r[-1]]
            for x in reversed(r[:-1]):
                if abs(island[-1]-x)>1.6/self.nx: break
                island.append(x)
            if len(island)<len(r)*.85: return sum(island)/len(island)
            return r[-1]-sign*max(.025,abs(r[-1]-r[0])*.18)
        return (min(r)+max(r))/2

    def snap(self,x,z,depth_bias=0):
        x=max(0,min(1,x));z=max(.005,min(.995,z))
        hit=self.depth_at(x,z)
        if hit is None:
            nearest=None
            for iz,row in enumerate(self.rows):
                zz=(iz+.5)/self.nz
                if abs(zz-z)>.12: continue
                for xx in row:
                    d=((xx-x)*self.width)**2+((zz-z)*self.height)**2
                    if nearest is None or d<nearest[0]: nearest=(d,xx,zz)
            if nearest:
                _,x,z=nearest
                hit=self.depth_at(x,z)
        y=(self.lo.y+self.hi.y)/2 if hit is None else (hit[0]+hit[1])/2+depth_bias*(hit[1]-hit[0])
        return Vector((self.lo.x+x*self.width,y,self.lo.z+z*self.height))


    def t_pose_band(self):
        """Detect a narrow bilateral horizontal arm band, not a wide torso."""
        if self.width < self.height*.68:
            return None
        bands=[]
        for j in range(int(.46*self.nz),int(.83*self.nz)):
            r=self.rows[j]
            if r and r[0]<.15 and r[-1]>.85 and len(r)>.65*self.nx:
                bands.append(j)
        if not bands or len(bands)>self.nz*.19:
            return None
        z=(bands[len(bands)//2]+.5)/self.nz
        if self.span(min(.98,z+.14))>.65 or self.span(max(.02,z-.16))>.65:
            return None
        return z

    def column_center(self,x,z):
        """Find the center of the connected vertical arm section near z."""
        i=max(0,min(self.nx-1,int(x*self.nx)))
        xx=(i+.5)/self.nx
        hits=[j for j,row in enumerate(self.rows)
              if any(abs(v-xx)<.25/self.nx for v in row)]
        if not hits:
            return z
        mid=min(hits,key=lambda j:abs((j+.5)/self.nz-z))
        group=set(hits)
        a=b=mid
        while a-1 in group: a-=1
        while b+1 in group: b+=1
        return (a+b+1)/(2*self.nz)

    def t_pose_arms(self,z):
        """Place shoulder, elbow, wrist and hand along mesh arm centerlines."""
        # Estimate torso width below the arms; shoulders near the torso edges.
        lower=self.row(max(.02,z-.13))
        half=max(.08,min(.24,(max(lower)-min(lower))/2 if lower else .15))
        coords={}
        for side,sign in (("L",1),("R",-1)):
            # Bilateral fit respects stylized proportions and exact arm reach.
            shoulder=.5+sign*half*.92
            hand=.5+sign*.475
            wrist=shoulder+(hand-shoulder)*.79
            elbow=shoulder+(wrist-shoulder)*.51
            for name,x in (("shoulder",shoulder),("elbow",elbow),("wrist",wrist),("hand",hand)):
                zz=self.column_center(x,z) if name!="shoulder" else z
                coords[name+"."+side]=(x,max(z-.07,min(z+.07,zz)))
        for name in ("shoulder","elbow","wrist","hand"):
            a,b=coords[name+".L"],coords[name+".R"]
            # Average vertical alignment for a confirmed near-horizontal T pose.
            avg=(a[1]+b[1])/2
            coords[name+".L"]=(a[0],avg)
            coords[name+".R"]=(b[0],avg)
        return coords


def fit_joints(obj,lo,hi,landmarks,seed):
    """Refine landmarks or estimate from the mesh silhouette and surface depth.

    Assumes upright, front-facing human. Hair, fused limbs, side views and
    incomplete surfaces may still mislead the fit.
    """
    sil=Silhouette(obj,lo,hi)
    if not any(sil.rows):
        return seed, "Template only"
    height=hi.z-lo.z; width=hi.x-lo.x
    norm=lambda p: ((p.x-lo.x)/width,(p.z-lo.z)/height)
    coords={k:norm(v) for k,v in seed.items()}
    if len(landmarks)!=33:
        # Neck is an upper-body silhouette constriction with a broader head
        # above and a broader shoulder span below. Prefer the most pronounced.
        candidates=[]
        for j in range(56,86):
            z=j/100
            w=sil.span(z)
            upper=max(sil.span(min(.98,z+d)) for d in (.035,.065,.10))
            lower=max(sil.span(max(.01,z-d)) for d in (.035,.065,.10))
            if w>0 and upper>w*1.10 and lower>w*1.07:
                candidates.append(((min(upper,lower)-w)/max(upper,lower)-abs(z-.74)*.12,z))
        neck=max(candidates)[1] if candidates else .76
        crotch=.40
        for j in range(22,63):
            r=sil.row(j/100)
            if r and min(r)<.46 and max(r)>.54 and not any(abs(x-.5)<.035 for x in r):
                crotch=j/100
        hip=min(neck-.18,crotch+.075)
        chest=hip+(neck-hip)*.73
        shoulder=neck-.045
        coords.update(hip=(.5,hip),chest=(.5,chest),neck=(.5,neck),head=(.5,.97))
        for s,sign in (("L",1),("R",-1)):
            elbow=shoulder-(shoulder-hip)*.66
            wrist=hip-.045
            hand=wrist-.045
            knee=crotch*.54
            ankle=.065
            coords.update({
                "shoulder."+s:(sil.side_center(shoulder,sign),shoulder),
                "elbow."+s:(sil.side_center(elbow,sign,True),elbow),
                "wrist."+s:(sil.side_center(wrist,sign,True),wrist),
                "hand."+s:(sil.side_center(hand,sign,True),hand),
                "hip."+s:(.5+(sil.side_center(max(.06,crotch-.035),sign)-.5)*.68,hip),
                "knee."+s:(sil.side_center(knee,sign),knee),
                "ankle."+s:(sil.side_center(ankle,sign),ankle),
                "toe."+s:(sil.side_center(.025,sign),.025),
            })
        source="Mesh silhouette"
    else:
        source="Pose landmarks + mesh silhouette"
    t_band=sil.t_pose_band()
    if t_band is not None:
        coords.update(sil.t_pose_arms(t_band))
        # The central spine should not inherit a tilted shoulder detection.
        coords["chest"]=(.5,t_band)
        coords["neck"]=(.5,min(.91,t_band+.055))
        # Locate leg separation below the arms, avoiding skewed landmarks.
        crotch=.35
        for j in range(15,int(min(.59,t_band-.12)*100)):
            row=sil.row(j/100)
            if row and min(row)<.46 and max(row)>.54 and not any(abs(x-.5)<.025 for x in row):
                crotch=j/100
        hip=min(t_band-.13,crotch+.075)
        coords["hip"]=(.5,hip)
        for side,sign in (("L",1),("R",-1)):
            coords["hip."+side]=(.5+(sil.side_center(max(.06,crotch-.035),sign)-.5)*.78,hip)
            for name,z in (("knee",crotch*.54),("ankle",.065),("toe",.025)):
                coords[name+"."+side]=(sil.side_center(z,sign),z)
        coords["head"]=(.5,.97)
        source+=" + T-pose fit"
    traced={}
    if t_band is None:
        crotch=max(.2,coords["hip"][1]-.075)
        traced=arm_trace.arms(obj,lo,hi,crotch)
        for name,p in traced.items(): coords[name]=((p[0]-lo.x)/width,(p[2]-lo.z)/height)
        if traced:
            source+=" + traced arms"
            tops=[coords[n][1] for n in ("shoulder.L","shoulder.R") if n in traced]
            shoulder=sum(tops)/len(tops)
            coords["chest"]=(coords["chest"][0],shoulder-.01)
            coords["neck"]=(coords["neck"][0],min(.91,shoulder+.055))
    # Separate anatomical spine and neck rather than one long torso bone.
    hip=coords["hip"];chest=coords["chest"];neck=coords["neck"]
    if chest[1]<=hip[1]: chest=(chest[0],min(.85,hip[1]+.10))
    if neck[1]<=chest[1]: neck=(neck[0],min(.91,chest[1]+.06))
    coords["chest"],coords["neck"]=chest,neck
    coords["spine_mid"]=((hip[0]+chest[0])/2,hip[1]+(chest[1]-hip[1])*.48)
    coords["head_base"]=(neck[0],min(.94,neck[1]+.055))
    coords["head"]=(coords["head"][0],max(coords["head_base"][1]+.035,.96))
    for s in ("L","R"):
        x,z=coords["toe."+s]
        coords["ball."+s]=(x,max(z,.035))
    points={}
    for name,(x,z) in coords.items():
        # Toes extend anteriorly, heels/ankles stay approximately central.
        bias=-.38 if name.startswith("toe.") else -.20 if name.startswith("ball.") else .06 if name.startswith("ankle.") else 0
        points[name]=Vector(traced[name]) if name in traced else sil.snap(x,z,bias)
        if name in ("hip","spine_mid","chest","neck","head_base","head"):
            # Snapping to nearby skin must not bend the spine sideways.
            points[name].x=lo.x+x*width
    if t_band is not None:
        for name in ("shoulder","elbow","wrist","hand"):
            a,b=points[name+".L"],points[name+".R"]
            # Keep left/right joint heights aligned; depth stays mesh-fitted.
            if abs(a.z-b.z)<height*.075:
                a.z=b.z=(a.z+b.z)/2
    return points,source
