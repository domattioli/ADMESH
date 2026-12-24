from gen import *
import dataclasses, hashlib, subprocess, sys
from admesh.loaders import _domain_from_polygon
from admesh.size_field import limit_gradient, compose_size_field
from admesh.api import use_force_kernel
from admesh._stages import distmesh as dm
sq=np.array([[0,0],[1,0],[1,1],[0,1]],float); hole=np.array([[.4,.4],[.6,.4],[.6,.6],[.4,.6]])
H=lambda m: hashlib.md5(m.nodes.tobytes()+m.elements.tobytes()).hexdigest()[:10]
if len(sys.argv)>1:
    m,_=mesh([sq,hole],h_max=.1); print(H(m)); sys.exit()
m,_=mesh([sq,hole],h_max=.1); m2,_=mesh([sq,hole],h_max=.1); print("repeat",H(m)==H(m2),"proc",subprocess.run([sys.executable,"p3.py","x"],capture_output=True,text=True).stdout.strip()==H(m))
print("seed None vs 0", H(mesh([sq,hole],h_max=.1,seed=None)[0])==H(m), "seed 1 differs",H(mesh([sq,hole],h_max=.1,seed=1)[0])!=H(m))
# mutation
d=_domain_from_polygon([sq.copy(),hole.copy()]); d=dataclasses.replace(d,pfix=np.array([[.2,.2]]))
import copy
snap=(d.pts.copy(),d.holes[0].copy(),d.pfix.copy()); ip=np.random.default_rng(0).random((50,2)); ip0=ip.copy()
for b in("fixed","free"):
    admesh.triangulate(d,h_max=.1,boundary=b,quality_gate=(0,0),initial_points=ip,channel_refine=(b=="fixed"),simplify=.01 if b=="fixed" else None)
print("mutated?",not(np.array_equal(snap[0],d.pts) and np.array_equal(snap[1],d.holes[0]) and np.array_equal(snap[2],d.pfix) and np.array_equal(ip,ip0)))
# on_iter raising
class X(Exception): pass
def boom(k,p,t): raise X()
f0,s0=dm._HAS_CPP,getattr(dm,"_cpp_distmesh_step",None)
for k in("numpy","cpp","numba"):
    try:
        with use_force_kernel(k): admesh.triangulate(d,h_max=.1,on_iter=boom,quality_gate=(0,0))
    except X: print(k,"on_iter exc propagates; restored", dm._HAS_CPP is f0 and dm._cpp_distmesh_step is s0)
def mut(k,p,t): p[:]=0
try: r=admesh.triangulate(d,h_max=.1,on_iter=mut,quality_gate=(0,0)); print("on_iter mutating arrays: n",r.n_nodes,gate(r,[sq,hole],.1), "same as without",H(r)==H(admesh.triangulate(d,h_max=.1,quality_gate=(0,0))))
except Exception as e: print("on_iter mutate EXC",type(e).__name__,str(e)[:80])
try:
    with use_force_kernel("bogus"): pass
except ValueError as e: print(e, dm._HAS_CPP is f0)
# limit_gradient
f=lambda p: np.where(np.hypot(p[:,0]-.5,p[:,1]-.5)<.1,.02,.3)
for delta in (None,.01,.05):
    L=limit_gradient(f,(0,0,1,1),g=.2,delta=delta)
    g=np.linspace(0,1,101); X_,Y_=np.meshgrid(g,g); P_=np.c_[X_.ravel(),Y_.ravel()]; v=L(P_).reshape(X_.shape); gy,gx=np.gradient(v,.01); print("delta",delta,"max grad",np.hypot(gx,gy).max().round(3),"min",v.min().round(4),"v<=f+",(v.ravel()-f(P_)).max().round(4),"far",L(np.array([[5.,5.],[-3,-3]])))
# narrow feature missed
f2=lambda p: np.where(np.hypot(p[:,0]-.503,p[:,1]-.503)<.004,.002,.3)
L=limit_gradient(f2,(0,0,1,1),g=.2); print("narrow dip: value at dip",L(np.array([[.503,.503]])),"wanted .002")
L=limit_gradient(lambda p: np.full(len(p),.3)+0*p[:,0]+np.where(p[:,0]>.7,np.nan,0),(0,0,1,1)); print("nan in",L(np.array([[.5,.5],[.8,.8]])))
# non-square bbox axis order
f3=lambda p: .02+.1*p[:,0]
L=limit_gradient(f3,(0,0,4,1),g=.2); q=np.array([[3.,.5],[.5,.9]]); print("axes",L(q),f3(q))
c=compose_size_field((lambda p: np.full(len(p),.5),),(lambda p: np.full(len(p),.1),),hmin=.2,hmax=.4)
with warnings.catch_warnings(record=True) as w: warnings.simplefilter("always"); print("compose",c(np.zeros((2,2))),len(w))
print("empty pts",c(np.zeros((0,2))))
