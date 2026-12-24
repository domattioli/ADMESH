"""Build a domain from a small, strict description of its shape.

A description is a plain ``dict`` (or the same thing read from JSON) that a
person or a language model can write, for example::

    {
        "units": "km",
        "outer": {"shape": "circle", "diameter": 10},
        "islands": [
            {
                "shape": "ellipse", "length": 4, "width": 0.8, "heading": 0,
                "position": {"direction": "east", "distance": 3},
            }
        ],
        "h_max": 0.5,
    }

:func:`compile_description` checks it and returns a :class:`CompiledDescription`.
:func:`mesh_from_description` also meshes it. :func:`description_from_text` runs
a caller-supplied provider that turns text into a description. ADMESH ships no
provider and makes no network call here. The format reference is
``docs/domain-description.md``.

This is an API-layer module, not a MATLAB port.
"""

from __future__ import annotations

import json
import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Protocol

import numpy as np
from shapely import is_valid_reason  # type: ignore[import-untyped]
from shapely.geometry import Polygon  # type: ignore[import-untyped]

from admesh.api import BoundarySegment, Domain, Mesh, triangulate
from admesh.boundary_types import BoundaryType
from admesh.loaders import _domain_from_polygon

__all__ = [
    "CompiledDescription",
    "DescriptionError",
    "DescriptionProvider",
    "compile_description",
    "description_from_text",
    "mesh_from_description",
]

# Limits. A description may come from a model, so every size is bounded.
MAX_VERTICES = 1000  # per polygon
MAX_ISLANDS = 50
# Node limits, estimated before meshing. The mesher holds a table of all nodes
# against the boundary nodes, so its memory grows with the product of the two.
MAX_NODES = 50_000  # outer bounding box area / smallest edge squared
MAX_BOUNDARY_NODES = 1500  # total outline length / smallest edge
MAX_TEXT = 4000  # characters handed to a provider
MAX_ATTEMPTS = 5  # provider calls per description_from_text call
MAX_ERRORS = 20  # listed in one DescriptionError
_MIN_LENGTH = 1.0  # metres
_MAX_LENGTH = 1.0e7  # metres; also the largest absolute coordinate

_UNITS = {"m": 1.0, "km": 1000.0}
_SHAPES = {
    "circle": ("diameter",),
    "ellipse": ("length", "width", "heading"),
    "rectangle": ("length", "width", "heading"),
    "polygon": ("vertices",),
}
_DIRECTIONS = {  # degrees clockwise from north
    "north": 0.0,
    "northeast": 45.0,
    "east": 90.0,
    "southeast": 135.0,
    "south": 180.0,
    "southwest": 225.0,
    "west": 270.0,
    "northwest": 315.0,
}
_FIELD_HELP = {
    "units": 'the length unit, "m" or "km"',
    "outer": "an object that describes the outer shape",
    "shape": "one of " + ", ".join(f'"{s}"' for s in _SHAPES),
    "diameter": "a number, the full width of the circle (twice the radius)",
    "length": "a number, the full size along the heading",
    "width": "a number, the full size across the heading",
    "heading": "a number of degrees clockwise from north that the length points to",
    "vertices": "a list of [x, y] points",
    "position": 'an object, {"direction": ..., "distance": ...} or {"x": ..., "y": ...}',
    "direction": "one of " + ", ".join(f'"{d}"' for d in _DIRECTIONS),
    "distance": "a number, from the centre of the outer shape to the centre of the island",
    "x": "a number, east is positive",
    "y": "a number, north is positive",
}
_NOT_INSIDE = "must lie fully inside the outer shape"


class DescriptionError(ValueError):
    """A description is not valid.

    Attributes
    ----------
    errors : tuple of str
        One line per problem. Each line starts with the field it is about, such
        as ``islands[0].width``, and says what is allowed there.
    """

    def __init__(self, errors: list[str] | tuple[str, ...], prefix: str = "") -> None:
        shown = list(errors[:MAX_ERRORS])
        if len(errors) > MAX_ERRORS:
            shown.append(f"({len(errors) - MAX_ERRORS} more errors not shown)")
        self.errors: tuple[str, ...] = tuple(shown)
        super().__init__(prefix + "\n".join(shown))


class DescriptionProvider(Protocol):
    """Turns text into a description. The caller writes and passes one.

    ``previous`` and ``errors`` are ``None`` and ``()`` on the first call. On a
    retry they hold the answer that was rejected and the reasons, so the
    provider can ask its model for a corrected description.
    """

    def __call__(self, text: str, previous: Any, errors: tuple[str, ...], /) -> dict[str, Any]: ...


@dataclass(frozen=True)
class CompiledDescription:
    """A checked description, ready for :func:`admesh.triangulate`.

    Attributes
    ----------
    domain : Domain
        Outer ring in ``domain.pts`` and one ring per island in
        ``domain.holes``, in metres, x to the east and y to the north.
    h_max : float
        Largest edge length in metres.
    h_min : float or None
        Smallest edge length in metres, or None for a uniform mesh.
    """

    domain: Domain
    h_max: float
    h_min: float | None


@dataclass(frozen=True)
class _Shape:
    path: str
    width: float  # narrowest full width, metres
    ring: Callable[[float], np.ndarray]  # longest edge on a curve -> (N, 2) metres
    centre: tuple[float, float]
    is_polygon: bool = False


def _show(value: object) -> str:
    """Short text for a rejected value. Never prints a whole container."""
    if isinstance(value, str):
        return json.dumps(value[:40]) + ("..." if len(value) > 40 else "")
    if value is None or isinstance(value, (bool, float)):
        return json.dumps(value)
    if isinstance(value, int):
        return str(value) if abs(value) < 10**18 else "a very large integer"
    if isinstance(value, dict):
        return "an object"
    if isinstance(value, (list, tuple)):
        return f"a list of {len(value)}"
    return f"a {type(value).__name__}"


def _snap(points: np.ndarray) -> np.ndarray:
    """Round to the micrometre that fort.14 stores.

    10 km and 10000 m then give the same coordinates to the last bit.
    """
    return np.round(points, 6) + 0.0  # + 0.0 turns -0.0 into 0.0


def _place(ring: np.ndarray, heading: float, centre: tuple[float, float]) -> np.ndarray:
    """Turn a local ring (first axis = length) to ``heading`` and move it."""
    s, c = math.sin(math.radians(heading)), math.cos(math.radians(heading))
    u, v = ring[:, 0], ring[:, 1]
    return _snap(np.column_stack([u * s - v * c + centre[0], u * c + v * s + centre[1]]))


def _ellipse_ring(a: float, b: float, spacing: float) -> np.ndarray:
    """Points on an ellipse with half-axes ``a`` and ``b``, evenly spaced by length.

    Each quarter gets at least two edges. The four axis ends are always points,
    so the full length and width are kept exactly.
    """
    t = np.linspace(0.0, np.pi / 2.0, 2049)
    x, y = a * np.cos(t), b * np.sin(t)
    s = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
    k = max(2, math.ceil(s[-1] / spacing))
    u = np.interp(np.linspace(0.0, s[-1], k + 1), s, t)
    q = np.column_stack([a * np.cos(u), b * np.sin(u)])
    q[0], q[-1] = (a, 0.0), (0.0, b)
    back = q[::-1]
    return np.vstack(
        [q[:-1], back[:-1] * (-1.0, 1.0), q[:-1] * (-1.0, -1.0), back[:-1] * (1.0, -1.0)]
    )


def _edge_lengths(ring: np.ndarray) -> np.ndarray:
    return np.hypot(*(np.roll(ring, -1, axis=0) - ring).T)


class _Reader:
    """Reads the fields of one description and collects every problem found."""

    def __init__(self) -> None:
        self.errors: list[str] = []
        self.units = "m"
        self.scale = 1.0
        self.centre = (0.0, 0.0)  # of the outer shape, metres

    def fail(self, path: str, message: str) -> None:
        self.errors.append(f"{path}: {message}")

    def raise_if_errors(self) -> None:
        if self.errors:
            raise DescriptionError(self.errors)

    def length_text(self, metres: float) -> str:
        return f"{metres / self.scale:.6g} {self.units}"

    def fields(
        self, value: object, path: str, required: tuple[str, ...], optional: tuple[str, ...] = ()
    ) -> dict[str, Any] | None:
        """Check that ``value`` is an object with exactly the allowed fields."""
        if not isinstance(value, dict):
            self.fail(path or "description", f"must be an object, got {_show(value)}")
            return None
        dot = f"{path}." if path else ""
        allowed = required + optional
        unknown = [k for k in value if k not in allowed]
        for key in unknown[:MAX_ERRORS]:
            name = key if isinstance(key, str) and key.isidentifier() and len(key) <= 40 else None
            self.fail(
                f"{dot}{name}" if name else (path or "description"),
                f"unknown field{'' if name else ' ' + _show(key)}; "
                f"allowed fields here: {', '.join(allowed)}",
            )
        for key in required:
            if key not in value:
                self.fail(f"{dot}{key}", f"missing; give {_FIELD_HELP[key]}")
        return value

    def choice(self, value: object, path: str, allowed: dict[str, Any]) -> str | None:
        if isinstance(value, str) and value in allowed:
            return value
        names = ", ".join(f'"{a}"' for a in allowed)
        self.fail(path, f"must be one of {names}; got {_show(value)}")
        return None

    def number(self, value: object, path: str, low: float, high: float, unit: str) -> float | None:
        """A finite number in ``[low, high]``. ``True`` is not a number here."""
        if isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high:
            return float(value)  # NaN and infinities fail the range test
        self.fail(path, f"must be a number from {low:.10g} to {high:.10g}{unit}; got {_show(value)}")
        return None

    def length(self, value: object, path: str, low: float = _MIN_LENGTH) -> float | None:
        """A length in the description's units, returned in metres."""
        n = self.number(
            value, path, low / self.scale, _MAX_LENGTH / self.scale, f" {self.units}"
        )
        return None if n is None else float(np.round(n * self.scale, 6))

    def coordinate(self, value: object, path: str) -> float | None:
        return self.length(value, path, low=-_MAX_LENGTH)

    def position(self, value: object, path: str) -> tuple[float, float] | None:
        if isinstance(value, dict) and ("x" in value or "y" in value):
            self.fields(value, path, ("x", "y"))
            if "x" in value and "y" in value:
                x = self.coordinate(value["x"], f"{path}.x")
                y = self.coordinate(value["y"], f"{path}.y")
                if x is not None and y is not None:
                    return x, y
            return None
        self.fields(value, path, ("direction", "distance"))
        if not isinstance(value, dict) or "direction" not in value or "distance" not in value:
            return None
        direction = self.choice(value["direction"], f"{path}.direction", _DIRECTIONS)
        distance = self.length(value["distance"], f"{path}.distance", low=0.0)
        if direction is None or distance is None:
            return None
        angle = math.radians(_DIRECTIONS[direction])
        return (
            self.centre[0] + distance * math.sin(angle),
            self.centre[1] + distance * math.cos(angle),
        )

    def shape(self, value: object, path: str, *, island: bool) -> _Shape | None:
        """The outer shape, or an island. A polygon carries its own coordinates."""
        if not isinstance(value, dict):
            self.fail(path, f"must be an object, got {_show(value)}")
            return None
        if "shape" not in value:
            self.fail(f"{path}.shape", f"missing; give {_FIELD_HELP['shape']}")
            return None
        kind = self.choice(value["shape"], f"{path}.shape", _SHAPES)
        if kind is None:
            return None
        placed = island and kind != "polygon"
        self.fields(value, path, ("shape", *_SHAPES[kind], *(("position",) if placed else ())))
        if kind == "polygon":
            return self.polygon(value["vertices"], path) if "vertices" in value else None

        sizes: dict[str, float | None] = {}
        for key in _SHAPES[kind]:
            if key not in value:
                sizes[key] = None
            elif key == "heading":
                sizes[key] = self.number(value[key], f"{path}.heading", 0.0, 360.0, " degrees")
            else:
                sizes[key] = self.length(value[key], f"{path}.{key}")
        centre: tuple[float, float] | None = (0.0, 0.0)
        if placed:
            centre = self.position(value["position"], f"{path}.position") if "position" in value else None
        if centre is None or any(v is None for v in sizes.values()):
            return None

        at = centre
        heading = sizes.get("heading") or 0.0
        a = (sizes["diameter"] if kind == "circle" else sizes["length"]) / 2.0  # type: ignore[operator]
        b = a if kind == "circle" else sizes["width"] / 2.0  # type: ignore[operator]
        if kind == "rectangle":
            corners = np.array([[a, -b], [a, b], [-a, b], [-a, -b]])
            return _Shape(path, 2 * min(a, b), lambda h: _place(corners, heading, at), at)
        return _Shape(
            path, 2 * min(a, b), lambda h: _place(_ellipse_ring(a, b, h), heading, at), at
        )

    def polygon(self, value: object, path: str) -> _Shape | None:
        path_v = f"{path}.vertices"
        if not isinstance(value, (list, tuple)) or not 3 <= len(value) <= MAX_VERTICES:
            self.fail(path_v, f"must be a list of 3 to {MAX_VERTICES} [x, y] points; got {_show(value)}")
            return None
        rows: list[tuple[float, float]] = []
        for i, point in enumerate(value):
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                self.fail(f"{path_v}[{i}]", f"must be an [x, y] pair; got {_show(point)}")
                continue
            x = self.coordinate(point[0], f"{path_v}[{i}][0]")
            y = self.coordinate(point[1], f"{path_v}[{i}][1]")
            if x is not None and y is not None:
                rows.append((x, y))
        if len(rows) != len(value):
            return None
        if rows[0] == rows[-1]:
            rows.pop()
        if len(set(rows)) < 3:
            self.fail(path_v, "must hold at least 3 different points")
            return None
        ring = _snap(np.array(rows, dtype=np.float64))
        poly = Polygon(ring)
        if not poly.is_valid or poly.area <= 0.0:
            self.fail(
                path_v,
                "the outline must not cross, touch or fold back on itself "
                f"({is_valid_reason(poly)}, in metres)",
            )
            return None
        box = np.array(poly.minimum_rotated_rectangle.exterior.coords)
        width = float(np.hypot(*np.diff(box[:3], axis=0).T).min())
        return _Shape(
            path, width, lambda h: ring, (poly.centroid.x, poly.centroid.y), is_polygon=True
        )


def compile_description(data: dict[str, Any]) -> CompiledDescription:
    """Check a description and build its :class:`admesh.Domain`.

    Parameters
    ----------
    data : dict
        The description. See ``docs/domain-description.md`` for the format.

    Returns
    -------
    CompiledDescription
        The domain in metres, with the edge lengths to mesh it at.

    Raises
    ------
    DescriptionError
        If a field is missing, unknown or out of range, or if the shapes do not
        fit together. The error lists every problem of the same stage: first the
        fields, then the geometry.
    """
    r = _Reader()
    top = r.fields(data, "", ("units", "outer"), ("islands", "h_min", "h_max"))
    units = r.choice(top["units"], "units", _UNITS) if top and "units" in top else None
    if top is None or units is None:
        raise DescriptionError(r.errors)  # no length can be read without units
    r.units, r.scale = units, _UNITS[units]

    outer = r.shape(top["outer"], "outer", island=False) if "outer" in top else None
    if outer is not None:
        r.centre = outer.centre
    raw = top.get("islands", [])
    islands: list[_Shape] = []
    if not isinstance(raw, (list, tuple)) or len(raw) > MAX_ISLANDS:
        r.fail("islands", f"must be a list of at most {MAX_ISLANDS} objects; got {_show(raw)}")
    else:
        for i, item in enumerate(raw):
            shape = r.shape(item, f"islands[{i}]", island=True)
            if shape is not None:
                islands.append(shape)
    h_min = r.length(top["h_min"], "h_min") if "h_min" in top else None
    h_max = r.length(top["h_max"], "h_max") if "h_max" in top else None
    r.raise_if_errors()
    assert outer is not None

    shapes = [outer, *islands]
    coarse = [s.ring(math.inf) for s in shapes]
    extent = np.ptp(outer.ring(float(np.ptp(coarse[0], axis=0).max()) / 32.0), axis=0)
    for shape, ring in zip(islands, coarse[1:]):
        if np.ptp(ring, axis=0).max() > extent.max():
            r.fail(shape.path, _NOT_INSIDE)
    r.raise_if_errors()
    if h_max is None:
        h_max = min(float(np.hypot(*extent)) / 20.0, *(s.width for s in shapes))
    if h_min is not None and h_min > h_max:
        r.fail("h_min", f"must not be larger than h_max ({r.length_text(h_max)})")
        r.raise_if_errors()
    smallest = h_max if h_min is None else h_min
    nodes = float(extent[0] * extent[1]) / smallest**2
    on_boundary = sum(float(_edge_lengths(ring).sum()) for ring in coarse) / smallest
    if nodes > MAX_NODES or on_boundary > MAX_BOUNDARY_NODES:
        r.fail(
            "h_max" if h_min is None else "h_min",
            f"edges of {r.length_text(smallest)} need about {nodes:.0f} nodes, {on_boundary:.0f} "
            f"of them on the boundary; the limits are {MAX_NODES} and {MAX_BOUNDARY_NODES}; "
            "use longer edges, a smaller outer shape or wider islands",
        )
        r.raise_if_errors()

    rings = [s.ring(h_max) for s in shapes]
    _check_geometry(r, shapes, rings, h_max, smallest)
    r.raise_if_errors()
    return CompiledDescription(_domain_from_polygon(rings), h_max, h_min)


def _check_geometry(
    r: _Reader, shapes: list[_Shape], rings: list[np.ndarray], h_max: float, smallest: float
) -> None:
    """Check the rings that will be meshed: nesting, overlap, gaps and widths."""
    tol = 1.0 - 1e-9
    for shape, ring in zip(shapes, rings):
        if shape.width < h_max * tol:
            r.fail(
                shape.path,
                f"is only {r.length_text(shape.width)} wide, less than h_max "
                f"({r.length_text(h_max)}); make it wider or lower h_max",
            )
        if shape.is_polygon:
            edges = _edge_lengths(ring)
            i = int(edges.argmin())
            if edges[i] < 0.25 * h_max * tol:
                r.fail(
                    f"{shape.path}.vertices",
                    f"points {i} and {(i + 1) % len(ring)} are {r.length_text(edges[i])} apart; "
                    f"keep neighbours at least a quarter of h_max "
                    f"({r.length_text(0.25 * h_max)}) apart, or lower h_max",
                )
    polys = [Polygon(ring) for ring in rings]
    size, lower = ("h_max", "h_max or set h_min") if smallest == h_max else ("h_min", "h_min")
    advice = f"must be at least {size} ({r.length_text(smallest)}); move or shrink it, or lower {lower}"
    for i in range(1, len(shapes)):
        path = shapes[i].path
        if not polys[0].contains(polys[i]):
            r.fail(path, _NOT_INSIDE)
            continue
        gap = polys[0].exterior.distance(polys[i])
        if gap < smallest * tol:
            r.fail(path, f"the gap to the outer boundary is {r.length_text(gap)}; it {advice}")
        for j in range(1, i):
            if polys[j].intersects(polys[i]):
                r.fail(path, f"must not overlap {shapes[j].path}")
                continue
            gap = polys[j].distance(polys[i])
            if gap < smallest * tol:
                r.fail(path, f"the gap to {shapes[j].path} is {r.length_text(gap)}; it {advice}")


def mesh_from_description(data: dict[str, Any]) -> Mesh:
    """Check a description and mesh it.

    The same description gives the same mesh on the same machine and build.
    Write it out with :meth:`admesh.Mesh.to_fort14`.

    Parameters
    ----------
    data : dict
        The description. See ``docs/domain-description.md`` for the format.

    Returns
    -------
    Mesh
        Node coordinates in metres. The first boundary is the outer ring
        (mainland). Every other boundary is one island.

    Raises
    ------
    DescriptionError
        If the description is not valid.

    Notes
    -----
    Without ``h_min`` every edge is close to ``h_max``. With it, edges shrink
    towards ``h_min`` where the water is narrow (``channel_refine=True``). The
    advisory quality gate of :func:`admesh.triangulate` is off here, because a
    sharp corner in the outline limits quality; look at ``mesh.quality``. For
    other options, pass ``compile_description(data).domain`` to
    :func:`admesh.triangulate`.
    """
    c = compile_description(data)
    mesh = triangulate(
        c.domain,
        h_max=c.h_max,
        h_min=c.h_min,
        channel_refine=c.h_min is not None and c.h_min < c.h_max,
        seed=0,
        quality_gate=(0.0, 0.0),
    )
    # Boundary rings come largest first, so the outer ring is the first one.
    islands = tuple(
        BoundarySegment(node_ids=s.node_ids, bc_type=BoundaryType.ISLAND, is_open=False)
        for s in mesh.boundaries[1:]
    )
    return replace(mesh, boundaries=(*mesh.boundaries[:1], *islands))


def description_from_text(
    text: str, provider: DescriptionProvider | None = None, *, max_attempts: int = 3
) -> dict[str, Any]:
    """Ask a provider for a description and return it once it is valid.

    An invalid answer goes back to the provider together with the reasons, up to
    ``max_attempts`` calls in all. The result is not meshed, so the caller can
    look at it first.

    Parameters
    ----------
    text : str
        What the user wrote. At most ``MAX_TEXT`` characters.
    provider : DescriptionProvider
        Callable ``(text, previous, errors) -> dict``. There is no default.
    max_attempts : int
        Most provider calls to make, from 1 to ``MAX_ATTEMPTS``.

    Returns
    -------
    dict
        A description that :func:`compile_description` accepts.

    Raises
    ------
    ValueError
        If no provider is given, or ``text`` or ``max_attempts`` is out of range.
    DescriptionError
        If the last allowed answer is still not valid.

    Notes
    -----
    An exception raised by the provider itself is passed on and not retried.
    """
    if provider is None:
        raise ValueError(
            "description_from_text needs a provider: ADMESH ships none and calls no model by "
            "itself. Pass a callable (text, previous, errors) -> dict, or write the description "
            "by hand and call mesh_from_description"
        )
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT:
        raise ValueError(f"text must be a non-empty string of at most {MAX_TEXT} characters")
    if isinstance(max_attempts, bool) or max_attempts not in range(1, MAX_ATTEMPTS + 1):
        raise ValueError(f"max_attempts must be from 1 to {MAX_ATTEMPTS}, got {max_attempts!r}")
    previous: Any = None
    errors: tuple[str, ...] = ()
    for _ in range(max_attempts):
        previous = provider(text, previous, errors)
        try:
            compile_description(previous)
        except DescriptionError as exc:
            errors = exc.errors
        else:
            return previous
    raise DescriptionError(errors, f"no valid description after {max_attempts} attempts:\n")
