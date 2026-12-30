"""Lines inside the mesh: ``Domain.constraints`` (#186).

A constraint is an open line inside the domain, such as a channel or a levee,
that must become a chain of mesh edges. The idea to space nodes on such lines
by curvature, and to let them refine the elements around them, comes from Kang
and Kubatko (2024, https://doi.org/10.5194/gmd-17-1603-2024). This is an
independent implementation, not a port of ADMESH+:

* :func:`line_size` gives the element size that the lines ask for;
* :func:`place_lines` cuts the lines at the shore and at each other, and puts
  nodes on them;
* :func:`force_lines` makes every line segment an edge of a triangulation.
"""
from __future__ import annotations

import warnings
from collections.abc import Callable, Sequence

import numpy as np

# Element size on a bend, as a share of its radius. ``channel_refine`` uses the
# same number for bends of the shore: about two elements per radian.
_CURVE_SHARE = 0.5
# A turn sharper than this is a corner, and a corner becomes a node.
_CORNER_DEG = 30.0
# Wiggles below this share of the smallest element size are left out, for example
# the steps of a line traced on a raster.
_NOISE_SHARE = 0.1


def check_constraints(where: str, value) -> tuple[np.ndarray, ...]:
    """Return ``value`` as a tuple of ``(N, 2)`` lines or raise ``ValueError``."""
    if value is None or len(value) == 0:
        return ()
    if np.ndim(value[0]) == 1:  # one line instead of a list of lines
        value = [value]
    out = []
    for i, line in enumerate(value):
        name = f"{where}: constraint {i}"
        try:
            xy = np.asarray(line, dtype=np.float64)
        except (TypeError, ValueError):
            raise ValueError(f"{name} must be an (N, 2) array of numbers") from None
        if xy.ndim != 2 or xy.shape[1] != 2:
            raise ValueError(f"{name} must have shape (N, 2), got {xy.shape}")
        if not np.isfinite(xy).all():
            raise ValueError(f"{name} has a coordinate that is not finite")
        xy = xy[np.r_[True, np.any(np.diff(xy, axis=0) != 0.0, axis=1)]]
        if len(xy) < 2:
            raise ValueError(f"{name} needs at least 2 different points")
        out.append(xy)
    return tuple(out)


def _length(xy: np.ndarray) -> np.ndarray:
    """Distance along the line from its start to each vertex."""
    return np.r_[0.0, np.cumsum(np.hypot(*np.diff(xy, axis=0).T))]


def _at(xy: np.ndarray, s: np.ndarray) -> np.ndarray:
    """Points of the line at the distances ``s`` from its start."""
    along = _length(xy)
    return np.column_stack([np.interp(s, along, xy[:, 0]), np.interp(s, along, xy[:, 1])])


def _thin(xy: np.ndarray, tol: float) -> np.ndarray:
    """Drop vertices that change the line by less than ``tol``."""
    import shapely

    closed = np.array_equal(xy[0], xy[-1])
    thin = shapely.get_coordinates(shapely.simplify(shapely.linestrings(xy), tol))
    return xy if len(thin) < (4 if closed else 2) else thin


def _turns(xy: np.ndarray) -> np.ndarray:
    """Whether the line turns sharply at each vertex; False at both ends."""
    d = np.diff(xy, axis=0)
    turn = np.abs(np.arctan2(d[:-1, 0] * d[1:, 1] - d[:-1, 1] * d[1:, 0], (d[:-1] * d[1:]).sum(axis=1)))
    return np.r_[False, turn > np.radians(_CORNER_DEG), False]


def _smooth(xy: np.ndarray, h: float) -> tuple[np.ndarray, np.ndarray]:
    """The line without its small wiggles, and its corners ``(C, 2)``.

    A corner is sharp in a close look and from afar. The steps of a raster are
    sharp only in the close look, and a tight bend only from afar.
    """
    close = _thin(xy, 0.1 * _NOISE_SHARE * h)
    far = _thin(close, _NOISE_SHARE * h)
    corners = far[_turns(far)]
    sharp = close[_turns(close)]
    return far, corners[_is_one_of(corners, sharp)]


def _is_one_of(xy: np.ndarray, points: np.ndarray) -> np.ndarray:
    """Whether each point of ``xy`` equals one of ``points``."""
    return np.isin(xy @ np.array([1.0, 1j]), points @ np.array([1.0, 1j]))


def _curve_sizes(xy: np.ndarray, h_min: float, h_max: float) -> tuple[np.ndarray, np.ndarray]:
    """Points along one line and the size that its curvature asks for there."""
    xy, corners = _smooth(xy, h_min)
    points, sizes = [], []
    cuts = np.r_[0, 1 + np.flatnonzero(_is_one_of(xy[1:-1], corners)), len(xy) - 1]
    for a, b in zip(cuts[:-1], cuts[1:]):
        piece = xy[a : b + 1]
        total = _length(piece)[-1]
        n = max(int(np.ceil(total / (0.5 * h_min))), 1)
        q = _at(piece, np.linspace(0.0, total, n + 1))
        h = np.full(n + 1, h_max)
        if n >= 8:
            # Turn over a window of 4 steps to each side (two smallest elements).
            d = np.diff(q, axis=0)
            angle = np.unwrap(np.arctan2(d[:, 1], d[:, 0]))
            total_angle = np.r_[0.0, np.cumsum(angle)]
            i = np.arange(n + 1)
            lo, hi = np.maximum(i - 4, 0), np.minimum(i + 4, n)
            left = (total_angle[i] - total_angle[lo]) / np.maximum(i - lo, 1)
            right = (total_angle[hi] - total_angle[i]) / np.maximum(hi - i, 1)
            step = total / n
            bend = np.abs(right - left) / (0.5 * (hi - lo) * step)
            bend[[0, -1]] = bend[[1, -2]]
            h = np.clip(_CURVE_SHARE / np.maximum(bend, 1e-300), h_min, h_max)
        points.append(q)
        sizes.append(h)
    return np.vstack(points), np.concatenate(sizes)


def line_size(
    lines: Sequence[np.ndarray], h_min: float, h_max: float, g: float
) -> Callable[[np.ndarray], np.ndarray] | None:
    """Element size near the lines, or None when they need nothing below ``h_max``.

    On a line the size is half the radius of its curve, between ``h_min`` and
    ``h_max``. Away from it the size grows by ``g`` per unit of length.
    """
    from scipy.spatial import cKDTree

    parts = [_curve_sizes(xy, h_min, h_max) for xy in lines]
    q = np.vstack([p for p, _ in parts])
    h = np.concatenate([s for _, s in parts])
    fine = h < h_max
    if not fine.any():
        return None
    q, h = q[fine], h[fine]
    # One tree for each range of sizes, smallest first. The nearest point of a
    # range counts; the result is at most 10 percent above the exact minimum.
    level = np.floor(np.log(h / h_min) / np.log(1.1)).astype(np.int64)
    trees: list[tuple[float, np.ndarray, cKDTree]] = []

    def fh_lines(pts: np.ndarray) -> np.ndarray:
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        out = np.full(len(pts), h_max)
        for low, sizes, tree in trees:
            d, i = tree.query(pts, distance_upper_bound=(h_max - low) / g)
            near = np.isfinite(d)
            out[near] = np.minimum(out[near], sizes[i[near]] + g * d[near])
        return out

    for k in np.unique(level):
        at = np.flatnonzero(level == k)
        at = at[h[at] < fh_lines(q[at])]  # the others are covered by smaller sizes nearby
        if len(at):
            trees.append((float(h[at].min()), h[at], cKDTree(q[at])))

    return fh_lines


def smaller_of(fh: Callable | None, other: Callable, h0: float) -> Callable:
    """The smaller of two size fields; ``fh=None`` means ``h0`` everywhere."""

    def fh_min(pts):
        a = h0 if fh is None else np.asarray(fh(pts), dtype=np.float64).reshape(-1)
        return np.minimum(a, other(pts))

    return fh_min


def _insert(xy: np.ndarray, x: np.ndarray) -> np.ndarray:
    """Add the point ``x``, which lies on the line, as a vertex."""
    if (xy == x).all(axis=1).any():
        return xy
    a, d = xy[:-1], np.diff(xy, axis=0)
    u = np.clip(((x - a) * d).sum(axis=1) / np.maximum((d * d).sum(axis=1), 1e-300), 0.0, 1.0)
    k = int(np.argmin(np.hypot(*(a + u[:, None] * d - x).T)))
    return np.insert(xy, k + 1, x, axis=0)


def _nearest(target: np.ndarray, x: np.ndarray, reach: float) -> np.ndarray | None:
    """Point of a line nearest to ``x`` within ``reach``; one of its vertices if possible."""
    d = np.hypot(*(target - x).T)
    if d.min() <= reach:
        return target[int(np.argmin(d))]
    a, v = target[:-1], np.diff(target, axis=0)
    u = np.clip(((x - a) * v).sum(axis=1) / np.maximum((v * v).sum(axis=1), 1e-300), 0.0, 1.0)
    foot = a + u[:, None] * v
    d = np.hypot(*(foot - x).T)
    return foot[int(np.argmin(d))] if d.min() <= reach else None


def _join_ends(lines: list[np.ndarray], rings: list[np.ndarray], size: Callable) -> list[np.ndarray]:
    """Lengthen each line whose end almost touches the shore or another line.

    A gap below half an element would only leave room for bad triangles.
    """
    import shapely

    lines = list(lines)
    # Lines only grow by less than half an element at their ends, so the search
    # for candidates may use the lines as they came, with twice the reach.
    tree = shapely.STRtree([shapely.linestrings(xy) for xy in (*rings, *lines)])
    for i in range(len(lines)):
        for end in (0, -1):
            x = lines[i][end]
            reach = 0.5 * float(size(x[None, :])[0])
            best, where = None, None
            for j in np.sort(tree.query(shapely.points(x), predicate="dwithin", distance=2.0 * reach)):
                k = int(j) - len(rings)
                if k == i:
                    continue
                y = _nearest(rings[j] if k < 0 else lines[k], x, reach)
                if y is not None and (best is None or np.hypot(*(y - x)) < np.hypot(*(best - x))):
                    best, where = y, k
            if best is None:
                continue
            if where >= 0:
                lines[where] = _insert(lines[where], best)
            if np.any(best != x):
                xy = lines[i]
                # Move a vertex that is too close to the new end instead of adding one.
                far = np.hypot(*(xy - best).T) > reach
                far[-1 if end == 0 else 0] = True
                keep = np.flatnonzero(far)
                xy = xy[keep[0]:] if end == 0 else xy[: keep[-1] + 1]
                lines[i] = np.vstack([best, xy]) if end == 0 else np.vstack([xy, best])
    return lines


def _spread(xy: np.ndarray, size: Callable, closed: bool) -> np.ndarray:
    """Distances along the line, both ends included, for nodes spaced by ``size``."""
    along = _length(xy)
    total = along[-1]
    n = max(64, 4 * len(xy))
    while True:
        s = np.unique(np.r_[np.linspace(0.0, total, n + 1), along])
        h = size(_at(xy, s))
        if total / n <= 0.25 * h.min() or n > 2_000_000:
            break
        n = int(np.ceil(4.0 * total / h.min()))
    # The number of elements up to s; nodes go where it is a whole number.
    count = np.r_[0.0, np.cumsum(np.diff(s) * 0.5 * (1.0 / h[1:] + 1.0 / h[:-1]))]
    m = max(int(round(count[-1])), 3 if closed else 1)
    out = np.interp(np.linspace(0.0, count[-1], m + 1), count, s)
    out[0], out[-1] = 0.0, total
    return out


def _uncross(pieces: list[tuple[np.ndarray, np.ndarray]], rings: list[np.ndarray]) -> list[np.ndarray]:
    """Nodes of the pieces, with more of them where mesh edges would cross.

    ``pieces`` holds lines and the distances of the nodes along them. The lines
    do not cross, but the straight edges between their nodes cut the bends and
    can cross another line or the shore. Halving those edges ends it.
    """
    import shapely

    shore = [np.stack([r[:-1], r[1:]], axis=1) for r in rings]
    at = [s for _, s in pieces]
    for _ in range(12):
        nodes = [_at(xy, s) for (xy, _), s in zip(pieces, at)]
        for (xy, _), p in zip(pieces, nodes):
            p[0], p[-1] = xy[0], xy[-1]
        edges = shapely.linestrings(np.vstack([*(np.stack([p[:-1], p[1:]], axis=1) for p in nodes), *shore]))
        i, j = shapely.STRtree(edges).query(edges, predicate="crosses")
        n_edges = np.array([len(p) - 1 for p in nodes])
        cut = np.zeros(len(edges), dtype=bool)
        cut[i[(i < n_edges.sum()) | (j < n_edges.sum())]] = True
        cut = cut[: n_edges.sum()]
        if not cut.any():
            break
        for k, part in enumerate(np.split(cut, np.cumsum(n_edges)[:-1])):
            half = 0.5 * (at[k][1:] + at[k][:-1])
            at[k] = np.sort(np.r_[at[k], half[part]])
    return nodes


def place_lines(
    lines: Sequence[np.ndarray],
    rings: Sequence[np.ndarray],
    fh: Callable | None,
    h0: float,
    where: str = "triangulate",
    origin: np.ndarray | None = None,
) -> tuple[np.ndarray, list[np.ndarray]]:
    """Put nodes on the lines.

    Parts outside the domain that ``rings`` bound are cut off with a warning.
    Lines that cross get a common node there. Ends and corners become nodes; in
    between, the spacing follows ``fh``.

    Returns the nodes ``(K, 2)`` and, for each piece between two ends or
    junctions, the indices of its nodes in order. Warnings add ``origin`` to
    the coordinates they name.
    """
    import shapely

    from admesh.api import _polygon_from_rings

    def size(pts):
        if fh is None:
            return np.full(len(pts), h0)
        return np.maximum(np.asarray(fh(pts), dtype=np.float64).reshape(-1), 0.1 * h0)

    closed = [np.vstack([r, r[:1]]) if np.any(r[0] != r[-1]) else np.asarray(r) for r in rings]
    water = shapely.make_valid(_polygon_from_rings([np.asarray(r) for r in rings]))
    span = float(np.ptp(closed[0], axis=0).max())

    kept, corners, lost = [], np.empty((0, 2)), 0.0
    for xy in lines:
        xy, sharp = _smooth(xy, float(size(xy).min()))
        corners = np.vstack([corners, sharp])
        line = shapely.linestrings(xy)
        inside = shapely.intersection(line, water)
        lost += float(shapely.length(line) - shapely.length(inside))
        parts = shapely.get_parts(shapely.line_merge(inside)) if inside.geom_type != "LineString" else [inside]
        kept += [
            shapely.get_coordinates(p) for p in parts
            if p.geom_type == "LineString" and shapely.length(p) > 1e-9 * span
        ]
    if lost > 1e-6 * span:
        warnings.warn(
            f"{where}: a length of {lost:.3g} of Domain.constraints lies outside the domain; cut it off.",
            UserWarning, stacklevel=3,
        )
    if not kept:
        return np.empty((0, 2)), []

    kept = _join_ends(kept, closed, size)
    ends = np.vstack([xy[[0, -1]] for xy in kept])
    # The union splits lines where they cross; the merge joins what was split
    # only by a vertex. Junctions and the ends of the lines stay split.
    merged = shapely.get_parts(shapely.line_merge(shapely.union_all([shapely.linestrings(k) for k in kept])))
    pieces = []
    for part in merged:
        xy = shapely.get_coordinates(part)
        stop = _is_one_of(xy[1:-1], np.vstack([ends, corners]))
        cuts = np.r_[0, 1 + np.flatnonzero(stop), len(xy) - 1]
        along = _length(xy)
        is_end = _is_one_of(xy, ends)
        begin, at = 0, []
        for a, b in zip(cuts[:-1], cuts[1:]):
            s = along[a] - along[begin] + _spread(xy[a : b + 1], size, bool(np.array_equal(xy[a], xy[b])))
            at.append(s[1:] if at else s)
            if is_end[b] or b == cuts[-1]:  # corners do not split a line, ends do
                pieces.append((xy[begin : b + 1], np.concatenate(at)))
                begin, at = b, []
    pieces = _uncross(pieces, closed)

    points, index = np.unique(np.vstack(pieces), axis=0, return_inverse=True)
    stops = np.cumsum([len(p) for p in pieces])[:-1]
    chains = [np.asarray(c) for c in np.split(index.ravel(), stops)]

    ends_of = chain_segments(chains)
    edges = shapely.linestrings(points[ends_of])
    i, j = shapely.STRtree(edges).query(shapely.points(points), predicate="dwithin", distance=0.1 * size(points))
    other = (ends_of[j] != i[:, None]).all(axis=1)
    if other.any():
        x, y = points[i[other][0]] + (0.0 if origin is None else origin)
        warnings.warn(
            f"{where}: lines of Domain.constraints come much closer to each other than the element "
            f"size ({len(np.unique(i[other]))} nodes, one near x={x:.6g}, y={y:.6g}); the triangles "
            "between them have a bad shape. Merge or drop such lines, or use smaller elements there.",
            UserWarning, stacklevel=3,
        )
    return points, chains


def chain_segments(chains: Sequence[np.ndarray]) -> np.ndarray:
    """The segments of the chains as ``(S, 2)`` index pairs."""
    if not chains:
        return np.empty((0, 2), dtype=np.int64)
    return np.vstack([np.column_stack([c[:-1], c[1:]]) for c in chains]).astype(np.int64)


def missing_segments(elements: np.ndarray, segments: np.ndarray) -> np.ndarray:
    """The segments that are not edges of the triangles."""
    n = int(max(elements.max(), segments.max())) + 1
    e = np.sort(np.vstack([elements[:, [0, 1]], elements[:, [1, 2]], elements[:, [2, 0]]]), axis=1)
    s = np.sort(segments, axis=1)
    return segments[~np.isin(s[:, 0] * n + s[:, 1], e[:, 0] * n + e[:, 1])]


def force_lines(points: np.ndarray, elements: np.ndarray, chains: Sequence[np.ndarray]) -> np.ndarray:
    """Return ``elements`` with every segment of the chains as an edge."""
    from admesh._cdt import constrained_triangles

    segments = chain_segments(chains)
    if not len(segments) or not len(missing_segments(elements, segments)):
        return elements
    return np.asarray(constrained_triangles(points, elements, segments), dtype=np.int64)


def near_lines(points: np.ndarray, line_points: np.ndarray, chains: Sequence[np.ndarray]) -> np.ndarray:
    """Distance from each point to the nearest line segment."""
    import shapely

    s = chain_segments(chains)
    tree = shapely.STRtree(shapely.linestrings(np.stack([line_points[s[:, 0]], line_points[s[:, 1]]], axis=1)))
    (_, _), d = tree.query_nearest(shapely.points(points), return_distance=True, all_matches=False)
    return d
