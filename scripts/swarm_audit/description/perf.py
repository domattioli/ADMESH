import time, sys, warnings
from admesh.description import *
import admesh.description as D
D.MAX_NODES=1e9
def go(tag,d):
    t=time.time(); m=mesh_from_description(d); print(tag,m.n_nodes,[s.node_ids.size for s in m.boundaries][:3],round(m.quality.min(),3),round(time.time()-t,1),flush=True)
ex={"units":"km","outer":{"shape":"circle","diameter":10},"islands":[{"shape":"ellipse","length":4,"width":.8,"heading":0,"position":{"direction":"east","distance":3}}]}
go("ex",ex); go("ex",ex)
go("h100",{**ex,"h_max":.1}); go("h50",{**ex,"h_max":.05}); go("h22",{**ex,"h_max":.0225})
go("grade50",{**ex,"h_max":.5,"h_min":.05}); go("grade22",{**ex,"h_max":.5,"h_min":.0225})
go("thin1000",{"units":"m","outer":{"shape":"rectangle","length":10000,"width":10,"heading":0},"h_max":10})
go("thin1000x20",{"units":"m","outer":{"shape":"rectangle","length":10000,"width":200,"heading":0},"h_max":10})
go("thin5000x20",{"units":"m","outer":{"shape":"rectangle","length":50000,"width":200,"heading":0},"h_max":10})
