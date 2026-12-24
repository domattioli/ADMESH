import numpy as np
from cmp import CASES
from og import dom
from admesh._stages.octree_grid import build_octree
from admesh._stages.octree_medial import *
for nm in ('channel w=0.2 th=30','annulus .7-1'):
    f,ma,bb=CASES[nm]
    base=None
    for sc,sh in ((1,0),(1e-3,0),(1024.,0),(1e-5,0),(1,1e6),(1e3,1e6)):
        g=lambda p:sc*f((p-sh)/sc); T=build_octree(dom(g,tuple(sc*b+sh for b in bb)),.05*sc,.2*sc)
        h,m=size_field_octree(T,hmin=.01*sc,hmax=.2*sc); h=h/sc
        if base is None: base=(h,m)
        same=len(h)==len(base[0]); print(nm,sc,sh,len(h),m.sum(), 'max dh',abs(h-base[0]).max() if same else 'tree differs')
