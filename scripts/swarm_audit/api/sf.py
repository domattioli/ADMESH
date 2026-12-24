import warnings, numpy as np, admesh
from admesh.loaders import _domain_from_polygon
from scipy.spatial import cKDTree
sq=np.array([[0,0],[1,0],[1,1],[0,1]],float)
d=_domain_from_polygon([sq])
def f(p): return np.clip(0.02+0.2*np.hypot(p[:,0]-0.5,p[:,1]-0.5),0.02,0.1)
def rep(name,**kw):
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try: m=admesh.triangulate(d,seed=0,quality_gate=(0,0),**kw)
        except Exception as e: print(name,"EXC",type(e).__name__,e); return
    t=m.elements; e=np.unique(np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),1),axis=0)
    L=np.linalg.norm(m.nodes[e[:,0]]-m.nodes[e[:,1]],axis=1); mid=m.nodes[e].mean(1)
    r=np.hypot(*(mid-0.5).T)
    c=L[r<0.08]; o=L[(r>0.3)]
    print(f"{name:45s} n={m.n_nodes} Lmax={L.max():.3f} centre L={c.mean() if len(c) else np.nan:.3f} outer L={o.mean():.3f} minq={m.quality.min():.3f} warn={len(w)}")
for b in ("fixed","free"):
    rep(f"{b} size_field h_max=.1",size_field=f,h_max=.1,boundary=b)
    rep(f"{b} size_field h_min=.02 h_max=.1",size_field=f,h_min=.02,h_max=.1,boundary=b)
    rep(f"{b} contrib h_min=.02 h_max=.1",user_contribs=(f,),h_min=.02,h_max=.1,boundary=b)
    rep(f"{b} size_field none",size_field=f,boundary=b)
    rep(f"{b} size_field h_max=.02",size_field=f,h_max=.02,boundary=b)
    rep(f"{b} h_min only",h_min=.02,boundary=b)
    rep(f"{b} default",boundary=b)
    rep(f"{b} h_min=.2 h_max=.1",h_min=.2,h_max=.1,boundary=b)
