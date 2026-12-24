import numpy as np
from cmp import CASES
from og import dom
from admesh._stages.octree_grid import build_octree
from admesh._stages.octree_medial import *
for nm in ('channel w=0.4 th=0','channel w=0.1 th=0','annulus .7-1','channel w=0.4 th=60'):
    f,ma,bb=CASES[nm]; T=build_octree(dom(f,bb),.05,.2); m=medial_leaves(T); c=np.array([l.center for l in T.leaves]); sz=np.array([l.max_corner-l.min_corner for l in T.leaves])
    off=ma(c[m]); print(nm,'medial',m.sum(),'max off / cell',(off/sz[m].max(1)).max()); k=np.argsort(-off)[:6]; print(np.c_[c[m][k],off[k],sz[m][k],[T.leaves[i].D for i in np.flatnonzero(m)[k]]])
