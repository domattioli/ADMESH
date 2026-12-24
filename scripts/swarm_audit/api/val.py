from gen import *
from admesh import balance_valence_triangles, BalanceConfig, Mesh
import dataclasses
from scipy.spatial import Delaunay
def ar(n,t):
    p=n[t]; return .5*((p[:,1,0]-p[:,0,0])*(p[:,2,1]-p[:,0,1])-(p[:,2,0]-p[:,0,0])*(p[:,1,1]-p[:,0,1]))
cnt=dict(neg=0,area=0,bnd=0,edge3=0,n=0,flips=0,qual=0,noband=0)
ex=None
for s in range(200):
    rng=np.random.default_rng(s); rings=rand_domain(rng); h=float(rng.choice([.1,.2]))
    m,w=mesh(rings,h_max=h,max_iter=int(rng.choice([1,5,60])))
    r=balance_valence_triangles(m); n=r.mesh
    a0,a1=ar(m.nodes,m.elements),ar(n.nodes,n.elements)
    cnt["n"]+=1; cnt["flips"]+=r.edges_flipped
    if (a1<=0).any(): cnt["neg"]+=1
    if abs(np.abs(a1).sum()-a0.sum())>1e-9: 
        cnt["area"]+=1; ex=ex or (s,h,np.abs(a1).sum(),a0.sum())
    e=lambda t:np.unique(np.sort(np.concatenate([t[:,[0,1]],t[:,[1,2]],t[:,[2,0]]]),1),axis=0,return_counts=True)
    u0,c0=e(m.elements); u1,c1=e(n.elements)
    if not np.array_equal(u0[c0==1],u1[c1==1]): cnt["bnd"]+=1
    if (c1>2).any(): cnt["edge3"]+=1
print(cnt,"first area defect",ex)
# scale
sm=dataclasses.replace(m,nodes=m.nodes*1e-9)
print("scale 1", balance_valence_triangles(m).edges_flipped,"scale 1e-8",balance_valence_triangles(dataclasses.replace(m,nodes=m.nodes*1e-8)).edges_flipped)
# no boundaries on mesh
print("mesh without boundaries", balance_valence_triangles(dataclasses.replace(m,boundaries=())).edges_flipped)
