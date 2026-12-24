"""Faster driver for :func:`admesh._stages.distmesh.distmesh2d` (#216).

:func:`distmesh2d` here runs the same iteration as the locked port, in the same
order and with the same rounding, so the mesh is identical bit for bit. It only
skips work whose result is already known:

* a pinned node that the boundary projection left unchanged is never projected
  again (its force is zero, so the projection would return the same point);
* the signed distance is not evaluated at a point that must be inside the domain.
  The solver only compares such a value with ``0`` or ``-geps``, and a distance
  changes by at most the length of the step, so an earlier value near the point
  is enough to know the answer (only for polygon domains, see :func:`_is_exact`);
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
from admesh._fast_sdf import fast_sdf
from admesh._stages import distmesh as _dm

# Every function that fast_sdf returns shares one code object.
_FAST_SDF_CODE = fast_sdf([np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])]).__code__


def _is_exact(fd):
    """True when ``fd`` came from ``fast_sdf``: pointwise, and an exact distance.

    A function supplied by the user may be neither, so it gets every call the
    port makes.
    """
    return getattr(fd, "__code__", None) is _FAST_SDF_CODE


@njit(cache=True)
def _undecided_nodes(p, seen, depth, settled, limit):
    """Rows of ``p`` whose signed distance has to be evaluated.

    ``depth[i]`` is the signed distance at ``seen[i]``.
    """
    rows = np.empty(p.shape[0], np.int64)
    m = 0
    for i in range(p.shape[0]):
        if i < settled.shape[0] and settled[i]:
            continue
        if depth[i] + np.hypot(p[i, 0] - seen[i, 0], p[i, 1] - seen[i, 1]) < limit:
            continue
        rows[m] = i
        m += 1
    return rows[:m].copy()


@njit(cache=True)
def _undecided_triangles(cen, t, seen, depth, limit):
    """Rows of ``cen`` that no corner of the triangle proves to be inside."""
    rows = np.empty(t.shape[0], np.int64)
    m = 0
    for i in range(t.shape[0]):
        for j in t[i]:
            if depth[j] + np.hypot(cen[i, 0] - seen[j, 0], cen[i, 1] - seen[j, 1]) < limit:
                break
        else:
            rows[m] = i
            m += 1
    return rows[:m].copy()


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
        fh = lambda q: np.ones(len(q), dtype=float)
    geps = geps_factor * h0
    deps = np.sqrt(np.finfo(float).eps) * h0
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

    n = len(p)
    if n == 0:
        raise ValueError("distmesh2d: no point lies inside the domain; use a smaller h0")
    exact = _is_exact(fd)
    limit = -2.0 * geps  # further inside than any threshold below
    seen = p.copy()
    depth = np.full(n, np.inf)
    settled = np.zeros(nfix, dtype=bool)  # pinned nodes that the projection leaves alone
    everything = np.arange(n)

    step = _dm._cpp_distmesh_step if _dm._HAS_CPP else distmesh_force.distmesh2d_step
    pold = None
    t = np.empty((0, 3), dtype=np.int64)
    bars = np.empty((0, 2), dtype=np.int64)
    for k in range(niter):
        if pold is None or _max_move(p, pold, 0) / h0 > ttol:
            pold = p.copy()
            t_all = _dm._delaunay(p).astype(np.int64)
            cen = _centroids(p, t_all)
            if exact:
                rows = _undecided_triangles(cen, t_all, seen, depth, limit)
                keep = np.ones(len(cen), dtype=bool)
                keep[rows] = fd(cen[rows]) < -geps
            else:
                keep = fd(cen) < -geps
            t = _filter_sort(t_all, keep)
            bars = _unique_bars(t, n)
        if bars.size == 0:
            break

        hbars = fh(_midpoints(p, bars))
        p_new = step(p, bars, hbars, Fscale, deltat, nfix)

        # Project points that drifted outside back along the gradient of fd.
        rows = _undecided_nodes(p_new, seen, depth, settled, limit) if exact else everything
        q = p_new[rows]
        d = fd(q)
        if exact:
            seen[rows] = q
            depth[rows] = d
        outside = d > 0
        if outside.any():
            po = q[outside]
            d_o = d[outside]
            dx = (fd(po + np.array([deps, 0.0])) - d_o) / deps
            dy = (fd(po + np.array([0.0, deps])) - d_o) / deps
            denom = dx * dx + dy * dy
            safe = denom > 0
            shift = np.zeros_like(po)
            shift[safe, 0] = d_o[safe] * dx[safe] / denom[safe]
            shift[safe, 1] = d_o[safe] * dy[safe] / denom[safe]
            p_new[rows[outside]] = po - shift
        if exact:
            settled = (p_new[:nfix] == p[:nfix]).all(axis=1)

        if on_iter is not None:
            on_iter(k, p_new, t)
        done = nfix < n and _max_move(p_new, p, nfix) / h0 < dptol
        p = p_new
        if done:
            break

    # Final triangulation of the converged nodes and cleanup, as in the port.
    if n >= 3:
        t_all = _dm._delaunay(p)
        centroids = (p[t_all[:, 0]] + p[t_all[:, 1]] + p[t_all[:, 2]]) / 3.0
        t = np.sort(t_all[fd(centroids) < -geps], axis=1)
    return _dm.fixmesh(p, _dm._boundary_cleanup(p, t, None))[:2]
