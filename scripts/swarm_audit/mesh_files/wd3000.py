import dataclasses, warnings, time, sys, admesh; warnings.simplefilter("ignore")
f="tests/fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"
d=admesh.load_domain_from_fort14(f)
if sys.argv[1]=="old": d=dataclasses.replace(d,bbox=(-2992.416713, -4909.816232, 49914.809892, 50091.911765))
its=[0]
def cb(*a,**k): its[0]+=1
for b,h,mi in (("free",3000.,20),("free",3000.,100),("fixed",3000.,20)):
    t=time.time(); m=admesh.triangulate(d,h_max=h,seed=0,boundary=b,quality_gate=(0,0),max_iter=mi); print(sys.argv[1],b,h,mi,m.n_nodes,"%.1fs"%(time.time()-t),flush=True)
