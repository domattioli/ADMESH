"""Move the nodes of a small patch so that its triangles get a better shape.

Used by :func:`admesh.balance_valence_triangles` after an edge flip. Not a port:
the solver of the port moves nodes by bar forces and then triangulates again,
which would undo the flip. Here the triangles stay as they are. Without Numba the
same code runs as plain Python, only slower.
"""

from __future__ import annotations

import numpy as np

try:
    from numba import njit
except ImportError:  # pragma: no cover - Numba is a dependency

    def njit(**_options):
        return lambda f: f


@njit(cache=True)
def _node_energy(x: np.ndarray, tris: np.ndarray, sign: np.ndarray, n: int) -> float:
    """Sum of 1 / quality over the triangles at node ``n``, or infinity if one is flat or turned over."""
    total = 0.0
    for t in range(len(tris)):
        i, j, k = tris[t, 0], tris[t, 1], tris[t, 2]
        if n != i and n != j and n != k:
            continue
        ux, uy = x[j, 0] - x[i, 0], x[j, 1] - x[i, 1]
        vx, vy = x[k, 0] - x[i, 0], x[k, 1] - x[i, 1]
        edges = ux**2 + uy**2 + vx**2 + vy**2 + (vx - ux) ** 2 + (vy - uy) ** 2
        area = sign[t] * (ux * vy - uy * vx)
        if area <= 1e-6 * edges:
            return np.inf
        total += edges / (2.0 * 3.0**0.5 * area)
    return total


@njit(cache=True)
def relax_patch(x: np.ndarray, tris: np.ndarray, sign: np.ndarray, free: np.ndarray, sweeps: int = 12) -> None:
    """Move the nodes ``free`` of a small patch in place, one Newton step each per sweep.

    Every step lowers the energy of the node, and a triangle that turns flat has
    infinite energy. So no triangle can turn over, and the patch keeps its outline.
    """
    for _ in range(sweeps):
        largest = 0.0
        for n in free:
            shortest = np.inf
            for t in range(len(tris)):
                if n == tris[t, 0] or n == tris[t, 1] or n == tris[t, 2]:
                    for m in tris[t]:
                        if m != n:
                            shortest = min(shortest, np.hypot(x[m, 0] - x[n, 0], x[m, 1] - x[n, 1]))
            x0, y0 = x[n, 0], x[n, 1]
            h = 1e-3 * shortest
            f = np.empty((3, 3))
            for i in range(3):
                for j in range(3):
                    x[n, 0], x[n, 1] = x0 + (i - 1) * h, y0 + (j - 1) * h
                    f[i, j] = _node_energy(x, tris, sign, n)
            x[n, 0], x[n, 1] = x0, y0
            if not np.isfinite(f).all():
                continue
            gx, gy = (f[2, 1] - f[0, 1]) / (2 * h), (f[1, 2] - f[1, 0]) / (2 * h)
            hxx = (f[2, 1] - 2 * f[1, 1] + f[0, 1]) / h**2
            hyy = (f[1, 2] - 2 * f[1, 1] + f[1, 0]) / h**2
            hxy = (f[2, 2] - f[2, 0] - f[0, 2] + f[0, 0]) / (4 * h**2)
            det = hxx * hyy - hxy**2
            if det > 0.0 and hxx > 0.0:
                dx, dy = (hxy * gy - hyy * gx) / det, (hxy * gx - hxx * gy) / det
            else:
                dx, dy = -gx * shortest**2, -gy * shortest**2
            step = np.hypot(dx, dy)
            if step == 0.0:
                continue
            scale = min(1.0, 0.3 * shortest / step)
            for _k in range(8):
                x[n, 0], x[n, 1] = x0 + scale * dx, y0 + scale * dy
                if _node_energy(x, tris, sign, n) < f[1, 1]:
                    largest = max(largest, scale * step / shortest)
                    break
                scale *= 0.5
            else:
                x[n, 0], x[n, 1] = x0, y0
        if largest < 1e-3:
            break
