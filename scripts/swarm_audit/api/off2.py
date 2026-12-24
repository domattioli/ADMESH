import sys
from gen import *
import time
P0=np.array([[0,0],[100,0],[120,60],[60,90],[-10,70]],float); H0=np.array([[40,30],[60,30],[60,50],[40,45]],float)
for off in ((0,0),(5e5,4.2e6),(5e5,9.5e6)):
  for sc,h in ((1,1),(.1,.5),(.1,.1)):
    for b in ("fixed","free"):
        R=[P0*sc+off,H0*sc+off]; t0=time.time()
        try: m,w=mesh(R,h_max=h,boundary=b,max_iter=100)
        except Exception as e: print("h",h,off,b,"EXC",type(e).__name__,str(e)[:100]); continue
        print("extent",120*sc,"h",h,off,b,m.n_nodes,m.n_elements,"minq",m.quality.min().round(3),"mean",m.quality.mean().round(3),gate(m,R,h,b=="fixed"),f"{time.time()-t0:.1f}s")
