import numpy as np, sys
sys.path.insert(0,'/tmp/claude-0/s/555865376264/scratchpad/numerics')
from admesh.medial_vdt import *
from og import rect
def seg(p,a,b):
    a=np.array(a,float);b=np.array(b,float);ab=b-a;t=np.clip(((p-a)@ab)/max(ab@ab,1e-300),0,1); return np.hypot(*(p-a-t[:,None]*ab).T)
sq=rect(-.5,-.5,.5,.5)
C={
'disk':(lambda p:np.hypot(p[:,0],p[:,1])-1,(-1,-1,1,1),lambda p:np.hypot(p[:,0],p[:,1])),
'annulus':(lambda p:np.maximum(np.hypot(p[:,0],p[:,1])-1,.4-np.hypot(p[:,0],p[:,1])),(-1,-1,1,1),lambda p:abs(np.hypot(p[:,0],p[:,1])-.7)),
'square':(sq,(-.5,-.5,.5,.5),lambda p:np.hypot(p[:,0],p[:,1])),
'rect8x1':(rect(0,0,8,1),(0,0,8,1),lambda p:seg(p,(.5,.5),(7.5,.5))),
}
def rot(f,th):
    R=np.array([[np.cos(th),-np.sin(th)],[np.sin(th),np.cos(th)]])
    return (lambda p:f(p@R)), R
for n,(f,bb,ma) in C.items():
  for dl in (.05,.0237,.01):
   for dw in (.2,1.,4.):
    r=compute_vdt_medial_axis(f,bb,dl,delta_w=dw)
    X,Y=np.meshgrid(r.xs,r.ys); P=np.c_[X.ravel(),Y.ravel()]; ins=(r.sdf<0).ravel()
    ex=2*(abs(r.sdf).ravel()+ma(P)); e=(r.width.ravel()-ex)[ins]
    m=r.medial; mp=np.c_[X[m],Y[m]]
    print(f"{n:8s} delta={dl} dw={dw} raw={r.medial_raw.sum()} med={m.sum()} width err min {e.min():.3f} max {e.max():.3f} mean {e.mean():.3f}; MA pixel offset max {ma(mp).max() if len(mp) else np.nan:.3f}; dbnd err {abs(np.linalg.norm(r.vdt,axis=2)-abs(r.sdf))[r.sdf<0].max():.2e}")
