"""Domain loading utilities for TOML, fort.14, and JSON formats.

Provides loaders to construct Domain objects from file-based domain definitions
compatible with ADMESH-Domains registry format.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Callable

import numpy as np

from admesh.api import Domain, Mesh

__all__ = [
    "load_domain_from_toml",
    "load_domain_from_fort14",
    "load_domain_from_json",
]

def _shapely_sdf(rings: list[np.ndarray]) -> Callable[[np.ndarray], np.ndarray]:
    from shapely.geometry import Polygon
    import shapely
    from shapely import distance as shp_distance, points as shp_points

    if not rings:
        raise ValueError("rings must contain at least one outer ring")
    outer = np.asarray(rings[0], dtype=np.float64)
    holes = [np.asarray(r, dtype=np.float64) for r in rings[1:]]
    polygon = Polygon(outer, holes=holes if holes else None)
    boundary = polygon.boundary
    shapely.prepare(polygon)
    shapely.prepare(boundary)

    def sdf(p: np.ndarray) -> np.ndarray:
        pts = np.asarray(p, dtype=np.float64)
        if pts.ndim == 1:
            pts = pts[None, :]
        sp = shp_points(pts[:, 0], pts[:, 1])
        d = shp_distance(sp, boundary)
        inside = shapely.contains_xy(polygon, pts[:, 0], pts[:, 1])
        return np.where(inside, -d, d).astype(np.float64)

    return sdf


def _open_ring(ring: np.ndarray) -> np.ndarray:
    """Return ``ring`` without a repeated closing vertex."""
    ring = np.asarray(ring, dtype=np.float64)
    if len(ring) > 1 and np.array_equal(ring[0], ring[-1]):
        return ring[:-1].copy()
    return ring.copy()


def _domain_from_polygon(
    rings: list[np.ndarray],
    *,
    pfix: np.ndarray | None = None,
    bbox: tuple[float, float, float, float] | None = None,
) -> Domain:
    """Internal helper: build a Domain from polygon rings via Shapely SDF.

    Parameters
    ----------
    rings : list[np.ndarray]
        List of ring coordinate arrays. First is outer boundary, rest are holes.
    pfix : np.ndarray | None
        Optional fixed points.
    bbox : tuple[float, float, float, float] | None
        Optional declared bounding box as (xmin, ymin, xmax, ymax).
        If provided, validates the 4-tuple and uses it as the Domain bbox.
        If None, computes bbox from the extent of all rings (default behavior).

    Returns
    -------
    Domain
        Domain with specified or computed bbox.

    Raises
    ------
    ValueError
        If bbox is provided but invalid (not 4 floats, or xmin>=xmax, etc).
    """
    if not rings:
        raise ValueError("rings must be non-empty")
    outer = np.asarray(rings[0], dtype=np.float64)
    if outer.ndim != 2 or outer.shape[1] != 2:
        raise ValueError(f"outer ring must have shape (M, 2), got {outer.shape}")

    # Validate and use declared bbox if provided; otherwise compute from rings
    if bbox is not None:
        if not isinstance(bbox, (tuple, list)) or len(bbox) != 4:
            raise ValueError(f"bbox must be a 4-tuple (xmin, ymin, xmax, ymax), got {bbox}")
        try:
            bbox_floats = tuple(float(x) for x in bbox)
        except (TypeError, ValueError):
            raise ValueError(f"bbox values must be convertible to float, got {bbox}")
        xmin, ymin, xmax, ymax = bbox_floats
        if xmin >= xmax:
            raise ValueError(f"bbox xmin ({xmin}) must be < xmax ({xmax})")
        if ymin >= ymax:
            raise ValueError(f"bbox ymin ({ymin}) must be < ymax ({ymax})")
        final_bbox = bbox_floats
    else:
        # Default: extent of every ring. A later ring can lie outside the first
        # one: a mesh in several parts has one outline per part.
        extent = np.vstack([np.asarray(r, dtype=np.float64).reshape(-1, 2) for r in rings])
        final_bbox = (
            float(extent[:, 0].min()),
            float(extent[:, 1].min()),
            float(extent[:, 0].max()),
            float(extent[:, 1].max()),
        )

    from admesh._fast_sdf import fast_sdf

    return Domain(
        sdf=fast_sdf(rings),
        bbox=final_bbox,
        pfix=pfix,
        pts=_open_ring(outer),
        holes=tuple(_open_ring(np.asarray(r, dtype=np.float64)) for r in rings[1:]),
    )


# tomllib is in the standard library from Python 3.11, the minimum supported version.
import tomllib


def load_domain_from_toml(path: str | Path) -> Domain:
    """Load a domain definition from a TOML file.

    Expected TOML structure::

        [domain]
        name = "example"
        bbox = [-1.0, -1.0, 1.0, 1.0]

        [[domain.rings]]
        coords = [[-1, -1], [1, -1], [1, 1], [-1, 1]]

        [[domain.rings]]  # Optional: interior islands
        coords = [[-0.25, -0.25], [0.25, -0.25], [0.25, 0.25], [-0.25, 0.25]]

        [[domain.fixed_points]]  # Optional: pinned vertices
        coords = [[-1, -1], [1, 1]]

    Parameters
    ----------
    path : str or Path
        Path to TOML domain file.

    Returns
    -------
    Domain
        Ready for admesh.triangulate().

    Notes
    -----
    The declared ``bbox`` in the file, if present, overrides the bounding box
    computed from ring extent. Omit ``bbox`` to auto-compute.
    """
    path = Path(path)
    with open(path, "rb" if hasattr(tomllib, "load") else "r") as f:  # type: ignore[arg-type]
        if hasattr(tomllib, "load"):
            data = tomllib.load(f)  # type: ignore[attr-defined]
        else:
            data = tomllib.load(f)  # type: ignore[attr-defined]

    domain_spec = data.get("domain", {})
    bbox_raw = domain_spec.get("bbox")
    bbox = None
    if bbox_raw:
        if len(bbox_raw) != 4:
            raise ValueError(f"TOML domain.bbox must be a 4-tuple; got {bbox_raw}")
        bbox = tuple(float(x) for x in bbox_raw)  # type: ignore[arg-type]

    rings_raw = domain_spec.get("rings", [])
    if not rings_raw:
        raise ValueError("TOML domain.rings must contain at least one ring (outer boundary)")

    rings = [np.array(r.get("coords", []), dtype=np.float64) for r in rings_raw]

    fixed_points = None
    fixed_raw = domain_spec.get("fixed_points")
    if fixed_raw:
        coords_list = [fp.get("coords") for fp in fixed_raw]
        if coords_list and coords_list[0]:
            fixed_points = np.array(coords_list[0], dtype=np.float64)

    # bbox intentionally recomputed from the land-boundary ring extent: the full
    # mesh-node extent includes open-ocean nodes outside the ring polygon (#205).
    return _domain_from_polygon(rings, pfix=fixed_points, bbox=bbox)


def _counterclockwise(mesh: Mesh) -> Mesh:
    """``mesh`` with every element counterclockwise, as ADCIRC requires.

    The boundary walk follows edges in element direction. Where neighbours
    turn in opposite directions it stops and the ring is lost.
    """
    a, b, c = (mesh.nodes[mesh.elements[:, k]] for k in range(3))
    u, v = b - a, c - a
    clockwise = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0] < 0.0
    if not clockwise.any():
        return mesh
    elements = np.where(clockwise[:, None], mesh.elements[:, ::-1], mesh.elements)
    return dataclasses.replace(mesh, elements=elements)


def _fort14_rings(mesh) -> list[np.ndarray]:
    """Outer ring then hole rings of a fort.14 mesh.

    Uses the mesh's own boundary loops (edges used by one triangle), so the
    rings match the mesh outline exactly. The largest-area loop is the outer
    ring (land and ocean parts together); every other loop is a hole. Land
    segment flags are not used: a land segment alone is not closed where
    the ocean boundary opens, and closing it with a chord puts pinned nodes
    inside the water.
    """
    from admesh.api import _derive_boundary_segments

    segs = _derive_boundary_segments(mesh.elements, mesh.nodes)
    rings = [mesh.nodes[np.asarray(sg.node_ids)] for sg in segs]

    def _area(r: np.ndarray) -> float:
        x, y = r[:, 0], r[:, 1]
        return abs(float(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))) / 2

    return sorted(rings, key=_area, reverse=True)


def load_domain_from_fort14(path: str | Path) -> Domain:
    """Load a domain boundary from a fort.14 mesh file.

    Extracts the outer boundary polygon from a fort.14 mesh. Uses mesh
    node coordinates to compute bbox and boundary vertices as fixed points.

    Parameters
    ----------
    path : str or Path
        Path to fort.14 mesh file.

    Returns
    -------
    Domain
        Domain with polygon rings extracted from fort.14 boundaries.
    """
    from admesh.fort14 import read_fort14

    mesh = _counterclockwise(read_fort14(path))
    rings = _fort14_rings(mesh)

    if not rings:
        raise ValueError(f"No land boundary found in {path}")


    # Mark boundary vertices as fixed points
    fixed_points = None
    if rings and len(rings[0]) > 0:
        fixed_points = np.array(rings[0][[0, len(rings[0]) // 2, -1]], dtype=np.float64)

    return _domain_from_polygon(rings, pfix=fixed_points)


def load_domain_from_json(path: str | Path) -> Domain:
    """Load a domain definition from a JSON file.

    Expected JSON structure::

        {
          "name": "example",
          "bbox": [-1.0, -1.0, 1.0, 1.0],
          "rings": [
            [[-1, -1], [1, -1], [1, 1], [-1, 1]],
            [[-0.25, -0.25], [0.25, -0.25], [0.25, 0.25], [-0.25, 0.25]]
          ],
          "fixed_points": [[-1, -1], [1, 1]]
        }

    Parameters
    ----------
    path : str or Path
        Path to JSON domain file.

    Returns
    -------
    Domain
        Ready for admesh.triangulate().

    Notes
    -----
    The declared ``bbox`` in the file, if present, overrides the bounding box
    computed from ring extent. Omit ``bbox`` to auto-compute.
    """
    path = Path(path)
    with open(path) as f:
        data = json.load(f)

    bbox_raw = data.get("bbox")
    bbox = None
    if bbox_raw:
        if len(bbox_raw) != 4:
            raise ValueError(f"JSON bbox must be a 4-tuple; got {bbox_raw}")
        bbox = tuple(float(x) for x in bbox_raw)  # type: ignore[arg-type]

    rings_raw = data.get("rings", [])
    if not rings_raw:
        raise ValueError("JSON rings must contain at least one ring (outer boundary)")

    rings = [np.array(r, dtype=np.float64) for r in rings_raw]

    fixed_points = None
    fixed_raw = data.get("fixed_points")
    if fixed_raw:
        fixed_points = np.array(fixed_raw, dtype=np.float64)

    return _domain_from_polygon(rings, pfix=fixed_points, bbox=bbox)
