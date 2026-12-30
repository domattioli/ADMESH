"""Accelerators for distmesh (#216).

``distmesh2d`` is the solver loop that ``admesh.triangulate`` runs by default. It
returns the port's result bit for bit below 2,000 points. ``ADMESH_ACCEL=0`` in
the environment runs the port instead.

``delaunay`` triangulates the points inside that loop from 2,000 points on. The
mesh can then differ slightly from the port's. ``ADMESH_DELAUNAY=scipy`` turns it
off. It needs Numba; without Numba the loop uses SciPy.

``distmesh_force`` is an optional Numba force step. Nothing uses it by default;
bind it with ``admesh.api.use_force_kernel("numba")``.
"""
