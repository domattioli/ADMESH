import numpy as np, glob, admesh, io, dataclasses
from admesh.loaders import _fort14_rings, load_domain_from_fort14, _domain_from_polygon
from admesh import read_fort14, write_fort14
def A(r): x,y=r.T; return abs(np.dot(x,np.roll(y,-1))-np.dot(y,np.roll(x,-1)))/2
def sA(m):
    a=m.nodes[m.elements]; return .5*((a[:,1,0]-a[:,0,0])*(a[:,2,1]-a[:,0,1])-(a[:,2,0]-a[:,0,0])*(a[:,1,1]-a[:,0,1]))
fs=glob.glob("tests/fixtures/fort14/adcirc_examples/*.14")+["tests/fixtures/meshes/Block_O.14"]
rng=np.random.default_rng(0)
for f in fs:
    m=read_fort14(f); s=sA(m); R=_fort14_rings(m)
    print(f.split("/")[-1],"cw elems",(s<0).sum(),"mesh area",abs(s).sum(),"rings",len(R),"outer-holes",A(R[0])-sum(map(A,R[1:])), "orphans", m.n_nodes-len(np.unique(m.elements)))
    dom=load_domain_from_fort14(f)
    c=m.nodes[m.elements].mean(1); print("   centroids outside sdf:", (dom.sdf(c)>=0).sum())
    for frac in (1.0,.5,.02):
        e=m.elements.copy(); k=rng.random(len(e))<frac; e[k]=e[k][:,::-1]
        m2=dataclasses.replace(m,elements=e)
        R2=_fort14_rings(m2); print("   flipped",frac,"rings",len(R2),"outer-holes",(A(R2[0])-sum(map(A,R2[1:]))) if R2 else None)
    b=io.StringIO(); write_fort14(m,b); b.seek(0); r=read_fort14(b); s2=sA(r)
    print("   roundtrip max dx",abs(r.nodes-m.nodes).max(),"depth",0 if m.bathymetry is None else abs(r.bathymetry-m.bathymetry).max(),"sign flips",(np.sign(s2)!=np.sign(s)).sum(), "min edge", np.linalg.norm(m.nodes[m.elements]-m.nodes[np.roll(m.elements,1,1)],axis=2).min())
