"""Public Python API of ADMESH."""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import math
import os
import sys
import traceback
import warnings
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable, NamedTuple, Sequence

import numpy as np
from scipy.spatial import QhullError

from admesh.boundary_types import BoundaryType

if TYPE_CHECKING:
    from typing import TextIO

    from shapely.geometry import MultiPolygon, Polygon

__all__ = [
    "BoundarySegment",
    "Mesh",
    "Domain",
    "triangulate",
]


class _LandColumns(NamedTuple):
    """What follows the node id in the rows of one fort.14 land-boundary type."""

    paired: bool  # a node across the weir, pipe or periodic boundary
    n_coeffs: int | None  # coefficients behind the crest height; None: no height either

    @property
    def fields(self) -> tuple[str, ...]:
        """The :class:`BoundarySegment` fields that hold these columns."""
        return ("back_nodes",) * self.paired + ("heights", "coeffs") * (self.n_coeffs is not None)


# IBTYPE codes whose rows carry more than the node id. The column order is in
# docs/PORTING_NOTES.md, "Weir, pipe and periodic boundaries".
_LAND_COLUMNS: dict[int, _LandColumns] = {
    **dict.fromkeys((3, 13, 23), _LandColumns(paired=False, n_coeffs=1)),
    **dict.fromkeys((4, 24, 64), _LandColumns(paired=True, n_coeffs=2)),
    **dict.fromkeys((5, 25), _LandColumns(paired=True, n_coeffs=5)),
    94: _LandColumns(paired=True, n_coeffs=None),
}


@dataclass(frozen=True, slots=True)
class BoundarySegment:
    """A single boundary segment of a :class:`Mesh`.

    Attributes
    ----------
    node_ids
        Shape ``(N,)``, dtype ``int64``. 0-based node indices in
        declaration order.
    bc_type
        Either a :class:`BoundaryType` member (named ADCIRC code) or a
        plain ``int`` (unmapped code preserved for round-trip).
    is_open
        ``True`` if this segment lives in the fort.14 open boundary
        block.
    back_nodes
        Shape ``(N,)``, dtype ``int64``, 0-based. The node across the
        boundary for each of ``node_ids``: two-sided weirs (IBTYPE 4, 24,
        64), pipes (5, 25) and periodic boundaries (94). Otherwise ``None``.
    heights
        Shape ``(N,)``, ``float64``. Crest height per node of a weir or pipe
        boundary (IBTYPE 3, 13, 23, 4, 24, 64, 5, 25). Otherwise ``None``.
    coeffs
        Shape ``(N, K)``, ``float64``, in fort.14 column order. IBTYPE 3, 13
        and 23: supercritical flow coefficient. 4, 24 and 64: subcritical,
        supercritical. 5 and 25: the same two, then pipe height, pipe
        coefficient, pipe diameter. Otherwise ``None``.

    A type has all of its fields or none of them. A segment with a weir, pipe
    or periodic code and no such data is allowed; it holds node ids only.
    """

    node_ids: np.ndarray
    bc_type: BoundaryType | int
    is_open: bool
    back_nodes: np.ndarray | None = None
    heights: np.ndarray | None = None
    coeffs: np.ndarray | None = None

    def __post_init__(self) -> None:
        ids = self.node_ids
        if not isinstance(ids, np.ndarray):
            raise TypeError(
                f"BoundarySegment.node_ids must be a numpy.ndarray, got {type(ids).__name__}"
            )
        if ids.ndim != 1:
            raise ValueError(
                f"BoundarySegment.node_ids must be 1-D, got ndim={ids.ndim}"
            )
        if ids.dtype != np.int64:
            raise ValueError(
                f"BoundarySegment.node_ids must be int64, got dtype={ids.dtype}"
            )
        if ids.size > 0 and ids.min() < 0:
            raise ValueError(
                "BoundarySegment.node_ids contains negative indices "
                "(must be 0-based)"
            )
        if self._has_land_data():
            self._check_land_data()

    def _has_land_data(self) -> bool:
        """True if the segment holds weir, pipe or periodic boundary data."""
        return not (self.back_nodes is None and self.heights is None and self.coeffs is None)

    def _check_land_data(self) -> None:
        """Raise unless the optional arrays fit the boundary type and the nodes."""
        code, n = int(self.bc_type), self.node_ids.size
        given = tuple(
            name for name in ("back_nodes", "heights", "coeffs") if getattr(self, name) is not None
        )
        columns = _LAND_COLUMNS.get(code)
        if self.is_open or columns is None:
            block = "open" if self.is_open else "land"
            raise ValueError(
                f"BoundarySegment of IBTYPE {code} in the {block} block has no {', '.join(given)}"
            )
        if given != columns.fields:
            raise ValueError(
                f"BoundarySegment of IBTYPE {code} needs {', '.join(columns.fields)} together "
                f"and nothing else, got {', '.join(given)}"
            )
        shapes = {"back_nodes": (n,), "heights": (n,), "coeffs": (n, columns.n_coeffs)}
        for name in given:
            values = getattr(self, name)
            dtype = np.int64 if name == "back_nodes" else np.float64
            if not isinstance(values, np.ndarray):
                raise TypeError(
                    f"BoundarySegment.{name} must be a numpy.ndarray, got {type(values).__name__}"
                )
            if values.shape != shapes[name] or values.dtype != dtype:
                raise ValueError(
                    f"BoundarySegment.{name} of IBTYPE {code} must be {np.dtype(dtype)} with shape "
                    f"{shapes[name]}, got {values.dtype} with shape {values.shape}"
                )
        if self.back_nodes is not None and n > 0 and self.back_nodes.min() < 0:
            raise ValueError(
                "BoundarySegment.back_nodes contains negative indices "
                "(must be 0-based)"
            )


def _check_node_ids(mesh: Mesh, where: str) -> None:
    """Raise ``ValueError`` if the mesh names a node it does not have."""
    ids = [mesh.elements.ravel()]
    ids += [s.node_ids for s in mesh.boundaries]
    ids += [s.back_nodes for s in mesh.boundaries if s.back_nodes is not None]
    used = np.concatenate(ids)
    if used.size and (used.min() < 0 or used.max() >= mesh.n_nodes):
        wrong = used[(used < 0) | (used >= mesh.n_nodes)][0]
        raise ValueError(
            f"{where}: a triangle or boundary segment names node {wrong}, "
            f"but the mesh has {mesh.n_nodes} nodes (counted from 0)"
        )


def _warn_caller(message: str) -> None:
    """Give a ``UserWarning`` at the line outside ADMESH that led here."""
    level, frame = 2, sys._getframe(1)
    while frame.f_back is not None and str(frame.f_globals.get("__name__")).split(".")[0] == "admesh":
        level, frame = level + 1, frame.f_back
    warnings.warn(message, UserWarning, stacklevel=level)


def _warn_missing_depth(depth: np.ndarray | None, where: str) -> None:
    """Warn if some depths are not a finite number, which a tide model does not accept."""
    missing = 0 if depth is None else int(np.count_nonzero(~np.isfinite(depth)))
    if missing:
        _warn_caller(f"{where}: {missing} of {len(depth)} nodes have a depth that is not a finite number.")


def _warn_land_data_lost(mesh: Mesh, step: str, result: str) -> None:
    """Warn the caller of ``step`` if ``mesh`` has weir, pipe or periodic data."""
    codes = sorted({int(seg.bc_type) for seg in mesh.boundaries if seg._has_land_data()})
    if codes:
        _warn_caller(
            f"{step} drops the paired nodes, heights and coefficients of weir, pipe and periodic "
            f"boundaries (IBTYPE {', '.join(map(str, codes))}). {result} does not contain them."
        )


def _same_optional(
    a: np.ndarray | None, b: np.ndarray | None, same: Callable[[np.ndarray, np.ndarray], bool]
) -> bool:
    """Compare two arrays that may both be ``None``."""
    if a is None or b is None:
        return a is b
    return a.shape == b.shape and bool(same(a, b))


@dataclass(frozen=True, slots=True)
class Mesh:
    """Triangular mesh with optional bathymetry and per-element quality.

    Node indices are 0-based and bathymetry is elevation (positive up). The
    readers and writers convert to and from the 1-based ids and depths of files.
    """

    nodes: np.ndarray
    elements: np.ndarray
    boundaries: tuple[BoundarySegment, ...] = ()
    bathymetry: np.ndarray | None = None
    quality: np.ndarray | None = None
    title: str = ""
    #: Node ids along each line of ``Domain.constraints``, one array for each
    #: piece between two ends or junctions. Only :func:`triangulate` sets it;
    #: a mesh made from this one, or read from a file, has none.
    constraints: tuple[np.ndarray, ...] = field(default=(), compare=False)

    @property
    def n_nodes(self) -> int:
        return int(self.nodes.shape[0])

    @property
    def n_elements(self) -> int:
        return int(self.elements.shape[0])

    @property
    def n_boundaries(self) -> int:
        return len(self.boundaries)

    def to_fort14(self, path: "str | os.PathLike[str] | TextIO") -> None:
        """Serialize this mesh to ADCIRC v55 fort.14 (``admesh.fort14.write_fort14``)."""
        from admesh.fort14 import write_fort14

        write_fort14(self, path)

    def to_msh(self, path: "str | os.PathLike[str] | TextIO") -> None:
        """Serialize this mesh to Gmsh ASCII v2.2 (``admesh.gmsh.write_msh``)."""
        from admesh.gmsh import write_msh

        write_msh(self, path)

    def plot(self, ax=None, **kwargs):
        """Draw the mesh wireframe via chilmesh.

        Delegates to ``admesh.viz.plot_mesh`` → ``chilmesh.CHILmesh.plot``.

        Raises
        ------
        ImportError
            If chilmesh is not installed. Install with
            ``pip install admesh2D[viz]``.
        """
        from admesh.viz import plot_mesh

        return plot_mesh(self, ax=ax, **kwargs)

    def plot_quality(self, ax=None, cmap="cool", **kwargs):
        """Colormap elements by shape quality via chilmesh.

        Delegates to ``admesh.viz.plot_mesh_quality`` →
        ``chilmesh.CHILmesh.plot_quality``.

        Raises
        ------
        ImportError
            If chilmesh is not installed. Install with
            ``pip install admesh2D[viz]``.
        """
        from admesh.viz import plot_mesh_quality

        return plot_mesh_quality(self, ax=ax, cmap=cmap, **kwargs)

    def plot_layers(self, ax=None, cmap="viridis", **kwargs):
        """Color mesh elements by onion-peel layer via chilmesh.

        Delegates to ``admesh.viz.plot_mesh_layers`` →
        ``chilmesh.CHILmesh.plot_layer``.

        Raises
        ------
        ImportError
            If chilmesh is not installed. Install with
            ``pip install admesh2D[viz]``.
        """
        from admesh.viz import plot_mesh_layers

        return plot_mesh_layers(self, ax=ax, cmap=cmap, **kwargs)

    def equals(self, other: "Mesh", *, atol: float = 1e-10, rtol: float = 0.0) -> bool:
        """Tolerance-aware equality check for round-trip tests.

        Connectivity (``elements``, per-segment BC labels, node ids and
        paired nodes) is compared exactly; coordinates, bathymetry and the
        heights and coefficients of weirs and pipes use
        ``np.allclose`` with the supplied tolerances. Two depths that are
        both NaN are equal. ``quality`` is ignored. Anything that is not a
        mesh is not equal.
        """
        if not isinstance(other, Mesh):
            return False
        if self.nodes.shape != other.nodes.shape:
            return False
        if self.elements.shape != other.elements.shape:
            return False
        if not np.array_equal(self.elements, other.elements):
            return False
        if not np.allclose(self.nodes, other.nodes, atol=atol, rtol=rtol):
            return False
        if (self.bathymetry is None) != (other.bathymetry is None):
            return False
        if self.bathymetry is not None and other.bathymetry is not None:
            if self.bathymetry.shape != other.bathymetry.shape:
                return False
            if not np.allclose(
                self.bathymetry, other.bathymetry, atol=atol, rtol=rtol, equal_nan=True
            ):
                return False
        if len(self.boundaries) != len(other.boundaries):
            return False
        for a, b in zip(self.boundaries, other.boundaries):
            if a.is_open != b.is_open:
                return False
            if int(a.bc_type) != int(b.bc_type):
                return False
            if not np.array_equal(a.node_ids, b.node_ids):
                return False
            if not _same_optional(a.back_nodes, b.back_nodes, np.array_equal):
                return False
            close = functools.partial(np.allclose, atol=atol, rtol=rtol)
            if not _same_optional(a.heights, b.heights, close):
                return False
            if not _same_optional(a.coeffs, b.coeffs, close):
                return False
        return True

    def __repr__(self) -> str:
        if self.quality is not None and self.quality.size > 0:
            min_q = float(self.quality.min())
            mean_q = float(self.quality.mean())
            q_part = f", min_q={min_q:.2f}, mean_q={mean_q:.2f}"
        else:
            q_part = ""
        return (
            f"Mesh(n_nodes={self.n_nodes}, n_elements={self.n_elements}"
            f"{q_part}, n_boundaries={self.n_boundaries})"
        )

    def __str__(self) -> str:
        lines = ["Mesh"]
        lines.append(f"  nodes:      {self.n_nodes} × 2 (float64)")
        lines.append(f"  elements:   {self.n_elements} × 3 (int64)")
        if self.quality is not None and self.quality.size > 0:
            qmin = float(self.quality.min())
            qmean = float(self.quality.mean())
            qmax = float(self.quality.max())
            lines.append(
                f"  quality:    min={qmin:.2f}, mean={qmean:.2f}, max={qmax:.2f} (2 x inradius / circumradius)"
            )
        else:
            lines.append("  quality:    not computed")
        if self.boundaries:
            lines.append(f"  boundaries: {self.n_boundaries} segments")
            for i, seg in enumerate(self.boundaries):
                code = int(seg.bc_type)
                label = f"code={code}"
                if code == 0 and not seg.is_open:
                    label = f"LAND {label}"  # the member for 0 is named OPEN
                elif code == 1:
                    label = f"ISLAND {label}"  # the member for 1 is named MAINLAND
                elif isinstance(seg.bc_type, BoundaryType):
                    label = f"{seg.bc_type.name} {label}"
                lines.append(
                    f"    [{i}] {label:<21} ({seg.node_ids.size} nodes)"
                )
        else:
            lines.append("  boundaries: none")
        if self.bathymetry is None:
            lines.append("  bathymetry: not set")
        else:
            lines.append(
                f"  bathymetry: {self.bathymetry.size} samples (float64)"
            )
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class Domain:
    """Geometric description for :func:`triangulate`.

    Attributes
    ----------
    sdf
        Signed-distance function: ``(N, 2) -> (N,)``. Negative inside,
        positive outside, zero on the boundary.
    bbox
        ``(xmin, ymin, xmax, ymax)`` extent (matches Shapely / matplotlib
        convention).
    pfix
        Optional ``(K, 2)`` array of fixed points the triangulator must
        keep.
    pts
        Optional ``(P, 2)`` array with the vertices of the outline.
        ``triangulate(boundary="fixed")`` needs it.
    bc_segments
        Optional boundary segments for the new mesh. Their node ids must be
        ids of the new mesh. If one does not exist there, :func:`triangulate`
        warns and derives the boundary itself.
    bathymetry
        Optional callable ``points (N, 2) -> elevation (N,)``, positive up.
        :func:`triangulate` evaluates it at the nodes of the new mesh.
        Domains made from a mesh or a fort.14 file carry the depth of that mesh.
    holes
        Optional tuple of ``(M, 2)`` inner (island) boundary rings. Used by
        ``triangulate(boundary="fixed")`` to relax and pin each hole ring
        like the outer ring ``pts``.
    constraints
        Optional tuple of ``(N, 2)`` lines inside the domain, such as channels
        or levees, that must become edges of the mesh. Needs
        ``triangulate(boundary="fixed")`` and an outline.
    """

    sdf: Callable[[np.ndarray], np.ndarray]
    bbox: tuple[float, float, float, float]
    pfix: np.ndarray | None = None
    pts: np.ndarray | None = None
    bc_segments: tuple[BoundarySegment, ...] = ()
    bathymetry: Callable[[np.ndarray], np.ndarray] | None = field(default=None, compare=False)
    holes: tuple[np.ndarray, ...] = field(default=(), compare=False)
    constraints: tuple[np.ndarray, ...] = field(default=(), compare=False)

    @classmethod
    def from_polygon(
        cls,
        rings: "np.ndarray | Sequence[np.ndarray]",
        *,
        pfix: np.ndarray | None = None,
        constraints: "Sequence[np.ndarray] | None" = None,
        bbox: tuple[float, float, float, float] | None = None,
    ) -> "Domain":
        """Build a domain from polygon coordinates.

        Parameters
        ----------
        rings : array_like or sequence of array_like
            One ``(M, 2)`` ring, or a list of rings: the outline first, then one
            ring per island. The direction of a ring does not matter, and it may
            repeat its first point at the end.
        pfix : array_like or None
            Points ``(K, 2)`` that must become nodes of the mesh.
        constraints : sequence of array_like or None
            Lines ``(N, 2)`` inside the domain that must become edges of the
            mesh. See :func:`triangulate`.
        bbox : tuple or None
            ``(xmin, ymin, xmax, ymax)``. By default the extent of all rings.

        Returns
        -------
        Domain
            A domain for :func:`triangulate`.

        Raises
        ------
        ValueError
            If a ring is not an ``(M, 2)`` array of finite numbers with at least
            three different points, or if ``pfix`` or ``bbox`` is not valid.

        Examples
        --------
        >>> import admesh
        >>> outline = [(0, 0), (4, 0), (4, 2), (0, 2)]
        >>> island = [(1, 0.8), (1.5, 0.8), (1.5, 1.2), (1, 1.2)]
        >>> domain = admesh.Domain.from_polygon([outline, island])
        >>> mesh = admesh.triangulate(domain, h_max=0.25)
        """
        from admesh.loaders import _domain_from_polygon

        single = len(rings) > 0 and np.ndim(rings[0]) == 1
        checked = []
        for i, ring in enumerate([rings] if single else rings):
            name = "the outline" if i == 0 else f"island ring {i}"
            try:
                xy = np.asarray(ring, dtype=np.float64)
            except (TypeError, ValueError):
                raise ValueError(f"Domain.from_polygon: {name} must be an (M, 2) array of numbers") from None
            if xy.ndim != 2 or xy.shape[1] != 2:
                raise ValueError(f"Domain.from_polygon: {name} must have shape (M, 2), got {xy.shape}")
            if not np.isfinite(xy).all():
                raise ValueError(f"Domain.from_polygon: {name} has a coordinate that is not finite")
            if len(np.unique(xy, axis=0)) < 3:
                raise ValueError(f"Domain.from_polygon: {name} needs at least 3 different points")
            if np.linalg.matrix_rank(xy - xy[0], tol=1e-12 * np.ptp(xy, axis=0).max()) < 2:
                raise ValueError(f"Domain.from_polygon: {name} has all its points on one line")
            checked.append(xy)
        if not checked:
            raise ValueError("Domain.from_polygon: rings is empty")
        if pfix is not None:
            pfix = _check_points("Domain.from_polygon", "pfix", pfix) if np.size(pfix) else None
        domain = _domain_from_polygon(checked, pfix=pfix, bbox=bbox)
        if constraints is not None and len(constraints):
            from admesh._lines import check_constraints

            domain = dataclasses.replace(
                domain, constraints=check_constraints("Domain.from_polygon", constraints)
            )
        return domain

    @classmethod
    def from_mesh(cls, mesh: "Mesh") -> "Domain":
        """Recover a multiply-connected domain from a mesh.

        Extracts the boundary rings from the mesh, tells the outer ring of each
        part from the holes by turning direction, and constructs a Domain
        suitable for re-triangulation. The mesh may consist of several separate
        parts and its elements may turn either way; it is not modified.

        Elements must not overlap. Where separate parts lie on top of each
        other, points covered twice can come out as outside the domain.

        Parameters
        ----------
        mesh : Mesh
            Source mesh with nodes and elements. A domain cannot hold weir,
            pipe or periodic boundary data; if the mesh has any, a
            ``UserWarning`` says that it is dropped.

        Returns
        -------
        Domain
            Domain with SDF derived from mesh boundary and interior bathymetry
            (if available), and bc_segments recovered from the mesh boundary.
            Those segments hold node ids of ``mesh``, so :func:`triangulate`
            does not copy them to its output; it derives the boundary of the
            new mesh instead.
        """
        from admesh.loaders import _counterclockwise

        # The ring walk follows the element direction. When neighbours turn the
        # same way no ring is lost, and with every part counterclockwise outer
        # rings run counterclockwise and holes clockwise.
        mesh = _counterclockwise(mesh)

        # Extract boundary segments (rings) from the mesh
        bc_segments = _SourceMeshSegments(
            BoundarySegment(seg.node_ids, _ring_code(mesh.nodes[seg.node_ids]), is_open=False)
            for seg in _derive_boundary_segments(mesh.elements, mesh.nodes)
        )
        if not bc_segments:
            raise ValueError("Mesh has no boundary")

        # Compute domain bbox from all nodes
        bbox = (
            float(mesh.nodes[:, 0].min()),
            float(mesh.nodes[:, 1].min()),
            float(mesh.nodes[:, 0].max()),
            float(mesh.nodes[:, 1].max()),
        )
        _warn_land_data_lost(mesh, "Domain.from_mesh", "A mesh generated from this domain")

        # Build SDF using:
        #  1. Dense-sampled boundary polyline for accurate distance (fixes #38 gradient spikes)
        #  2. in_polygon winding test for correct sign — enabled by the junction-aware ring
        #     walk in _derive_boundary_segments which now produces closed rings even for
        #     real-world ADCIRC meshes with pinch-point boundary nodes.

        # Exact signed distance with vectorized shapely 2 (contains_xy +
        # distance to the ring boundary). Replaced a per-point in_polygon
        # test plus a KD-tree over a diag/500 resample of the rings, which
        # was ~9x slower and off by up to ~diag/1000 near the coast.
        sdf = _shapely_sdf([mesh.nodes[seg.node_ids] for seg in bc_segments])

        if getattr(mesh, "bathymetry", None) is not None:
            from admesh._depth import mesh_interpolator

            bathy_interp = mesh_interpolator(mesh.nodes, mesh.elements, mesh.bathymetry)
        else:
            bathy_interp = None

        return cls(sdf=sdf, bbox=bbox, bc_segments=bc_segments, bathymetry=bathy_interp)


class _SourceMeshSegments(tuple[BoundarySegment, ...]):
    """Boundary segments whose node ids belong to the mesh a domain came from.

    They describe the source mesh. :func:`triangulate` must not hand them on:
    in the new mesh the same ids name unrelated nodes.
    """

    __slots__ = ()


def _signed_area(ring: np.ndarray) -> float:
    """Area of a ring of points: positive when it runs counterclockwise."""
    x, y = (ring - ring[0]).T
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _polygon_from_rings(rings: "list[np.ndarray]") -> "Polygon | MultiPolygon":
    """Polygon of a mesh from its boundary rings, sorted by area, largest first.

    Counterclockwise rings bound a part and clockwise rings bound a hole. Each
    hole goes to the smallest part around it, so that a part may lie inside a
    hole of another part.
    """
    import shapely
    from shapely.geometry import MultiPolygon, Polygon

    areas = [_signed_area(ring) for ring in rings]
    parts = [k for k, area in enumerate(areas) if area > 0.0]
    if len(parts) < 2:
        return Polygon(rings[0], rings[1:])

    outlines = {k: Polygon(rings[k]) for k in parts}
    holes: dict[int, list[np.ndarray]] = {k: [] for k in parts}
    for k, area in enumerate(areas):
        if k in holes:
            continue
        # A part inside this hole can cover the sample point too, but it is
        # smaller than the hole.
        sample = Polygon(rings[k]).representative_point()
        around = [
            j for j in parts if areas[j] > -area and shapely.contains(outlines[j], sample)
        ]
        holes[around[-1] if around else parts[0]].append(rings[k])
    return MultiPolygon([Polygon(rings[k], holes[k]) for k in parts])


def _shapely_sdf(rings: "list[np.ndarray]") -> Callable[[np.ndarray], np.ndarray]:
    """Signed distance to the polygon of a mesh, from its directed boundary rings."""
    import shapely

    from admesh._fast_sdf import mark_polygon

    poly = _polygon_from_rings(rings)
    shapely.prepare(poly)
    line = poly.boundary
    shapely.prepare(line)

    def sdf(points: np.ndarray) -> np.ndarray:
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        dist = shapely.distance(shapely.points(pts), line)
        inside = shapely.contains_xy(poly, pts[:, 0], pts[:, 1])
        return np.where(inside, -dist, dist)

    return mark_polygon(sdf, rings, lambda origin: _shapely_sdf([r - origin for r in rings]))


# ---------------------------------------------------------------------------
# Boundary seeding helper (issue #2).
# ---------------------------------------------------------------------------


def _seed_boundary_1d(
    pts: np.ndarray,
    fh: "Callable[[np.ndarray], np.ndarray] | None",
    h0: float,
) -> np.ndarray:
    """Sample a closed boundary polygon at adaptive spacing.

    For each edge ``pts[i] -> pts[(i+1) % n]``, inserts intermediate points
    at spacing ``fh(midpoint)`` (or ``h0`` when ``fh`` is None).  The
    interior samples become extra ``pfix`` entries so that short boundary
    segments — e.g. the notch walls in ``NOTCHED_RECTANGLE`` — are seeded
    with enough nodes even when the 2-D lattice is coarse.

    Endpoints are excluded from the returned array (they should already be
    in ``domain.pfix``).
    """
    seeds: list[np.ndarray] = []
    n = len(pts)
    for i in range(n):
        p0 = pts[i]
        p1 = pts[(i + 1) % n]
        edge_vec = p1 - p0
        edge_len = float(np.linalg.norm(edge_vec))
        if edge_len < 1e-14:
            continue
        midpoint = (p0 + p1) / 2.0
        h_edge = float(fh(midpoint[None, :])[0]) if fh is not None else h0
        h_edge = max(h_edge, h0 * 0.1)
        n_interior = max(int(np.floor(edge_len / h_edge)) - 1, 0)
        if n_interior > 0:
            ts = np.linspace(0.0, 1.0, n_interior + 2)[1:-1]
            seeds.append(p0[None, :] + ts[:, None] * edge_vec[None, :])
    return np.vstack(seeds) if seeds else np.empty((0, 2), dtype=np.float64)


# ---------------------------------------------------------------------------
# Boundary derivation helper.
# ---------------------------------------------------------------------------


def _ring_area(ring: list[int], nodes: np.ndarray) -> float:
    """Compute signed area of a ring using the shoelace formula.

    Parameters
    ----------
    ring : list[int]
        Ordered node indices forming a closed boundary.
    nodes : (N, 2) ndarray
        Mesh node coordinates.

    Returns
    -------
    float
        Absolute signed area of the polygon. Larger values indicate larger rings.
        Used to distinguish outer rings (larger area) from holes (smaller areas).
    """
    if len(ring) < 3:
        return 0.0
    pts = nodes[ring]
    x = pts[:, 0]
    y = pts[:, 1]
    # Shoelace formula: A = 0.5 * |sum(x_i * y_{i+1} - x_{i+1} * y_i)|
    signed_area = 0.5 * abs(np.sum(x[:-1] * y[1:] - x[1:] * y[:-1]) + x[-1] * y[0] - x[0] * y[-1])
    return float(signed_area)


def _derive_boundary_segments(
    elements: np.ndarray,
    nodes: np.ndarray,
    *,
    default_bc: BoundaryType = BoundaryType.MAINLAND,
) -> tuple[BoundarySegment, ...]:
    """Walk boundary edges of a triangulation and assemble into rings.

    A boundary edge is one that appears in exactly one triangle. This
    function chains adjacent boundary edges into closed rings, then wraps
    each ring as a :class:`BoundarySegment` with the supplied default BC
    type (caller can relabel afterward). A ring follows the edge of one
    region outside the mesh, so it may pass a pinch node several times.
    """
    if not len(elements):
        return ()
    # Directed edges in the order of the triangles, and how often each occurs in either direction.
    directed = np.asarray(elements, dtype=np.int64)[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
    key = directed.min(axis=1) * (int(directed.max()) + 1) + directed.max(axis=1)
    order = np.argsort(key, kind="stable")
    key = key[order]
    differs = key[1:] != key[:-1]
    single = np.concatenate([[True], differs]) & np.concatenate([differs, [True]])
    boundary = directed[np.sort(order[single])].tolist()
    if not boundary:
        return ()

    # Build a directed-edge adjacency restricted to boundary edges.
    # Use a list per node so junction nodes (where ≥2 boundary rings
    # share a vertex, e.g. where open-ocean meets land boundary in ADCIRC
    # meshes) don't silently overwrite each other.
    next_nodes: dict[int, list[int]] = {}
    for u, v in boundary:
        next_nodes.setdefault(u, []).append(v)

    def _pick_next(cur: int, prev: int | None, candidates: list[int]) -> int | None:
        """At junction nodes pick the successor that turns most left.

        For non-junction nodes (len==1) just returns the single candidate.
        For junctions, uses the signed angle of the turn prev→cur→cand to
        select the leftmost (counter-clockwise) continuation, keeping each
        ring consistently oriented.
        """
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        if prev is None:
            return candidates[0]
        p_prev = nodes[prev]
        p_cur = nodes[cur]
        v_in = p_cur - p_prev
        best, best_angle = None, float("inf")
        for c in candidates:
            v_out = nodes[c] - p_cur
            angle = float(np.arctan2(
                v_in[0] * v_out[1] - v_in[1] * v_out[0],
                v_in[0] * v_out[0] + v_in[1] * v_out[1],
            ))
            if angle < best_angle:
                best_angle, best = angle, c
        return best

    # Walk rings, tracking both visited nodes and used directed edges so a
    # shared junction node doesn't block a second ring from starting there.
    used_edges: set[tuple[int, int]] = set()
    visited: set[int] = set()
    rings: list[list[int]] = []
    for start in sorted(next_nodes):
        # Try each outgoing edge from start as a potential ring entry.
        for first_step in list(next_nodes.get(start, [])):
            if (start, first_step) in used_edges:
                continue
            first = (start, first_step)
            ring = [start]
            prev, cur = first
            used_edges.add(first)
            closed = False
            # Every step uses up one boundary edge, so the walk ends. A ring can
            # have more edges than nodes: it may pass a pinch node repeatedly,
            # also the one it starts from. It is closed when its first edge comes
            # up again; stopping at the first node made the rings depend on the
            # numbering of the nodes.
            while True:
                candidates = [
                    v for v in next_nodes.get(cur, [])
                    if (cur, v) not in used_edges or (cur, v) == first
                ]
                nxt = _pick_next(cur, prev, candidates)
                closed = (cur, nxt) == first
                if nxt is None or closed:
                    break
                ring.append(cur)
                used_edges.add((cur, nxt))
                prev, cur = cur, nxt
            if closed and len(ring) >= 3:
                rings.append(ring)
                visited.update(ring)

    # Order rings by signed area, largest first — the outer ring of a
    # multiply-connected polygon always has the largest area, independent of
    # node sampling. This fixes issue #11 where internal coastlines with more
    # nodes than the outer ocean ring were incorrectly identified as the outer.
    rings.sort(key=lambda ring: _ring_area(ring, nodes), reverse=True)
    return tuple(
        BoundarySegment(
            node_ids=np.asarray(ring, dtype=np.int64),
            bc_type=default_bc,
            is_open=False,
        )
        for ring in rings
    )


def _ring_code(points: np.ndarray) -> BoundaryType:
    """Code of a closed boundary ring with the mesh to its left: coast 0, island 1."""
    return BoundaryType(0 if _signed_area(points) > 0.0 else 1)


def mesh_boundaries(nodes: np.ndarray, elements: np.ndarray) -> tuple[BoundarySegment, ...]:
    """Return the closed boundary rings of a triangle mesh with their ADCIRC codes.

    The outline of each separate part is an outer coast (code 0), and each hole
    an island (code 1). Every ring repeats its first node as its last node.
    :func:`triangulate` labels its meshes the same way.

    There is one ring for each region outside the mesh. So parts that touch at a
    single node share one coast, which passes that node twice, and a part inside
    a hole that touches the rim of the hole belongs to that island. A hole that
    touches the coast at a single node stays an island. The numbering of the
    nodes has no influence on the codes.

    Parameters
    ----------
    nodes : ndarray
        ``(N, 2)`` node coordinates.
    elements : ndarray
        ``(M, 3)`` node ids of the triangles, 0-based. They may turn either way.

    Returns
    -------
    tuple[BoundarySegment, ...]
        One segment per ring, the largest first.

    Raises
    ------
    ValueError
        If a triangle is listed twice or names a node twice, if more than two
        triangles share an edge, or if triangles lie on top of each other so
        that the boundary edges form no closed rings.
    """
    from admesh.loaders import _counterclockwise

    mesh = _counterclockwise(
        Mesh(nodes=np.asarray(nodes, dtype=np.float64), elements=np.asarray(elements, dtype=np.int64))
    )
    triangles = np.sort(mesh.elements, axis=1)
    edges = np.concatenate([triangles[:, k] for k in ([0, 1], [1, 2], [0, 2])])
    if (triangles[:, 1:] == triangles[:, :-1]).any():
        raise ValueError("mesh_boundaries: a triangle names a node twice")
    if len(np.unique(triangles, axis=0)) < len(triangles):
        raise ValueError("mesh_boundaries: a triangle is listed twice")
    count = np.unique(edges, axis=0, return_counts=True)[1]
    if (count > 2).any():
        raise ValueError("mesh_boundaries: more than two triangles share an edge, so the boundary is not defined")
    rings = _derive_boundary_segments(mesh.elements, mesh.nodes)
    if sum(len(ring.node_ids) for ring in rings) != (count == 1).sum():
        raise ValueError("mesh_boundaries: triangles lie on top of each other, so the boundary has no closed rings")
    return _coast_and_islands(rings, mesh.nodes)


def _coast_and_islands(
    rings: tuple[BoundarySegment, ...], nodes: np.ndarray
) -> tuple[BoundarySegment, ...]:
    """Boundary rings as a mesh reports them: coast code 0, islands code 1, closed.

    The mesh lies to the left of a ring, so a counterclockwise ring is the
    outer coast of a part and a clockwise ring is an island. The order of the
    rings cannot tell: a mesh may have several parts. A ring that touches
    itself at a pinch node gets one code, from the sign of its whole area.
    So parts that hang together at single nodes share one coast, code 0, and a
    hole with a part in it that touches the rim at a node is one island, code 1.

    Every ring repeats its first node at the end. ADCIRC closes only island
    codes itself; with code 0 the last edge would stay without a boundary.
    See ``docs/research/fort14-boundary-codes.md``.
    """
    return tuple(
        BoundarySegment(
            node_ids=np.append(ring.node_ids, ring.node_ids[0]),
            bc_type=_ring_code(nodes[ring.node_ids]),
            is_open=False,
        )
        for ring in rings
    )


# ---------------------------------------------------------------------------
# Pipeline (T021).
# ---------------------------------------------------------------------------


def _sdf_of(domain):
    return getattr(domain, "sdf", None) or getattr(domain, "fd")


def _bbox_diag(bbox: tuple[float, float, float, float]) -> float:
    xmin, ymin, xmax, ymax = bbox
    return float(np.hypot(xmax - xmin, ymax - ymin))


def _load_domain_from_source(source: str | "os.PathLike[str]") -> Domain:
    """Load domain from file or registry.

    Parameters
    ----------
    source : str or os.PathLike
        File path or mesh_id string (from the Valence registry).

    Returns
    -------
    Domain
        Loaded domain ready for triangulation.
    """
    import os
    from pathlib import Path

    source_str = str(source)
    is_path = (
        isinstance(source, os.PathLike)
        or ("/" in source_str or "\\" in source_str)
        or any(source_str.endswith(ext) for ext in [".toml", ".json", ".14", ".grd"])
    )

    # A bare "Name.14" that is not a local file is a registry filename.
    if (
        is_path
        and not isinstance(source, os.PathLike)
        and "/" not in source_str
        and "\\" not in source_str
        and source_str.endswith(".14")
        and not Path(source_str).exists()
    ):
        is_path = False

    if not is_path:
        # A bare name is a registry mesh name (filename such as "Block_O.14").
        # Registry errors surface with the name.
        from admesh.registry import RegistryError, load_domain_from_registry
        try:
            return load_domain_from_registry(source_str)
        except RegistryError as e:
            raise type(e)(f"Registry mesh '{source_str}': {e}") from None

    # Load as file
    from admesh.loaders import (
        load_domain_from_fort14,
        load_domain_from_json,
        load_domain_from_toml,
    )

    path = Path(source)
    if not path.exists():
        raise ValueError(f"Domain file not found: {path}")

    suffix = path.suffix.lower()
    if suffix == ".toml":
        return load_domain_from_toml(path)
    elif suffix in [".14", ".grd"]:
        return load_domain_from_fort14(path)
    elif suffix == ".json":
        return load_domain_from_json(path)
    else:
        raise ValueError(
            f"Unknown domain file format: {suffix}. Supported: .toml, .14, .grd, .json"
        )


_MEDIAL_METHODS = ("grid", "octree", "vdt")
_MEDIAL_MAX_CELLS = 4_000_000


def _medial_leaf_lookup(tree, leaf_values: np.ndarray) -> Callable[[np.ndarray], np.ndarray]:
    """Return ``pts (N, 2) -> value (N,)`` by leaf lookup on a quadtree.

    The tree leaves are rasterised once onto a uniform lookup image at the
    finest leaf size, so each query is a vectorised array index.
    """
    leaves = tree.leaves
    xmin, ymin = (float(v) for v in tree.root.min_corner)
    xmax, ymax = (float(v) for v in tree.root.max_corner)
    kmax = max(int(leaf.depth) for leaf in leaves)
    n = 2 ** kmax
    cw, ch = (xmax - xmin) / n, (ymax - ymin) / n
    img = np.zeros((n, n), dtype=np.int32)
    for i, leaf in enumerate(leaves):
        x0 = int(round((float(leaf.min_corner[0]) - xmin) / cw))
        x1 = int(round((float(leaf.max_corner[0]) - xmin) / cw))
        y0 = int(round((float(leaf.min_corner[1]) - ymin) / ch))
        y1 = int(round((float(leaf.max_corner[1]) - ymin) / ch))
        img[y0:y1, x0:x1] = i
    vals = np.asarray(leaf_values, dtype=np.float64)

    def field(pts: np.ndarray) -> np.ndarray:
        p = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        ix = np.clip(np.floor((p[:, 0] - xmin) / cw).astype(np.intp), 0, n - 1)
        iy = np.clip(np.floor((p[:, 1] - ymin) / ch).astype(np.intp), 0, n - 1)
        return vals[img[iy, ix]]

    return field


def _medial_contribution(
    method: str,
    sdf: Callable[[np.ndarray], np.ndarray],
    bbox: tuple[float, float, float, float],
    *,
    h_max: float,
    h_min: float,
) -> tuple[Callable[[np.ndarray], np.ndarray], float]:
    """Build the channel-width size contribution for ``medial_method``.

    Returns ``(field, h_floor)`` where ``h_floor`` is the smallest size the
    field takes inside the domain.

    All three methods share one grid spacing ``h_max / 4`` (enlarged when the
    grid would exceed four million cells), one element-per-feature count
    ``R = 2`` and one size range ``[h_min, h_max]``, so they differ only in
    how the medial axis is found.
    """
    R = 2.0
    width, height = bbox[2] - bbox[0], bbox[3] - bbox[1]
    delta = h_max / 4.0
    cells = (width / delta + 1.0) * (height / delta + 1.0)
    if cells > _MEDIAL_MAX_CELLS:
        delta *= float(np.sqrt(cells / _MEDIAL_MAX_CELLS))

    if method == "vdt":
        from admesh.medial_vdt import vdt_size_field

        class _Dom:
            pass

        dom = _Dom()
        dom.sdf, dom.bbox = sdf, bbox
        field = vdt_size_field(dom, delta, hmin=h_min, hmax=h_max, R=R)
        return field, field.h_floor

    if method == "grid":
        from admesh._stages.distance import eval_sdf_grid
        from admesh._stages.medial_axis import apply_medial_axis
        from admesh.medial_vdt import grid_interpolator

        X, Y, D = eval_sdf_grid(sdf, bbox, delta)
        h = apply_medial_axis(
            np.full_like(D, h_max), D, delta, R=R, hmax=h_max, hmin=h_min
        )
        inside = D < 0.0
        floor = float(h[inside].min()) if inside.any() else h_max
        return grid_interpolator(X[0, :], Y[:, 0], h), floor

    # method == "octree"
    from admesh._stages.octree_grid import build_octree
    from admesh._stages.octree_medial import size_field_octree as _octree_medial

    class _Dom:
        pass

    dom = _Dom()
    dom.sdf, dom.bbox = sdf, bbox
    tree = build_octree(dom, h_min=delta, h_max=h_max)
    h_leaf, _ = _octree_medial(tree, R=R, hmin=h_min, hmax=h_max)
    leaf_inside = np.array([leaf.D < 0.0 for leaf in tree.leaves])
    floor = float(h_leaf[leaf_inside].min()) if leaf_inside.any() else h_max
    return _medial_leaf_lookup(tree, h_leaf), floor


# Limits on the seeding of a size field finer than ``h_max``. The solver
# evaluates the size on a lattice of the smallest size, then compares every
# node it keeps with every fixed point, at about 45 bytes per pair.
_MAX_LATTICE_NODES = 2_000_000
_MAX_SEED_PAIRS = 100_000_000


def _finite_sizes(fh: Callable, fill: float, name: str) -> Callable:
    """Return ``fh`` with NaN, infinite and non-positive sizes set to ``fill``.

    One such value makes every force in the solver NaN, which leaves a mesh of
    the boundary nodes alone. Warns once, the first time it happens.
    """
    warned = False

    def g(pts):
        nonlocal warned
        h = np.asarray(fh(pts), dtype=np.float64)
        bad = ~(np.isfinite(h) & (h > 0.0))
        if not bad.any():
            return h
        if not warned:
            warned = True
            warnings.warn(
                f"size field {name!r} produced {int(bad.sum())} invalid value(s) "
                f"(NaN / infinite / non-positive) at {len(h)} points; "
                f"using {fill:.6g} there",
                UserWarning,
                stacklevel=3,
            )
        return np.where(bad, fill, h)

    return g


def _at_least(fh: Callable, floor: float) -> Callable:
    """Return ``fh`` with sizes below ``floor`` raised to ``floor``."""

    def g(pts):
        return np.maximum(fh(pts), floor)

    return g


def _smallest_size(
    fh: Callable,
    sdf: Callable,
    bbox,
    rings: list[np.ndarray],
    n_fixed: int,
    h0: float,
    h_min: float | None,
) -> tuple[float, float]:
    """Smallest size ``fh`` asks for inside the domain, and the one to use.

    Samples the rings and a lattice, and refines the lattice until its spacing
    resolves the smallest size found. The first lattice has 2e4 points or the
    spacing ``h0``, whichever is finer; a dip narrower than that can be missed.

    The two results differ when the size asked for would exceed
    ``_MAX_LATTICE_NODES`` or ``_MAX_SEED_PAIRS``. The size to use is then the
    smallest one within both limits, at most ``h0``.
    """
    x0, y0, x1, y1 = (float(v) for v in bbox)
    area = (x1 - x0) * (y1 - y0)
    step_min = float(np.sqrt(area / _MAX_LATTICE_NODES))
    asked = np.inf
    step = max(min(h0, float(np.sqrt(area / 2e4))), step_min)
    while True:
        X, Y = np.meshgrid(np.arange(x0, x1 + step, step), np.arange(y0, y1 + step, step))
        q = np.column_stack([X.ravel(), Y.ravel()])
        parts, ds = [q[np.asarray(sdf(q)).reshape(-1) < 0.0]], [np.empty(0)]
        for r in rings:
            d = np.roll(r, -1, axis=0) - r
            length = np.linalg.norm(d, axis=1)
            n = np.maximum(np.ceil(length / step), 1.0).astype(np.int64)
            i = np.repeat(np.arange(len(r)), n)
            k = np.arange(len(i)) - np.repeat(np.cumsum(n) - n, n)
            parts.append(r[i] + (k / n[i])[:, None] * d[i])  # starts at the vertex
            ds.append((length / n)[i])
        h = np.asarray(fh(np.vstack(parts)), dtype=np.float64)
        if not len(h):
            return h0, h0
        asked = min(asked, float(h.min()))
        if asked >= step or step <= step_min:
            break
        step = max(asked, step_min)
    if h_min is not None:
        asked = max(asked, float(h_min))

    h_in, h_ring = h[: len(parts[0])], h[len(parts[0]):]
    ds_ring = np.concatenate(ds)

    def pairs(size):
        nodes = 2.0 / np.sqrt(3.0) * (step / np.maximum(h_in, size)) ** 2
        return nodes.sum() * (n_fixed + (ds_ring / np.maximum(h_ring, size)).sum())

    used = max(asked, step_min)
    while used < h0 and pairs(used) > _MAX_SEED_PAIRS:
        used *= 1.1
    return asked, min(used, h0)


def _split_collinear(p: np.ndarray, t: np.ndarray, tol: float = 1e-9) -> np.ndarray:
    """Re-insert points qhull omitted as collinear/coplanar on a triangle edge.

    Delaunay drops points lying exactly on a hull edge (collinear boundary
    nodes). Each such point splits the triangle(s) sharing that edge. ``tol``
    is the largest distance from the edge that counts as on it.
    """
    used = np.zeros(len(p), dtype=bool)
    used[t.ravel()] = True
    for k in np.flatnonzero(~used):
        x = p[k]
        for ti in range(len(t)):
            tri = t[ti]
            hit = None
            for s in range(3):
                a, b = tri[s], tri[(s + 1) % 3]
                ab = p[b] - p[a]
                L2 = float(ab @ ab)
                if L2 == 0.0:
                    continue
                u = float((x - p[a]) @ ab) / L2
                if 0.0 < u < 1.0 and abs(ab[0] * (x[1] - p[a][1]) - ab[1] * (x[0] - p[a][0])) <= tol * np.sqrt(L2):
                    hit = (a, b, tri[(s + 2) % 3])
                    break
            if hit is None:
                continue
            a, b, c = hit
            # split every triangle sharing edge (a, b)
            new, drop_idx = [], []
            for tj in range(len(t)):
                tt = list(t[tj])
                if a in tt and b in tt:
                    o = [v for v in tt if v != a and v != b][0]
                    new += [[a, k, o], [k, b, o]]
                    drop_idx.append(tj)
            t = np.vstack([np.delete(t, drop_idx, axis=0), np.array(new, dtype=np.int64)])
            break
    return t


def _thinned(p, share, h0, seed):
    """Choose the given share of the points, evenly spread: a mask.

    The points are visited along a Hilbert curve, and one is taken each time the shares
    add up to one more. Choosing each point by chance leaves gaps and crowds, which the
    solver then has to smooth out.
    """
    cell = ((p - p.min(axis=0)) / h0).astype(np.int64)
    side = 1 << int(cell.max(initial=1)).bit_length()
    x, y = cell[:, 0].copy(), cell[:, 1].copy()
    along = np.zeros(len(p), dtype=np.int64)
    s = side >> 1
    while s:
        rx, ry = (x & s) > 0, (y & s) > 0
        along += s * s * ((3 * rx) ^ ry)
        turn = ~ry
        flip = turn & rx
        x, y = np.where(flip, side - 1 - x, x), np.where(flip, side - 1 - y, y)
        x, y = np.where(turn, y, x), np.where(turn, x, y)
        s >>= 1
    order = np.argsort(along, kind="stable")
    total = np.cumsum(share[order]) + np.random.default_rng(seed).random()
    out = np.zeros(len(p), dtype=bool)
    out[order] = np.diff(np.floor(total), prepend=0.0) > 0
    return out


def _port_wanted() -> bool:
    """Whether ``ADMESH_ACCEL=0`` asks for the generator of the MATLAB port."""
    return os.environ.get("ADMESH_ACCEL", "1").strip().lower() in ("0", "false")


def _solve_fast(
    rings, ring_nodes, n_verts, keep_points, sdf, fh, h0, bbox, *, line_nodes=None, line_chains=(),
    seed=0, niter=None, dptol=None, ttol=None, initial_points=None, on_iter=None,
):
    """Mesh with :func:`admesh._accel.relax.relax`; return ``None`` if it cannot.

    It gets the same seeds as the solver of the port: an even lattice, thinned by the
    size field. The first ``n_verts`` ring nodes stay where they are, the others may slide
    along the coast. ``ttol`` has no meaning here.
    """
    from scipy.spatial import cKDTree

    from admesh._accel.relax import AVAILABLE, relax
    from admesh._cdt import ring_segments
    from admesh._stages import distmesh as _dm

    if not AVAILABLE:
        return None
    pinned = ring_nodes
    if len(keep_points):
        pinned = np.vstack([pinned, keep_points[np.asarray(sdf(keep_points)).reshape(-1) <= 0.0]])
    lines = None
    if len(line_chains):
        from admesh._lines import chain_segments, near_lines

        pinned = np.vstack([pinned, line_nodes])
    first = np.sort(np.unique(pinned, axis=0, return_index=True)[1])
    pinned = pinned[first]
    slides = (first >= n_verts) & (first < len(ring_nodes))
    if len(line_chains):
        ids = cKDTree(pinned).query(line_nodes)[1]
        lines = chain_segments([ids[c] for c in line_chains])

    if initial_points is None:
        p = _dm._initial_distribution(bbox, h0)
    else:
        p = np.asarray(initial_points, dtype=np.float64).reshape(-1, 2)
    away = -np.asarray(sdf(p), dtype=np.float64)
    p, away = p[away > 0.05 * h0], away[away > 0.05 * h0]
    size = np.full(len(p), h0) if fh is None else np.maximum(np.asarray(fh(p), dtype=np.float64), 0.1 * h0)
    # Half the distance between two rows of the lattice, so that the density stays right.
    ok = away > 0.43 * size
    if initial_points is None and len(p):
        ok &= _thinned(p, (size.min() / size) ** 2, h0, seed)
    p, size = p[ok], size[ok]
    if len(pinned) > len(ring_nodes) and len(p):
        ok = cKDTree(pinned[len(ring_nodes):]).query(p)[0] > 0.6 * size
        if len(line_chains):
            ok &= near_lines(p, line_nodes, line_chains) > 0.43 * size
        p = p[ok]
    options = {} if dptol is None else {"tol": float(dptol), "rest": 1e-12}
    if niter is not None:
        options["sweeps"] = niter
    try:
        return relax(
            p, pinned, ring_segments(pinned, rings), sdf,
            None if fh is None else (lambda q: np.maximum(np.asarray(fh(q), dtype=np.float64), 0.1 * h0)),
            lines=lines, slides=slides, on_sweep=on_iter, **options,
        )
    except ValueError:  # a segment that no edge can follow
        return None


def _fixed_boundary_postpass(
    nodes: np.ndarray,
    elements: np.ndarray,
    ring_nodes: np.ndarray,
    sdf: Callable[[np.ndarray], np.ndarray],
    fh: "Callable[[np.ndarray], np.ndarray] | None",
    h0: float,
    h_area: float | None = None,
    rings: "list[np.ndarray] | None" = None,
    keep_points: np.ndarray | None = None,
    line_nodes: np.ndarray | None = None,
    line_chains: "list[np.ndarray] | tuple" = (),
) -> tuple[np.ndarray, np.ndarray]:
    """API-layer cleanup for ``boundary="fixed"`` (not a MATLAB port).

    Removes free nodes with ``|fd| < 0.5 h``, re-triangulates (Delaunay, then every ring segment is
    forced in as an edge and regions are classified inside or outside, #223)
    and reuses the solver cleanup (``_boundary_cleanup`` + ``fixmesh``).
    Without ``rings``, or when a ring segment cannot be recovered, the
    triangles are kept by a centroid test instead.
    Ring nodes are never moved or removed here, and the solver round-off on
    them is undone. ``keep_points`` are further fixed points (``Domain.pfix``)
    that must survive; those outside the domain are ignored. ``line_nodes`` and
    ``line_chains`` come from ``place_lines``: free nodes close to a line are
    removed too, and its segments become edges.
    """
    from scipy.spatial import Delaunay, cKDTree

    from admesh._stages.distmesh import fixmesh

    # The solver can lose pinned ring nodes (cleanup of near-duplicate or sliver
    # nodes); restore any that are missing so every ring node is kept.
    pinned = ring_nodes
    extent = float(np.ptp(ring_nodes, axis=0).max())
    # Two points closer than this are the same point. Coordinates far from the
    # origin (projected metres) resolve no better than a few ulp.
    ptol = max(1e-9 * min(1.0, extent), 8.0 * np.finfo(float).eps * float(np.abs(ring_nodes).max()))
    if keep_points is not None and len(keep_points):
        inside = np.asarray(sdf(keep_points), dtype=np.float64).reshape(-1) <= ptol
        pinned = np.vstack([ring_nodes, keep_points[inside]])
    if len(line_chains):
        pinned = np.vstack([pinned, line_nodes])
    miss = cKDTree(nodes).query(pinned)[0] > ptol
    if miss.any():
        nodes = np.vstack([nodes, pinned[miss]])
    d_ring, i_ring = cKDTree(pinned).query(nodes)
    is_ring = d_ring <= ptol  # pinned nodes may carry solver round-off
    nodes = np.where(is_ring[:, None], pinned[i_ring], nodes)
    h_loc = (
        np.maximum(np.asarray(fh(nodes), dtype=np.float64).reshape(-1), 0.1 * h0)
        if fh is not None else np.full(len(nodes), h0)
    )
    # Only ring nodes may lie on the boundary: drop every free node close to it.
    near_bnd = np.abs(np.asarray(sdf(nodes), dtype=np.float64)) < 0.5 * h_loc
    drop = ~is_ring & near_bnd
    if len(line_chains):
        from admesh._lines import near_lines

        drop |= ~is_ring & (near_lines(nodes, line_nodes, line_chains) < 0.5 * h_loc)
    p = nodes[~drop]
    t_all = Delaunay(p).simplices.astype(np.int64)
    q = p[t_all]
    ar = 0.5 * np.abs((q[:, 1, 0] - q[:, 0, 0]) * (q[:, 2, 1] - q[:, 0, 1])
                      - (q[:, 2, 0] - q[:, 0, 0]) * (q[:, 1, 1] - q[:, 0, 1]))
    _ha = float(h0 if h_area is None else h_area)  # caller scale, not refined h0
    t_all = t_all[ar > 1e-12 * _ha * _ha]  # zero-area slivers on collinear ring runs
    t_all = _split_collinear(p, t_all, ptol)
    t = None
    if rings is not None:
        from admesh._cdt import constrained_triangles, inside_triangles, ring_segments

        try:
            segs = ring_segments(p, rings)
            forced = segs
            if len(line_chains):
                from admesh._lines import chain_segments

                ids = cKDTree(p).query(line_nodes)[1]
                forced = np.vstack([segs, chain_segments([ids[c] for c in line_chains])])
            t_c = constrained_triangles(p, t_all, forced)
            t = np.sort(inside_triangles(p, t_c, segs, sdf, min_height=ptol), axis=1).astype(np.int64)
        except ValueError:
            t = None  # fall back to the centroid test below
    if t is None:
        cen = p[t_all].mean(axis=1)
        t = np.sort(t_all[np.asarray(sdf(cen)) < 0.0], axis=1).astype(np.int64)
    # No sliver cleanup here: it would orphan (delete) pinned ring nodes.
    p_out, t_out = fixmesh(p, t)[:2]
    return p_out, t_out


@contextlib.contextmanager
def use_force_kernel(kind: str):
    """Bind the distmesh force step for the duration of a ``with`` block (#216).

    ``kind`` is ``"numpy"`` (pure NumPy, no compiled step), ``"cpp"`` (the
    optional compiled step, if it imported) or ``"numba"`` (the additive kernel
    in :mod:`admesh._accel.distmesh_force`). The previous binding is restored on
    exit, also when the body raises. ``admesh._stages.distmesh`` itself is not
    edited; only its module-level hook names are rebound. Not thread-safe.

    Raises ``RuntimeError`` if the requested kernel is not available.
    """
    from admesh._stages import distmesh as _dm

    saved_flag = _dm._HAS_CPP
    saved_step = getattr(_dm, "_cpp_distmesh_step", None)
    if kind == "numpy":
        _dm._HAS_CPP = False
    elif kind == "cpp":
        if not saved_flag:
            raise RuntimeError("the compiled distmesh step is not available")
    elif kind == "numba":
        try:
            from admesh._accel.distmesh_force import distmesh2d_step
        except ImportError as exc:
            raise RuntimeError(f"the Numba force kernel is not available: {exc}") from exc
        _dm._cpp_distmesh_step = distmesh2d_step
        _dm._HAS_CPP = True
    else:
        raise ValueError(f"kind must be 'numpy', 'cpp' or 'numba', got {kind!r}")
    try:
        yield
    finally:
        _dm._HAS_CPP = saved_flag
        if saved_step is None:
            if hasattr(_dm, "_cpp_distmesh_step"):
                del _dm._cpp_distmesh_step
        else:
            _dm._cpp_distmesh_step = saved_step


def _local_origin(bbox, h: float) -> np.ndarray | None:
    """Offset to subtract before meshing, or None when none is needed.

    Delaunay lifts points to ``x**2 + y**2``. With projected coordinates (for
    example UTM metres, 4e6) that term resolves no better than ``eps * c**2``,
    which must stay far below ``h**2``: at 1e-3 of it qhull drops nodes and
    returns overlapping triangles. An axis is only moved when it is so far from
    zero that ``(x - origin) + origin`` gives back every ``x`` bit for bit.
    """
    b = np.asarray(bbox, dtype=np.float64)
    mid, half = 0.5 * (b[:2] + b[2:]), 0.5 * (b[2:] - b[:2])
    with np.errstate(over="ignore", invalid="ignore"):
        far = (np.finfo(float).eps * mid ** 2 > 1e-6 * h ** 2) & (np.abs(mid) > 8.0 * half)
    return np.where(far, np.round(mid), 0.0) if far.any() else None


def _translated(fn: Callable, origin: np.ndarray) -> Callable:
    """Return ``fn`` for points given relative to ``origin``."""

    @functools.wraps(fn)
    def g(pts):
        return fn(np.asarray(pts, dtype=np.float64) + origin)

    return g


def _translated_on_iter(on_iter: Callable, origin: np.ndarray) -> Callable:
    """Return ``on_iter`` for a solver whose points are relative to ``origin``.

    It gets a copy of the points, so that writing into it does not change the mesh.
    """

    def g(k, p, t):
        return on_iter(k, p + origin, t)

    return g


def _depth_in_rings(rings: list[np.ndarray]) -> np.ndarray:
    """For each ring, the number of other rings around it."""
    import shapely

    polygons = [shapely.make_valid(shapely.Polygon(r)) for r in rings]
    x, y = np.array([shapely.get_coordinates(p.representative_point())[0] for p in polygons]).T
    area = shapely.area(polygons)
    # Rings do not cross, so of two around one point the larger holds the smaller.
    return sum((shapely.contains_xy(p, x, y) & (a > area)).astype(int) for p, a in zip(polygons, area))


def _keep_nested(old: list[np.ndarray], new: list[np.ndarray], which: list[int], where: str) -> list[np.ndarray]:
    """Drop the thinned rings that no longer lie in the ring that held them, with a warning.

    ``new[k]`` is what is left of ``old[which[k]]``. A ring bounds water or land
    by the number of rings around it. If a cape is cut off, an island behind it
    lies outside the coast and would turn into a separate piece of water.
    """
    before = _depth_in_rings(old)[which]
    dropped = 0
    while len(new) > 1:
        around = _depth_in_rings(new)
        changed = 1 + np.flatnonzero((around - before)[1:] % 2)
        if not changed.size:
            break
        k = int(changed[np.argmin(around[changed])])  # the outermost, whose loss may put the others right
        new, before, dropped = new[:k] + new[k + 1:], np.delete(before, k), dropped + 1
    if dropped:
        warnings.warn(
            f"{where} cuts away the coast around {dropped} ring(s); dropped them.",
            UserWarning,
            stacklevel=3,
        )
    return new


def _solves_free(domain: Domain, boundary: str) -> bool:
    """Whether the solver has only the distance function to keep nodes on the boundary."""
    outline = (getattr(domain, name, None) for name in ("pts", "boundary_polygon"))
    return boundary == "free" or all(ring is None for ring in outline)


def _translate_domain(domain: Domain, origin: np.ndarray, exact: bool = False) -> Domain:
    """Copy of an API or port ``Domain`` with its coordinates relative to ``origin``.

    With ``exact`` the distance to a polygon is computed from the moved polygon.
    The solver takes the direction to the boundary from differences over 1.5e-8
    times the element size, which drown in the rounding of large coordinates.
    """
    from admesh._fast_sdf import mark_polygon, polygon_of

    x0, y0 = (float(v) for v in origin)
    b = domain.bbox
    new: dict[str, object] = {"bbox": (b[0] - x0, b[1] - y0, b[2] - x0, b[3] - y0)}
    for name in ("sdf", "fd", "bathymetry"):
        fn = getattr(domain, name, None)
        polygon = None if fn is None else polygon_of(fn)
        if polygon is not None and exact:
            new[name] = polygon.rebuild(origin)
        elif fn is not None:
            new[name] = moved = _translated(fn, origin)
            if polygon is not None:
                rings, rebuild = polygon.rings, polygon.rebuild
                mark_polygon(moved, [r - origin for r in rings], lambda more, build=rebuild: build(origin + more))
    for name in ("pfix", "pts", "fixed_points", "boundary_polygon"):
        v = getattr(domain, name, None)
        if v is not None and np.size(v):
            new[name] = np.asarray(v, dtype=np.float64) - origin
    for name in ("holes", "constraints"):
        lines = getattr(domain, name, None)
        if lines:
            new[name] = tuple(np.asarray(r, dtype=np.float64) - origin for r in lines)
    return dataclasses.replace(domain, **new)  # type: ignore[arg-type]


def _check_shallow(value) -> tuple[float, float]:
    try:
        share, depth = map(float, value)
    except (TypeError, ValueError):
        share = depth = float("nan")
    if not (0.0 < share <= 1.0 and 0.0 < depth < float("inf")):
        raise ValueError(
            "triangulate: shallow must be a pair (share, depth) with a share above 0 and up to 1 "
            f"and a depth above 0, got {value!r}"
        )
    return share, depth


def _smaller_in_shallow_water(fh, h_top, elevation, share, depth, h_min):
    """Return the size field ``fh`` (or ``h_top``) times ``share`` at the shore, times 1 from ``depth`` on."""

    def size(q):
        h = np.full(len(q), float(h_top)) if fh is None else np.asarray(fh(q), dtype=np.float64).reshape(-1)
        # Without a depth, as outside a source mesh, the size stays.
        water = np.nan_to_num(-np.asarray(elevation(q), dtype=np.float64).reshape(-1), nan=depth)
        out = h * np.interp(water, [0.0, depth], [share, 1.0])
        return out if h_min is None else np.maximum(out, np.minimum(h, h_min))

    return size


def _check_size(name: str, value, zero_ok: bool = False) -> float | None:
    """Return a size argument of :func:`triangulate` as a float, or raise ``ValueError``."""
    if value is None:
        return None
    try:
        size = float(value)
    except (TypeError, ValueError):
        size = math.nan
    if not math.isfinite(size) or size < 0.0 or (size == 0.0 and not zero_ok):
        raise ValueError(f"triangulate: {name} must be a positive number, got {value!r}")
    return size


def _check_points(where: str, name: str, value) -> np.ndarray:
    """Return a point argument of the function ``where`` as ``(K, 2)`` floats, or raise ``ValueError``."""
    pts = np.asarray(value, dtype=np.float64)
    if pts.ndim == 1 and pts.size == 2:
        pts = pts.reshape(1, 2)
    if pts.ndim != 2 or pts.shape[1] != 2:
        raise ValueError(f"{where}: {name} must have shape (K, 2), got {pts.shape}")
    if not np.isfinite(pts).all():
        raise ValueError(f"{where}: {name} must be finite")
    return pts


def _raised_by_admesh(err: BaseException) -> bool:
    """True if ADMESH raised ``err``, not a size field or a distance function that it called."""
    names = [frame.f_globals.get("__name__", "") for frame, _ in traceback.walk_tb(err.__traceback__)]
    own = [name.split(".")[0] for name in names if name.split(".")[0] not in ("numpy", "scipy")]
    return bool(own) and own[-1] == "admesh"


def _too_coarse(h0: float, seeded: bool, thinned: bool = False) -> ValueError:
    """The error for a call whose nodes inside the domain make no triangle."""
    hint = " or pass other initial_points" if seeded else ""
    if thinned:
        hint += ", or a smaller simplify"
    return ValueError(
        f"triangulate: the element size {h0:.6g} is too coarse for this domain, too few "
        f"nodes fall inside it. Use a smaller h_max{hint}. If that does not help, the domain "
        "is empty: check that no hole fills the outline and that the bounding box holds it."
    )


def _warn_free_boundary(nodes, elements, sdf: Callable, bbox, origin, outline: bool) -> None:
    """Warn if a mesh with a free boundary bridges a gap or leaves much of the domain empty."""
    from admesh._free_boundary import bridging_edges, covered_share

    # Without an outline, boundary='fixed' falls back to the mode that warns here.
    other = "boundary='fixed'" if outline else "a domain from Domain.from_polygon with boundary='fixed'"
    advice = f"Use a smaller h_max or {other}."
    bridges = bridging_edges(nodes, elements, sdf)
    if len(bridges):
        x, y = nodes[bridges[0]].mean(axis=0) + (0.0 if origin is None else origin)
        warnings.warn(
            f"triangulate(boundary='free'): {len(bridges)} triangle edge(s) reach across a gap "
            f"in the domain that is narrower than the elements, one of them near x={x:.6g}, "
            f"y={y:.6g}. {advice}",
            UserWarning,
            stacklevel=3,
        )
    share = covered_share(nodes, elements, sdf, bbox)
    if share < 0.75:
        warnings.warn(
            f"triangulate(boundary='free'): the mesh covers only {100 * share:.0f} % of the "
            f"domain, because the elements are too large for it. {advice}",
            UserWarning,
            stacklevel=3,
        )


def _solve(port_domain, h0: float, fh: Callable | None, opts: dict) -> tuple:
    """Run distmesh on a port ``Domain`` and return ``(p, t)``.

    The loop in :mod:`admesh._accel.distmesh2d` returns the port's mesh bit for
    bit in less time below 2,000 points (#216). Larger meshes can differ slightly;
    ``ADMESH_DELAUNAY=scipy`` in the environment prevents that. ``ADMESH_ACCEL=0``
    runs the port itself. So does replacing a function of ``admesh._stages.routine``, as
    benchmarks and tests do to time or stub the solver.
    """
    from admesh._stages import distmesh, routine

    if (
        _port_wanted()
        or routine.distmesh2d is not distmesh.distmesh2d
        or routine.triangulate.__module__ != routine.__name__
    ):
        return routine.triangulate(port_domain, h0=h0, fh=fh, **opts)

    from admesh._accel.distmesh2d import distmesh2d

    # The port also seeds along boundary_polygon. triangulate has done that before:
    # the seeds are fixed points by now, or there are none.
    pfix = port_domain.fixed_points
    return distmesh2d(
        port_domain.fd, fh, h0, port_domain.bbox, pfix if pfix.size else None, **opts
    )


def triangulate(
    domain: Domain | str | "os.PathLike[str]",
    *,
    h_max: float | None = None,
    h_min: float | None = None,
    size_field: Callable[[np.ndarray], np.ndarray] | None = None,
    user_contribs: tuple[Callable[[np.ndarray], np.ndarray], ...] = (),
    combine: Callable[[list[np.ndarray]], np.ndarray] = np.minimum.reduce,
    background: str = "uniform",
    seed: int | None = None,
    max_iter: int | None = None,
    solver: str = "fast",
    initial_points: "np.ndarray | None" = None,
    # Advisory default, NOT a binding invariant (#140):
    # (0.30, 0.60) is an MVP port-sanity smoke floor, caller-overridable. Mesh
    # quality is hyperparameter-driven (h_min/h_max/g); aggressive ratios
    # legitimately lower min quality. Pass (0.0, 0.0) to disable the gate.
    quality_gate: tuple[float, float] | None = (0.30, 0.60),
    ttol: float | None = None,
    dptol: float | None = None,
    medial_method: str | None = None,
    on_iter: Callable[[int, np.ndarray, np.ndarray], None] | None = None,
    boundary: str = "fixed",
    channel_refine: bool | None = None,
    simplify: float | str | None = None,
    gradation: float | None = None,
    shallow: tuple[float, float] | None = None,
    balance_valence: bool = False,
) -> Mesh:
    """Generate a triangular mesh on ``domain``.

    Parameters
    ----------
    domain : Domain, str, or os.PathLike
        Domain object, file path (TOML/JSON/fort.14), or mesh name in the
        Valence registry.
    h_max : float or None
        Target maximum edge length. If None, defaults to bbox_diagonal / 20.
    h_min : float or None
        Lower bound for the element sizes. Alone it does not refine: the
        target stays ``h_max`` or its default.
    size_field : callable or None
        Pre-composed size field function: target edge length at ``(N, 2)``
        points. Sizes below ``h_max`` lower the initial lattice spacing of the
        generator to the smallest size in the domain, but not below ``h_min``.
        That size is found by sampling; a dip narrower than about 1/140 of the
        bounding box can be missed. If it needs too much memory, a larger size
        is used and a ``UserWarning`` names both. NaN, infinite and
        non-positive sizes are replaced by ``h_max`` with a ``UserWarning``.
    user_contribs : tuple of callables
        User-defined size field contributions. Sizes below ``h_max`` work as
        for ``size_field``. Ignored with a ``UserWarning`` when ``size_field``
        is given.
    combine : callable
        Function to combine multiple size fields (default: np.minimum.reduce).
    background : str
        Background grid strategy: 'uniform' (default) or 'octree' (adaptive
        octree-backed size field).
    seed : int or None
        Random seed for reproducibility.
    max_iter : int or None
        Maximum iterations for mesh generation.
    solver : {'fast', 'classic'}
        ``'fast'`` (default) triangulates once and then moves only the nodes
        that are not in place yet. It also repairs flat triangles at the end. It
        needs Numba, ``boundary='fixed'`` and a domain with an outline that does
        not cross itself; otherwise the classic solver runs.
        ``'classic'`` is the distmesh loop of the MATLAB version. It makes the
        meshes of ADMESH 1.3.0 and earlier, up to small differences.
    quality_gate : tuple[float, float] or None
        Smallest and mean quality that the mesh must reach; a lower value
        raises a ``ValueError``. Default: (0.30, 0.60). Pass None or
        (0.0, 0.0) to disable the gate.
    ttol : float or None
        Relative displacement threshold for Delaunay rebuild. Default: 0.27.
    dptol : float or None
        Interior node movement tolerance for convergence. Default: 2e-3.
    medial_method : {None, 'grid', 'octree', 'vdt'}
        Optional channel-width size contribution, added to the other
        contributions and combined through ``combine``. ``None`` (default)
        adds nothing and leaves the output unchanged. The size is
        ``clip(LFS / 2, h_min, h_max)`` where ``LFS`` is the local feature
        size, the distance to the boundary plus the distance to the medial
        axis. The methods differ in how the medial axis is found:
        ``'grid'`` uses the grid method of the original ADMESH (2012),
        ``'octree'`` uses the octree leaf graph, and ``'vdt'`` uses the vector distance transform
        of Kang and Kubatko (2024, https://doi.org/10.5194/gmd-17-1603-2024)
        with corner pruning. All three share one grid spacing, ``h_max / 4``
        (enlarged to keep the grid under four million cells), and use
        ``h_min`` (default ``h_max / 100``) as the lower size bound. When a
        method is chosen, the initial lattice spacing of the generator is
        lowered to the smallest size the contribution takes inside the domain
        (not below ``h_min``).
    on_iter : callable or None
        Optional callback called once per DistMesh iteration with the
        iteration index (int), the current node positions (N, 2), and the
        current triangles (M, 3). Default None. It does not change the mesh.
    simplify : float, "auto" or None
        Only used with ``boundary='fixed'`` (ignored with a warning
        otherwise).  Tolerance, in coordinate units (> 0), for thinning dense
        input boundary vertices before they are pinned: each ring gets
        Douglas-Peucker simplification at this tolerance, then vertices closer
        than the tolerance to the previous kept vertex are dropped.  Kept
        vertices are a subset of the input.  Holes that collapse below 3
        vertices are dropped with a warning; a collapsed outer ring raises
        ``ValueError``.  ``"auto"`` fits the coast to the element size instead:
        channels, spits and islands too small for an element are left out,
        straits between larger waters are widened to one element, and the
        coast is thinned to about one point per element. Use it for a raw
        coastline. It does not work with ``Domain.constraints``.
        Default None keeps every vertex and warns when the
        shortest ring edge is under ``0.25 h``.
    channel_refine : bool or None
        Build a channel-aware size field (a medial-axis term, then a gradient
        limit of 0.2) so narrow channels get interior nodes. With
        ``boundary='free'``, ``background='octree'`` or a domain without a
        polygon, ``build_h`` adds a curvature term. ``h_max`` (or its default) is the upper
        size; the lower size is ``h_min`` (default ``h_max / 8``). The initial
        lattice has the spacing of the smallest size in the field. Off by
        default (``None`` or ``False``): elements then have the uniform size
        ``h_max``. It applies only when no
        ``size_field``, ``user_contribs`` or ``medial_method`` is given.
        ``True`` with a user ``size_field`` is ignored with a
        ``UserWarning``. If the estimated grid or lattice is too large
        (more than 4e6 field cells or 2e6 lattice nodes) it falls back to
        uniform sizing with a ``UserWarning``; pass a ``size_field`` instead.
    shallow : tuple[float, float] or None
        ``(share, depth)``: smaller elements in shallow water. All sizes are
        multiplied by ``share`` where the water has no depth, by 1 where it is
        ``depth`` or deeper, and by a value in between where it is shallower.
        The depth comes from ``Domain.bathymetry``, in the unit of that
        function. ``h_min`` still holds. In a test with the M2 tide on the
        Western North Atlantic, ``(0.88, 200)`` with the same number of nodes
        made the error 9 % smaller; much smaller shares made it larger, because
        the deep water then gets too few nodes. Not with ``channel_refine``.
    gradation : float or None
        Largest growth of the element size per unit of length, for example 0.1
        for sizes that grow by at most 0.1 over a distance of 1. Small values
        give a smoother change from small to large elements and more nodes.
        It limits ``size_field``, ``user_contribs`` and ``medial_method``,
        which ``None`` (default) leaves as they are, and replaces the 0.2 that
        ``channel_refine`` and ``background='octree'`` use by default. It has
        no effect on a uniform size.
    balance_valence : bool
        If true, edges of the finished mesh are flipped and the nodes around
        them moved, so that more interior nodes have six triangles
        (:func:`admesh.balance_valence_triangles` with ``relax=True``). The
        smallest quality does not get worse. Nodes on the boundary and
        ``Domain.pfix`` stay in place. Default False.
    boundary : {'fixed', 'free', 'slide'}
        Boundary node treatment. ``'fixed'`` (default) relaxes boundary nodes
        along each polygon ring with a 1D DistMesh
        (:mod:`admesh.boundary_relax`), pins the original vertices and relaxed
        nodes, and after the solve removes every free node within ``0.5 h`` of
        the boundary, so the boundary nodes are exactly the ring nodes. It
        needs a polygon (``Domain.pts`` or ``boundary_polygon``); without one
        it warns and behaves like ``'free'``. ``'free'`` moves the boundary
        nodes during the solve and puts them back on the outline; corners of
        the outline need not become nodes. It warns when triangles
        reach across a gap narrower than the elements, or when the mesh leaves
        much of the domain empty. ``'slide'`` is not implemented yet.

    Returns
    -------
    Mesh
        Triangulated mesh with quality metrics and boundaries. If the domain has
        ``constraints``, every segment of those lines is an edge of the mesh and
        ``Mesh.constraints`` lists their nodes.

    Raises
    ------
    ValueError
        If an argument is not valid, the domain source cannot be resolved, the
        outer ring collapses below 3 vertices under ``simplify``, the elements
        are too large for the domain, or the mesh does not reach
        ``quality_gate``.
    RegistryError
        If a registry mesh name is given and registry access fails (no token,
        invalid token, unknown name, API unavailable).
    """
    if simplify is not None:
        if isinstance(simplify, str):
            if simplify != "auto":
                raise ValueError(f"triangulate: simplify must be a number > 0, 'auto' or None, got {simplify!r}")
        elif not simplify > 0:
            raise ValueError(f"triangulate: simplify must be > 0, got {simplify!r}")
        if boundary != "fixed":
            warnings.warn(
                "triangulate: simplify is only used with boundary='fixed'; ignored.",
                UserWarning,
                stacklevel=2,
            )
    if boundary == "slide":
        raise ValueError(
            "triangulate: boundary='slide' is not implemented yet; "
            "use 'fixed' or 'free'"
        )
    if solver not in ("classic", "fast"):
        raise ValueError(f"triangulate: solver must be 'classic' or 'fast', got {solver!r}")
    if boundary not in ("fixed", "free"):
        raise ValueError(
            f"triangulate: boundary must be 'fixed' or 'free', got {boundary!r}"
        )
    if medial_method is not None and medial_method not in _MEDIAL_METHODS:
        raise ValueError(
            f"triangulate: medial_method must be None or one of "
            f"{_MEDIAL_METHODS}, got {medial_method!r}"
        )

    h_max = _check_size("h_max", h_max)
    h_min = _check_size("h_min", h_min, zero_ok=True) or None  # 0: no lower bound
    if h_min is not None and h_max is not None and h_min > h_max:
        warnings.warn(
            f"triangulate: h_min={h_min:g} is larger than h_max={h_max:g}",
            UserWarning,
            stacklevel=2,
        )
    gradation = _check_size("gradation", gradation)
    _g = 0.2 if gradation is None else gradation
    if shallow is not None:
        shallow = _check_shallow(shallow)
        if channel_refine:
            raise ValueError("triangulate: shallow does not work with channel_refine yet")
    if initial_points is not None:
        initial_points = _check_points("triangulate", "initial_points", initial_points)
        if not len(initial_points):
            raise ValueError("triangulate: initial_points is empty; leave it out for the default start")
    try:
        gate_min, gate_mean = (0.0, 0.0) if quality_gate is None else map(float, quality_gate)
    except (TypeError, ValueError):
        raise ValueError(
            f"triangulate: quality_gate must be a pair (min, mean) or None, got {quality_gate!r}"
        ) from None

    # Lazy imports — keeps `import admesh` cheap and avoids a hard
    # dependency cycle with the faithful-port modules at import time.
    from admesh._stages.domains import Domain as _PortDomain
    from admesh._stages.quality import mesh_quality

    if not isinstance(domain, (_PortDomain, Domain)):
        domain = _load_domain_from_source(domain)

    if shallow is not None and getattr(domain, "bathymetry", None) is None:
        raise ValueError("triangulate: shallow needs a domain with depths; set Domain.bathymetry")

    # Evaluated on the finished mesh, in the coordinates of the caller.
    elevation = domain.bathymetry if isinstance(domain, Domain) else None

    # Far from the coordinate origin, mesh relative to a local origin.
    _h_ref = float(h_max) if h_max is not None else _bbox_diag(domain.bbox) / 20.0
    if h_min is not None and h_min > 0:
        _h_ref = min(_h_ref, float(h_min))
    _origin = _local_origin(domain.bbox, _h_ref)
    if _origin is not None:
        domain = _translate_domain(domain, _origin, exact=_solves_free(domain, boundary))
        if size_field is not None:
            size_field = _translated(size_field, _origin)
        user_contribs = tuple(_translated(f, _origin) for f in user_contribs)
        if initial_points is not None:
            initial_points = np.asarray(initial_points, dtype=np.float64) - _origin
        if on_iter is not None:
            on_iter = _translated_on_iter(on_iter, _origin)

    # Adapt if it's a port Domain.
    api_domain = None  # Track whether we have an api.Domain (may have bc_segments)
    if isinstance(domain, _PortDomain):
        # Input is already a faithful-port Domain; use it directly.
        port_domain = domain
        bbox = domain.bbox
        h0_default = max(_bbox_diag(bbox) / 20.0, 1e-6)
        h0 = float(h_max) if h_max is not None else h0_default
        pfix = np.asarray(domain.fixed_points, dtype=np.float64) if domain.fixed_points is not None else np.empty((0, 2), dtype=np.float64)
    else:
        api_domain = domain  # Track the api.Domain for bc_segments access later
        # Resolve h0 from h_max, falling back to a fraction of the bbox diagonal.
        if h_max is None:
            h0 = max(_bbox_diag(domain.bbox) / 20.0, 1e-6)
        else:
            h0 = float(h_max)

        # Adapter: the faithful-port `Domain` carries the SDF + fixed points.
        pfix = domain.pfix
        if pfix is None:
            pfix = np.empty((0, 2), dtype=np.float64)
        pfix = _check_points("triangulate", "Domain.pfix", pfix) if np.size(pfix) else np.empty((0, 2))
        port_domain = _PortDomain(
            name="api_v1",
            fd=domain.sdf,
            bbox=domain.bbox,
            fixed_points=pfix,
        )

    # Build kwargs for the driver. seed / niter only forwarded when the
    # caller supplied them — let the routine apply its own defaults.
    opts: dict[str, object] = {}
    if seed is not None:
        opts["seed"] = int(seed)
    if max_iter is not None:
        opts["niter"] = int(max_iter)
    if ttol is not None:
        opts["ttol"] = float(ttol)
    if dptol is not None:
        opts["dptol"] = float(dptol)
    if initial_points is not None:
        opts["initial_points"] = np.asarray(initial_points, dtype=np.float64)
    if on_iter is not None:
        opts["on_iter"] = _translated_on_iter(on_iter, np.zeros(2))

    # Resolve the size field. Cases:
    #
    #   1. Caller passed a pre-composed `size_field=`. They've already
    #      done their own composition; we use it as-is. If they ALSO
    #      passed `user_contribs=` we warn — those would be ignored
    #      otherwise, which silently violates the contract.
    #   2. Caller passed `user_contribs=`. Wrap them via
    #      `compose_size_field` with `size_field` (if any) as the sole
    #      Phase-1 builtin. Default combiner is `np.minimum.reduce`.
    #   3. Caller passed h_min or h_max but no user_contribs — auto-create
    #      a uniform clamping size field so the bounds are not silently ignored.
    #   4. Neither — uniform sizing falls through (`fh=None`).
    medial_fn = None
    if h_max is None and h_min is not None:
        h0 = max(h0, float(h_min))
    _h_top = float(h0)  # h_max or its default; ``h0`` can be lowered below
    if medial_method is not None:
        _m_hmax = float(h0)
        _m_hmin = float(h_min) if h_min is not None else _m_hmax / 100.0
        medial_fn, _m_floor = _medial_contribution(
            medial_method,
            getattr(port_domain, "fd"),
            tuple(float(b) for b in port_domain.bbox),
            h_max=_m_hmax,
            h_min=_m_hmin,
        )
        # The driver treats ``h0`` as the smallest target edge length (it seeds
        # a lattice of that spacing and thins it by the size field), so a
        # contribution that refines below ``h_max`` needs a finer ``h0``.
        h0 = min(h0, max(_m_floor, _m_hmin))

    if size_field is not None and user_contribs:
        warnings.warn(
            "triangulate: both `size_field` and `user_contribs` were "
            "supplied; ignoring `user_contribs`.",
            UserWarning,
            stacklevel=2,
        )
        if medial_fn is None:
            fh = size_field
        else:
            from admesh.size_field import compose_size_field

            fh = compose_size_field(
                builtins=(size_field,),
                user_contribs=(medial_fn,),
                combine=combine,
                hmin=h_min,
                hmax=h_max,
            )
    elif user_contribs or h_min is not None or h_max is not None or medial_fn is not None:
        from admesh.size_field import compose_size_field

        # Build Phase-1 builtins: include size_field if provided
        builtins_phase1 = (size_field,) if size_field is not None else ()

        # Build Phase-2 user contributions
        user_phase2 = tuple(user_contribs)
        _has_other = bool(builtins_phase1) or bool(user_phase2)

        # If h_min/h_max specified without other size fields, create a bounded field.
        # NOTE (#65 / spec 025 Step 3 DEFERRED): wiring build_h() here as the
        # unconditional default degrades MVP convex-domain min_q 0.30 -> 0.22
        # (curvature+medial size-gradient -> low-quality distmesh transition
        # tris), violating the constitutional MVP quality gate + spec 025
        # AC-005/AC-006. Deferred pending operator decision (make conditional on
        # domain features / tune scales / revise gate). Steps 1+2 (Domain.bathymetry
        # + from_mesh extraction) shipped — additive, no behavior change.
        if not _has_other:
            # Create a clamping size field directly to avoid warning noise.
            def _clamped_uniform(pts):
                pts_arr = np.asarray(pts, dtype=np.float64)
                # h_max (or its default) is the target; h_min is only a bound.
                return np.full(pts_arr.shape[0], _h_top, dtype=np.float64)
            user_phase2 = (_clamped_uniform,)

        if medial_fn is not None:
            user_phase2 = (*user_phase2, medial_fn)

        fh = compose_size_field(
            builtins=builtins_phase1,
            user_contribs=user_phase2,
            combine=combine,
            hmin=h_min,
            hmax=h_max,
        )
    elif size_field is None and (h_min is not None or h_max is not None):
        # Fix #37: h_min/h_max were silently ignored when no user_contribs
        # provided. Auto-compose a uniform field that clamps to [h_min, h_max].
        from admesh.size_field import compose_size_field

        _h_max_val = h_max if h_max is not None else h0
        _uniform = lambda pts: np.full(len(pts), _h_max_val, dtype=float)  # noqa: E731
        fh = compose_size_field(
            builtins=(_uniform,),
            user_contribs=(),
            combine=combine,
            hmin=h_min,
            hmax=h_max,
        )
    else:
        fh = size_field  # may still be None — uniform sizing

    _user_sized = size_field is not None or bool(user_contribs)
    if _user_sized:
        fh = _finite_sizes(
            fh, _h_top,
            getattr(size_field, "__qualname__", repr(size_field))
            if size_field is not None else "user_contribs",
        )

    if channel_refine is True and size_field is not None:
        warnings.warn(
            "triangulate: channel_refine ignored because a size_field was given.",
            UserWarning,
            stacklevel=2,
        )
    _cr = bool(channel_refine)  # opt-in: None and False mean off
    if _cr and (size_field is not None or user_contribs or medial_method is not None):
        _cr = False
    _h_area = float(h_max) if h_max is not None else float(h0)
    if _cr:
        _hmax_c = float(h0)
        # A user h_min sets the floor; h_min >= h_max means uniform was asked for.
        _hmin_c = float(h_min) if h_min is not None else _hmax_c / 8.0
        _bb = port_domain.bbox
        _w = float(_bb[2] - _bb[0])
        _hh = float(_bb[3] - _bb[1])
        _cells = (_w / (_hmin_c / 2.0)) * (_hh / (_hmin_c / 2.0))
        _nodes_est = _w * _hh / _hmin_c ** 2
        if _cells > 4e6 or _nodes_est > 2e6:
            warnings.warn(
                "triangulate: domain is too large for automatic channel "
                f"refinement (~{_cells:.2g} field cells, ~{_nodes_est:.2g} "
                "lattice nodes); using uniform sizing. Pass a size_field to "
                "refine channels.",
                UserWarning,
                stacklevel=2,
            )
            _cr = False
    # In fixed mode with boundary rings the channel field is built from the
    # simplified rings, after ring simplification below (#240). Other cases
    # (no rings, octree background) keep the signed-distance route.
    _cr_defer = (
        _cr
        and boundary == "fixed"
        and background != "octree"
        and (
            getattr(domain, "pts", None) is not None
            or getattr(domain, "boundary_polygon", None) is not None
        )
    )
    if _cr and not _cr_defer:
        from admesh._stages.mesh_size import build_h
        from admesh.size_field import limit_gradient

        _pd = _PortDomain(
            name="channel", fd=_sdf_of(domain), bbox=port_domain.bbox,
            fixed_points=np.empty((0, 2)),
        )
        _h = build_h(
            _pd, base=_hmax_c, medial_scale=0.3, curvature_scale=0.5,
            hmin=_hmin_c, hmax=_hmax_c,
        )
        fh = limit_gradient(_h, tuple(port_domain.bbox), g=_g)

    if shallow is not None:
        fh = _smaller_in_shallow_water(fh, _h_top, domain.bathymetry, *shallow, h_min)
        _user_sized = True

    # Lines inside the mesh (#186). With an h_min, bends of the lines refine the mesh.
    _lines: tuple[np.ndarray, ...] = ()
    if getattr(domain, "constraints", None):
        from admesh._lines import check_constraints, line_size, smaller_of

        _lines = check_constraints("triangulate", domain.constraints)
        if boundary != "fixed" or (
            getattr(domain, "pts", None) is None and getattr(domain, "boundary_polygon", None) is None
        ):
            raise ValueError(
                "triangulate: Domain.constraints needs boundary='fixed' and a domain with an "
                "outline, for example from Domain.from_polygon"
            )
    _line_fh = line_size(_lines, h_min, _h_top, _g) if _lines and h_min is not None and h_min < _h_top else None
    if _line_fh is not None:
        fh = smaller_of(fh, _line_fh, _h_top)

    if _user_sized or _line_fh is not None or (_cr and not _cr_defer):
        # The solver seeds a lattice of spacing ``h0`` and thins it by the size
        # field, so ``h0`` must not exceed the smallest size, or the mesh comes
        # out coarser than asked for everywhere.
        _known = [
            np.asarray(r, dtype=np.float64).reshape(-1, 2)
            for r in (
                getattr(domain, "pts", None),
                getattr(domain, "boundary_polygon", None),
                *(getattr(domain, "holes", None) or ()),
            )
            if r is not None and np.size(r)
        ]
        if _line_fh is not None:  # there and back, because these are closed rings
            _known += [np.vstack([r, r[-2:0:-1]]) for r in _lines]
        _asked, _used = _smallest_size(
            fh, _sdf_of(domain), port_domain.bbox, _known,
            len(pfix) + sum(len(r) for r in _known), h0, h_min,
        )
        if _asked < h0:
            if _used > _asked:
                warnings.warn(
                    f"triangulate: the size field asks for sizes down to "
                    f"{_asked:.3g}, which needs too much memory on this domain; "
                    f"using {_used:.3g} as the smallest size. Pass h_min to "
                    "choose it.",
                    UserWarning,
                    stacklevel=2,
                )
            h0 = _used
            fh = _at_least(fh, h0)
            # The choice of a local origin above knew only ``h_max``.
            if _origin is None:
                _origin = _local_origin(port_domain.bbox, h0)
                if _origin is not None:
                    fh = _translated(fh, _origin)
                    if _line_fh is not None:
                        _line_fh = _translated(_line_fh, _origin)
                    _free = _solves_free(domain, boundary)
                    domain = _translate_domain(domain, _origin, exact=_free)
                    port_domain = _translate_domain(port_domain, _origin, exact=_free)  # type: ignore[assignment]
                    pfix = pfix - _origin if pfix.size else pfix
                    if initial_points is not None:
                        opts["initial_points"] = opts["initial_points"] - _origin
                    if on_iter is not None:
                        opts["on_iter"] = _translated_on_iter(on_iter, _origin)

    if gradation is not None and background != "octree" and (_user_sized or medial_fn is not None):
        from admesh.size_field import limit_gradient

        # ``h0`` is the smallest size by now, so this grid resolves every step of the field.
        _box = port_domain.bbox
        fh = limit_gradient(fh, _box, g=gradation, delta=max(h0 / 2.0, _bbox_diag(_box) / 2000.0))

    if background == "octree":
        from admesh.octree import octree_size_field
        _bbox = port_domain.bbox
        _hmax_o = _h_top
        _hmin_o = float(h_min) if h_min is not None else _hmax_o / 100.0
        _base = fh if fh is not None else (
            lambda pts: np.full(len(np.atleast_2d(pts)), _hmax_o, dtype=float))
        class _BBoxShim:
            bbox = _bbox
        fh = octree_size_field(_BBoxShim, _base, h_min=_hmin_o, h_max=_hmax_o, g=_g)
    elif background != "uniform":
        raise ValueError(f"triangulate: background must be 'uniform' or 'octree', got {background!r}")

    # Issue #2: if the domain carries explicit boundary vertices (pts), seed
    # intermediate points along each edge so short boundary segments get
    # adequate coverage even when the 2-D lattice is coarse.
    # Use getattr because admesh.domains.Domain (MVP class) lacks `pts`.
    _pts = getattr(domain, "pts", None)
    domain_pts = _pts if _pts is not None else getattr(domain, "boundary_polygon", None)
    _sdf = getattr(domain, "sdf", None) or getattr(domain, "fd", None)
    ring_nodes = None  # set in boundary="fixed" mode
    _line_p: np.ndarray = np.empty((0, 2))  # nodes on the lines inside the mesh
    _chains: list[np.ndarray] = []
    if boundary == "fixed" and domain_pts is None:
        warnings.warn(
            "triangulate(boundary='fixed'): domain has no boundary ring "
            "(no 'pts' or 'boundary_polygon'); falling back to free boundary "
            "behaviour.",
            UserWarning,
            stacklevel=2,
        )
    if domain_pts is not None:
        _outline = np.asarray(domain_pts, dtype=np.float64).reshape(-1, 2)
        _bb = np.asarray(domain.bbox, dtype=np.float64)
        _slack = 1e-9 * _bbox_diag(domain.bbox)
        if (_outline.min(axis=0) < _bb[:2] - _slack).any() or (_outline.max(axis=0) > _bb[2:] + _slack).any():
            warnings.warn(
                "triangulate: the bounding box of the domain does not hold its outline; "
                "the part outside the box gets no nodes of its own.",
                UserWarning,
                stacklevel=2,
            )
    if domain_pts is not None and boundary == "fixed":
        from admesh.boundary_relax import _simplify_ring, relax_rings

        _rings = [np.asarray(domain_pts, dtype=np.float64)]
        _rings += [
            np.asarray(r, dtype=np.float64)
            for r in (getattr(domain, "holes", None) or ())
        ]
        if simplify == "auto":
            from admesh._coast import fit_coast
            from admesh._fast_sdf import fast_sdf

            if _lines:
                raise ValueError("triangulate: simplify='auto' does not work with Domain.constraints yet")

            def _coast_size(q):
                return np.full(len(q), h0) if fh is None else np.maximum(np.asarray(fh(q), dtype=np.float64), 0.1 * h0)

            _rings = fit_coast(_rings, _coast_size)
            if not _rings:
                raise _too_coarse(h0, initial_points is not None)
            _sdf = fast_sdf(_rings)
        elif simplify is not None:
            from admesh._fast_sdf import fast_sdf, polygon_of

            _new = []
            _which = []  # index in _rings of each ring in _new
            _dropped = 0
            for _i, _r in enumerate(_rings):
                _s = _simplify_ring(_r, float(simplify))
                if len(_s) < 3:
                    if _i == 0:
                        raise ValueError(
                            "triangulate: simplify="
                            f"{simplify:g} collapses the outer boundary ring "
                            "below 3 vertices; use a smaller tolerance"
                        )
                    _dropped += 1
                    continue
                _new.append(_s)
                _which.append(_i)
            if _dropped:
                warnings.warn(
                    f"triangulate: simplify={simplify:g} collapsed {_dropped} "
                    "hole ring(s) below 3 vertices; dropped them.",
                    UserWarning,
                    stacklevel=2,
                )
            if polygon_of(_sdf) is not None and sum(map(len, _new)) < sum(map(len, _rings)):
                # The mesh ends at the thinned rings, so the distance must too.
                # With the old outline a cut corner of an island counted as land,
                # and the whole mesh could be taken for the outside.
                _new = _keep_nested(_rings, _new, _which, f"triangulate: simplify={simplify:g}")
                _sdf = fast_sdf(_new)
            _rings = _new
        else:
            _min_e = np.inf
            for _r in _rings:
                _rr = np.asarray(_r, dtype=np.float64).reshape(-1, 2)
                _e = np.linalg.norm(np.roll(_rr, -1, axis=0) - _rr, axis=1)
                _e = _e[_e > 1e-14]
                if _e.size:
                    _min_e = min(_min_e, float(_e.min()))
            if _min_e < 0.25 * h0:
                warnings.warn(
                    f"triangulate(boundary='fixed'): input boundary has edges "
                    f"down to {_min_e:.3g}, much shorter than h={h0:.3g}; "
                    "pinned close vertices make slivers. Pass "
                    "simplify='auto' to fit the coast to the element size.",
                    UserWarning,
                    stacklevel=2,
                )
        # The fixed-boundary guarantees need rings that do not cross: a
        # self-intersecting outline has no consistent inside (#223). Rings
        # that only touch at a vertex are accepted. The crossing is reported
        # after meshing (see below).
        from admesh._cdt import first_ring_crossing

        _crossing = first_ring_crossing(_rings)
        if _cr_defer:
            from admesh.channel_field import build_channel_field

            fh = build_channel_field(_rings, _hmin_c, _hmax_c, g=_g)
            h0 = min(h0, fh.h_floor) if _line_fh is not None else fh.h_floor
            if _line_fh is not None:
                fh = smaller_of(fh, _line_fh, _h_top)
        _verts = np.vstack(_rings)
        if _lines:
            from scipy.spatial import cKDTree

            from admesh._lines import place_lines

            _line_p, _chains = place_lines(domain.constraints, _rings, fh, h0, origin=_origin)
            if len(_line_p):
                _tol = 1e-9 * _bbox_diag(domain.bbox)
                # Line ends on the shore are ring nodes like the vertices, the others are fixed points.
                _shore = np.abs(np.asarray(_sdf(_line_p), dtype=np.float64)) <= _tol
                _shore &= cKDTree(_verts).query(_line_p)[0] > _tol
                _known_p = np.vstack([pfix, _verts]) if pfix.size else _verts
                _inner = cKDTree(_known_p).query(_line_p)[0] > _tol
                _verts = np.vstack([_verts, _line_p[_shore]])
                if (_inner & ~_shore).any():
                    pfix = np.vstack([pfix, _line_p[_inner & ~_shore]])
        _keep = pfix  # the caller's fixed points; ``pfix`` gains the ring nodes below
        # fixed mode keeps every input vertex: pin them all in the 1D relax
        # so it only fills the gaps between them.
        _pins = np.vstack([pfix, _verts]) if pfix.size else _verts
        _relaxed = relax_rings(_rings, fh, h0, pinned_points=_pins)
        _rn = np.vstack(_relaxed)
        # Drop relaxed nodes crowding an original vertex (vertices are kept).
        _h_rn = (
            np.asarray(fh(_rn), dtype=np.float64).reshape(-1)
            if fh is not None else np.full(len(_rn), h0)
        )
        _h_rn = np.maximum(_h_rn, 0.1 * h0)
        from scipy.spatial import cKDTree

        _dv, _ = cKDTree(_verts).query(_rn)
        _rn = _rn[_dv > 0.5 * _h_rn]
        ring_nodes = np.vstack([_verts, _rn])
        pfix = np.vstack([pfix, ring_nodes]) if pfix.size else ring_nodes
        port_domain = _PortDomain(
            name="api_v1", fd=_sdf, bbox=domain.bbox, fixed_points=pfix,
        )
    elif domain_pts is not None:
        boundary_seeds = _seed_boundary_1d(
            np.asarray(domain_pts, dtype=np.float64), fh, h0
        )
        if boundary_seeds.size:
            pfix = (
                np.vstack([pfix, boundary_seeds]) if pfix.size else boundary_seeds
            )
            port_domain = _PortDomain(
                name="api_v1",
                fd=_sdf,
                bbox=domain.bbox,
                fixed_points=pfix,
            )

    fast = None
    if solver == "fast" and not _port_wanted() and ring_nodes is not None and _crossing is None:
        fast = _solve_fast(
            _rings, ring_nodes, len(_verts), _keep, _sdf, fh, h0, port_domain.bbox,
            line_nodes=_line_p, line_chains=_chains, **opts,
        )
    try:
        p, t = _solve(port_domain, h0, fh, opts) if fast is None else fast
    except (ValueError, QhullError) as err:
        # QH6214: too few points, QH6154: all on one line, the others: none at all.
        codes = ("QH6214", "QH6154", "zero-size array", "no point lies inside the domain")
        nothing_inside = any(code in str(err) for code in codes)
        if not nothing_inside or not _raised_by_admesh(err):
            raise
        if ring_nodes is None:
            raise _too_coarse(h0, initial_points is not None) from err
        p, t = np.empty((0, 2)), np.empty((0, 3), dtype=np.int64)  # the ring nodes may do
    nodes = np.asarray(p, dtype=np.float64)
    elements = np.asarray(t, dtype=np.int64)

    if ring_nodes is not None and fast is None:
        nodes, elements = _fixed_boundary_postpass(
            nodes, elements, ring_nodes, _sdf, fh, h0, _h_area, rings=_rings,
            keep_points=_keep, line_nodes=_line_p, line_chains=_chains,
        )
    if ring_nodes is not None:
        if _crossing is not None:
            # Not an error: the mesh-derived outline of tests/fixtures/fort14/
            # adcirc_examples/wnat_test.14 crosses itself and is meshed today.
            if _origin is not None:
                _crossing = tuple(np.add(_crossing, _origin))
            warnings.warn(
                "triangulate(boundary='fixed'): the boundary rings cross "
                f"themselves (self-intersection at x={_crossing[0]:.6g}, "
                f"y={_crossing[1]:.6g}); a watertight boundary is not "
                "guaranteed. Fix the outline.",
                UserWarning,
                stacklevel=2,
            )

    if not len(elements):
        raise _too_coarse(h0, initial_points is not None, thinned=simplify not in (None, 'auto'))
    if ring_nodes is None:
        _warn_free_boundary(nodes, elements, _sdf, port_domain.bbox, _origin, domain_pts is not None)
    if balance_valence:
        from scipy.spatial import cKDTree

        from admesh.valence import BalanceConfig, balance_valence_triangles

        _kept: np.ndarray = np.empty(0, dtype=np.int64)
        if pfix.size:
            _far, _near = cKDTree(nodes).query(pfix)
            _kept = _near[_far <= 1e-9 * _bbox_diag(port_domain.bbox)]
        _balanced = balance_valence_triangles(
            Mesh(nodes=nodes, elements=elements), BalanceConfig(relax=True, fixed_nodes=_kept)
        ).mesh
        nodes, elements = _balanced.nodes, _balanced.elements

    if _chains:
        from scipy.spatial import cKDTree

        from admesh._lines import chain_segments, force_lines, missing_segments

        _off, _ids = cKDTree(nodes).query(_line_p)
        _chains = [_ids[c].astype(np.int64) for c in _chains]
        try:  # balancing can flip an edge of a line; a line can also need this when the shore is bad
            elements = force_lines(nodes, elements, _chains)
        except ValueError:
            pass
        _gone = missing_segments(elements, chain_segments(_chains))
        if len(_gone) or _off.max() > 1e-6 * h0:
            _x, _y = (nodes[_gone[0]].mean(axis=0) if len(_gone) else _line_p[np.argmax(_off)]) + (
                0.0 if _origin is None else _origin
            )
            raise ValueError(
                "triangulate: a line of Domain.constraints cannot be made of mesh edges near "
                f"x={_x:.6g}, y={_y:.6g}. The line probably touches the shore or another line "
                "there. Use a smaller h_max, or an h_min to refine its bends."
            )

    min_q, mean_q, q_per = mesh_quality(nodes, elements)
    if min_q < gate_min:
        raise ValueError(
            f"triangulate: min_q {min_q:.3f} < quality_gate[0] {gate_min:.2f}"
        )
    if mean_q < gate_mean:
        raise ValueError(
            f"triangulate: mean_q {mean_q:.3f} < quality_gate[1] {gate_mean:.2f}"
        )

    # Derive boundary segments. If the caller pre-declared bc_segments
    # on the Domain, pass them through verbatim — they're the user's
    # contract about the output. Otherwise label the outer coast of each part
    # 0 and every island 1. The segments Domain.from_mesh(old_mesh)
    # recovers hold node ids of the old mesh and are never passed through.
    boundaries: tuple[BoundarySegment, ...] = ()
    if (
        api_domain
        and api_domain.bc_segments
        and not isinstance(api_domain.bc_segments, _SourceMeshSegments)
    ):
        # Validate that all node_ids in bc_segments are valid for the new mesh.
        max_node_id = -1
        valid = True
        for seg in api_domain.bc_segments:
            if seg.node_ids.size > 0:
                seg_max = int(np.max(seg.node_ids))
                if seg.back_nodes is not None:
                    seg_max = max(seg_max, int(np.max(seg.back_nodes)))
                max_node_id = max(max_node_id, seg_max)
                if seg_max >= len(nodes):
                    valid = False
                    break

        if valid and max_node_id >= 0:
            boundaries = tuple(api_domain.bc_segments)
        else:
            # Fall back to deriving boundaries from the triangulation
            if max_node_id >= len(nodes):
                warnings.warn(
                    f"triangulate: Domain.bc_segments reference node ids outside the generated mesh "
                    f"(max id {max_node_id}, n_nodes {len(nodes)}); deriving boundaries from the triangulation instead.",
                    UserWarning,
                    stacklevel=2
                )
    if not boundaries:
        boundaries = _coast_and_islands(_derive_boundary_segments(elements, nodes), nodes)

    depth = None
    if _origin is not None:
        nodes = nodes + _origin
    if elevation is not None:
        depth = np.asarray(elevation(nodes), dtype=np.float64)
        if depth.shape != (len(nodes),):
            raise ValueError(
                f"triangulate: Domain.bathymetry must return one value per point, "
                f"got shape {depth.shape} for {len(nodes)} points"
            )
        _warn_missing_depth(depth, "triangulate")

    return Mesh(
        nodes=nodes,
        elements=elements,
        boundaries=boundaries,
        bathymetry=depth,
        quality=np.asarray(q_per, dtype=np.float64),
        title="",
        constraints=tuple(_chains),
    )