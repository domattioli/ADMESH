import re,json,sys,time,warnings,pathlib,concurrent.futures as cf
W=pathlib.Path("web/worker.js").read_text()
src=re.search(r"const PY_RUN = `\n(.*?)\n`;",W,re.S).group(1)
CASES={
"square":[[[100,100],[900,100],[900,500],[100,500]]],
"tri":[[[0,0],[1000,0],[500,600]]],
"L":[[[0,0],[1000,0],[1000,300],[400,300],[400,600],[0,600]]],
"island":[[[0,0],[1000,0],[1000,600],[0,600]],[[400,200],[400,400],[600,400],[600,200]]],
"islandCCW":[[[0,0],[1000,0],[1000,600],[0,600]],[[400,200],[600,200],[600,400],[400,400]]],
"tiny_island":[[[0,0],[1000,0],[1000,600],[0,600]],[[500,300],[503,300],[502,303]]],
"near_wall":[[[0,0],[1000,0],[1000,600],[0,600]],[[1,200],[1,400],[200,400],[200,200]]],
"near_wall_eps":[[[0,0],[1000,0],[1000,600],[0,600]],[[0.01,200],[0.01,400],[200,400],[200,200]]],
"two_close":[[[0,0],[1000,0],[1000,600],[0,600]],[[300,200],[300,400],[499,400],[499,200]],[[501,200],[501,400],[700,400],[700,200]]],
"spike":[[[0,0],[1000,0],[1000,600],[500,600],[500,5],[490,600],[0,600]]],
"neck":[[[0,0],[480,0],[499,300],[501,300],[520,0],[1000,0],[1000,600],[520,600],[501,310],[499,310],[480,600],[0,600]]],
"needle":[[[0,0],[1000,1],[0,2]]],
"tinydomain":[[[0,0],[3,0],[3,3],[0,3]]],
"collinear":[[[0,0],[500,0],[1000,0],[1000,600],[0,600]]],
"closepts":[[[0,0],[1000,0],[1000,0.5],[1000,600],[0,600]]],
}
def go(n):
    import os; ns={}; exec(src,ns)
    p=f"/tmp/claude-0/s/555865376264/scratchpad/draw/p_{n}.json"; json.dump({"name":n,"rings":CASES[n]},open(p,"w"))
    t=time.time()
    try:
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            r=json.loads(ns["run"](p,None,None,None))
        return n,r["stats"],{k:(v["ok"],v["count"]) for k,v in r["checks"].items()},round(time.time()-t,1),[str(x.message)[:120] for x in w][:3]
    except Exception as e: return n,type(e).__name__,str(e)[:200],round(time.time()-t,1)
if __name__=="__main__":
    with cf.ProcessPoolExecutor(3) as ex:
        for r in ex.map(go, sys.argv[1:] or CASES): print(*r,flush=True)
