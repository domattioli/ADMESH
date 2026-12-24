import pickle,sys,numpy as np
from scipy.spatial import cKDTree
a,b=(pickle.load(open(f,"rb")) for f in sys.argv[1:3]); same=bits=0; 
for k in a:
    x,y=a[k],b[k]
    if isinstance(x,str) or isinstance(y,str):
        if isinstance(x,str)!=isinstance(y,str) or x!=y: print(k,"|",x if isinstance(x,str) else len(x[0]),"->",y if isinstance(y,str) else len(y[0]))
        else: same+=1
        continue
    seg=len(x[2])==len(y[2]) and all(np.array_equal(p,q) for p,q in zip(x[2],y[2]))
    if x[0].shape==y[0].shape and np.array_equal(x[1],y[1]):
        d=np.abs(x[0]-y[0]).max()
        if d==0 and seg: same+=1
        elif d<1e-8*np.ptp(x[0]) and seg: bits+=1; mx=max(globals().get("mx",0),d)
        else: print(k,"node max diff",d,"seg same",seg)
    else: print(k,f"nodes {len(x[0])}->{len(y[0])} tri {len(x[1])}->{len(y[1])} minq {x[3].min():.3f}->{y[3].min():.3f} meanq {x[3].mean():.3f}->{y[3].mean():.3f} segs {len(x[2])}->{len(y[2])}", "maxdist",cKDTree(x[0]).query(y[0])[0].max())
print("identical",same,"round-off only",bits,"max",globals().get("mx",0),"of",len(a))
