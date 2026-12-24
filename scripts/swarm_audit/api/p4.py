from gen import *
import dataclasses, time
from admesh.loaders import _domain_from_polygon
from admesh.size_field import limit_gradient, compose_size_field
from admesh import triangulate_batch, triangulate, domains
sq=np.array([[0,0],[1,0],[1,1],[0,1]],float); hole=np.array([[.4,.4],[.6,.4],[.6,.6],[.4,.6]])
def fcontrib(p): return .1+0*p[:,0]
if __name__=="__main__":
    f3=lambda p: .02+.1*p[:,0]
    L=limit_gradient(f3,(0,0,4,1),g=.2); q=np.array([[3.,.5],[.5,.9]]); print("axes",L(q),f3(q))
    c=compose_size_field((lambda p: np.full(len(p),.5),),(lambda p: np.full(len(p),.1),),hmin=.2,hmax=.4)
    with warnings.catch_warnings(record=True) as w: warnings.simplefilter("always"); print("compose",c(np.zeros((2,2))),len(w))
    print("empty pts",c(np.zeros((0,2))))
    print("combine add: ", compose_size_field((),(fcontrib,),combine=np.add.reduce)(np.zeros((2,2))))
    print("combine max: ", compose_size_field((),(fcontrib,),combine=np.maximum.reduce)(np.zeros((2,2))), "combine mean", compose_size_field((),(fcontrib,fcontrib),combine=lambda a: np.mean(a,axis=0))(np.zeros((2,2))))
    ds=[domains.UNIT_SQUARE,domains.L_SHAPE,domains.UNIT_DISK]
    t=time.time()
    try:
        r=triangulate_batch(ds,n_jobs=2,h_max=.2,quality_gate=(0,0)); s=[triangulate(d,h_max=.2,quality_gate=(0,0)) for d in ds]
        print("batch same",[a.equals(b,atol=0) for a,b in zip(r,s)],time.time()-t)
    except Exception as e: print("batch EXC",type(e).__name__,str(e)[:200])
    for a in ([ds[0]],):
        print(len(triangulate_batch(a,h_max=.2)))
    for nj in (0,-1,1.5,"2",True):
        try: print("n_jobs",nj,len(triangulate_batch(ds[:2],n_jobs=nj,h_max=.3,quality_gate=(0,0))))
        except Exception as e: print("n_jobs",nj,type(e).__name__,str(e)[:100])
    try: triangulate_batch(ds[:2],n_jobs=2,h_max=.2,quality_gate=(.99,.99))
    except Exception as e: print("err in worker",type(e).__name__,e)
    try: triangulate_batch("abc",n_jobs=1,h_max=.2)
    except Exception as e: print("str as domains",type(e).__name__,str(e)[:100])
    # port domain + modes
    for n,d in domains.ALL.items():
      for b in ("fixed","free"):
        for bg in ("uniform","octree"):
          for mm in (None,"grid","octree","vdt"):
            try:
                with warnings.catch_warnings(record=True) as w:
                    warnings.simplefilter("always"); m=triangulate(d,h_max=.15,h_min=.03,boundary=b,background=bg,medial_method=mm,quality_gate=(0,0),max_iter=60)
                t=m.elements; e=np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),1); u,cc=np.unique(e,axis=0,return_counts=True); bb=u[cc==1]; deg=np.bincount(bb.ravel())
                bad=((deg!=0)&(deg!=2)).sum()
                if bad or m.quality.min()<.05 or m.nodes.shape[0]>3000: print(n,b,bg,mm,m.n_nodes,m.quality.min().round(3),"pinch",bad,len(w))
            except Exception as e: print(n,b,bg,mm,"EXC",type(e).__name__,str(e)[:100])
