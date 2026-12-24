import sys
from gen import *
import admesh.api as A, admesh._cdt as C, scipy.spatial as sp
def case(s,scale,off):
    rng=np.random.default_rng(s); rings=[r*scale+off for r in rand_domain(rng)]; h=float(rng.choice([.1,.2,.35,.6]))*scale
    return rings,h
def ar(p,t):
    q=p[t]; return .5*((q[:,1,0]-q[:,0,0])*(q[:,2,1]-q[:,0,1])-(q[:,2,0]-q[:,0,0])*(q[:,1,1]-q[:,0,1]))
D=sp.Delaunay
class DD:
    def __new__(cls,p,*a,**k):
        r=D(p,*a,**k); t=r.simplices; q=D(p-p.mean(0)); 
        hull=sp.ConvexHull(p-p.mean(0)).volume
        u=len(np.unique(t)); print("  Delaunay n",len(p),"used",u,"area/hull",np.abs(ar(p,t)).sum()/hull,"coplanar",len(r.coplanar),"centred: used",len(np.unique(q.simplices)),np.abs(ar(p,q.simplices)).sum()/hull, "min",np.abs(ar(p,t)).min())
        return r
_s=A._split_collinear
def sc(p,t):
    o=_s(p,t); print("  split",len(t),"->",len(o),"area",np.abs(ar(p,t)).sum(),np.abs(ar(p,o)).sum()); return o
A._split_collinear=sc
_c=C.constrained_triangles; _i=C.inside_triangles
def cs(p,t,s):
    try: r=_c(p,t,s); print("  cdt area",np.abs(ar(p,r)).sum(),"neg",(ar(p,r)<=0).sum(), len(t),len(r)); return r
    except Exception as e: print("  CDT fail",e); raise
def ins(p,t,s,sdf):
    r=_i(p,t,s,sdf); print("  inside area",np.abs(ar(p,r)).sum(),len(r)); return r
C.constrained_triangles=cs; C.inside_triangles=ins
o=A._fixed_boundary_postpass
def pp(*a,**k):
    sp.Delaunay=DD
    try: return o(*a,**k)
    finally: sp.Delaunay=D
A._fixed_boundary_postpass=pp
for s in map(int,sys.argv[3:]):
    print("seed",s); rings,h=case(s,float(sys.argv[1]),float(sys.argv[2])); m,w=mesh(rings,h_max=h,max_iter=80); print(s,gate(m,rings,h),"true",Polygon(rings[0],rings[1:]).area)
