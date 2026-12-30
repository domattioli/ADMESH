"""Delaunay triangulation for the distmesh loop (#216).

:func:`delaunay` inserts the points one by one into a triangulation and restores
the Delaunay property with edge flips (Lawson 1977). One extra vertex "at
infinity" closes the triangulation, so the convex hull needs no special case and
no artificial far points.

The predicates use plain floating point. The result is therefore checked: when a
check fails, :func:`delaunay` returns ``None`` and the caller uses SciPy.

Where the Delaunay triangulation is unique, the triangles are the ones that
SciPy returns, in another order. It is not unique when four points lie on one
circle, and rounding decides when two points almost coincide. Then the two can
return different, equally valid triangles.
"""
from __future__ import annotations

import numpy as np

try:
    from numba import njit
except ImportError:  # pragma: no cover - the web build has no Numba
    njit = None

AVAILABLE = njit is not None


def _jit(f):
    return njit(cache=True, nogil=True)(f) if AVAILABLE else f


@_jit
def _orient(p, a, b, c):
    """Twice the signed area of (a, b, c); positive when counterclockwise."""
    return (p[b, 0] - p[a, 0]) * (p[c, 1] - p[a, 1]) - (p[b, 1] - p[a, 1]) * (p[c, 0] - p[a, 0])


@_jit
def _in_circle(p, a, b, c, d, tol=2e-15):
    """Positive when d is inside the circle of the counterclockwise (a, b, c).

    A value below ``tol`` times the size of its terms counts as 0. The default is
    the rounding error, so that no edge flips forever.
    """
    ax = p[a, 0] - p[d, 0]
    ay = p[a, 1] - p[d, 1]
    bx = p[b, 0] - p[d, 0]
    by = p[b, 1] - p[d, 1]
    cx = p[c, 0] - p[d, 0]
    cy = p[c, 1] - p[d, 1]
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    det = a2 * (bx * cy - by * cx) + b2 * (cx * ay - cy * ax) + c2 * (ax * by - ay * bx)
    size = (
        a2 * (abs(bx * cy) + abs(by * cx))
        + b2 * (abs(cx * ay) + abs(cy * ax))
        + c2 * (abs(ax * by) + abs(ay * bx))
    )
    return det if abs(det) > tol * size else 0.0


@_jit
def _must_flip(p, inf, new, u, v, d):
    """True when the edge u-v between (new, u, v) and the vertex d must go."""
    if d == inf:  # u-v is on the hull: keep it unless ``new`` lies on it
        return _orient(p, new, u, v) <= 0.0
    if u == inf:
        return _orient(p, new, d, v) > 0.0
    if v == inf:
        return _orient(p, new, u, d) > 0.0
    return _in_circle(p, new, u, v, d) > 0.0


@_jit
def _build(p, order, tol2):
    """Return (triangles, neighbors, used rows, status); status 0 means success.

    ``nb[i, k]`` is the triangle across the edge opposite vertex ``k``. The
    vertex ``len(p)`` is the one at infinity.
    """
    n = len(p)
    inf = n
    t = np.empty((2 * n + 2, 3), dtype=np.int64)
    nb = np.empty((2 * n + 2, 3), dtype=np.int64)

    # First triangle: the first point, one apart from it, one off their line.
    a = order[0]
    ib = 1
    while ib < n and (p[order[ib], 0] - p[a, 0]) ** 2 + (p[order[ib], 1] - p[a, 1]) ** 2 <= tol2:
        ib += 1
    if ib >= n:
        return t, nb, 0, 1
    b = order[ib]
    ab2 = (p[b, 0] - p[a, 0]) ** 2 + (p[b, 1] - p[a, 1]) ** 2
    ic = ib + 1
    while ic < n and _orient(p, a, b, order[ic]) ** 2 <= 1e-12 * ab2 * ab2:
        ic += 1
    if ic >= n:
        return t, nb, 0, 1
    c = order[ic]
    if _orient(p, a, b, c) < 0:
        b, c = c, b
    t[0] = (a, b, c)
    t[1] = (inf, c, b)
    t[2] = (inf, a, c)
    t[3] = (inf, b, a)
    nb[0] = (1, 2, 3)
    nb[1] = (0, 3, 2)
    nb[2] = (0, 1, 3)
    nb[3] = (0, 2, 1)
    m = 4
    at = 0
    stack = np.empty(4096, dtype=np.int64)

    for step in range(1, n):
        if step == ib or step == ic:
            continue
        v = order[step]
        # Walk towards v. ``at`` is always a finite triangle.
        came = -1
        steps = 0
        while True:
            goto = -1
            for k in range(3):
                j = nb[at, k]
                if j != came and _orient(p, t[at, (k + 1) % 3], t[at, (k + 2) % 3], v) < 0.0:
                    goto = j
                    break
            if goto < 0:
                break
            came = at
            at = goto
            if t[at, 0] == inf or t[at, 1] == inf or t[at, 2] == inf:
                break  # outside the hull, in view of this hull edge
            steps += 1
            if steps > m:
                return t, nb, m, 2
        twin = False
        for k in range(3):
            w = t[at, k]
            if w != inf and (p[w, 0] - p[v, 0]) ** 2 + (p[w, 1] - p[v, 1]) ** 2 <= tol2:
                twin = True
        if twin:  # a second point at the same place gets no triangle
            if t[at, 0] == inf or t[at, 1] == inf or t[at, 2] == inf:
                at = came
            continue

        # Split triangle ``at`` into three around v. v is vertex 0 of each.
        i, j, k = at, m, m + 1
        m += 2
        x, y, z = t[i]
        nx, ny, nz = nb[i]
        t[i] = (v, x, y)
        t[j] = (v, y, z)
        t[k] = (v, z, x)
        nb[i] = (nz, j, k)
        nb[j] = (nx, k, i)
        nb[k] = (ny, i, j)
        for q in range(3):
            if nb[nx, q] == i:
                nb[nx, q] = j
                break
        for q in range(3):
            if nb[ny, q] == i:
                nb[ny, q] = k
                break
        stack[0], stack[1], stack[2] = i, j, k
        top = 3
        while top:
            top -= 1
            i = stack[top]
            j = nb[i, 0]
            q = 0
            while nb[j, q] != i:
                q += 1
            d = t[j, q]
            x, y = t[i, 1], t[i, 2]
            if not _must_flip(p, inf, v, x, y, d):
                continue
            # (v, x, y) + (d, y, x)  ->  (v, x, d) + (v, d, y)
            dx_side = nb[j, (q + 1) % 3]  # across the edge x-d
            dy_side = nb[j, (q + 2) % 3]  # across the edge d-y
            vy_side = nb[i, 1]
            t[i, 2] = d
            nb[i, 0] = dx_side
            nb[i, 1] = j
            t[j] = (v, d, y)
            nb[j] = (dy_side, vy_side, i)
            for r in range(3):
                if nb[dx_side, r] == j:
                    nb[dx_side, r] = i
                    break
            for r in range(3):
                if nb[vy_side, r] == i:
                    nb[vy_side, r] = j
                    break
            if top + 2 > len(stack):
                return t, nb, m, 3
            stack[top] = i
            stack[top + 1] = j
            top += 2
        at = i
        # Continue from a finite triangle at v.
        for _ in range(m):
            if t[at, 1] != inf and t[at, 2] != inf:
                break
            at = nb[at, 1]
        else:
            return t, nb, m, 4
    return t, nb, m, 0


@_jit
def _check(p, t, nb, m):
    """True when the triangles tile the convex hull and every edge is Delaunay.

    The circle test is looser than the one in ``_build``: rounding depends on the
    order of the corners, and points on one circle would fail without a fault.
    """
    inf = len(p)
    for i in range(m):
        a, b, c = t[i]
        finite = a != inf and b != inf and c != inf
        if finite and not _orient(p, a, b, c) > 0.0:
            return False
        for k in range(3):
            j = nb[i, k]
            if j > i:
                u, v = t[i, (k + 1) % 3], t[i, (k + 2) % 3]
                for q in range(3):
                    if nb[j, q] == i:
                        break
                else:
                    return False
                if t[j, (q + 1) % 3] != v or t[j, (q + 2) % 3] != u:
                    return False
                if finite and t[j, q] != inf and _in_circle(p, a, b, c, t[j, q], 1e-13) > 0.0:
                    return False
    return True


def _snake(p):
    """Rows of points with equal counts, every second row backwards.

    Neighbors in the order are then close together, also where the points are
    much denser in one place than in another.
    """
    n = len(p)
    rows = max(int(np.sqrt(n / 4.0)), 1)
    row = np.empty(n, dtype=np.int64)
    row[np.argsort(p[:, 1], kind="stable")] = np.arange(n) * rows // n
    return np.lexsort((np.where(row % 2 == 0, p[:, 0], -p[:, 0]), row))


def _order(p):
    """Insertion order: rounds of random points, each about twice the one before.

    Inserting row after row makes long chains of flips when the points lie in
    regular rows, as they do in an even mesh. A coarse random start prevents that
    (Amenta, Choi and Rote 2003). The random numbers are always the same.
    """
    pick = np.random.default_rng(0).permutation(len(p))
    ends = [len(p)]
    while ends[-1] > 500:
        ends.append(ends[-1] // 2)
    parts = []
    start = 0
    for end in reversed(ends):
        part = np.sort(pick[start:end])
        parts.append(part[_snake(p[part])])
        start = end
    return np.concatenate(parts)


def delaunay(p):
    """Counterclockwise Delaunay triangles of ``p`` as (M, 3) int64, or ``None``.

    ``None`` means: use another method. The points may be too few, all on one
    line or not finite, or rounding broke the triangulation. Of points that
    coincide, only the first in insertion order gets triangles.
    """
    p = np.ascontiguousarray(p, dtype=np.float64)
    if not AVAILABLE or len(p) < 3 or not np.isfinite(p).all():
        return None
    low = p.min(axis=0)
    size = float((p.max(axis=0) - low).max())
    if not size > 0.0:
        return None
    q = p - low
    t, nb, m, status = _build(q, _order(q), (1e-14 * size) ** 2)
    if status or not _check(q, t, nb, m):
        return None
    t = t[:m]
    return t[(t != len(p)).all(axis=1)]
