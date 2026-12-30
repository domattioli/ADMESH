"""Faster driver for :func:`admesh._stages.distmesh.distmesh2d` (#216).

:func:`distmesh2d` here runs the same iteration as the locked port, in the same
order and with the same rounding. Below ``OWN_DELAUNAY_FROM`` points the mesh is
identical bit for bit. From there on :mod:`admesh._accel.delaunay` triangulates
the points in the loop. It can choose other triangles than SciPy where points lie
on one circle or almost coincide, so the mesh can differ from the port's.
``ADMESH_DELAUNAY=scipy`` in the environment keeps the port's mesh at every size.

The loop also skips work whose result is already known:

* a pinned node that the boundary projection left unchanged is never projected
  again (its force is zero, so the projection would return the same point);
* the signed distance is not evaluated at a point that must be inside the domain.
  The solver only compares such a value with ``0`` or ``-geps``, and a distance
  changes by at most the length of the step, so an earlier value near the point
  is enough to know the answer (only for polygon domains, see :func:`_is_exact`);
* bars are deduplicated with one sort, and forces are summed with
  ``np.bincount``, which adds in the same order as ``np.add.at``.

The locked port stays the reference: ``tests/test_accel_distmesh2d.py`` compares
the two. Below ``OWN_DELAUNAY_FROM`` points this module compiles nothing.
"""
from __future__ import annotations

import os

import numpy as np
from scipy.spatial import cKDTree

from admesh._accel.delaunay import delaunay
from admesh._fast_sdf import fast_sdf
from admesh._stages import distmesh as _dm
from admesh.api import _translated

# All functions that a factory returns share one code object, and only they do.
_FAST_SDF_CODE = fast_sdf([np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])]).__code__
_TRANSLATED_CODE = _translated(len, np.zeros(2)).__code__

# From this many points on, the loop uses admesh._accel.delaunay. Below it the time
# saved is small, and the first call has to compile (about 6 s, once per install).
OWN_DELAUNAY_FROM = 2000


def _is_exact(fd):
    """True when ``fd`` came from ``fast_sdf``: pointwise, and an exact distance.

    ``triangulate`` may have moved it to a local origin, which changes neither.
    A function supplied by the user may be neither, so it gets every call the
    port makes.
    """
    if getattr(fd, "__code__", None) is _TRANSLATED_CODE:
        fd = fd.__wrapped__
    return getattr(fd, "__code__", None) is _FAST_SDF_CODE


def _length(v):
    return np.sqrt(v[..., 0] ** 2 + v[..., 1] ** 2)


def _unique_bars(t, n):
    """Same rows in the same order as ``_stages.distmesh._unique_bars``."""
    a, b, c = t.astype(np.int64).T
    key = np.concatenate([a * n + b, a * n + c, b * n + c])
    key.sort()
    first = np.ones(len(key), dtype=bool)
    first[1:] = key[1:] != key[:-1]
    return np.column_stack(np.divmod(key[first], n))


def _force_step(p, bars, hbars, Fscale, deltat, nfix):
    """Same result as the inline NumPy step of the port, bit for bit."""
    n = len(p)
    barvec = p[bars[:, 0]] - p[bars[:, 1]]
    L = _length(barvec)
    L0 = hbars * Fscale * np.sqrt((L ** 2).sum() / (hbars ** 2).sum())
    F = np.maximum(L0 - L, 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        Fvec = np.where(L[:, None] > 0, (F / L)[:, None] * barvec, 0.0)
    ends = np.concatenate([bars[:, 0], bars[:, 1]])
    p_new = p.copy()
    for axis in (0, 1):
        f = np.concatenate([Fvec[:, axis], -Fvec[:, axis]])
        p_new[nfix:, axis] += deltat * np.bincount(ends, f, minlength=n)[nfix:]
    return p_new


def _triangles(p):
    """Delaunay triangles of all points, for one round of the loop."""
    own = os.environ.get("ADMESH_DELAUNAY", "").strip().lower() != "scipy"
    t = delaunay(p) if own and len(p) >= OWN_DELAUNAY_FROM else None
    return _dm._delaunay(p) if t is None else t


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
    settled = np.zeros(n, dtype=bool)  # pinned nodes that the projection leaves alone

    step = _dm._cpp_distmesh_step if _dm._HAS_CPP else _force_step
    pold = None
    t = np.empty((0, 3), dtype=np.int64)
    bars = np.empty((0, 2), dtype=np.int64)
    for k in range(niter):
        if pold is None or _length(p - pold).max() / h0 > ttol:
            pold = p.copy()
            t_all = _triangles(p)
            cen = (p[t_all[:, 0]] + p[t_all[:, 1]] + p[t_all[:, 2]]) / 3.0
            if exact:
                inside = depth[t_all] + _length(cen[:, None] - seen[t_all]) < limit
                keep = inside.any(axis=1)  # one corner is enough proof
                keep[~keep] = fd(cen[~keep]) < -geps
            else:
                keep = fd(cen) < -geps
            t = np.sort(t_all[keep], axis=1)
            bars = _unique_bars(t, n)
        if bars.size == 0:
            break

        hbars = fh((p[bars[:, 0]] + p[bars[:, 1]]) / 2.0)
        p_new = step(p, bars, hbars, Fscale, deltat, nfix)

        # Project points that drifted outside back along the gradient of fd.
        rows = slice(None)
        if exact:
            known = settled | (depth + _length(p_new - seen) < limit)
            rows = np.flatnonzero(~known)
        q = p_new[rows]
        d = fd(q)
        if exact:
            seen[rows], depth[rows] = q, d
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
            q[outside] = po - shift
            p_new[rows] = q
        if exact:
            settled[:nfix] = (p_new[:nfix] == p[:nfix]).all(axis=1)

        if on_iter is not None:
            on_iter(k, p_new, t)
        done = nfix < n and _length(p_new[nfix:] - p[nfix:]).max() / h0 < dptol
        p = p_new
        if done:
            break

    # Final triangulation of the converged nodes and cleanup, as in the port.
    if n >= 3:
        t_all = _dm._delaunay(p)
        centroids = (p[t_all[:, 0]] + p[t_all[:, 1]] + p[t_all[:, 2]]) / 3.0
        t = np.sort(t_all[fd(centroids) < -geps], axis=1)
    return _dm.fixmesh(p, _dm._boundary_cleanup(p, t, None))[:2]
