from common import *
import cProfile, pstats
name=sys.argv[1]; b=sys.argv[2] if len(sys.argv)>2 else "fixed"
d,_=load(name)
kw=dict(h_max=CALL_ARGS[name]["h_max"], quality_gate=(0,0), boundary=b)
admesh.triangulate(d,**kw)
pr=cProfile.Profile(); t=time.perf_counter(); c=time.process_time()
pr.enable(); m=admesh.triangulate(d,**kw); pr.disable()
print(name,b,"wall",time.perf_counter()-t,"cpu",time.process_time()-c,len(m.nodes),len(m.elements))
pstats.Stats(pr).sort_stats("tottime").print_stats(22)
