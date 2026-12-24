import io,hashlib
from admesh.description import *
import admesh
out=[]
b={"units":"km","outer":{"shape":"circle","diameter":10},"islands":[{"shape":"ellipse","length":4,"width":.8,"heading":0,"position":{"direction":"east","distance":3}}],"h_max":.5}
for d in (b,{**b,"h_min":.1},{**b,"h_max":.2}):
    f=io.StringIO(); mesh_from_description(d).to_fort14(f); out.append(hashlib.sha256(f.getvalue().encode()).hexdigest()[:12])
c=compile_description(b); print(out, admesh.triangulate(c.domain,h_max=c.h_max,boundary="free").n_nodes)
