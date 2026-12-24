"""snapshot meshes: python snap.py out.pkl [set]"""
import sys,pickle,time
sys.path.insert(0,"/tmp/claude-0/s/555865376264/scratchpad/api-audit")
from gen import *
R="/home/user/ADMESH/.claude/worktrees/agent-aec27416036a0b648/"
out={}
def run(name,dom,**kw):
    kw={"quality_gate":(0,0),"seed":0,**kw}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try: m=admesh.triangulate(dom,**kw); out[name]=(m.nodes,m.elements,[s.node_ids for s in m.boundaries],m.quality)
        except Exception as e: out[name]=repr(e)[:100]
from admesh import domains
from admesh.loaders import _domain_from_polygon
for n,d in domains.ALL.items():
    for b in("fixed","free"):
        for h in (.1,.2): run(f"port {n} {b} {h}",d,h_max=h,boundary=b)
        run(f"port {n} {b} medial",d,h_max=.15,h_min=.04,medial_method="grid",boundary=b)
        run(f"port {n} {b} octree",d,h_max=.15,h_min=.04,background="octree",boundary=b)
for s in range(60):
    rng=np.random.default_rng(s); rings=rand_domain(rng); h=float(rng.choice([.1,.2,.35]))
    for b in("fixed","free"): run(f"rand {s} {b}",_domain_from_polygon(rings),h_max=h,boundary=b)
    if s<12: run(f"rand {s} channel",_domain_from_polygon(rings),h_max=.3,h_min=.05,channel_refine=True)
F=R+"tests/fixtures/"
for n,f,h in (("Block_O",F+"meshes/Block_O.14",None),("wetdry",F+"fort14/adcirc_examples/wetting_and_drying_test.14",None),("wnat.json",R+"web/examples/wnat.json",.8)):
    for b in("fixed","free"): run(f"{n} {b}",f,boundary=b,**({} if h is None else dict(h_max=h)))
pickle.dump(out,open(sys.argv[1],"wb")); print(admesh.__file__,len(out))
