import random, copy, math, json, time, sys
from admesh.description import *
BAY={"units":"km","outer":{"shape":"circle","diameter":10},"islands":[{"shape":"ellipse","length":4,"width":.8,"heading":0,"position":{"direction":"east","distance":3}},{"shape":"polygon","vertices":[[-3,0],[-2,0],[-2,1]]}],"h_max":.5,"h_min":.1}
def paths(n,p=()):
    yield p
    it = n.items() if isinstance(n,dict) else enumerate(n) if isinstance(n,list) else ()
    for k,v in it: yield from paths(v,p+(k,))
P=[p for p in paths(BAY) if p]
J=[None,True,False,0,-0.0,-1,1e-320,1e308,-1e308,math.nan,math.inf,-math.inf,10**400,-10**4299*10,"","x","\ud800","1",b"x",[],[[]],{}, {"x":1,"y":2},{"x":math.nan,"y":[]},{"shape":"polygon","vertices":[[0,0]]*999},{"shape":"circle"},{1:2},(1,2),set(),object(),1+2j,lambda:0,[1,2],[[0,0],[0,0],[0,0]],[[0,0],[1e4,0],[1e4,1e4]],3.3,.001,1e4]
n=ok=0; mx=0
for s in range(20000):
    R=random.Random(s); d=copy.deepcopy(BAY)
    for _ in range(R.randint(1,3)):
        p=R.choice(P); node=d
        try:
            for k in p[:-1]: node=node[k]
            r=R.random()
            if r<.8: node[p[-1]]=R.choice(J)
            elif r<.9: del node[p[-1]]
            else: node[R.choice(["radius",5,None,"a b"])]=1
        except Exception: pass
    t=time.time()
    try: compile_description(d); ok+=1
    except DescriptionError as e:
        n+=1; assert len(str(e))<8000 and all("\n" not in x for x in e.errors); str(e).encode()
    mx=max(mx,time.time()-t)
print("rejected",n,"accepted",ok,"slowest s",round(mx,3))
