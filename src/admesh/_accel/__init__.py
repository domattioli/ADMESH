"""Optional accelerators, not used by default and not imported by ``admesh``.

``distmesh_force`` is a Numba force step for distmesh (#216). It agrees with the
NumPy step exactly, but measured only about 1.07x end to end on WNAT, because
the force step is about 14 percent of the run time (see
``specs/032-open-issue-sweep/baselines.md``). It is kept for experiments; bind
it with ``admesh.api.use_force_kernel("numba")``. Numba is needed only here.
"""
