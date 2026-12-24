import sys, numpy as np
from admesh import read_msh
for n in ["unique","collide","nogroups","quads","order2"]:
    try: m=read_msh(f"{sys.argv[1]}/{n}.msh")
    except Exception as e: print(n, type(e).__name__, e); continue
    E=set()
    for t in m.elements: 
        for a,b in ((0,1),(1,2),(2,0)): E.add(frozenset((int(t[a]),int(t[b]))))
    print(n, m.n_nodes, m.n_elements, "orphans", m.n_nodes-len(np.unique(m.elements)))
    for s in m.boundaries:
        i=s.node_ids; bad=sum(frozenset((int(a),int(b))) not in E for a,b in zip(i,i[1:]))
        print("   ", repr(s.bc_type), "open" if s.is_open else "land", len(i), "steps that are not mesh edges:", bad, "of", len(i)-1)
