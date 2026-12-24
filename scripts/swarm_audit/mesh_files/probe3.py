import json, os, tempfile, numpy as np, warnings, signal, time
import admesh
from admesh import load_domain_from_json as J, load_domain_from_toml as T, triangulate
d=tempfile.mkdtemp()
SQ=[[0,0],[1,0],[1,1],[0,1]]; H=[[.4,.4],[.6,.4],[.6,.6],[.4,.6]]
class TO(Exception): pass
def al(*a): raise TO("timeout")
signal.signal(signal.SIGALRM, al)
def go(name, load, text, ext):
    p=os.path.join(d,"x."+ext); open(p,"w").write(text)
    t=time.time(); signal.alarm(25)
    try:
        dom=load(p)
        info=f"pts={None if dom.pts is None else dom.pts.shape} holes={[h.shape for h in dom.holes]} pfix={None if dom.pfix is None else dom.pfix.tolist()} bbox={dom.bbox}"
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            try:
                m=triangulate(dom,h_max=.2,seed=0,quality_gate=(0,0))
                a=m.nodes[m.elements]; ar=.5*abs((a[:,1,0]-a[:,0,0])*(a[:,2,1]-a[:,0,1])-(a[:,2,0]-a[:,0,0])*(a[:,1,1]-a[:,0,1]))
                info+=f" MESH n={m.n_nodes} area={ar.sum():.3f} minA={ar.min():.2e}"
            except TO: info+=" MESH TIMEOUT"
            except Exception as e: info+=f" MESH {type(e).__name__}: {str(e)[:140]}"
        ws={str(x.message)[:80] for x in w}
        print(f"{name:28s}", info, ws or "")
    except TO: print(f"{name:28s} TIMEOUT")
    except Exception as e: print(f"{name:28s} RAISES {type(e).__name__}: {str(e)[:160]}")
    signal.alarm(0)
def j(name, rings, **k): go("json "+name, J, json.dumps({"rings":rings,**k}), "json")
j("open", [SQ]); j("closed",[SQ+SQ[:1]]); j("cw",[SQ[::-1]]); j("dup vertex",[[SQ[0],SQ[0]]+SQ[1:]])
j("hole",[SQ,H]); j("hole first",[H,SQ]); j("hole outside",[SQ,[[2,0],[3,0],[3,1],[2,1]]]); j("hole empty",[SQ,[]]); j("hole 2 pts",[SQ,H[:2]])
j("2 pts",[SQ[:2]]); j("1 pt",[SQ[:1]]); j("2pts closed",[[SQ[0],SQ[1],SQ[0]]]); j("collinear",[[[0,0],[.5,0],[1,0]]]); j("nan",[SQ[:2]+[[float('nan'),1]]+SQ[3:]]); j("inf",[SQ[:2]+[[float('inf'),1]]+SQ[3:]])
j("3d",[[p+[0] for p in SQ]]); j("3d hole",[SQ,[p+[0] for p in H]]); j("flat ring",SQ); j("dict ring",[{"coords":SQ}]); j("ragged",[[[0,0],[1],[1,1]]]); j("str",[[["a","b"],[1,0],[1,1]]])
j("fixed flat",[SQ],fixed_points=[.5,.5]); j("fixed outside",[SQ],fixed_points=[[5,5]]); j("bbox str",[SQ],bbox="abcd"); j("bbox nan",[SQ],bbox=[0,0,float('nan'),1]); j("bbox small",[SQ],bbox=[0,0,.5,.5])
j("bbox int",[SQ],bbox=5)
go("json top list",J,json.dumps([SQ]),"json"); go("json invalid",J,"{","json")
go("json BOM",J,"\ufeff"+json.dumps({"rings":[SQ]}),"json")
t=lambda *a,**k: go(*a,**k)
c=lambda r: "coords = "+json.dumps(r)+"\n"
t("toml two fixed tables",T,"[domain]\n[[domain.rings]]\n"+c(SQ)+"[[domain.fixed_points]]\ncoords=[[0.5,0.5]]\n[[domain.fixed_points]]\ncoords=[[0.25,0.75]]\n","toml")
t("toml fixed inline",T,"[domain]\nfixed_points=[[0.5,0.5]]\n[[domain.rings]]\n"+c(SQ),"toml")
t("toml fixed one coord",T,"[domain]\n[[domain.rings]]\n"+c(SQ)+"[[domain.fixed_points]]\ncoords=[0.5,0.5]\n","toml")
t("toml rings inline",T,"[domain]\nrings=["+json.dumps(SQ)+"]\n","toml")
t("toml typo coord hole",T,"[domain]\n[[domain.rings]]\n"+c(SQ)+"[[domain.rings]]\ncoord = "+json.dumps(H)+"\n","toml")
t("toml typo outer",T,"[domain]\n[[domain.rings]]\npts = "+json.dumps(SQ)+"\n","toml")
