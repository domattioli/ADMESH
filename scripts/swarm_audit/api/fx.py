import sys,glob,numpy as np,admesh,shapely,warnings,time
from shapely.geometry import Polygon
from admesh.api import _derive_boundary_segments
for f in sorted(glob.glob(sys.argv[1]+"/tests/**/*.14",recursive=True)+glob.glob(sys.argv[1]+"/tests/**/*.grd",recursive=True)):
    try: m=admesh.read_fort14(f)
    except Exception as e: print(f[-45:],"READ",type(e).__name__); continue
    if m.n_elements>60000: print(f[-45:],"big",m.n_elements); continue
    t=m.elements;p=m.nodes[t]; ar=.5*((p[:,1,0]-p[:,0,0])*(p[:,2,1]-p[:,0,1])-(p[:,2,0]-p[:,0,0])*(p[:,1,1]-p[:,0,1]))
    e=np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),1);u,c=np.unique(e,axis=0,return_counts=True);b=u[c==1]
    s=_derive_boundary_segments(m.elements,m.nodes)
    cov=np.vstack([np.sort(np.c_[x.node_ids,np.roll(x.node_ids,-1)],1) for x in s]) if s else np.empty((0,2),int)
    deg=np.bincount(b.ravel()); pin=(deg>2).sum()
    A=np.nan; val=None
    if s:
        P=Polygon(m.nodes[s[0].node_ids],[m.nodes[x.node_ids] for x in s[1:]]); val=P.is_valid; A=P.area
    rep=sum(len(np.unique(x.node_ids))!=len(x.node_ids) for x in s)
    print(f[-45:],"ne",m.n_elements,"cw",(ar<0).sum(),"zero",(ar==0).sum(),"bedges",len(b),"covered",len(np.unique(cov,axis=0)),"rings",len(s),"pinch",pin,"rep",rep,"valid",val,"area mesh/poly",np.abs(ar).sum()/A)
