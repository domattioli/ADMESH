"""Constrained triangulation helpers for ``triangulate(boundary="fixed")``.

API-layer code, not a MATLAB port. NumPy, SciPy and plain Python only: no
Numba and no compiled extension, so it runs in the browser build (Pyodide).

Two steps turn an ordinary Delaunay triangulation of the mesh nodes into one
that honours the boundary rings:

* :func:`constrained_triangles` recovers every missing constraint segment by
  edge flips (Sloan, 1993). Constraint segments are never flipped.
* :func:`inside_triangles` labels the regions that the constraint segments
  cut out by flood fill and tests each region once against the domain, so the
  mesh boundary is exactly the constraint segments. A per-triangle centroid
  test cannot promise that.
"""

from __future__ import annotations

from collections import deque
from typing import Callable

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def _orient(p: np.ndarray, a: int, b: int, c: int) -> float:
    return float((p[b, 0] - p[a, 0]) * (p[c, 1] - p[a, 1])
                 - (p[b, 1] - p[a, 1]) * (p[c, 0] - p[a, 0]))


def _ccw(p: np.ndarray, tris: np.ndarray) -> np.ndarray:
    t = np.array(tris, dtype=np.int64)
    o = ((p[t[:, 1], 0] - p[t[:, 0], 0]) * (p[t[:, 2], 1] - p[t[:, 0], 1])
         - (p[t[:, 1], 1] - p[t[:, 0], 1]) * (p[t[:, 2], 0] - p[t[:, 0], 0]))
    flip = o < 0
    t[flip] = t[flip][:, [0, 2, 1]]
    return t


class _Mesh:
    """Triangle soup with half-edge and vertex-star lookups, for flips."""

    def __init__(self, p: np.ndarray, tris: np.ndarray):
        self.p = p
        self.tri = [list(map(int, t)) for t in tris]
        self.he: dict[tuple[int, int], int] = {}
        self.star: dict[int, set[int]] = {}
        for i, (a, b, c) in enumerate(self.tri):
            self._add(i, a, b, c)

    def _add(self, i: int, a: int, b: int, c: int) -> None:
        self.he[(a, b)] = i
        self.he[(b, c)] = i
        self.he[(c, a)] = i
        for v in (a, b, c):
            self.star.setdefault(v, set()).add(i)

    def _remove(self, i: int) -> None:
        a, b, c = self.tri[i]
        for e in ((a, b), (b, c), (c, a)):
            del self.he[e]
        for v in (a, b, c):
            self.star[v].discard(i)

    def third(self, i: int, a: int, b: int) -> int:
        return next(v for v in self.tri[i] if v != a and v != b)

    def flip(self, u: int, v: int) -> tuple[int, int]:
        """Replace edge (u, v) by the other diagonal; return it as (x, y)."""
        t1 = self.he[(u, v)]
        t2 = self.he[(v, u)]
        x = self.third(t1, u, v)  # left of u->v
        y = self.third(t2, u, v)  # right of u->v
        self._remove(t1)
        self._remove(t2)
        self.tri[t1] = [x, y, v]
        self.tri[t2] = [y, x, u]
        self._add(t1, x, y, v)
        self._add(t2, y, x, u)
        return x, y

    def array(self) -> np.ndarray:
        live = set(self.he.values())
        return np.array([self.tri[i] for i in sorted(live)], dtype=np.int64)


def _first_crossing(m: _Mesh, a: int, b: int):
    """First edge crossed by segment a-b, as (u, v) with u right, v left."""
    p = m.p
    for ti in m.star.get(a, ()):
        tri = m.tri[ti]
        k = tri.index(a)
        if b in (tri[(k + 1) % 3], tri[(k + 2) % 3]):
            return None  # edge a-b already present
    d = p[b] - p[a]
    for ti in m.star.get(a, ()):
        tri = m.tri[ti]
        k = tri.index(a)
        u, v = tri[(k + 1) % 3], tri[(k + 2) % 3]
        du = _orient(p, a, b, u)
        dv = _orient(p, a, b, v)
        if du < 0.0 < dv:
            return u, v
        # A node on the line a-b ahead of a blocks the constraint; one behind
        # a is harmless.
        for w, dw in ((u, du), (v, dv)):
            if dw == 0.0 and float((p[w] - p[a]) @ d) > 0.0:
                raise ValueError("constraint passes through a mesh node")
    raise ValueError("constraint start node has no triangle in the way")


def _crossing_edges(m: _Mesh, a: int, b: int) -> list[tuple[int, int]]:
    first = _first_crossing(m, a, b)
    if first is None:
        return []
    out = [first]
    u, v = first
    guard = 4 * len(m.tri) + 16
    while guard:
        guard -= 1
        ti = m.he.get((v, u))
        if ti is None:
            raise ValueError("constraint leaves the triangulation")
        w = m.third(ti, u, v)
        if w == b:
            return out
        s = _orient(m.p, a, b, w)
        if s == 0.0:
            raise ValueError("constraint passes through a mesh node")
        if s > 0.0:
            u, v = u, w
        else:
            u, v = w, v
        out.append((u, v))
    raise ValueError("constraint walk did not terminate")


def _segments_cross(p: np.ndarray, a: int, b: int, c: int, d: int) -> bool:
    return (_orient(p, a, b, c) * _orient(p, a, b, d) < 0.0
            and _orient(p, c, d, a) * _orient(p, c, d, b) < 0.0)


def constrained_triangles(
    points: np.ndarray, simplices: np.ndarray, segments: np.ndarray
) -> np.ndarray:
    """Return ``simplices`` flipped so every constraint segment is an edge.

    Parameters
    ----------
    points : (N, 2) array
    simplices : (T, 3) int array, a triangulation of ``points``
    segments : (S, 2) int array of constraint endpoints (indices into
        ``points``). Segments must not cross each other and no node may lie
        in the interior of a segment.

    Raises
    ------
    ValueError
        If a constraint cannot be recovered (it crosses another constraint,
        passes through a node, or leaves the triangulation).
    """
    p = np.asarray(points, dtype=np.float64)
    m = _Mesh(p, _ccw(p, simplices))
    fixed: set[tuple[int, int]] = set()
    segs = [(int(a), int(b)) for a, b in np.asarray(segments).reshape(-1, 2) if a != b]
    for a, b in segs:
        fixed.add((min(a, b), max(a, b)))
    for a, b in segs:
        queue = deque(_crossing_edges(m, a, b))
        guard = 20 * (len(queue) + 4) ** 2
        while queue:
            guard -= 1
            if guard < 0:
                raise ValueError("constraint recovery did not converge")
            u, v = queue.popleft()
            if (min(u, v), max(u, v)) in fixed:
                raise ValueError("constraint segments cross each other")
            t1 = m.he.get((u, v))
            t2 = m.he.get((v, u))
            if t1 is None or t2 is None:
                raise ValueError("constraint leaves the triangulation")
            x, y = m.third(t1, u, v), m.third(t2, u, v)
            # The quad u, y, v, x is strictly convex when x-y crosses u-v.
            if not _segments_cross(p, u, v, x, y):
                queue.append((u, v))
                continue
            x, y = m.flip(u, v)
            if _segments_cross(p, a, b, x, y):
                queue.append((x, y))
    return m.array()


def inside_triangles(
    points: np.ndarray,
    simplices: np.ndarray,
    segments: np.ndarray,
    sdf: Callable[[np.ndarray], np.ndarray],
    min_height: float = 0.0,
) -> np.ndarray:
    """Return the triangles of the regions that lie inside the domain.

    Regions are the connected sets of triangles reachable without crossing a
    constraint segment. Each region is classified once, by the signed distance
    at the centroid of its largest triangle (negative means inside).

    A region whose largest triangle is no higher than ``min_height`` is always
    outside. Such a region is the gap between a hull edge and ring nodes that
    are collinear up to rounding; the sign of the distance there is noise.
    """
    p = np.asarray(points, dtype=np.float64)
    t = np.asarray(simplices, dtype=np.int64)
    n = len(t)
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    owner = np.tile(np.arange(n), 3)
    key = np.sort(e, axis=1)
    # Constraint edges do not connect triangles.
    nv = int(len(p))
    ckeys = np.sort(np.asarray(segments, dtype=np.int64).reshape(-1, 2), axis=1)
    ck = ckeys[:, 0] * nv + ckeys[:, 1]
    k = key[:, 0] * nv + key[:, 1]
    keep = ~np.isin(k, ck)
    k, owner = k[keep], owner[keep]
    order = np.argsort(k, kind="stable")
    k, owner = k[order], owner[order]
    same = np.flatnonzero(k[1:] == k[:-1])
    rows, cols = owner[same], owner[same + 1]
    g = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
    ncomp, label = connected_components(g, directed=False)
    q = p[t]
    area = 0.5 * np.abs((q[:, 1, 0] - q[:, 0, 0]) * (q[:, 2, 1] - q[:, 0, 1])
                        - (q[:, 2, 0] - q[:, 0, 0]) * (q[:, 1, 1] - q[:, 0, 1]))
    best = np.full(ncomp, -1, dtype=np.int64)
    order = np.argsort(area, kind="stable")  # ascending: last write is the largest
    best[label[order]] = order
    cen = q[best].mean(axis=1)
    inside = np.asarray(sdf(cen), dtype=np.float64).reshape(-1) < 0.0
    longest = np.linalg.norm(q[best] - np.roll(q[best], -1, axis=1), axis=2).max(axis=1)
    inside &= 2.0 * area[best] > min_height * longest
    return t[inside[label]]


def ring_segments(points: np.ndarray, rings, rel_tol: float = 1e-7) -> np.ndarray:
    """Constraint segments of ``rings`` as index pairs into ``points``.

    Each ring edge is split at every mesh node that lies on it (the relaxed
    ring nodes), so that no node falls in the interior of a segment.
    """
    from scipy.spatial import cKDTree

    p = np.asarray(points, dtype=np.float64)
    tree = cKDTree(p)
    out: list[tuple[int, int]] = []
    for ring in rings:
        r = np.asarray(ring, dtype=np.float64).reshape(-1, 2)
        ends = np.roll(r, -1, axis=0)
        lengths = np.hypot(*(ends - r).T)
        near = tree.query_ball_point(0.5 * (r + ends), 0.5 * lengths * (1.0 + 1e-9) + rel_tol * lengths)
        for i in range(len(r)):
            a, b, L = r[i], ends[i], float(lengths[i])
            d = b - a
            if L == 0.0:
                continue
            cand = np.asarray(near[i], dtype=np.int64)
            rel = p[cand] - a
            s = (rel @ d) / (L * L)
            perp = np.abs(d[0] * rel[:, 1] - d[1] * rel[:, 0]) / L
            ok = (perp <= rel_tol * L) & (s >= -rel_tol) & (s <= 1.0 + rel_tol)
            cand, s = cand[ok], s[ok]
            order = np.argsort(s, kind="stable")
            chain = cand[order]
            for u, v in zip(chain[:-1], chain[1:]):
                if u != v:
                    out.append((int(u), int(v)))
    return np.array(out, dtype=np.int64).reshape(-1, 2)


def first_ring_crossing(rings):
    """Return ``(x, y)`` of the first place where ring segments cross, or None.

    Only proper crossings count (two segments meeting at a point inside both).
    Rings that touch at a vertex, as mesh-derived outlines often do, are not
    reported.
    """
    import shapely
    from shapely import STRtree

    a_all, b_all = [], []
    for ring in rings:
        r = np.asarray(ring, dtype=np.float64).reshape(-1, 2)
        a_all.append(r)
        b_all.append(np.roll(r, -1, axis=0))
    a = np.vstack(a_all)
    b = np.vstack(b_all)
    ok = np.any(a != b, axis=1)
    a, b = a[ok], b[ok]
    segs = shapely.linestrings(np.stack([a, b], axis=1))
    i, j = STRtree(segs).query(segs, predicate="crosses")
    keep = i < j
    if not keep.any():
        return None
    k = int(np.argmin(i[keep]))
    pt = shapely.intersection(segs[i[keep][k]], segs[j[keep][k]])
    c = shapely.get_coordinates(pt)
    return (float(c[0, 0]), float(c[0, 1])) if len(c) else None

