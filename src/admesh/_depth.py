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
    Two arrays ``x, y`` of one shape are accepted too, as ``build_h`` passes them;
    the values then have that shape.
    """
    import shapely

    values = np.asarray(values, dtype=np.float64)
    corners = nodes[elements]
    u, v = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    # Rounding of the coordinates gives a flat triangle an area of up to this.
    longest = np.sqrt(np.maximum((u**2).sum(axis=1), (v**2).sum(axis=1)))
    flat = np.abs(area) <= 8.0 * np.finfo(float).eps * np.abs(corners).max(initial=0.0) * longest
    if flat.all():
        raise ValueError("the mesh has depths but no triangle with an area to interpolate them in")
    corners, u, v, area, tris = (a[~flat] for a in (corners, u, v, area, elements))
    tree = shapely.STRtree(shapely.polygons(corners))

    def interpolate(points: np.ndarray, y: np.ndarray | None = None) -> np.ndarray:
        if y is not None:
            x = np.asarray(points, dtype=np.float64)
            return interpolate(np.column_stack([x.ravel(), np.ravel(y)])).reshape(x.shape)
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
        at = values[tris[found]]
        at = np.where((weights > 1e-6) | np.isfinite(at), at, 0.0)  # a NaN counts from a real weight on
        return np.sum(weights * at, axis=1)

    return interpolate
