import numpy as np, sys, warnings
warnings.simplefilter('ignore')
from admesh.api import _medial_contribution
from og import rect
from vdt_an import seg
def rotated(f,ma,th):
    c,s=np.cos(th),np.sin(th); R=np.array([[c,-s],[s,c]])
    return (lambda p:f(p@R)),(lambda p:ma(p@R))
def ch(L,w): return rect(-L/2,-w/2,L/2,w/2), (lambda p:seg(p,(-L/2+w/2,0),(L/2-w/2,0)))
CASES={}
for r in (.1,.3,1.): CASES[f'disk r={r}']=((lambda p,r=r:np.hypot(p[:,0],p[:,1])-r),(lambda p:np.hypot(p[:,0],p[:,1])),(-r,-r,r,r))
for w in (.1,.2,.4):
  for th in (0,15,30,45,60):
    f,m=rotated(*ch(2,w),np.deg2rad(th)); CASES[f'channel w={w} th={th}']=(f,m,(-1.2,-1.2,1.2,1.2) if th else (-1,-w/2,1,w/2))
CASES['annulus .7-1']=((lambda p:np.maximum(np.hypot(p[:,0],p[:,1])-1,.7-np.hypot(p[:,0],p[:,1]))),(lambda p:abs(np.hypot(p[:,0],p[:,1])-.85)),(-1,-1,1,1))
if __name__=="__main__":
  scale=float(sys.argv[1]) if len(sys.argv)>1 else 1.; shift=float(sys.argv[2]) if len(sys.argv)>2 else 0.
  hmax,hmin=.2,.01
  for n,(f,ma,bb) in CASES.items():
    g=lambda p,f=f:scale*f((np.asarray(p)-shift)/scale)
    B=tuple(scale*b+shift for b in bb)
    q=np.random.default_rng(0).uniform((bb[0],bb[1]),(bb[2],bb[3]),(6000,2)); q=q[f(q)<0]; hx=np.clip((np.abs(f(q))+ma(q))/2,hmin,hmax)
    out=[]
    for m in ('grid','octree','vdt'):
        h=_medial_contribution(m,g,B,h_max=hmax*scale,h_min=hmin*scale)[0](q*scale+shift)/scale; e=h/hx; out.append(f"{m} {np.quantile(e,.02):.2f}/{e.mean():.2f}/{np.quantile(e,.98):.2f}")
    print(f"{n:24s}",' | '.join(out))
