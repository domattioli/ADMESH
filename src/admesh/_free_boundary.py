"""Checks of a mesh whose boundary nodes were free to move.

With ``boundary="free"`` the solver knows the domain only through its signed
distance. A gap narrower than the elements can end up under triangles that reach
across it, and a part of the domain can end up without triangles. Nothing in the
solver notices, so :func:`admesh.triangulate` asks here.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

#: Halvings of an edge before the search gives up: gaps down to 1/4096 of it are seen.
_HALVINGS = 11


def bridging_edges(nodes: np.ndarray, elements: np.ndarray, sdf: Callable) -> np.ndarray:
    """Return the interior edges that reach across a gap, as a ``(K, 2)`` array of node ids.

    Such an edge leaves the domain and comes back in on the opposite side of the
    gap, where the boundary faces the other way. An edge that only cuts a corner
    comes back in over a side that is turned less than 120 degrees and does not
    count. Edges on the rim of the mesh do not count either.
    """
    edges = np.sort(np.concatenate([elements[:, [0, 1]], elements[:, [1, 2]], elements[:, [2, 0]]]), axis=1)
    edges, count = np.unique(edges, axis=0, return_counts=True)
    edges = edges[count > 1]
    a, b = nodes[edges[:, 0]], nodes[edges[:, 1]]
    length = np.hypot(*(b - a).T)

    def dist(edge: np.ndarray, at: np.ndarray, shift=(0.0, 0.0)) -> np.ndarray:
        pts = a[edge] + at[:, None] * (b[edge] - a[edge]) + shift
        return np.asarray(sdf(pts), dtype=np.float64).reshape(-1)

    # Pieces of edges, by midpoint. The distance d at the midpoint clears the
    # piece when it is at least half as long. Otherwise look at both halves.
    outside = np.full(len(edges), np.nan)  # place on the edge that is out of the domain
    edge, mid, half = np.arange(len(edges)), np.full(len(edges), 0.5), 0.5
    for _ in range(_HALVINGS + 1):
        if not edge.size:
            break
        d = dist(edge, mid)
        out = d > 1e-4 * length[edge]
        outside[edge[out]] = mid[out]
        near = (d > -half * length[edge]) & np.isnan(outside[edge])
        half /= 2
        edge, mid = np.tile(edge[near], 2), np.concatenate([mid[near] - half, mid[near] + half])

    edge = np.flatnonzero(~np.isnan(outside))
    if not edge.size:
        return edges[edge]
    ends = []
    for end in (0.0, 1.0):  # where the edge leaves the domain and where it returns
        land, water = outside[edge], np.full(len(edge), end)
        for _ in range(30):
            middle = 0.5 * (land + water)
            is_out = dist(edge, middle) > 0.0
            land, water = np.where(is_out, middle, land), np.where(is_out, water, middle)
        ends.append(land)
    width = ends[1] - ends[0]
    step = 0.05 * width * length[edge]
    normal = []
    for at in (ends[0] + 0.1 * width, ends[1] - 0.1 * width):
        g = np.column_stack([
            dist(edge, at, np.outer(step, axis)) - dist(edge, at, np.outer(-step, axis))
            for axis in ((1.0, 0.0), (0.0, 1.0))
        ])
        normal.append(g / np.maximum(np.hypot(*g.T), np.finfo(float).tiny)[:, None])
    return edges[edge[(normal[0] * normal[1]).sum(axis=1) < -0.5]]


def covered_share(nodes: np.ndarray, elements: np.ndarray, sdf: Callable, bbox) -> float:
    """Return the area of the mesh divided by the area of the domain, to about 1 %."""
    x0, y0, x1, y1 = (float(v) for v in bbox)
    n = 200
    x, y = np.meshgrid(x0 + (np.arange(n) + 0.5) * (x1 - x0) / n, y0 + (np.arange(n) + 0.5) * (y1 - y0) / n)
    inside = np.asarray(sdf(np.column_stack([x.ravel(), y.ravel()]))) < 0.0
    p = nodes[elements]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    area = 0.5 * np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum()
    domain = inside.mean() * (x1 - x0) * (y1 - y0)
    return float(area / domain) if domain > 0.0 else 1.0
