# mutation fuzz of fort.14 and msh readers: only the documented error, never a silent boundary change for whitespace edits
import io, numpy as np, os, collections
os.environ["ADMESH_NO_SHARE_HINT"]="1"
from admesh import Mesh, BoundarySegment as B, read_fort14, write_fort14, read_msh, write_msh, Fort14ParseError, GmshParseError
rng=np.random.default_rng(3); I=lambda *a: np.array(a,dtype=np.int64)
m=Mesh(np.array([[0,0],[1.5,0],[1.5,1.25],[0,1.25],[3,3.]]),np.array([[0,1,2],[0,2,3],[2,4,3]]),(B(I(0,1),0,True),B(I(1,2),0,False),B(I(2,4,3,0),24,False)),np.array([1,2,3,4,5.]),title="t")
for w,r,E in ((write_fort14,read_fort14,Fort14ParseError),(write_msh,read_msh,GmshParseError)):
    b=io.StringIO(); w(m,b); L=b.getvalue().splitlines(); c=collections.Counter()
    for t in range(20000):
        K=list(L); k=int(rng.integers(1,len(K))); op=int(rng.integers(6))
        if op==0: del K[k]
        elif op==1: K.insert(k,K[int(rng.integers(len(K)))])
        elif op==2:
            T=K[k].split(); 
            if T: T[int(rng.integers(len(T)))]=str(rng.choice(["-1","0","99","x","nan","1e3","2.0","","3 3"])); K[k]=" ".join(T)
        elif op==3: K=K[:k]
        elif op==4: T=K[k].split(); K[k]=" ".join(T[:-1])
        else: T=K[k].split(); K[k]=" ".join(T+["7"])
        try: r(io.StringIO("\n".join(K))); c["ok"]+=1
        except E: c["parse error"]+=1
        except Exception as e:
            key=f"{type(e).__name__}: {str(e)[:70]}"; c[key]+=1
            if c[key]==1: print("   example:", key, "op",op,"line",k,repr(L[k]),"->",repr(K[k]) if k<len(K) else None)
    print(r.__name__, dict(c))
