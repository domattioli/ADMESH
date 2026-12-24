import sys, random, warnings, io, time
import numpy as np
from collections import Counter
from shapely.geometry import Polygon
from admesh.description import *
import admesh
seed0=int(sys.argv[1]); N=int(sys.argv[2])
DIRS="north northeast east southeast south southwest west northwest".split()
def shp(R,size,island):
    k=R.choice(["circle","ellipse","rectangle"]+([] if island else ["polygon"]))
    if k=="circle": d={"shape":k,"diameter":size}
    elif k=="polygon":
        n=R.randint(3,12); th=sorted(R.uniform(0,6.283) for _ in range(n)); 
        import math
        d={"shape":k,"vertices":[[round(size/2*R.uniform(.5,1)*math.cos(t),3)+7,round(size/2*R.uniform(.5,1)*math.sin(t),3)-3] for t in th]}
    else: d={"shape":k,"length":size,"width":round(size*R.uniform(.15,1),3),"heading":R.choice([0,90,45,R.uniform(0,360)])}
    if island: d["position"]=R.choice([{"direction":R.choice(DIRS),"distance":round(R.uniform(0,4),2)},{"x":round(R.uniform(-4,4),2),"y":round(R.uniform(-4,4),2)}])
    return d
res=Counter(); minq=[]; bad=0
t0=time.time()
for s in range(seed0,seed0+N):
    if time.time()-t0>200: print("stopped at",s); break
    R=random.Random(s)
    d={"units":"km","outer":shp(R,10,False),"islands":[shp(R,round(R.uniform(.5,4),2),True) for _ in range(R.randint(0,3))]}
    if R.random()<.6: d["h_max"]=round(R.uniform(.2,1.2),2)
    if R.random()<.4: d["h_min"]=round(R.uniform(.06,.4),2)
    try: c=compile_description(d)
    except DescriptionError as e: res["rejected: "+e.errors[0].split(":")[1][:22]]+=1; continue
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try: m=mesh_from_description(d)
        except Exception as e: print("EXC",s,type(e),e,d); bad+=1; continue
    for x in w: res["warn "+str(x.message)[:70]]+=1
    p,t=m.nodes,m.elements
    a=.5*((p[t[:,1],0]-p[t[:,0],0])*(p[t[:,2],1]-p[t[:,0],1])-(p[t[:,1],1]-p[t[:,0],1])*(p[t[:,2],0]-p[t[:,0],0]))
    want=Polygon(c.domain.pts,c.domain.holes).area
    cnt=Counter(tuple(sorted(e)) for tri in t.tolist() for e in ((tri[0],tri[1]),(tri[1],tri[2]),(tri[2],tri[0])))
    deg=Counter(v for e,k in cnt.items() if k==1 for v in e)
    ok=(a>0).all() and abs(a.sum()/want-1)<1e-9 and max(cnt.values())==2 and set(deg.values())=={2} and len(m.boundaries)==1+len(d["islands"])
    if not ok: bad+=1; print("BAD",s,(a>0).all(),a.sum()/want-1,len(m.boundaries),1+len(d["islands"]),d)
    res["ok"]+=ok; minq.append((round(float(m.quality.min()),3),s))
print(res); print(sorted(minq)[:8],"bad",bad)
