from common import *
import pickle
name=sys.argv[1]
D=pickle.load(open(f"seq_{name}_fixed.pkl","rb"))
p0=D["seq"][0][0]; nf=D["info"]["nfix"]
u,inv,cnt=np.unique(p0,axis=0,return_inverse=True,return_counts=True)
print("dups",(cnt>1).sum(), "n in fixed", (inv[:nf]!=-1).sum(), cnt.max())
d,_=load(name)
orig=dm._delaunay
mode=sys.argv[2]
def canon(p):
    t=orig(p)
    if mode=="low":
        _,ix,inv=np.unique(p,axis=0,return_index=True,return_inverse=True)
        t=ix[inv][t].astype(t.dtype)
    elif mode=="rows":
        t=np.random.default_rng(0).permutation(t)
        t=np.roll(t,1,axis=1)
    return t
dm._delaunay=canon
m=admesh.triangulate(d,h_max=CALL_ARGS[name]["h_max"],quality_gate=(0,0))
print(name,mode,m.nodes.shape,m.elements.shape, D["nodes"].shape)
if m.nodes.shape==D["nodes"].shape:
    print("max diff",np.abs(m.nodes-D["nodes"]).max(),"elements equal",np.array_equal(m.elements,D["elements"]))
