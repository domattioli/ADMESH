"""Checks of a mesh whose boundary nodes were free to move.

With ``boundary="free"`` the solver knows the domain only through its signed
distance. A gap narrower than the elements can end up under triangles that reach
across it, and a part of the domain can end up without triangles. Nothing in the
solver notices, so :func:`admesh.triangulate` asks here.
"""

from __future__ import annotations

from typing import Callable

import numpy as np

from admesh._fast_sdf import fast_sdf, polygon_of

#: Halvings of an edge before the search gives up: gaps down to 1/4096 of it are seen.
_HALVINGS = 11
#: Samples of an edge that lies on the boundary, for a polygon and for any other
#: distance function, which may be slow: gaps down to 1/512 and 1/128 of it are seen.
_SAMPLES = 512, 128
#: Edges sampled in one call, which bounds the memory.
_BLOCK = 1000


def bridging_edges(nodes: np.ndarray, elements: np.ndarray, sdf: Callable) -> np.ndarray:
    """Return the edges that reach across a gap, as a ``(K, 2)`` array of node ids.

    Such an edge leaves the domain and comes back in on the opposite side of the
    gap, where the boundary faces the other way. An edge that only cuts a corner
    or a curve comes back in over a side that is turned less than 120 degrees and
    does not count.
    """
    polygon = polygon_of(sdf)
    samples = _SAMPLES[polygon is None]
    if polygon is not None:  # many points are asked for, and this one is quick
        sdf = fast_sdf(polygon.rings)
    edges = np.sort(np.concatenate([elements[:, [0, 1]], elements[:, [1, 2]], elements[:, [2, 0]]]), axis=1)
    edges = np.unique(edges, axis=0)
    a, b = nodes[edges[:, 0]], nodes[edges[:, 1]]
    length = np.hypot(*(b - a).T)

    def dist(edge: np.ndarray, at: np.ndarray, shift=(0.0, 0.0)) -> np.ndarray:
        pts = a[edge] + at[:, None] * (b[edge] - a[edge]) + shift
        return np.asarray(sdf(pts), dtype=np.float64).reshape(-1)

    # Pieces of edges, by midpoint. The distance d at the midpoint clears the
    # piece when it is at least half as long. Otherwise look at both halves.
    outside = np.full(len(edges), np.nan)  # place on the edge that is out of the domain
    # No piece of an edge on the straight boundary ever clears. Such an edge is
    # sampled instead: it may still cross the foot of a thin spit of land.
    on_boundary = np.arange(len(edges))
    for places in (np.array([0.21, 0.5, 0.83]), (np.arange(samples) + 0.5) / samples):
        flat = [on_boundary[:0]]
        for some in np.split(on_boundary, range(_BLOCK, len(on_boundary), _BLOCK)):
            d = dist(np.repeat(some, len(places)), np.tile(places, len(some))).reshape(-1, len(places))
            flat.append(some[(np.abs(d) <= 1e-6 * length[some, None]).all(axis=1)])
        on_boundary = np.concatenate(flat)
    edge = np.setdiff1d(np.arange(len(edges)), on_boundary)
    mid, half = np.full(len(edge), 0.5), 0.5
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


def _polygon_area(rings) -> float | None:
    """Area inside an outline without its holes, or ``None`` if the rings are not of that kind."""
    import shapely

    outline, *holes = (shapely.Polygon(ring) for ring in rings)
    if not outline.is_valid or not all(outline.contains(hole) for hole in holes):
        return None
    if shapely.unary_union(holes).area < (1.0 - 1e-9) * sum(hole.area for hole in holes):
        return None  # a ring inside another hole is land in a lake, or water on an island
    return outline.area - sum(hole.area for hole in holes)


def covered_share(nodes: np.ndarray, elements: np.ndarray, sdf: Callable, bbox) -> float:
    """Return the area of the mesh divided by the area of the domain.

    The area is exact for a polygon. For another distance function, or for rings
    that are not one outline with holes, it comes from 200 x 200 samples of the
    box. Samples can miss a channel narrower than 1/200 of the box or count it
    too often.
    """
    x0, y0, x1, y1 = (float(v) for v in bbox)
    p = nodes[elements]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    area = 0.5 * np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum()
    polygon = polygon_of(sdf)
    domain = _polygon_area(polygon.rings) if polygon is not None else None
    if domain is None:
        n = 200
        x, y = np.meshgrid(x0 + (np.arange(n) + 0.5) * (x1 - x0) / n, y0 + (np.arange(n) + 0.5) * (y1 - y0) / n)
        inside = np.asarray(sdf(np.column_stack([x.ravel(), y.ravel()]))) < 0.0
        domain = inside.mean() * (x1 - x0) * (y1 - y0)
    return float(area / domain) if domain > 0.0 else 1.0
