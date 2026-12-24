"""Valence balancing for triangular meshes via edge flipping.

Improves interior node valence toward the ideal value of 6 (equilateral
triangulation ideal). Boundary nodes are never repositioned; their element
star changes only insofar as interior-edge flips touch adjacent triangles.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from admesh.api import Mesh


@dataclass
class BalanceConfig:
    """Parameters governing the edge-flip valence balancing algorithm.

    ``convergence_threshold`` has no effect. The algorithm stops after a pass
    without a flip. The field is kept so that existing calls still work.
    """
    ideal_valence: int = 6
    max_iterations: int = 20
    convergence_threshold: float = 0.01
    quality_gate: float = 0.05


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


def _signed_quality(p0: np.ndarray, p1: np.ndarray, p2: np.ndarray) -> float:
    """Equilateral-triangle quality in [-1, 1], negative for clockwise order.

    Uses coordinate differences only, relative to the edge lengths, so the
    result does not depend on where the mesh lies or on its units.
    """
    ux, uy = float(p1[0] - p0[0]), float(p1[1] - p0[1])
    vx, vy = float(p2[0] - p0[0]), float(p2[1] - p0[1])
    denom = ux ** 2 + uy ** 2 + vx ** 2 + vy ** 2 + (vx - ux) ** 2 + (vy - uy) ** 2
    return 0.0 if denom == 0.0 else 2.0 * 3.0 ** 0.5 * (ux * vy - uy * vx) / denom


def balance_valence_triangles(
    mesh: "Mesh",
    config: BalanceConfig | None = None,
) -> BalanceResult:
    """Improve interior-node valence via edge flipping.

    Scans interior edges and flips those whose flip reduces the total
    absolute valence deficiency of interior nodes, subject to a per-flip
    quality gate. Boundary node positions and boundary segment topology
    are never altered.

    An edge is flipped only when its two triangles have the same node order and
    form a strictly convex quadrilateral, and when the new edge does not exist
    yet. The flipped triangles keep the node order of the pair they replace, so
    a counter-clockwise mesh stays counter-clockwise.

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
    if config is None:
        config = BalanceConfig()
    ideal = config.ideal_valence
    nodes = mesh.nodes
    elems = mesh.elements.copy()
    bnd = _boundary_mask(mesh)
    interior_idx = np.where(~bnd)[0]
    valence = _node_valence(mesh)
    stats_before = _valence_stats(valence, ideal, interior_idx)

    def _deficit(n: int, delta: int) -> int:
        return 0 if bnd[n] else abs(int(valence[n]) + delta - ideal)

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
            if len(tris) != 2 or tris[0] in dirty or tris[1] in dirty:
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
            q_old = [_signed_quality(*nodes[elems[t]]) for t in (t1, t2)]
            q_new = [_signed_quality(*nodes[tri]) for tri in (new1, new2)]
            q_all = q_old + q_new
            if not (min(q_all) > _FLAT_QUALITY or max(q_all) < -_FLAT_QUALITY):
                continue
            if min(abs(q) for q in q_new) < config.quality_gate:
                continue

            elems[t1] = new1
            elems[t2] = new2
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

    from admesh.api import Mesh
    from admesh._stages.quality import mesh_quality
    _, _, q = mesh_quality(nodes, elems)
    new_mesh = Mesh(
        nodes=mesh.nodes,
        elements=elems,
        boundaries=mesh.boundaries,
        bathymetry=mesh.bathymetry,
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
