import numpy as np, time
from admesh.octree import *
class D: pass
def B(b): d=D(); d.bbox=b; return d
# point location at the exact far edge and outside
T=build_octree(B((0,0,1,1)),h_min=.1,h_max=.5,oracle=lambda p:np.full(len(p),.5),padding=0.)
q=np.array([[1,1],[1,.75],[.75,1],[2,2],[0,0],[1,0],[.5,.5],[-1,2.]])
i=locate(T,q); print(np.c_[q,T.centers[i]])
# padded default
T=build_octree(B((0,0,1,1)),h_min=.05,h_max=.2,oracle=lambda p:.05+.2*np.abs(p[:,0]-.5))
q=np.array([[50,.5],[.5,50],[50,50],[T.bbox[2],.5]]); i=locate(T,q); print(T.bbox,T.root_nx,T.root_ny); print(np.c_[q,T.centers[i]])
bad=0;tot=0
rng=np.random.default_rng(0)
for _ in range(300):
    b=rng.uniform(-3,3,2); w=rng.integers(1,9,2)*.1
    T=build_octree(B((b[0],b[1],b[0]+w[0],b[1]+w[1])),h_min=.02,h_max=.1,oracle=lambda p:np.full(len(p),.1),padding=float(rng.choice([0,.1])))
    x0,y0,x1,y1=T.bbox
    q=np.array([[x1,y1],[x1,(y0+y1)/2+.01],[x0,y0],[x0,y1]]); i=locate(T,q)
    d=np.abs(q-T.centers[i]).max(1)-T.size[i]/2; bad+=(d>1e-9).sum(); tot+=4
print('edge points put in the wrong leaf',bad,'of',tot)
# NaN / inf oracle
for val in (np.nan,np.inf,0.,-1.):
    f=octree_size_field(B((0,0,1,1)),lambda p:np.where(np.hypot(p[:,0]-.5,p[:,1]-.5)<.08,val,.1),h_min=.02,h_max=.1)
    print(val,f(np.array([[.05,.05],[.5,.5],[.9,.9]])))
t=time.time(); f=octree_size_field(B((0,0,1,1)),lambda p:.02+.2*np.hypot(p[:,0],p[:,1]),h_min=.005,h_max=.1); t1=time.time(); f(rng.uniform(0,1,(2000,2))); print('build',t1-t,'2000 queries',time.time()-t1)
