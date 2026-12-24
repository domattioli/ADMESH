"""Valence balancing for triangular meshes via edge flipping.

Improves interior node valence toward the ideal value of 6 (equilateral
triangulation ideal). Boundary nodes are never repositioned; their element
star changes only insofar as interior-edge flips touch adjacent triangles.

Valence cannot be a force in the mesh solver: it is a whole number that does not
change when a node moves a little, and the solver replaces the triangles by a
new Delaunay triangulation again and again, which would undo the flips. So this
runs on the finished mesh. With ``BalanceConfig(relax=True)`` the nodes around a
flipped edge move to good places while the triangles stay as they are.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Sequence

import numpy as np

if TYPE_CHECKING:
    from admesh.api import Mesh


@dataclass
class BalanceConfig:
    """Parameters governing the edge-flip valence balancing algorithm.

    Attributes
    ----------
    ideal_valence
        Number of triangles wanted around each interior node.
    max_iterations
        Largest number of passes over the edges.
    convergence_threshold
        Has no effect. The algorithm stops after a pass without a flip. The
        field is kept so that existing calls still work.
    quality_gate
        A flip is refused if a new triangle has a lower quality. ``None``
        (default) refuses every flip that would lower the smallest quality of
        the mesh (:func:`admesh.mesh_quality`) or add a triangle with a quality
        below 0.3, and no triangle below 0.05 is made in any case. A number is used as it is, for the quality
        ``4 sqrt(3) area / (sum of squared edges)``: 0.05 gives more nodes with
        the ideal valence and some much worse triangles.
    relax
        If true, the interior nodes around a flipped edge move so that the
        triangles there get a better shape, and the flip is judged after that.
        More flips pass the gate. Depths at moved nodes are interpolated
        linearly in the old mesh.
    fixed_nodes
        Ids of further nodes that ``relax`` must not move. Nodes on the rim of
        the mesh and nodes of a boundary segment never move.
    """
    ideal_valence: int = 6
    max_iterations: int = 20
    convergence_threshold: float = 0.01
    quality_gate: float | None = None
    relax: bool = False
    fixed_nodes: "np.ndarray | Sequence[int]" = ()


@dataclass
class ValenceStats:
    """Valence statistics for interior nodes only."""
    min_val: int
    max_val: int
    mean_val: float
    pct_at_ideal: float


@dataclass
class BalanceResult:
    """Output of :func:`balance_valence_triangles`."""
    mesh: "Mesh"
    stats_before: ValenceStats
    stats_after: ValenceStats
    iterations: int
    converged: bool
    edges_flipped: int
    nodes_moved: int = 0


def compute_valence(elements: np.ndarray) -> np.ndarray:
    """Return per-node element-star valence (number of incident triangles).

    Parameters
    ----------
    elements:
        Shape ``(M, 3)``, 0-based node indices.

    Returns
    -------
    valence : ndarray[int32], shape (N,)
        ``valence[i]`` = number of triangles containing node ``i``.
    """
    if elements.size == 0:
        return np.zeros(0, dtype=np.int32)
    n = int(elements.max()) + 1
    val = np.zeros(n, dtype=np.int32)
    np.add.at(val, elements.ravel(), 1)
    return val


def _valence_stats(valence: np.ndarray, ideal: int, interior: np.ndarray) -> ValenceStats:
    v = valence[interior]
    if v.size == 0:
        return ValenceStats(0, 0, 0.0, 0.0)
    return ValenceStats(int(v.min()), int(v.max()), float(v.mean()), float(np.mean(v == ideal)))


def _boundary_mask(mesh: "Mesh") -> np.ndarray:
    """Nodes on the rim of the mesh, and nodes that a boundary segment names.

    A rim node counts even if no segment names it, as in a mesh from a file
    without boundary lines or on the back side of a weir.
    """
    mask = np.zeros(mesh.n_nodes, dtype=bool)
    for seg in mesh.boundaries:
        mask[seg.node_ids] = True
        if seg.back_nodes is not None:
            mask[seg.back_nodes] = True
    edges = np.sort(np.concatenate([mesh.elements[:, k] for k in ([0, 1], [1, 2], [2, 0])]), axis=1)
    unique, count = np.unique(edges, axis=0, return_counts=True)
    mask[unique[count == 1]] = True
    return mask


def _node_valence(mesh: Mesh) -> np.ndarray:
    """Valence of every node of *mesh*, with 0 for unused trailing nodes."""
    valence = compute_valence(mesh.elements)
    return np.pad(valence, (0, mesh.n_nodes - valence.size))


#: Signed quality at or below this counts as flat. Rounding of metre-scale edges
#: at UTM coordinates (up to 1e7) disturbs the quality by about 1e-9.
_FLAT_QUALITY = 1e-8

#: By default no flip adds a triangle below this quality. Without it a single bad
#: triangle anywhere in the mesh would allow equally bad ones everywhere. The value
#: is the smallest quality that :func:`admesh.triangulate` accepts by default.
_POOR_QUALITY = 0.3


def _signed_quality(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray) -> float:
    """Equilateral-triangle quality in [-1, 1], negative for clockwise order.

    Uses coordinate differences only, relative to the edge lengths, so the
    result does not depend on where the mesh lies or on its units.
    """
    ux, uy = float(p1[0] - p0[0]), float(p1[1] - p0[1])
    vx, vy = float(p2[0] - p0[0]), float(p2[1] - p0[1])
    denom = ux ** 2 + uy ** 2 + vx ** 2 + vy ** 2 + (vx - ux) ** 2 + (vy - uy) ** 2
    return 0.0 if denom == 0.0 else 2.0 * 3.0 ** 0.5 * (ux * vy - uy * vx) / denom


def _radius_ratio(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray) -> float:
    """The quality of :func:`admesh.mesh_quality` for one triangle: 2 r / R."""
    a = float(np.hypot(p1[0] - p0[0], p1[1] - p0[1]))
    b = float(np.hypot(p2[0] - p1[0], p2[1] - p1[1]))
    c = float(np.hypot(p0[0] - p2[0], p0[1] - p2[1]))
    product = a * b * c
    return 0.0 if product == 0.0 else max((b + c - a) * (c + a - b) * (a + b - c) / product, 0.0)


def _interpolate_moved(mesh: "Mesh", nodes: np.ndarray, moved: np.ndarray) -> np.ndarray | None:
    """Depths of *mesh* for its nodes at new places, linear in each old triangle."""
    if mesh.bathymetry is None or not moved.size:
        return mesh.bathymetry
    from admesh._depth import mesh_interpolator

    z = np.array(mesh.bathymetry, dtype=np.float64)
    z[moved] = mesh_interpolator(mesh.nodes, mesh.elements, z)(nodes[moved])
    return z


def balance_valence_triangles(
    mesh: "Mesh",
    config: BalanceConfig | None = None,
) -> BalanceResult:
    """Improve interior-node valence via edge flipping.

    Scans interior edges and flips those whose flip reduces the total
    absolute valence deficiency of interior nodes. By default no flip lowers
    the smallest quality of the mesh, and the number of triangles with a quality
    below 0.3 does not grow. Boundary nodes never move, and an edge
    that joins two neighbours of a boundary segment is never flipped.

    An edge is flipped only when its two triangles have the same node order and
    form a strictly convex quadrilateral, and when the new edge does not exist
    yet. The flipped triangles keep the node order of the pair they replace, so
    a counter-clockwise mesh stays counter-clockwise.

    No flip is ever undone. Each one lowers the sum of ``|valence - ideal|``
    over the interior nodes, which is a whole number, so the edge cannot flip
    back and the passes end.

    Parameters
    ----------
    mesh:
        Input triangular mesh.
    config:
        Algorithm parameters; defaults to :class:`BalanceConfig` defaults.

    Returns
    -------
    BalanceResult
        Contains the modified mesh plus before/after statistics.
    """
    from admesh._stages.quality import mesh_quality
    from admesh.api import Mesh

    if config is None:
        config = BalanceConfig()
    ideal = config.ideal_valence
    nodes = np.array(mesh.nodes, dtype=np.float64) if config.relax else mesh.nodes
    elems = mesh.elements.copy()
    bnd = _boundary_mask(mesh)
    interior_idx = np.where(~bnd)[0]
    valence = _node_valence(mesh)
    stats_before = _valence_stats(valence, ideal, interior_idx)
    # Rounding must not refuse a flip that keeps the smallest quality.
    floor = mesh_quality(nodes, elems)[0] * (1.0 - 1e-9) if config.quality_gate is None and len(elems) else 0.0
    gate = 0.05 if config.quality_gate is None else config.quality_gate

    if not len(elems):
        return BalanceResult(mesh, stats_before, stats_before, iterations=0, converged=True, edges_flipped=0)

    named = {
        (min(u, v), max(u, v))
        for seg in mesh.boundaries
        for ids in (seg.node_ids, seg.back_nodes)
        if ids is not None
        for u, v in zip(ids[:-1].tolist(), ids[1:].tolist())
    }
    movable = ~bnd
    fixed = np.asarray(config.fixed_nodes)
    if fixed.dtype == bool and fixed.shape != movable.shape:
        raise ValueError(f"BalanceConfig.fixed_nodes: a mask needs one value per node, got {fixed.shape}")
    movable[fixed if fixed.dtype == bool else fixed.astype(np.int64)] = False
    around: list[set[int]] = []  # triangles at each node
    if config.relax:
        from admesh._accel.patch_relax import relax_patch

        around = [set() for _ in range(mesh.n_nodes)]
        for ei, tri in enumerate(elems.tolist()):
            for n in tri:
                around[n].add(ei)

    def _deficit(n: int, delta: int) -> int:
        return 0 if bnd[n] else abs(int(valence[n]) + delta - ideal)

    def _floors(triangles) -> list[float]:
        """Smallest quality that each of these triangles may get, the worst first."""
        if config.quality_gate is not None:
            return []
        old = sorted(_radius_ratio(*nodes[tri]) for tri in triangles)
        return [max(floor, min(_POOR_QUALITY, q) * (1.0 - 1e-9)) for q in old]

    def _good(triangles, floors: list[float], gate: float = gate) -> bool:
        if any(abs(_signed_quality(*nodes[tri])) < gate for tri in triangles):
            return False
        return not floors or all(
            q >= low for q, low in zip(sorted(_radius_ratio(*nodes[tri]) for tri in triangles), floors)
        )

    def _relaxed(pair: tuple[int, int], quad: tuple[int, ...], floors: list[float]) -> bool:
        """Relax the nodes around two flipped triangles; put them back if that is not good."""
        ring = sorted({int(n) for q in quad for ei in around[q] for n in elems[ei]})
        free = [i for i, n in enumerate(ring) if movable[n]]
        others = sorted({ei for i in free for ei in around[ring[i]]} - set(pair))
        # A triangle that was worse than the gate before may stay as bad as it was.
        limit = min([gate, *(abs(_signed_quality(*nodes[elems[ei]])) for ei in others)])
        floors_others = _floors(elems[others])
        patch = [*pair, *others]
        ids, local = np.unique(elems[patch], return_inverse=True)
        origin = nodes[quad[0]].copy()
        x = nodes[ids] - origin
        tris = local.reshape(-1, 3).astype(np.int64)
        u, v = x[tris[:, 1]] - x[tris[:, 0]], x[tris[:, 2]] - x[tris[:, 0]]
        sign = np.sign(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
        free = np.searchsorted(ids, [ring[i] for i in free])
        before = x.copy()
        relax_patch(x, tris, sign, free)
        moved = free[(x[free] != before[free]).any(axis=1)]
        old = nodes[ids[moved]].copy()
        nodes[ids[moved]] = x[moved] + origin
        if _good(elems[list(pair)], floors) and _good(elems[others], floors_others, limit):
            return True
        nodes[ids[moved]] = old
        return False

    edges_flipped = 0
    converged = False
    it = 0

    for it in range(config.max_iterations):
        e2t: dict[tuple[int, int], list[int]] = {}
        for ei, tri in enumerate(elems):
            for k in range(3):
                u, v = int(tri[k]), int(tri[(k + 1) % 3])
                e2t.setdefault((min(u, v), max(u, v)), []).append(ei)

        flips = 0
        dirty: set[int] = set()
        new_edges: set[tuple[int, int]] = set()

        for (a, b), tris in e2t.items():
            if len(tris) != 2 or tris[0] in dirty or tris[1] in dirty or (a, b) in named:
                continue
            t1, t2 = tris
            others_c = [x for x in elems[t1].tolist() if x != a and x != b]
            others_d = [x for x in elems[t2].tolist() if x != a and x != b]
            if len(others_c) != 1 or len(others_d) != 1:
                continue
            c, d = others_c[0], others_d[0]
            if c == d:
                continue

            before = _deficit(a, 0) + _deficit(b, 0) + _deficit(c, 0) + _deficit(d, 0)
            after  = _deficit(a, -1) + _deficit(b, -1) + _deficit(c, 1) + _deficit(d, 1)
            if after >= before:
                continue

            # e2t is built once per pass: edges made since then are in new_edges.
            cd = (min(c, d), max(c, d))
            if cd in e2t or cd in new_edges:
                continue

            # Name the shared edge so that t1 runs a -> b -> c.
            tri1 = elems[t1].tolist()
            k = tri1.index(c)
            a, b = tri1[k - 2], tri1[k - 1]
            new1, new2 = [a, d, c], [d, b, c]

            # Strictly convex: old and new triangles all turn the same way.
            q_all = [_signed_quality(*nodes[tri]) for tri in (elems[t1], elems[t2], new1, new2)]
            if not (min(q_all) > _FLAT_QUALITY or max(q_all) < -_FLAT_QUALITY):
                continue
            floors = _floors((elems[t1], elems[t2]))
            good = _good((new1, new2), floors)
            if not good and not config.relax:
                continue

            old1, old2 = elems[t1].copy(), elems[t2].copy()
            elems[t1] = new1
            elems[t2] = new2
            if config.relax:
                around[b].remove(t1)
                around[d].add(t1)
                around[a].remove(t2)
                around[c].add(t2)
                if not _relaxed((t1, t2), (a, b, c, d), floors) and not good:
                    elems[t1], elems[t2] = old1, old2
                    around[b].add(t1)
                    around[d].remove(t1)
                    around[a].add(t2)
                    around[c].remove(t2)
                    continue
            valence[a] -= 1
            valence[b] -= 1
            valence[c] += 1
            valence[d] += 1
            dirty.update([t1, t2])
            new_edges.add(cd)
            flips += 1
            edges_flipped += 1

        if flips == 0:
            converged = True
            break

    stats_after = _valence_stats(valence, ideal, interior_idx)
    moved = np.flatnonzero((nodes != mesh.nodes).any(axis=1))

    _, _, q = mesh_quality(nodes, elems)
    new_mesh = Mesh(
        nodes=nodes,
        elements=elems,
        boundaries=mesh.boundaries,
        bathymetry=_interpolate_moved(mesh, nodes, moved),
        quality=q,
        title=mesh.title,
    )
    return BalanceResult(
        mesh=new_mesh,
        stats_before=stats_before,
        stats_after=stats_after,
        iterations=it + 1,
        converged=converged,
        edges_flipped=edges_flipped,
        nodes_moved=len(moved),
    )


def get_valence_report(mesh: "Mesh", config: BalanceConfig | None = None) -> str:
    """Return a human-readable valence statistics report for *mesh*.

    Parameters
    ----------
    mesh : Mesh
        Mesh whose interior-node vertex valences are summarized.
    config : BalanceConfig | None, optional
        Valence-balancing configuration; supplies the ``ideal_valence``
        target. Defaults to ``BalanceConfig()`` when ``None``.

    Returns
    -------
    str
        Multi-line report: interior-node count, min/mean/max valence, and the
        percentage of interior nodes at the ideal valence.
    """
    cfg = config or BalanceConfig()
    bnd = _boundary_mask(mesh)
    val = _node_valence(mesh)
    s = _valence_stats(val, cfg.ideal_valence, np.where(~bnd)[0])
    return (
        f"Valence Report (ideal={cfg.ideal_valence})\n"
        f"  Interior nodes : {int((~bnd).sum())}\n"
        f"  Min/Mean/Max   : {s.min_val}/{s.mean_val:.2f}/{s.max_val}\n"
        f"  At ideal       : {100 * s.pct_at_ideal:.1f}%"
    )
