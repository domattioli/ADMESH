import cProfile,pstats,numpy as np,admesh,warnings
from admesh.loaders import _domain_from_polygon
c=lambda p:np.clip(.02+.3*np.hypot(p[:,0]-.5,p[:,1]-.5),.02,.1)
d=_domain_from_polygon([np.array([[0,0],[1,0],[1,1],[0,1.]])])
pr=cProfile.Profile(); pr.enable(); admesh.triangulate(d,seed=0,quality_gate=(0,0),h_max=.1,size_field=c,background="octree",max_iter=20); pr.disable()
pstats.Stats(pr).sort_stats("cumtime").print_stats(16)
