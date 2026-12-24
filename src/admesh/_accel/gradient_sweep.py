"""A close start value for the gradient limiter.

:func:`admesh._stages.mesh_size.solve_iter` lowers sizes by one grid cell per
pass, so a small size in a large box takes thousands of passes. Fast sweeping
(Zhao 2005) solves nearly the same equation in a few passes; ``solve_iter`` then
only has the last digits to do. Without Numba there is no sweep, and
``solve_iter`` starts from the sizes themselves as before.
"""

from __future__ import annotations

import numpy as np

try:
    from numba import njit
except ImportError:  # pragma: no cover - Numba is a dependency
    njit = None


def _sweep(h0: np.ndarray, g: float, delta: float) -> np.ndarray:
    """Largest ``h <= h0`` with ``|grad h| <= g`` on a grid; the outermost cells keep ``h0``."""
    h = h0.copy()
    ny, nx = h.shape
    step = g * delta
    stop = 1e-12 * h.max()
    while True:
        change = 0.0
        for k in range(4):
            for jj in range(1, ny - 1):
                j = jj if k & 1 else ny - 1 - jj
                for ii in range(1, nx - 1):
                    i = ii if k & 2 else nx - 1 - ii
                    a, b = min(h[j, i - 1], h[j, i + 1]), min(h[j - 1, i], h[j + 1, i])
                    if a > b:
                        a, b = b, a
                    x = a + step
                    if x > b:
                        x = 0.5 * (a + b + max(2.0 * step**2 - (a - b) ** 2, 0.0) ** 0.5)
                    if x < h[j, i]:
                        change = max(change, h[j, i] - x)
                        h[j, i] = x
        if change <= stop:
            return h


def sweep_start(h0: np.ndarray, g: float, delta: float) -> np.ndarray:
    """Sizes ``h0`` limited to the gradient ``g``, nearly; ``h0`` itself without Numba."""
    return h0 if njit is None else _sweep(h0, g, delta)


if njit is not None:
    _sweep = njit(cache=True)(_sweep)
