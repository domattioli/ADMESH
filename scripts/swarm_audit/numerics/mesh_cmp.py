import numpy as np, warnings, time, sys
warnings.simplefilter('ignore')
from admesh import Domain, triangulate
from admesh.loaders import _domain_from_polygon, load_domain_from_fort14
from usr import poly
L=[[0, 0], [2, 0], [2, 0.4], [1.2, 0.4], [1.2, 1.0], [0, 1.0]]
db=[[0,0],[1,0],[1,.45],[2,.45],[2,0],[3,0],[3,1],[2,1],[2,.55],[1,.55],[1,1],[0,1]]
t=np.deg2rad(25); R=np.array([[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]])
doms={'disk':Domain(sdf=lambda p:np.hypot(p[:,0],p[:,1])-1,bbox=(-1,-1,1,1)),
'square':_domain_from_polygon([np.array([[0,0],[1,0],[1,1],[0,1.]])]),'L':_domain_from_polygon([np.array(L,float)]),
'dumbbell':_domain_from_polygon([np.array(db,float)]),'dumbbell25deg':_domain_from_polygon([np.array(db,float)@R.T])}
hs={'disk':(.25,.05),'square':(.1,.02),'L':(.1,.02),'dumbbell':(.2,.02),'dumbbell25deg':(.2,.02)}
for n,d in doms.items():
    for m in sys.argv[1:]:
        t0=time.time(); hM,hm=hs[n]
        try: M=triangulate(d,h_max=hM,h_min=hm,medial_method=None if m=='None' else m,seed=0,quality_gate=(0,0)); print(f"{n:14s}{m:7s} nodes {M.n_nodes:6d} tris {M.n_elements:6d} q min {M.quality.min():.2f} mean {M.quality.mean():.3f} {time.time()-t0:.1f}s",flush=True)
        except Exception as e: print(n,m,type(e).__name__,str(e)[:100],flush=True)
