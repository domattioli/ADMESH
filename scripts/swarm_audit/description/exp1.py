import numpy as np, time, warnings, sys, io
import admesh
from admesh.loaders import _domain_from_polygon
def curve(a,b,h,kmin,cx=0,cy=0):
    t=np.linspace(0,np.pi/2,2049); x=a*np.cos(t); y=b*np.sin(t)
    s=np.r_[0,np.cumsum(np.hypot(np.diff(x),np.diff(y)))]
    k=max(kmin,int(np.ceil(s[-1]/h-1e-9)))
    u=np.interp(np.linspace(0,s[-1],k+1),s,t)
    qx=a*np.cos(u); qy=b*np.sin(u); qx[-1]=0; qy[0]=0
    q=np.c_[qx,qy][:-1]
    r=np.vstack([q,np.c_[-q[:,1]*a/b,q[:,0]*b/a]]) if False else None
    p1=np.c_[qx,qy]; 
    ring=np.vstack([p1[:-1],(p1*[-1,1])[::-1][:-1],(p1*[-1,-1])[:-1],(p1*[1,-1])[::-1][:-1]])
    return np.round(ring+[cx,cy],6)+0.0
def run(tag,rings,**k):
    d=_domain_from_polygon(rings)
    t0=time.time()
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try: m=admesh.triangulate(d,quality_gate=(0,0),**k)
        except Exception as e: print(tag,"FAIL",type(e),e); return
    print(f"{tag:28s} n={m.n_nodes} e={m.n_elements} minq={m.quality.min():.3f} mean={m.quality.mean():.3f} b={[s.node_ids.size for s in m.boundaries]} t={time.time()-t0:.1f} warn={[str(x.message)[:60] for x in w]}")
for h in (700,500,400,250,100):
  for kmin in (2,3):
    run(f"h{h} k{kmin}",[curve(5000,5000,h,kmin),curve(400,2000,h,kmin,3000,0)],h_max=h)
for D in (700,500,350,250):
  for kmin in (2,3):
    run(f"tinyD{D} k{kmin}",[curve(5000,5000,500,kmin),curve(D/2,D/2,500,kmin,3000,0)],h_max=500)
for hm in (50,100,200):
  for kmin in (3,):
    run(f"cr hmin{hm} k{kmin}",[curve(5000,5000,500,kmin),curve(400,2000,500,kmin,3000,0)],h_max=500,h_min=hm,channel_refine=True)
    run(f"cr hmin{hm} tiny",[curve(5000,5000,500,kmin),curve(100,100,500,kmin,3000,0)],h_max=500,h_min=hm,channel_refine=True)
