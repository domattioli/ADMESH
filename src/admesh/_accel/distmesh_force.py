"""Numba force step for distmesh (#216). Optional and additive.

Same call signature and result as the compiled ``distmesh2d_step`` hook and the
inline NumPy force step in :mod:`admesh._stages.distmesh`::

    p_new = distmesh2d_step(p, bars, hbars, Fscale, deltat, nfix)

The arithmetic follows the NumPy path operation for operation (bar length,
``L0``, force accumulation in the same order) so that the result agrees with it
to rounding. The one global reduction, ``sum(L**2) / sum(hbars**2)``, is done
with NumPy so it uses the same pairwise summation as the reference.

Optional and unused by default: measured about 1.07x end to end on WNAT (#216
is parked). Importing this module needs Numba. If Numba is missing, ``ImportError`` is
raised and callers fall back to the NumPy or C++ path.
"""
from __future__ import annotations

import numpy as np
from numba import njit


@njit(cache=True)
def _bar_lengths(p, bars):
    m = bars.shape[0]
    L = np.empty(m)
    for i in range(m):
        dx = p[bars[i, 0], 0] - p[bars[i, 1], 0]
        dy = p[bars[i, 0], 1] - p[bars[i, 1], 1]
        L[i] = np.sqrt(dx * dx + dy * dy)
    return L


@njit(cache=True)
def _apply_forces(p, bars, hbars, L, Fscale, root, deltat, nfix):
    m = bars.shape[0]
    n = p.shape[0]
    ftot = np.zeros((n, 2))
    # np.add.at order in the reference: all "+" contributions, then all "-".
    for i in range(m):
        if L[i] > 0.0:
            f = max(hbars[i] * Fscale * root - L[i], 0.0)
            c = f / L[i]
            a = bars[i, 0]
            b = bars[i, 1]
            ftot[a, 0] += c * (p[a, 0] - p[b, 0])
            ftot[a, 1] += c * (p[a, 1] - p[b, 1])
    for i in range(m):
        if L[i] > 0.0:
            f = max(hbars[i] * Fscale * root - L[i], 0.0)
            c = f / L[i]
            a = bars[i, 0]
            b = bars[i, 1]
            ftot[b, 0] += -(c * (p[a, 0] - p[b, 0]))
            ftot[b, 1] += -(c * (p[a, 1] - p[b, 1]))
    out = p.copy()
    for j in range(nfix, n):
        out[j, 0] = p[j, 0] + deltat * ftot[j, 0]
        out[j, 1] = p[j, 1] + deltat * ftot[j, 1]
    return out


def distmesh2d_step(p, bars, hbars, Fscale, deltat, nfix):
    p = np.ascontiguousarray(p, dtype=np.float64)
    bars = np.ascontiguousarray(bars, dtype=np.int64)
    hbars = np.ascontiguousarray(hbars, dtype=np.float64)
    if bars.shape[0] == 0:
        return p.copy()
    L = _bar_lengths(p, bars)
    root = np.sqrt((L ** 2).sum() / (hbars ** 2).sum())
    return _apply_forces(p, bars, hbars, L, float(Fscale), float(root),
                         float(deltat), int(nfix))
