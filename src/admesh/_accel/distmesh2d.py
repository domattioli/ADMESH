"""Faster driver for :func:`admesh._stages.distmesh.distmesh2d` (#216).

:func:`distmesh2d` here runs the same iteration as the locked port, in the same
order and with the same rounding, so the mesh is identical bit for bit. It only
skips work whose result is already known:

* a pinned node that the boundary projection left unchanged is never projected
  again (its force is zero, so the projection would return the same point);
* the signed distance is not evaluated deep inside the domain, where the solver
  only compares it with a threshold (see :func:`admesh._fast_sdf.solver_view`);
* bars are collected and sorted per node instead of through ``np.unique``, and
  the force step runs in Numba (:mod:`admesh._accel.distmesh_force`).

The locked port stays the reference: ``tests/test_accel_distmesh2d.py`` compares
the two. Importing this module needs Numba; callers fall back to the port.
"""
from __future__ import annotations

import numpy as np
from numba import njit
from scipy.spatial import cKDTree

from admesh._accel import distmesh_force
from admesh._fast_sdf import solver_view
from admesh._stages import distmesh as _dm


@njit(cache=True)
def _filter_sort(t_all, keep):
    """``np.sort(t_all[keep], axis=1)``."""
    out = np.empty((np.count_nonzero(keep), 3), np.int64)
    m = 0
    for i in range(t_all.shape[0]):
        if keep[i]:
            a, b, c = t_all[i]
            if a > b:
                a, b = b, a
            if b > c:
                b, c = c, b
            if a > b:
                a, b = b, a
            out[m, 0], out[m, 1], out[m, 2] = a, b, c
            m += 1
    return out


@njit(cache=True)
def _unique_bars(t, n):
    """Same rows in the same order as ``_stages.distmesh._unique_bars``."""
    start = np.zeros(n + 1, np.int64)
    for a, b, _c in t:
        start[a + 1] += 2
        start[b + 1] += 1
    for i in range(n):
        start[i + 1] += start[i]
    fill = start[:-1].copy()
    other = np.empty(start[n], np.int64)
    for a, b, c in t:
        other[fill[a]] = b
        other[fill[a] + 1] = c
        other[fill[b]] = c
        fill[a] += 2
        fill[b] += 1
    bars = np.empty((start[n], 2), np.int64)
    m = 0
    for a in range(n):
        lo, hi = start[a], start[a + 1]
        for i in range(lo + 1, hi):  # insertion sort: a node has few bars
            v = other[i]
            j = i - 1
            while j >= lo and other[j] > v:
                other[j + 1] = other[j]
                j -= 1
            other[j + 1] = v
        for i in range(lo, hi):
            if i == lo or other[i] != other[i - 1]:
                bars[m, 0], bars[m, 1] = a, other[i]
                m += 1
    return bars[:m].copy()


@njit(cache=True)
def _centroids(p, t):
    out = np.empty((t.shape[0], 2))
    for i in range(t.shape[0]):
        a, b, c = t[i]
        out[i, 0] = (p[a, 0] + p[b, 0] + p[c, 0]) / 3.0
        out[i, 1] = (p[a, 1] + p[b, 1] + p[c, 1]) / 3.0
    return out


@njit(cache=True)
def _midpoints(p, bars):
    out = np.empty((bars.shape[0], 2))
    for i in range(bars.shape[0]):
        a, b = bars[i]
        out[i, 0] = (p[a, 0] + p[b, 0]) / 2.0
        out[i, 1] = (p[a, 1] + p[b, 1]) / 2.0
    return out


@njit(cache=True)
def _max_move(p, q, first):
    """Largest distance between matching rows of ``p`` and ``q`` from ``first`` on."""
    best = 0.0
    for i in range(first, p.shape[0]):
        dx = p[i, 0] - q[i, 0]
        dy = p[i, 1] - q[i, 1]
        best = max(best, dx * dx + dy * dy)
    return np.sqrt(best)


def _add_fixed_points(p, pfix, geps):
    """Fixed points first, then the free points that are not within ``geps`` of one."""
    if len(p):
        # The tree only finds candidates; the distance test is the port's own.
        near = np.isfinite(cKDTree(pfix).query(p, distance_upper_bound=2.0 * geps)[0])
        keep = ~near
        keep[near] = np.min(
            np.linalg.norm(p[near][:, None, :] - pfix[None, :, :], axis=2), axis=1
        ) > geps if near.any() else True
        p = p[keep]
    return np.vstack([pfix, p])


def distmesh2d(
    fd, fh, h0, bbox, pfix=None, *, initial_points=None, dptol=2e-3, ttol=0.27,
    Fscale=1.2, deltat=0.2, geps_factor=1e-3, niter=500, seed=0, on_iter=None,
):
    """Same arguments and result as the port, without ``return_diagnostics``."""
    if fh is None:
        fh = lambda q: np.ones(len(q), dtype=float)  # noqa: E731
    geps = geps_factor * h0
    deps = np.sqrt(np.finfo(float).eps) * h0
    pointwise = getattr(fd, "exact_distance", False)
    fd_exact = fd
    if pointwise:
        fd = solver_view(fd, bbox, geps)

    if initial_points is not None:
        p = np.asarray(initial_points, dtype=float).reshape(-1, 2)
        p = p[fd(p) < geps]
    else:
        p = _dm._initial_distribution(bbox, h0)
        p = p[fd(p) < geps]
        p = _dm._rejection_method(p, fh, np.random.default_rng(seed))
    nfix = 0
    if pfix is not None:
        pfix = np.asarray(pfix, dtype=float).reshape(-1, 2)
        nfix = len(pfix)
        if nfix:
            p = _add_fixed_points(p, pfix, geps)

    step = _dm._cpp_distmesh_step if _dm._HAS_CPP else distmesh_force.distmesh2d_step
    pold = None
    t = np.empty((0, 3), dtype=np.int64)
    bars = np.empty((0, 2), dtype=np.int64)
    live = slice(None)  # rows whose projection can still change them
    for k in range(niter):
        if pold is None or _max_move(p, pold, 0) / h0 > ttol:
            pold = p.copy()
            t_all = _dm._delaunay(p).astype(np.int64)
            t = _filter_sort(t_all, fd(_centroids(p, t_all)) < -geps)
            bars = _unique_bars(t, len(p))
        if bars.size == 0:
            break

        hbars = fh(_midpoints(p, bars))
        p_new = step(p, bars, hbars, Fscale, deltat, nfix)

        # Project points that drifted outside back along the gradient of fd.
        q = p_new[live]
        d = fd(q)
        outside = d > 0
        if outside.any():
            po = q[outside]
            d_o = d[outside]
            dx = (fd_exact(po + np.array([deps, 0.0])) - d_o) / deps
            dy = (fd_exact(po + np.array([0.0, deps])) - d_o) / deps
            denom = dx * dx + dy * dy
            safe = denom > 0
            shift = np.zeros_like(po)
            shift[safe, 0] = d_o[safe] * dx[safe] / denom[safe]
            shift[safe, 1] = d_o[safe] * dy[safe] / denom[safe]
            q[outside] = po - shift
            p_new[live] = q
        if pointwise and nfix:
            settled = (p_new[:nfix] == p[:nfix]).all(axis=1)
            live = np.concatenate([np.flatnonzero(~settled), np.arange(nfix, len(p))])

        if on_iter is not None:
            on_iter(k, p_new, t)
        done = nfix < len(p) and _max_move(p_new, p, nfix) / h0 < dptol
        p = p_new
        if done:
            break

    # Final triangulation of the converged nodes and cleanup, as in the port.
    if len(p) >= 3:
        t_all = _dm._delaunay(p)
        centroids = (p[t_all[:, 0]] + p[t_all[:, 1]] + p[t_all[:, 2]]) / 3.0
        t = np.sort(t_all[fd(centroids) < -geps], axis=1)
    return _dm.fixmesh(p, _dm._boundary_cleanup(p, t, None))[:2]
