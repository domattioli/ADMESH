from gen import *
import time
from scipy.spatial import Delaunay
from shapely.geometry import Polygon
def ar(p,t):
    q=p[t]; return .5*((q[:,1,0]-q[:,0,0])*(q[:,2,1]-q[:,0,1])-(q[:,2,0]-q[:,0,0])*(q[:,1,1]-q[:,0,1]))
rng=np.random.default_rng(0)
for h in (100,10,1,.1,.01):
    n=2000; p=rng.random((n,2))*h*45; q=p+[5e5,4.2e6]
    t=Delaunay(q).simplices; t0=Delaunay(p).simplices; u=np.unique(t)
    from admesh import mesh_quality
    print("qhull h",h,"used",len(u),"area ratio",np.abs(ar(q,t)).sum()/np.abs(ar(p,t0)).sum(),"meanq",mesh_quality(q,t)[1],mesh_quality(p,t0)[1])
P0=np.array([[0,0],[100,0],[120,60],[60,90],[-10,70]],float); H0=np.array([[40,30],[60,30],[60,50],[40,45]],float)
for h in (10,4,2,1):
  for off in ((0,0),(5e5,4.2e6)):
    for b in ("fixed","free"):
        R=[P0+off,H0+off]; t0=time.time(); m,w=mesh(R,h_max=h,boundary=b,max_iter=100)
        print("h",h,off,b,m.n_nodes,m.n_elements,"minq",m.quality.min().round(3),"mean",m.quality.mean().round(3),gate(m,R,h,b=="fixed"),f"{time.time()-t0:.1f}s")
