from common import *
import pickle
def key(t): 
    t=np.sort(t,axis=1); return set(map(tuple,t.tolist()))
for f in ["WNAT_fixed","WNAT_free","ENPAC_fixed","ENPAC_free"]:
    D=pickle.load(open(f"seq_{f}.pkl","rb")); seq=D["seq"]; h0=D["info"]["h0"]
    out=[]
    prev=None; unusedprev=None; chg=0
    for p,t in seq[:]:
        a,b,c=p[t[:,0]],p[t[:,1]],p[t[:,2]]
        det=(b[:,0]-a[:,0])*(c[:,1]-a[:,1])-(b[:,1]-a[:,1])*(c[:,0]-a[:,0])
        near=(np.abs(det)<1e-9*h0*h0).sum()
        un=np.setdiff1d(np.arange(len(p)),t.ravel())
        if unusedprev is not None and not np.array_equal(un,unusedprev): chg+=1
        unusedprev=un
        if prev is not None and len(prev[0])==len(p):
            pp,pt=prev
            det2=lambda q,t:(q[t[:,1],0]-q[t[:,0],0])*(q[t[:,2],1]-q[t[:,0],1])-(q[t[:,1],1]-q[t[:,0],1])*(q[t[:,2],0]-q[t[:,0],0])
            d0=det2(pp,pt); d1=det2(p,pt)
            inv=((np.sign(d0)*d1)<=0)&(np.abs(d0)>1e-9*h0*h0)
            same=len(key(pt)&key(t)); moved=(p!=pp).any(axis=1).sum()
            out.append((near,int(inv.sum()),len(t)-same,moved,len(un)))
        prev=(p,t)
    o=np.array(out); print(f,"h0",h0,"calls",len(seq),"unusedchg",chg); print(" near0 / inverted / tri changed / moved / unused"); print(o[:6].tolist()); print(" med",np.median(o,axis=0),"max",o.max(axis=0),"calls w/ inversions",(o[:,1]>0).sum())
