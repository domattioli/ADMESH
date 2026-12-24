import numpy as np, warnings, time
warnings.simplefilter('ignore')
from admesh.loaders import _domain_from_polygon
from admesh.channel_field import build_channel_field
from admesh.medial_vdt import *
from usr import poly
class D: pass
def report(name,h,hx): e=h/hx; print(f"{name:40s} h/exact min {e.min():.2f} mean {e.mean():.2f} max {e.max():.2f}")
hmax=.2;R=2
for k in (.5,1,1.5,2,3):
    r=k*hmax; d=D(); d.sdf=lambda p,r=r:np.hypot(p[:,0],p[:,1])-r; d.bbox=(-r,-r,r,r)
    q=np.random.default_rng(0).uniform(-r,r,(4000,2)); q=q[np.hypot(*q.T)<.95*r]
    hx=np.clip(np.full(len(q),r/R),.02,hmax)
    for dl in (hmax/4,.01): report(f"exact-sdf disk r={k}hmax delta={dl}",vdt_size_field(d,dl,hmin=.02,hmax=hmax)(q),hx)
    for n in (16,64,200): report(f"  channel_field polygon n={n}",build_channel_field([poly(n)*r],.02,hmax)(q),hx)
# ellipse a=2b
