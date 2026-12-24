from common import *
import pickle
from scipy.spatial import Delaunay, _qhull
D=pickle.load(open("seq_WNAT_fixed.pkl","rb")); seq=D["seq"][::12]
def best(f,n=5):
    r=[]
    for _ in range(n):
        t=time.perf_counter(); f(); r.append(time.perf_counter()-t)
    return min(r)*1e3/len(seq)
def raw(opts):
    def f():
        for p,t in seq:
            q=_qhull._Qhull(b"d",p,opts,required_options=b"Qt",furthest_site=False,incremental=False,interior_point=None)
            out=q.get_simplex_facet_array(); q.close()
    return f
print("Delaunay ms", best(lambda:[Delaunay(p).simplices for p,_ in seq]))
def same(opts):
    ok=0
    for p,t in seq:
        q=_qhull._Qhull(b"d",p,opts,required_options=b"Qt",furthest_site=False,incremental=False,interior_point=None)
        s=q.get_simplex_facet_array()[0]; q.close()
        ok+=set(map(tuple,np.sort(s,1).tolist()))==set(map(tuple,np.sort(t,1).tolist()))
    return ok,len(seq)
for o in [b"Qbb Qc Qz Q12",b"Qbb Qz Q12",b"Qbb Q12",b"Qz Q12",b"Q12",b"Qbb Qc Qz Q12 Q3",b"Qbb Qc Qz Q12 Q8", b"Qbb Qz Q12 Q3 Q5",b"Qbb Qz Q12 Q15"]:
    try: print(o, "ms",round(best(raw(o)),2), "same", same(o))
    except Exception as e: print(o,"ERR",str(e)[:200])
