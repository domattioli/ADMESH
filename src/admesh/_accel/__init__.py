"""Accelerators for distmesh (#216). Both return the port's result bit for bit.

``distmesh2d`` is the solver loop that ``admesh.triangulate`` runs by default. It
is plain NumPy. ``ADMESH_ACCEL=0`` in the environment runs the port instead.

``distmesh_force`` is an optional Numba force step. Nothing uses it by default;
bind it with ``admesh.api.use_force_kernel("numba")``. Only this one needs Numba.
"""
