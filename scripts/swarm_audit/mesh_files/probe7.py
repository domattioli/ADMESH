import json, sys, time, warnings, tempfile, os, signal, admesh, numpy as np
from admesh import load_domain_from_json as J
d=tempfile.mkdtemp(); SQ=[[0,0],[1,0],[1,1],[0,1]]; H=[[.4,.4],[.6,.4],[.6,.6],[.4,.6]]
def run(name,rings,**k):
    p=os.path.join(d,"x.json"); json.dump({"rings":rings},open(p,"w")); dom=J(p); t=time.time()
    signal.alarm(100)
    try: m=admesh.triangulate(dom,seed=0,quality_gate=(0,0),**k)
    except Exception as e: print(name,k,type(e).__name__,str(e)[:100],"%.1fs"%(time.time()-t)); return
    a=m.nodes[m.elements]; ar=.5*abs((a[:,1,0]-a[:,0,0])*(a[:,2,1]-a[:,0,1])-(a[:,2,0]-a[:,0,0])*(a[:,1,1]-a[:,0,1])).sum()
    print(name,k,"n",m.n_nodes,"area",round(ar,3),"%.1fs"%(time.time()-t)); signal.alarm(0)
class TO(Exception): pass
def h(*a): raise TO()
signal.signal(signal.SIGALRM,h); warnings.simplefilter("ignore")
O=[[2,0],[3,0],[3,1],[2,1]]
{"a":lambda:run("order swapped",[H,SQ],h_max=.2,boundary="free"),
 "b":lambda:run("order swapped",[H,SQ]),
 "c":lambda:run("hole outside",[SQ,O],h_max=.2,boundary="free"),
 "d":lambda:run("hole outside",[SQ,O],h_max=.2)}[sys.argv[1]]()
