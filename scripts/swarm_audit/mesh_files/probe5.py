import numpy as np, admesh, time, warnings
from admesh.loaders import _fort14_rings, load_domain_from_fort14
from admesh import read_fort14, Domain
f="tests/fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"
m=read_fort14(f)
R=_fort14_rings(m)
for r in R: print("ring",len(r),"bbox",r.min(0),r.max(0))
print("nodes bbox",m.nodes.min(0),m.nodes.max(0))
dom=load_domain_from_fort14(f); print("dom bbox",dom.bbox)
def sA(m):
    a=m.nodes[m.elements]; return .5*((a[:,1,0]-a[:,0,0])*(a[:,2,1]-a[:,0,1])-(a[:,2,0]-a[:,0,0])*(a[:,1,1]-a[:,0,1]))
print("src area",sA(m).sum(), "nodes outside dom.bbox", ((m.nodes<np.array(dom.bbox[:2])-1e-6)|(m.nodes>np.array(dom.bbox[2:])+1e-6)).any(1).sum())
for name,d in (("loader",dom),("from_mesh",Domain.from_mesh(m))):
  for b in ("free","fixed"):
    if name=="from_mesh" and b=="fixed": continue
    t=time.time()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try:
            x=admesh.triangulate(d,h_max=3000.,seed=0,boundary=b,quality_gate=(0,0)); a=sA(x)
            print(name,b,"area",abs(a).sum(),"n",x.n_nodes,"in %.1fs"%(time.time()-t),[str(q.message)[:100] for q in w][:3])
        except Exception as e: print(name,b,type(e).__name__,str(e)[:200])
