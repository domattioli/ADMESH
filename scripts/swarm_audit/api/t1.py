import time; t0=time.time()
from gen import *
print("import",time.time()-t0)
for s in range(8):
    rng=np.random.default_rng(s); t0=time.time(); rings=rand_domain(rng); t1=time.time(); h=float(rng.choice([.1,.2,.35,.6]))
    m,w=mesh(rings,h_max=h,max_iter=80); print(s,h,m.n_nodes,"gen",round(t1-t0,2),"mesh",round(time.time()-t1,2),gate(m,rings,h),flush=True)
