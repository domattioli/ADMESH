import sys,numpy as np,admesh,shapely,warnings
from shapely.geometry import Polygon
from admesh.api import _derive_boundary_segments
from admesh._cdt import first_ring_crossing
R=sys.argv[1]
for f in ("adcirc_examples/wnat_test.14","adcirc_examples/wetting_and_drying_test.14"):
    m=admesh.read_fort14(R+"/tests/fixtures/fort14/"+f)
    s=_derive_boundary_segments(m.elements,m.nodes); rings=[m.nodes[x.node_ids] for x in s]
    print(f,"cross",first_ring_crossing(rings)); 
    for x in s:
        i=x.node_ids; u,c=np.unique(i,return_counts=True)
        r=m.nodes[i]; sa=.5*np.sum(r[:,0]*np.roll(r[:,1],-1)-np.roll(r[:,0],-1)*r[:,1])
        if (c>1).any() or len(s)<6: print("  ring n",len(i),"repeats",(c>1).sum(),"signed area",sa)
    tot=np.abs(admesh.api._ring_area(range(3),m.nodes)) 
    tri=shapely.polygons(m.nodes[m.elements]); print("  sum tri",shapely.area(tri).sum(),"union",shapely.union_all(tri).area)
    sg=[.5*np.sum(r[:,0]*np.roll(r[:,1],-1)-np.roll(r[:,0],-1)*r[:,1]) for r in rings]; print("  signed sum",sum(sg),"pos",[x for x in sg if x>0][:8])
    d=admesh.Domain.from_mesh(m); cen=m.nodes[m.elements].mean(1); print("  from_mesh: own centroids outside",(d.sdf(cen)>0).sum(),"of",len(cen))
    d=admesh.load_domain_from_fort14(R+"/tests/fixtures/fort14/"+f); print("  loader: own centroids outside",(d.sdf(cen)>0).sum(),"bbox",d.bbox, "mesh",m.nodes.min(0),m.nodes.max(0))
