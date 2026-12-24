import sys
src=open('src/admesh/_cpp/distmesh_module.cpp').read(); out=sys.argv[1]
def m(name,*prs):
    s=src
    for a,b in prs:
        assert s.count(a)==1,(name,a); s=s.replace(a,b)
    open(f'{out}/{name}.cpp','w').write(s)
m('running_sum',('L2_np.attr("sum")()','py::float_([&]{double t=0;for(py::ssize_t i=0;i<M;++i)t+=L2[i];return t;}())'))
m('one_scatter',('''        Ftot[2 * bars[2 * i] + 1] += fy[i];
    }
    for (py::ssize_t i = 0; i < M; ++i) {''','''        Ftot[2 * bars[2 * i] + 1] += fy[i];'''))
m('cutoff',('fx[i] = L[i] > 0.0 ?','fx[i] = L[i] > 1e-14 ?'))
m('order',('h * py::float_(Fscale) * root','h * (py::float_(Fscale) * root)'))
m('nan_clamp',('d <= 0.0 ? 0.0 : d','d > 0.0 ? d : 0.0'))
m('nfix_off',('k < 2 * nfix &&','k < 2 * nfix - 1 &&'))
