import dataclasses, warnings, numpy as np, admesh
from shapely.geometry import Polygon, MultiPolygon; from shapely.ops import unary_union
from admesh.quality import *; warnings.simplefilter("ignore")
f="tests/fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"
src=admesh.read_fort14(f); U=unary_union([Polygon(src.nodes[t]) for t in src.elements])
new=admesh.load_domain_from_fort14(f); old=dataclasses.replace(new,bbox=(-2992.416713, -4909.816232, 49914.809892, 50091.911765))
def q(m):
    a=m.nodes[m.elements]; L2=((a-np.roll(a,1,1))**2).sum((1,2)); u=a[:,1]-a[:,0]; v=a[:,2]-a[:,0]; A=abs(u[:,0]*v[:,1]-u[:,1]*v[:,0])/2
    return 4*np.sqrt(3)*A/L2, A
print("source area %.4e"%U.area)
for b in ("free","fixed"):
  for h in (1500.,3000.):
    for n,d in (("old",old),("new",new)):
        try: m=admesh.triangulate(d,h_max=h,seed=0,boundary=b,quality_gate=(0,0))
        except Exception as e: print(b,h,n,type(e).__name__,str(e)[:80]); continue
        Q,A=q(m); M=unary_union([Polygon(m.nodes[t]) for t in m.elements])
        print(b,h,n,"nodes",m.n_nodes,"min q %.3f mean q %.3f"%(Q.min(),Q.mean()),"water missed %.2f%% land covered %.2f%%"%(100*U.difference(M).area/U.area,100*M.difference(U).area/U.area))
