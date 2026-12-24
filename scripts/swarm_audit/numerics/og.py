import numpy as np, time
from admesh._stages.octree_grid import *
from admesh._stages.octree_grid import build_octree, leaf_graph
from admesh._stages.octree_medial import *
def brute(tree):
    lo=np.array([l.min_corner for l in tree.leaves]); hi=np.array([l.max_corner for l in tree.leaves])
    L=(hi-lo).max(); t=1e-9*L; E=set()
    for i in range(len(lo)):
        ox=np.minimum(hi[i,0],hi[:,0])-np.maximum(lo[i,0],lo[:,0]); oy=np.minimum(hi[i,1],hi[:,1])-np.maximum(lo[i,1],lo[:,1])
        m=((abs(ox)<=t)&(oy>t))|((abs(oy)<=t)&(ox>t)); 
        for j in np.flatnonzero(m): 
            if j>i: E.add((i,int(j)))
    return E
class D: pass
def dom(sdf,bbox):
    d=D(); d.sdf=sdf; d.bbox=bbox; return d
def rect(a,b,c,d_): 
    def f(p):
        dx=np.maximum(a-p[:,0],p[:,0]-c); dy=np.maximum(b-p[:,1],p[:,1]-d_)
        return np.where((dx>0)&(dy>0),np.hypot(np.maximum(dx,0),np.maximum(dy,0)),np.maximum(dx,dy))
    return f
cases={'disk':(lambda p:np.hypot(p[:,0],p[:,1])-1,(-1,-1,1,1)),
 'square':(rect(-.5,-.5,.5,.5),(-.5,-.5,.5,.5)),
 'chan8x1':(rect(0,0,8,1),(0,0,8,1)),
 'annulus':(lambda p:np.maximum(np.hypot(p[:,0],p[:,1])-1,.4-np.hypot(p[:,0],p[:,1])),(-1,-1,1,1))}
if __name__=="__main__":
  for n,(f,bb) in cases.items():
    for hm in (0.05,0.025):
        t0=time.time(); T=build_octree(dom(f,bb),hm,.25); 
        e,s=leaf_graph(T); G={tuple(sorted(map(int,x))) for x in e}; B=brute(T)
        dep=np.array([l.depth for l in T.leaves]); 
        viol=sum(abs(dep[i]-dep[j])>1 for i,j in B)
        m=medial_leaves(T); mad=medial_distance(T,m)
        c=np.array([l.center for l in T.leaves]); Dv=np.array([l.D for l in T.leaves])
        print(n,hm,'leaves',len(T.leaves),'edges',len(G),'brute',len(B),'missing',len(B-G),'spurious',len(G-B),'2:1viol',viol,'medial',m.sum(),'of',(Dv<0).sum(),'maxdepth',dep.max())
