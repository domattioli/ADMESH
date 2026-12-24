import json
from admesh.description import *
from admesh import read_fort14
d={"units":"km","outer":{"shape":"circle","diameter":10},"islands":[{"shape":"ellipse","length":4,"width":.8,"heading":0,"position":{"direction":"east","distance":3}}],"h_max":.5}
m=mesh_from_description(d); print(m.n_nodes,m.n_elements,m.quality.min(),m.quality.mean(),[(s.bc_type,len(s.node_ids)) for s in m.boundaries])
m.to_fort14(S:='/tmp/claude-0/s/555865376264/scratchpad/text/bay.14'); print(open(S).read()[:200])
for bad in ({**d,"outer":{"shape":"circle","radius":5}},{**d,"h_max":1}):
    try: mesh_from_description(bad)
    except DescriptionError as e: print(e)
import matplotlib
