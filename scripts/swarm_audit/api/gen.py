import warnings, numpy as np, shapely, admesh
from shapely.geometry import Polygon
from admesh.loaders import _domain_from_polygon

def star(rng,c,r,n,jag):
    a=np.sort(rng.uniform(0,2*np.pi,n)) if rng.random()<.5 else np.linspace(0,2*np.pi,n,endpoint=False)+rng.uniform(0,.3)
    rr=r*(1-jag*rng.random(n))
    return np.c_[c[0]+rr*np.cos(a),c[1]+rr*np.sin(a)]

def rand_domain(rng):
    while True:
        outer=star(rng,(0,0),1.0,int(rng.integers(3,16)),rng.uniform(0,.75))
        P=Polygon(outer)
        if not P.is_valid or P.area<.15: continue
        rings=[outer]; shell=P
        for _ in range(int(rng.integers(0,4))):
            c=rng.uniform(-.7,.7,2)
            h=star(rng,c,rng.uniform(.04,.3),int(rng.integers(3,9)),rng.uniform(0,.5))
            H=Polygon(h)
            if H.is_valid and H.area>1e-4 and shell.contains(H) and shell.boundary.distance(H)>1e-3:
                rings.append(h); shell=Polygon(outer,rings[1:])
                if not shell.is_valid or shell.geom_type!="Polygon": rings.pop(); shell=Polygon(outer,rings[1:])
        if rng.random()<.5: rings=[r[::-1] if rng.random()<.5 else r for r in rings]
        return rings

def gate(m,rings,h,fixed=True):
    """structural gate: list of defects"""
    bad=[]
    n,t=m.nodes,m.elements
    P=Polygon(rings[0],rings[1:]); scale=np.ptp(np.vstack(rings),axis=0).max()
    p=n[t]; ar=.5*((p[:,1,0]-p[:,0,0])*(p[:,2,1]-p[:,0,1])-(p[:,2,0]-p[:,0,0])*(p[:,1,1]-p[:,0,1]))
    if (ar<=0).any(): bad.append(f"nonpos area {int((ar<=0).sum())}")
    if (ar<=1e-12*h*h).any(): bad.append(f"zero-ish area {int((ar<=1e-12*h*h).sum())}")
    if len(np.unique(t))!=len(n): bad.append("unused nodes")
    if len(np.unique(n,axis=0))!=len(n): bad.append("dup nodes")
    e=np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),1)
    u,c=np.unique(e,axis=0,return_counts=True)
    if (c>2).any(): bad.append("edge>2")
    b=u[c==1]; deg=np.bincount(b.ravel(),minlength=len(n))
    if ((deg!=0)&(deg!=2)).any(): bad.append(f"bnd deg!=2: {int(((deg!=0)&(deg!=2)).sum())}")
    # boundary segments
    segs=m.boundaries
    if len(segs)!=len(rings): bad.append(f"nseg {len(segs)} != rings {len(rings)}")
    se=[]
    for s in segs:
        i=s.node_ids; se.append(np.sort(np.c_[i,np.roll(i,-1)],1))
        if len(np.unique(i))!=len(i): bad.append("seg repeats node")
    if segs:
        se=np.vstack(se); 
        if not np.array_equal(np.unique(se,axis=0),np.unique(b,axis=0)): bad.append("segments != boundary edges")
    if fixed:
        V=np.vstack(rings); S=set(map(tuple,n.tolist()))
        miss=[v for v in V.tolist() if tuple(v) not in S]
        if miss: bad.append(f"lost vertices {len(miss)}/{len(V)}")
        L=np.linalg.norm(n[b[:,0]]-n[b[:,1]],axis=1).sum(); 
        if abs(L-P.length)>1e-6*P.length: bad.append(f"perimeter {L:.6g} vs {P.length:.6g}")
        if abs(ar.sum()-P.area)>1e-6*P.area: bad.append(f"area {ar.sum():.6g} vs {P.area:.6g}")
        mid=n[b].mean(1); dd=shapely.distance(shapely.points(mid),P.boundary)
        if dd.max()>1e-6*scale: bad.append(f"bnd edge off ring {dd.max()/scale:.2g}")
    cen=p.mean(1); d=np.where(shapely.contains_xy(P,cen[:,0],cen[:,1]),0,shapely.distance(shapely.points(cen),P))
    if d.max()>1e-9*scale: bad.append(f"centroid outside {int((d>1e-9*scale).sum())} max {d.max()/scale:.2g}")
    d=np.where(shapely.contains_xy(P,n[:,0],n[:,1]),0,shapely.distance(shapely.points(n),P))
    if d.max()>1e-6*scale: bad.append(f"node outside max {d.max()/scale:.2g}")
    return bad

def mesh(rings,**kw):
    kw={"quality_gate":(0,0),"seed":0,**kw}
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        m=admesh.triangulate(_domain_from_polygon(rings),**kw)
    m_w=[str(x.message)[:120] for x in w]
    return m,m_w
