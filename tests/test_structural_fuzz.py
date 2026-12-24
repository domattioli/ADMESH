"""Structural gate of AGENTS.md on seeded random polygons with holes.

``boundary="fixed"`` must give, for every valid domain: positive-area
triangles inside the domain, a watertight boundary that covers every ring,
every ring vertex as a node, and one boundary segment per ring. Coordinates
far from the origin (projected metres) and tiny units must not change that.
"""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest
import shapely
from shapely.geometry import Polygon

import admesh
from admesh.loaders import _domain_from_polygon


def _star(rng, center, radius, n, jag):
    if rng.random() < 0.5:
        a = np.sort(rng.uniform(0, 2 * np.pi, n))
    else:
        a = np.linspace(0, 2 * np.pi, n, endpoint=False) + rng.uniform(0, 0.3)
    r = radius * (1 - jag * rng.random(n))
    return np.c_[center[0] + r * np.cos(a), center[1] + r * np.sin(a)]


def _random_rings(seed):
    """A valid random polygon of about unit size with 0 to 3 holes, and h_max."""
    rng = np.random.default_rng(seed)
    while True:
        outer = _star(rng, (0, 0), 1.0, int(rng.integers(3, 16)), rng.uniform(0, 0.75))
        shell = Polygon(outer)
        if shell.is_valid and shell.area >= 0.15:
            break
    rings = [outer]
    for _ in range(int(rng.integers(0, 4))):
        center = rng.uniform(-0.7, 0.7, 2)
        hole = _star(rng, center, rng.uniform(0.04, 0.3), int(rng.integers(3, 9)), rng.uniform(0, 0.5))
        h = Polygon(hole)
        if h.is_valid and h.area > 1e-4 and shell.contains(h) and shell.boundary.distance(h) > 1e-3:
            cut = Polygon(outer, [*rings[1:], hole])
            if cut.is_valid and cut.geom_type == "Polygon":
                rings.append(hole)
                shell = cut
    if rng.random() < 0.5:
        rings = [r[::-1] if rng.random() < 0.5 else r for r in rings]
    return rings, float(rng.choice([0.1, 0.2, 0.35]))


def _defects(mesh, rings):
    """Every way ``mesh`` breaks the structural gate for the domain ``rings``."""
    bad = []
    n, t = mesh.nodes, mesh.elements
    domain = Polygon(rings[0], rings[1:])
    size = np.ptp(rings[0], axis=0).max()
    p = n[t]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    area = 0.5 * (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    if not (area > 0).all():
        bad.append(f"{int((area <= 0).sum())} triangles without positive area")
    if abs(area.sum() - domain.area) > 1e-6 * domain.area:
        bad.append(f"area {area.sum():.6g}, domain {domain.area:.6g}")
    if len(np.unique(t)) != len(n):
        bad.append("unused nodes")
    cen = shapely.points(p.mean(axis=1))
    if (shapely.distance(cen, domain) > 1e-9 * size).any():
        bad.append("triangle outside the domain")

    edges, count = np.unique(
        np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1),
        axis=0, return_counts=True,
    )
    boundary = edges[count == 1]
    if (count > 2).any():
        bad.append("edge shared by more than two triangles")
    if (np.bincount(boundary.ravel(), minlength=len(n)) % 2).any() or \
            (np.bincount(boundary.ravel()) > 2).any():
        bad.append("boundary not watertight")
    length = np.linalg.norm(n[boundary[:, 0]] - n[boundary[:, 1]], axis=1).sum()
    if abs(length - domain.length) > 1e-6 * domain.length:
        bad.append(f"boundary length {length:.6g}, rings {domain.length:.6g}")
    nodes = set(map(tuple, n.tolist()))
    lost = [x for x in np.vstack(rings).tolist() if tuple(x) not in nodes]
    if lost:
        bad.append(f"{len(lost)} ring vertices lost")

    if len(mesh.boundaries) != len(rings):
        bad.append(f"{len(mesh.boundaries)} boundary segments, {len(rings)} rings")
    if any(s.node_ids[0] != s.node_ids[-1] for s in mesh.boundaries):
        bad.append("boundary segment does not repeat its first node")
    if [int(s.bc_type) for s in mesh.boundaries] != [0] + [1] * (len(rings) - 1):
        bad.append("coast is not code 0 or an island is not code 1")
    seg = [np.sort(np.c_[s.node_ids[:-1], s.node_ids[1:]], axis=1) for s in mesh.boundaries]
    if not seg or not np.array_equal(np.unique(np.vstack(seg), axis=0), boundary):
        bad.append("boundary segments differ from the boundary edges")
    return bad


def _wrong_rings(ids):
    """Damaged copies of a closed ring of node ids."""
    swapped = ids.copy()
    swapped[[2, 3]] = swapped[[3, 2]]
    return {
        "last edge missing": ids[:-1],
        "one node left out": np.delete(ids, 2),
        "two nodes swapped": swapped,
        "edge from a node to itself": np.insert(ids, 2, ids[2]),
        "foreign node": np.insert(ids, 2, np.setdiff1d(np.arange(ids.max() + 2), ids)[0]),
    }


def test_the_gate_reports_a_wrong_ring():
    rings = [np.array([[0, 0], [4, 0], [4, 4], [0, 4]], float), np.array([[1, 1], [1, 2], [2, 2]], float)]
    m = admesh.triangulate(_domain_from_polygon(rings), h_max=1.0, max_iter=60, seed=0)
    assert _defects(m, rings) == []
    for which, segment in enumerate(m.boundaries):
        for damage, ids in _wrong_rings(segment.node_ids).items():
            wrong = list(m.boundaries)
            wrong[which] = replace(segment, node_ids=ids)
            assert "boundary segments differ from the boundary edges" in _defects(
                replace(m, boundaries=tuple(wrong)), rings
            ), (which, damage)


@pytest.mark.filterwarnings("ignore:.*input boundary has edges down to")
@pytest.mark.parametrize(
    "scale, offset",
    [(1.0, 0.0), (1.0, 1e7), (100.0, 4e6), (1e-7, 0.0)],
    ids=["unit", "unit-far", "100m-utm", "tiny"],
)
def test_random_domains_pass_the_structural_gate(scale, offset):
    failed = {}
    for seed in range(40):
        rings, h = _random_rings(seed)
        rings = [r * scale + offset for r in rings]
        m = admesh.triangulate(
            _domain_from_polygon(rings), h_max=h * scale, max_iter=60, seed=0,
            quality_gate=(0.0, 0.0),
        )
        bad = _defects(m, rings)
        if bad:
            failed[seed] = bad
    assert not failed


UTM = np.array([500_000.0, 9_500_000.0])  # easting and northing, metres


@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_projected_coordinates_mesh_as_well_as_local_ones(boundary):
    """A 30 m domain at a UTM location used to lose nodes and overlap itself."""
    ring = np.array([[0, 0], [30, 0], [30, 12], [12, 12], [12, 30], [0, 30]], dtype=float)
    kw = {"h_max": 0.75, "max_iter": 60, "seed": 0, "boundary": boundary, "quality_gate": (0.0, 0.0)}
    near = admesh.triangulate(_domain_from_polygon([ring]), **kw)
    far = admesh.triangulate(_domain_from_polygon([ring + UTM]), **kw)
    assert abs(len(far.nodes) - len(near.nodes)) <= 0.02 * len(near.nodes)
    assert far.quality.min() > 0.5
    p = far.nodes[far.elements] - UTM
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    area = 0.5 * (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    assert (area > 0).all()
    assert area.sum() == pytest.approx(Polygon(ring).area, rel=1e-3)


def test_callbacks_and_fixed_points_keep_the_callers_coordinates():
    """The local origin used for meshing never shows outside ``triangulate``."""
    ring = np.array([[0, 0], [10, 0], [10, 10], [0, 10]], dtype=float) + UTM
    domain = replace(_domain_from_polygon([ring]), pfix=np.array([[3.3, 4.7]]) + UTM)
    seen = []

    def size(pts):
        seen.append(np.array(pts))
        return np.full(len(pts), 1.0)

    def on_iter(k, p, t):
        seen.append(np.array(p))

    m = admesh.triangulate(domain, h_max=1.0, size_field=size, on_iter=on_iter,
                           max_iter=5, seed=0, quality_gate=(0.0, 0.0))
    seen = np.vstack(seen)
    assert (np.abs(seen - UTM - 5.0) < 20.0).all()
    assert {tuple(x) for x in domain.pfix.tolist()} <= {tuple(x) for x in m.nodes.tolist()}


@pytest.mark.parametrize("point", [[0.5, 0.05], [0.03, 0.0], [0.5, 0.5]],
                         ids=["near-edge", "on-edge-near-vertex", "interior"])
def test_fixed_mode_keeps_every_domain_pfix_point(point):
    """docs/PFIX_CONTRACT.md: every ``Domain.pfix`` point is a mesh node."""
    ring = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
    domain = replace(_domain_from_polygon([ring]), pfix=np.array([point]))
    m = admesh.triangulate(domain, h_max=0.2, seed=0, quality_gate=(0.0, 0.0))
    assert tuple(point) in {tuple(x) for x in m.nodes.tolist()}
