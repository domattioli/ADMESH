from gen import *
rng=np.random.default_rng(335); r=rand_domain(rng); print(r, Polygon(r[0]).area)
import traceback
for b in("fixed","free"):
    try: mesh(r,h_max=.6,boundary=b)
    except Exception: traceback.print_exc()
sq=np.array([[0,0],[1,0],[1,1],[0,1]],float); tri=np.array([[0,0],[1,0],[.5,.9]],float); thin=np.array([[0,0],[10,0],[10,.01],[0,.01]],float)
def T(name,rings,**kw):
    try:
        m,w=mesh(rings,**kw); print(name,kw,m.n_nodes,m.n_elements,gate(m,rings,1,kw.get("boundary","fixed")=="fixed"),"w",len(w),w[:1])
    except Exception as e: print(name,kw,"EXC",type(e).__name__,str(e)[:140].replace("\n"," "))
for b in("fixed","free"):
  for h in (.3,1,3,100,1e-9 if False else 5): T("sq",[sq],h_max=h,boundary=b)
  for h in (1,5): T("tri",[tri],h_max=h,boundary=b)
  for h in (1,.05): T("thin",[thin],h_max=h,boundary=b)
for kw in (dict(h_max=0),dict(h_max=-1),dict(h_max=float("nan")),dict(h_max=float("inf")),dict(h_max=.2,h_min=0),dict(h_max=.2,h_min=-1),dict(h_max=.2,h_min=float("nan")),dict(h_max=.2,h_min=.5),dict(h_max=.2,max_iter=0),dict(h_max=.2,max_iter=-3),dict(h_max=.2,seed=-1),dict(h_max=.2,quality_gate=(.99,.99)),dict(h_max=.2,quality_gate=None),dict(h_max="a"),dict(h_max=.2,simplify=float("nan")),dict(h_max=.2,simplify=-1),dict(h_max=.2,bogus=1),dict(h_max=.2,background="octre"),dict(h_max=.2,background="octree"),dict(h_max=.2,channel_refine=True),dict(h_max=.2,initial_points=np.zeros((0,2))),dict(h_max=.2,initial_points=np.array([[5.,5]])),dict(h_max=.2,user_contribs=(lambda p:np.full(len(p),np.nan),)),dict(h_max=.2,size_field=lambda p:np.full(len(p),np.nan)),dict(h_max=.2,size_field=lambda p:np.zeros(len(p))),dict(h_max=.2,size_field=lambda p:.1),dict(h_max=.2,size_field=lambda p:np.full((len(p),1),.1))):
  for b in("fixed","free"): T("sq",[sq],boundary=b,**kw)
