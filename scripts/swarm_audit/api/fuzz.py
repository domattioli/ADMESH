import sys, time, numpy as np, collections
sys.path.insert(0,sys.path[0]); from gen import *
lo,hi,mode,scale,off=int(sys.argv[1]),int(sys.argv[2]),sys.argv[3],float(sys.argv[4]),float(sys.argv[5])
C=collections.Counter(); t0=time.time()
for s in range(lo,hi):
    rng=np.random.default_rng(s); rings=[r*scale+off for r in rand_domain(rng)]; h=float(rng.choice([.1,.2,.35,.6]))*scale
    try: m,w=mesh(rings,h_max=h,boundary=mode,max_iter=80)
    except Exception as e:
        C["EXC"]+=1; print(s,mode,"h",h/scale,"nr",len(rings),"EXC",type(e).__name__,str(e)[:150]); continue
    b=gate(m,rings,h,mode=="fixed")
    if any("cross" in x for x in w): b.append("cross warn")
    for x in b: C[" ".join(x.split()[:2])]+=1
    C["ok" if not b else "bad"]+=1
    if b and C["bad"]<=25: print(s,mode,"h",h/scale,"nr",len(rings),"nv",[len(r) for r in rings],b)
print(mode,scale,off,dict(C),f"{time.time()-t0:.1f}s")
