"""Depth of a triangle mesh at any point."""
from __future__ import annotations

from typing import Callable

import numpy as np


def mesh_interpolator(
    nodes: np.ndarray, elements: np.ndarray, values: np.ndarray
) -> Callable[[np.ndarray], np.ndarray]:
    """Return ``points (N, 2) -> values (N,)``, linear in each triangle of a mesh.

    A plane comes back exactly, and a node of the mesh keeps its value. A point
    outside gets a value of the nearest triangle, never one beyond its corners.
    """
    import shapely

    values = np.asarray(values, dtype=np.float64)
    corners = nodes[elements]
    u, v = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    flat = area == 0.0
    corners, u, v, area, tris = (a[~flat] for a in (corners, u, v, area, elements))
    tree = shapely.STRtree(shapely.polygons(corners))

    def interpolate(points: np.ndarray) -> np.ndarray:
        p = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        if not len(p):
            return np.empty(0)
        found = np.empty(len(p), dtype=np.int64)
        which, triangle = tree.query_nearest(shapely.points(p), all_matches=False)
        found[which] = triangle
        w = p - corners[found, 0]
        a, b = u[found], v[found]
        s = (w[:, 0] * b[:, 1] - w[:, 1] * b[:, 0]) / area[found]
        t = (a[:, 0] * w[:, 1] - a[:, 1] * w[:, 0]) / area[found]
        weights = np.clip(np.column_stack([1.0 - s - t, s, t]), 0.0, None)
        weights /= weights.sum(axis=1, keepdims=True)
        return np.sum(weights * values[tris[found]], axis=1)

    return interpolate
