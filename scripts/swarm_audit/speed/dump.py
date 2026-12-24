from common import *
name=sys.argv[1]; b=sys.argv[2]
d,_=load(name)
seq=[]; orig=dm._delaunay
def rec(p):
    t=orig(p); seq.append((p.copy(),t.copy())); return t
dm._delaunay=rec
from admesh._stages import routine
o=routine.distmesh2d; info={}
def dd(*a,**k):
    info.update(h0=k["h0"],nfix=0 if k["pfix"] is None else len(k["pfix"]),pfix=k["pfix"]); r=o(*a,**k); info["out"]=r; return r
routine.distmesh2d=dd
m=admesh.triangulate(d,h_max=CALL_ARGS[name]["h_max"],quality_gate=(0,0),boundary=b)
import pickle
pickle.dump(dict(seq=seq,info=info,nodes=m.nodes,elements=m.elements),open(f"seq_{name}_{b}.pkl","wb"))
print(name,b,len(seq),"n",len(seq[0][0]),"nfix",info["nfix"],len(m.nodes),len(m.elements), "unused", [len(p)-len(np.unique(t)) for p,t in seq][:5])
