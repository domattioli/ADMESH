import importlib.util, sys, time, glob, numpy as np
sys.path.insert(0,'tests')
def load(d):
    f=glob.glob(f'/tmp/claude-0/s/555865376264/scratchpad/parity/{d}/*.so')[0]
    s=importlib.util.spec_from_file_location('_distmesh_cpp',f); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m.distmesh2d_step
def ref(p,bars,hbars,Fscale,deltat,nfix):
    barvec = p[bars[:, 0]] - p[bars[:, 1]]
    L = np.sqrt((barvec ** 2).sum(axis=1))
    L0 = hbars * Fscale * np.sqrt((L ** 2).sum() / (hbars ** 2).sum())
    F = np.maximum(L0 - L, 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        Fvec = np.where(L[:, None] > 0, (F / L)[:, None] * barvec, 0.0)
    Ftot = np.zeros_like(p)
    np.add.at(Ftot, bars[:, 0], Fvec); np.add.at(Ftot, bars[:, 1], -Fvec)
    if nfix>0: Ftot[:nfix]=0.0
    return p+deltat*Ftot
d=sys.argv[1]; step=load(d)
rng=np.random.default_rng(0); bad=0; n=0; mx=0
for M in (1,7,8,9,127,128,129,1000,20000):
  for k in range(20):
    N=max(4,M//3); p=rng.uniform(-90,30,(N,2)); bars=rng.integers(0,N,(M,2)); h=rng.uniform(.05,.5,M)*rng.choice([1,1e3])
    a=ref(p,bars,h,1.2,.2,k%3); b=step(p,bars,h,1.2,.2,k%3); n+=1
    if a.tobytes()!=b.tobytes(): bad+=1; mx=max(mx,np.abs(a-b).max())
N=5143;M=14100
p=rng.uniform(-90,30,(N,2)); bars=np.sort(rng.integers(0,N,(M,2)),axis=1); bars=bars[np.lexsort(bars.T[::-1])]; h=np.full(M,.5)
def t(f):
    r=[]
    for _ in range(400):
        t0=time.perf_counter(); f(p,bars,h,1.2,.2,100); r.append(time.perf_counter()-t0)
    return f'{min(r)*1e6:.0f}/{np.median(r)*1e6:.0f}us'
print(f'{d:9s} mismatched {bad}/{n} max {mx:.2e}  step min/median {t(step)}', ' numpy',t(ref) if d=='old' else '')
