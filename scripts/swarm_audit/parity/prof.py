import sys,time,cProfile,pstats; sys.path[:0]=['tests']
import test_cpp_parity as T
for n in ('fixed_ring_graded','pts_driver'):
    pr=cProfile.Profile(); t=time.time(); pr.enable(); r=T.MESHES[n](); pr.disable(); print(n,time.time()-t,len(r[0]),len(r[1]))
    pstats.Stats(pr).sort_stats('tottime').print_stats(6)
