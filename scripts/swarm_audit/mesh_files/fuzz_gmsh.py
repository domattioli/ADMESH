import io, numpy as np, admesh, glob, os
os.environ["ADMESH_NO_SHARE_HINT"]="1"
from admesh import Mesh, BoundarySegment, read_msh, write_msh, read_fort14, write_fort14
rng=np.random.default_rng(1)
for f in glob.glob("tests/fixtures/fort14/adcirc_examples/*.14")+["tests/fixtures/meshes/Block_O.14"]:
    m=read_fort14(f); b=io.StringIO(); write_msh(m,b); b.seek(0); g=read_msh(b); b=io.StringIO(); write_fort14(g,b); b.seek(0); h=read_fort14(b)
    print(os.path.basename(f), m.equals(g,atol=1e-6), m.equals(h,atol=1e-6))
bad=0
for t in range(2000):
    n=int(rng.integers(4,12)); nodes=rng.uniform(-180,180,(n,2)).round(6)
    el=np.array([rng.choice(n,3,replace=False) for _ in range(int(rng.integers(1,6)))],dtype=np.int64)
    segs=tuple(BoundarySegment(rng.integers(0,n,int(rng.integers(2,9))).astype(np.int64),int(rng.choice([0,1,2,3,10,11,20,24,52,-1])),bool(rng.integers(2))) for _ in range(int(rng.integers(0,6))))
    m=Mesh(nodes,el,segs,rng.uniform(-9,9,n).round(6))
    b=io.StringIO(); write_msh(m,b); b.seek(0)
    if not m.equals(read_msh(b),atol=1e-9): bad+=1
print("gmsh random round trips that differ:",bad,"of 2000")
# random line soups: every input line appears exactly once as a step
from admesh.gmsh import _join_lines
from collections import Counter
bad=0
for t in range(5000):
    n=int(rng.integers(3,9)); L=[tuple(int(v) for v in rng.choice(n,2,replace=False)) for _ in range(int(rng.integers(1,12)))]
    P=_join_lines(L); st=Counter(frozenset(p) for q in P for p in zip(q,q[1:]))
    bad+= st!=Counter(frozenset(p) for p in L)
print("line soups with lost or invented steps:",bad)
