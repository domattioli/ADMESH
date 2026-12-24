from gen import *
import dataclasses, pickle, traceback
from admesh.loaders import _domain_from_polygon
from admesh import Domain, Mesh, BoundarySegment
sq=np.array([[0,0],[1,0],[1,1],[0,1]],float)
hole=np.array([[.4,.4],[.6,.4],[.6,.6],[.4,.6]])
def quiet(f):
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always"); r=f()
    return r,[str(x.message)[:130] for x in w]
print("--- from_mesh finer remesh")
m,_=mesh([sq,hole],h_max=.2)
d=Domain.from_mesh(m)
for h in (.05,.2,.3):
    r,w=quiet(lambda: admesh.triangulate(d,h_max=h,seed=0,quality_gate=(0,0)))
    b=set()
    t=r.elements; e=np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),1); u,c=np.unique(e,axis=0,return_counts=True); bn=set(u[c==1].ravel())
    ids=np.concatenate([s.node_ids for s in r.boundaries])
    print(h,"old n",m.n_nodes,"new n",r.n_nodes,"true bnd nodes",len(bn),"seg ids",len(ids),"really on boundary",len(set(ids)&bn),w)
print("--- user pfix")
for pf in ([[.5,.05]],[[.5,.5]],[[.03,0.]],[[.5,0.]],[[.5,.12]],[[.31,.37]]):
  for b in ("fixed","free"):
    dd=dataclasses.replace(_domain_from_polygon([sq]),pfix=np.array(pf))
    r,w=quiet(lambda: admesh.triangulate(dd,h_max=.2,seed=0,quality_gate=(0,0),boundary=b))
    print(pf,b,"exact",bool((r.nodes==np.array(pf)[0]).all(1).any()),"dist",np.linalg.norm(r.nodes-pf[0],axis=1).min(), r.quality.min().round(3))
print("--- eq")
for f in (lambda: m==m, lambda: m==dataclasses.replace(m,title="x"), lambda: d==d, lambda: hash(m), lambda: m.equals(dataclasses.replace(m,title="x")), lambda: m.equals(3), lambda: m.boundaries[0]==m.boundaries[0], lambda: m.boundaries[0]==dataclasses.replace(m.boundaries[0],node_ids=m.boundaries[0].node_ids.copy())):
    try: print(f())
    except Exception as e: print(type(e).__name__,e)
print("--- NaN bathy equals", dataclasses.replace(m,bathymetry=np.full(m.n_nodes,np.nan)).equals(dataclasses.replace(m,bathymetry=np.full(m.n_nodes,np.nan))))
print("--- ring variants")
def T(name,rings,**kw):
    try:
        r,w=quiet(lambda: admesh.triangulate(_domain_from_polygon(rings) if not isinstance(rings,Domain) else rings,seed=0,quality_gate=(0,0),**kw)); R=[x for x in (rings if not isinstance(rings,Domain) else [rings.pts,*rings.holes])]
        R=[x[:-1] if np.array_equal(x[0],x[-1]) else x for x in R]
        print(name,r.n_nodes,r.quality.min().round(3),gate(r,R,kw["h_max"]),w)
    except Exception as e: print(name,"EXC",type(e).__name__,str(e)[:150])
cl=np.vstack([sq,sq[:1]])
T("closed",[cl],h_max=.2)
base=_domain_from_polygon([sq])
T("closed pts direct",dataclasses.replace(base,pts=cl),h_max=.2)
T("closed pts direct free",dataclasses.replace(base,pts=cl),h_max=.2,boundary="free")
dup=np.array([[0,0],[1,0],[1,0],[1,1],[0,1]],float)
T("dup vertex",[dup],h_max=.2); T("dup vertex free",[dup],h_max=.2,boundary="free")
near=np.array([[0,0],[1,0],[1,1e-12],[1,1],[0,1]],float); T("near dup",[near],h_max=.2)
near=np.array([[0,0],[1,0],[1,1e-10],[1,1],[0,1]],float); T("near dup 1e-10",[near],h_max=.2)
near=np.array([[0,0],[1,0],[1,1e-8],[1,1],[0,1]],float); T("near dup 1e-8",[near],h_max=.2)
near=np.array([[0,0],[1,0],[1,1e-6],[1,1],[0,1]],float); T("near dup 1e-6",[near],h_max=.2)
near=np.array([[0,0],[1,0],[1,1e-4],[1,1],[0,1]],float); T("near dup 1e-4",[near],h_max=.2)
col=np.array([[0,0],[.3,0],[.33,0],[1,0],[1,.5],[1,1],[.2,1],[0,1]],float); T("collinear",[col],h_max=.2)
spike=np.array([[0,0],[1,0],[1,.5],[3,.501],[1,.502],[1,1],[0,1]],float); T("spike",[spike],h_max=.2)
T("hole near coast",[sq,hole*[1,1]+[.399,0]],h_max=.2); T("hole near coast 1e-6",[sq,hole+[.399999,0]],h_max=.2)
T("hole touching coast at vertex",[sq,np.array([[1,.5],[.8,.6],[.8,.4]])],h_max=.2)
T("hole touching coast at edge pt free",[sq,np.array([[1,.5],[.8,.6],[.8,.4]])],h_max=.2,boundary="free")
T("two holes near",[sq,hole-[.15,0],hole+[.06,0]],h_max=.2)
T("two holes sharing vertex",[sq,np.array([[.5,.5],[.3,.6],[.3,.4]]),np.array([[.5,.5],[.7,.4],[.7,.6]])],h_max=.2)
T("degrees",[sq*3+[-77,37]],h_max=.2)
