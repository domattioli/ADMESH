# why CDT falls back, and seed 32
import sys, collections
from gen import *
import admesh._cdt as C
_c=C.constrained_triangles; F=[]
def cs(p,t,s):
    try: return _c(p,t,s)
    except Exception as e: F.append(str(e)); raise
C.constrained_triangles=cs
for scale,off in ((1,0),(100,4.2e6),(1e4,4.2e6),(3,-77)):
    cnt=collections.Counter()
    for s in range(300):
        rng=np.random.default_rng(s); rings=[r*scale+off for r in rand_domain(rng)]; h=float(rng.choice([.1,.2,.35,.6]))*scale
        F.clear()
        try: m,w=mesh(rings,h_max=h,max_iter=60)
        except Exception as e: cnt["EXC"]+=1; continue
        if F: cnt[F[0]]+=1; print(scale,s,F,gate(m,rings,h))
    print(scale,off,dict(cnt))
rng=np.random.default_rng(32); rings=rand_domain(rng); rng.choice([.1,.2,.35,.6]); m,w=mesh(rings,h_max=.1)
V=np.vstack(rings); S_=set(map(tuple,m.nodes.tolist())); 
for v in V:
    if tuple(v) not in S_: i=np.linalg.norm(m.nodes-v,axis=1).argmin(); print("lost",v.tolist(),"nearest",m.nodes[i].tolist(),np.linalg.norm(m.nodes[i]-v))
