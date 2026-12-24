import sys
from gen import *
import admesh.api as A, admesh._cdt as C
from scipy.spatial import cKDTree, Delaunay
def case(s,scale,off):
    rng=np.random.default_rng(s); rings=[r*scale+off for r in rand_domain(rng)]; h=float(rng.choice([.1,.2,.35,.6]))*scale
    return rings,h
orig=A._fixed_boundary_postpass
def spy(nodes,elements,ring_nodes,sdf,fh,h0,h_area=None,rings=None):
    d,_=cKDTree(ring_nodes).query(nodes); 
    print("  ring dist: tiny nonzero", np.unique(d[(d>0)&(d<1e-3)])[:5], "nring",len(ring_nodes), "miss", (cKDTree(nodes).query(ring_nodes)[0]>1e-9).sum(), "uniq ring",len(np.unique(ring_nodes,axis=0)))
    r=orig(nodes,elements,ring_nodes,sdf,fh,h0,h_area,rings=rings)
    e=np.sort(np.concatenate([r[1][:,[0,1]],r[1][:,[1,2]],r[1][:,[2,0]]]),1); u,c=np.unique(e,axis=0,return_counts=True); print("  post: n",len(r[0]),"t",len(r[1]),"maxshare",c.max())
    return r
A._fixed_boundary_postpass=spy
_c=C.constrained_triangles
def cs(p,t,s):
    try: return _c(p,t,s)
    except Exception as e: print("  CDT fail",e); raise
C.constrained_triangles=cs
for s in map(int,sys.argv[3:]):
    rings,h=case(s,float(sys.argv[1]),float(sys.argv[2])); m,w=mesh(rings,h_max=h,max_iter=80); print(s,gate(m,rings,h),w)
