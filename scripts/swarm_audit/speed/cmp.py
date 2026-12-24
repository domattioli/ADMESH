"""python cmp.py NAME boundary : locked loop vs accelerated loop, interleaved timing + exact comparison."""
from common import *
from admesh._stages import routine
from admesh._accel import distmesh2d as acc
name,b=sys.argv[1:3]; runs=int(sys.argv[3]) if len(sys.argv)>3 else 3
d,_=load(name)
kw=dict(h_max=CALL_ARGS[name]["h_max"],quality_gate=(0,0),boundary=b)
ref=routine.distmesh2d
def go(f):
    routine.distmesh2d=f; t=time.perf_counter(); c=time.process_time(); m=admesh.triangulate(d,**kw); return m,time.perf_counter()-t,time.process_time()-c
R=[];A=[]
go(ref);go(acc.distmesh2d)
for i in range(runs):
    m0,w0,c0=go(ref); m1,w1,c1=go(acc.distmesh2d); R.append((w0,c0)); A.append((w1,c1))
    assert np.array_equal(m0.nodes,m1.nodes) and np.array_equal(m0.elements,m1.elements), ("DIFF",m0.nodes.shape,m1.nodes.shape)
R=np.array(R);A=np.array(A)
print(name,b,"identical; wall ref",np.round(np.sort(R[:,0]),2),"acc",np.round(np.sort(A[:,0]),2),"ratio %.2f"%(np.median(R[:,0])/np.median(A[:,0])),"cpu ref/acc %.2f %.2f"%(np.median(R[:,1]),np.median(A[:,1])))
