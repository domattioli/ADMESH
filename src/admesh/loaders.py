"""Domain loading utilities for TOML, fort.14, and JSON formats.

Provides loaders to construct Domain objects from file-based domain definitions
compatible with ADMESH-Domains registry format.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any, Callable

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components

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


def _coords(raw: object, what: str) -> np.ndarray:
    """``raw`` from a domain file as an ``(M, 2)`` array of finite numbers."""
    try:
        pts = np.array(raw, dtype=np.float64)
    except (TypeError, ValueError):
        raise ValueError(f"{what} must be a list of [x, y] number pairs") from None
    if pts.ndim != 2 or pts.shape[1] != 2:
        raise ValueError(f"{what} must have shape (M, 2), got {pts.shape}")
    bad = np.flatnonzero(~np.isfinite(pts).all(axis=1))
    if bad.size:
        raise ValueError(
            f"{what} coordinates must be finite, got {pts[bad[0]].tolist()} at point {bad[0]}"
        )
    return pts


def _fixed_coords(raw: object, what: str) -> np.ndarray:
    """Like :func:`_coords`; a single point may be given as ``[x, y]``."""
    single = isinstance(raw, list) and len(raw) == 2 and not isinstance(raw[0], list)
    return _coords([raw] if single else raw, what)


def _require(valid: bool, message: str) -> None:
    """Domain files are documented to raise ``ValueError`` for any bad content."""
    if not valid:
        raise ValueError(message)


def _toml_coords(tables: Any, name: str) -> list[tuple[str, object]]:
    """``(label, coords)`` of every ``[[domain.<name>]]`` table."""
    form = f"[[domain.{name}]] table with a 'coords' list"
    _require(isinstance(tables, list), f"domain.{name} must be a {form}")
    out = []
    for k, table in enumerate(tables):
        what = f"domain.{name}[{k}]"
        _require(isinstance(table, dict) and "coords" in table, f"{what} must be a {form}")
        out.append((what, table["coords"]))
    return out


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
        if not np.isfinite(bbox_floats).all():
            raise ValueError(f"bbox values must be finite, got {bbox}")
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

        [[domain.fixed_points]]  # Optional: pinned vertices (may be repeated)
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
    # utf-8-sig: Windows editors may put a byte order mark in front.
    data = tomllib.loads(Path(path).read_bytes().decode("utf-8-sig"))

    domain_spec = data.get("domain", {})
    _require(isinstance(domain_spec, dict), "TOML domain must be a [domain] table")

    rings = [_coords(c, what) for what, c in _toml_coords(domain_spec.get("rings", []), "rings")]
    if not rings:
        raise ValueError("TOML domain.rings must contain at least one ring (outer boundary)")

    fixed = _toml_coords(domain_spec.get("fixed_points", []), "fixed_points")
    pins = [_fixed_coords(c, what) for what, c in fixed if c]
    fixed_points = np.vstack(pins) if pins else None

    # bbox intentionally recomputed from the land-boundary ring extent: the full
    # mesh-node extent includes open-ocean nodes outside the ring polygon (#205).
    return _domain_from_polygon(rings, pfix=fixed_points, bbox=domain_spec.get("bbox") or None)


def _counterclockwise(mesh: Mesh) -> Mesh:
    """``mesh`` with neighbouring elements turning the same way, each part counterclockwise.

    The boundary walk follows edges in element direction. Where neighbours
    turn in opposite directions it stops and the ring is lost. Two neighbours
    agree when they run along their common edge in opposite directions. The
    sign of an element's own area is not enough: an element folded over the
    rim has negative area but fits its neighbours. It decides only where the
    neighbours cannot agree. Returns a copy when any element is turned.
    """
    elements = mesh.elements
    n = len(elements)
    if n == 0:
        return mesh
    a, b, c = (mesh.nodes[elements[:, k]] for k in range(3))
    u, v = b - a, c - a
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]

    # Side k of element t is entry 3 * t + k. Pair the two sides of every
    # edge that exactly two elements share.
    tail = elements.astype(np.int64).ravel()
    head = np.roll(elements, -1, axis=1).astype(np.int64).ravel()
    edge = np.minimum(tail, head) * len(mesh.nodes) + np.maximum(tail, head)
    _, edge_id, count = np.unique(edge, return_inverse=True, return_counts=True)
    order = np.argsort(edge_id, kind="stable")
    order = order[count[edge_id[order]] == 2]
    first, second = order[::2], order[1::2]
    clash = tail[first] == tail[second]

    # State t is element t as given and state t + n the element turned round.
    # Linked states hold together, so each part shows up once per direction.
    s, r = first // 3, second // 3
    rows = np.concatenate([s, s + n])
    cols = np.concatenate([np.where(clash, r + n, r), np.where(clash, r, r + n)])
    links = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(2 * n, 2 * n))
    _, state = connected_components(links, directed=False)
    part_area = np.bincount(state, weights=np.concatenate([area, -area]))
    cannot_agree = state[:n] == state[n:]
    turn = np.where(cannot_agree, area < 0.0, part_area[state[:n]] < 0.0)
    if not turn.any():
        return mesh
    return dataclasses.replace(
        mesh, elements=np.where(turn[:, None], elements[:, ::-1], elements)
    )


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
    The depths of the file become ``Domain.bathymetry``, so a mesh generated
    from the domain has them too.

    Parameters
    ----------
    path : str or Path
        Path to fort.14 mesh file.

    Returns
    -------
    Domain
        Domain with polygon rings extracted from fort.14 boundaries.

    Warns
    -----
    UserWarning
        If the file has weir, pipe or periodic boundary data. A domain cannot
        hold it, so a mesh generated from the domain lacks it. Also in the
        cases that :func:`admesh.read_fort14` names.
    """
    from admesh._depth import mesh_interpolator
    from admesh.api import _warn_land_data_lost
    from admesh.fort14 import read_fort14

    mesh = _counterclockwise(read_fort14(path))
    _warn_land_data_lost(mesh, "load_domain_from_fort14", "A mesh generated from this domain")
    rings = _fort14_rings(mesh)

    if not rings:
        raise ValueError(f"No land boundary found in {path}")


    # Mark boundary vertices as fixed points
    fixed_points = None
    if rings and len(rings[0]) > 0:
        fixed_points = np.array(rings[0][[0, len(rings[0]) // 2, -1]], dtype=np.float64)

    domain = _domain_from_polygon(rings, pfix=fixed_points)
    if mesh.bathymetry is None:
        return domain
    return dataclasses.replace(
        domain, bathymetry=mesh_interpolator(mesh.nodes, mesh.elements, mesh.bathymetry)
    )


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
    data = json.loads(Path(path).read_bytes())  # bytes: UTF-8, with or without a BOM
    _require(isinstance(data, dict), "JSON domain must be a JSON object")

    rings_raw = data.get("rings", [])
    if not isinstance(rings_raw, list) or not rings_raw:
        raise ValueError("JSON rings must contain at least one ring (outer boundary)")
    rings = [_coords(r, f"rings[{k}]") for k, r in enumerate(rings_raw)]

    fixed_raw = data.get("fixed_points")
    fixed_points = _fixed_coords(fixed_raw, "fixed_points") if fixed_raw else None

    return _domain_from_polygon(rings, pfix=fixed_points, bbox=data.get("bbox") or None)
