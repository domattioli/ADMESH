import warnings,numpy as np,admesh,time
from admesh.loaders import _domain_from_polygon
from admesh import Domain
import admesh.api
print(admesh.__file__)
def d(s=1.): return _domain_from_polygon([np.array([[0,0],[1,0],[1,1],[0,1.]])*s])
def edge(m):
    p=m.nodes[m.elements]; L=np.linalg.norm(p-np.roll(p,-1,1),axis=2); c=p.mean(1); return L,c
def rep(name,f,dom=None,**kw):
    dom=dom or d(); t0=time.time()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try: m=admesh.triangulate(dom,seed=0,quality_gate=(0,0),**kw)
        except Exception as e: print(name,repr(e)[:150]); return
    L,c=edge(m); r=""
    if f is not None:
        q=L.mean(1)/f(c); r=f"edge/size p5 {np.percentile(q,5):.2f} med {np.median(q):.2f} p95 {np.percentile(q,95):.2f}"
    print(f"{name}: n={len(m.nodes)} L[{L.min():.3g},{L.max():.3g}] minq {m.quality.min():.3f} meanq {m.quality.mean():.3f} {r} {time.time()-t0:.1f}s",[str(x.message)[:110] for x in w][:3])
c=lambda p:np.clip(.02+.3*np.hypot(p[:,0]-.5,p[:,1]-.5),.02,.1)
k=lambda v:(lambda p:np.full(len(p),v))
for b in("fixed","free"):
    rep(b+" centre .02-.1 hmax .1",c,h_max=.1,size_field=c,boundary=b)
    rep(b+" same contrib",c,h_max=.1,user_contribs=(c,),boundary=b)
    rep(b+" no hmax",c,size_field=c,boundary=b)
    rep(b+" const .03 hmax .1",k(.03),h_max=.1,size_field=k(.03),boundary=b)
    rep(b+" octree",c,h_max=.1,size_field=c,background="octree",boundary=b)
    rep(b+" h_min .04",lambda p:np.maximum(c(p),.04),h_max=.1,h_min=.04,size_field=c,boundary=b)
    rep(b+" h_min only .02",None,h_min=.02,boundary=b)
    rep(b+" h_min only .2",None,h_min=.2,boundary=b)
    rep(b+" coarser than hmax",k(.3),h_max=.1,size_field=k(.3),boundary=b)
rep("nan part",None,h_max=.1,size_field=lambda p:np.where(p[:,0]>.8,np.nan,.1))
rep("small dip",None,h_max=.1,size_field=lambda p:np.where(np.hypot(p[:,0]-.51,p[:,1]-.52)<.02,.01,.1))
rep("medial no hmax x1",None,medial_method="grid"); rep("medial no hmax x100",None,dom=d(100.),medial_method="grid"); rep("medial hmin no hmax",None,medial_method="grid",h_min=.02)
rep("zero field",None,h_max=.2,size_field=lambda p:.3*np.abs(p[:,0]),max_iter=5)
