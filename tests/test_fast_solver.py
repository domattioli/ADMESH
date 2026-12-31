"""``triangulate(solver="fast")``: same guarantees as the classic solver, better triangles."""
from __future__ import annotations

import numpy as np
import pytest
from test_structural_fuzz import _random_rings

import admesh
from admesh._accel import relax
from admesh.quality import mesh_quality

pytestmark = pytest.mark.skipif(not relax.AVAILABLE, reason="needs Numba")

_a = np.linspace(0, 2 * np.pi, 60, endpoint=False)
COAST = (1.0 + 0.25 * np.sin(5 * _a))[:, None] * np.column_stack([np.cos(_a), np.sin(_a)])
HOLE = 0.3 * np.column_stack([np.cos(_a[::-4]), np.sin(_a[::-4])])
SQUARE = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
SLANTED = np.array([[0, 0], [3, 0.7], [2.1, 3.3], [1.2, 1.4], [-0.4, 2.9]])


def _spot(p):
    return np.clip(0.03 + 0.2 * np.hypot(p[:, 0] - 0.5, p[:, 1] - 0.3), 0.03, 0.15)


def _run(rings, h, lines=None, **kw):
    kw = {"seed": 0, "quality_gate": None, **kw}
    domain = admesh.Domain.from_polygon(rings, **({"constraints": lines} if lines else {}))
    return admesh.triangulate(domain, h_max=h, solver="fast", **kw)


def _check(m, rings):
    """Valid triangles whose boundary is the outline, with every vertex of it in place."""
    p, t = m.nodes, m.elements
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    area = 0.5 * np.abs((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0])
    assert area.min() > 0
    assert len(np.unique(t)) == len(p)
    edges, count = np.unique(np.sort(t[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1), axis=0, return_counts=True)
    assert count.max() <= 2
    corners = {tuple(x) for x in p}
    assert all(tuple(x) in corners for r in rings for x in np.asarray(r, float))
    # The rim is as long as the outline and encloses the same area: they are the same curve.
    rim = edges[count == 1]
    outline = sum(np.hypot(*(np.roll(r, -1, axis=0) - r).T).sum() for r in rings)
    assert np.hypot(*(p[rim[:, 0]] - p[rim[:, 1]]).T).sum() == pytest.approx(outline, rel=1e-9)

    def size(r):
        x, y = (np.asarray(r, float) - rings[0][0]).T
        return 0.5 * abs(x @ np.roll(y, -1) - y @ np.roll(x, -1))

    assert area.sum() == pytest.approx(size(rings[0]) - sum(map(size, rings[1:])), rel=1e-9)


@pytest.mark.parametrize("rings, h, low", [
    ([SQUARE], 0.1, 0.7), ([SQUARE], 0.02, 0.75), ([SLANTED], 0.11, 0.6), ([COAST], 0.08, 0.6),
    ([COAST, HOLE], 0.06, 0.6), ([100 * COAST + [4e5, 4.1e6], 100 * HOLE + [4e5, 4.1e6]], 6.0, 0.6),
])
def test_valid_and_well_shaped(rings, h, low):
    m = _run(rings, h)
    _check(m, rings)
    assert mesh_quality(m.nodes, m.elements)[0] > low


@pytest.mark.parametrize("seed", range(24))
def test_random_outlines(seed):
    rings, h = _random_rings(seed)
    m = _run(rings, h)
    old = admesh.triangulate(admesh.Domain.from_polygon(rings), h_max=h, seed=0, quality_gate=None)
    _check(m, rings)
    # A sharp corner of the outline limits both alike.
    assert mesh_quality(m.nodes, m.elements)[0] >= mesh_quality(old.nodes, old.elements)[0] - 0.08
    assert 0.7 < len(m.nodes) / len(old.nodes) < 1.2


def test_follows_a_size_field():
    m = _run([COAST], 0.15, size_field=_spot, h_min=0.03)
    _check(m, [COAST])
    e = np.unique(np.sort(m.elements[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1), axis=0)
    a, b = m.nodes[e[:, 0]], m.nodes[e[:, 1]]
    ratio = np.hypot(*(a - b).T) / _spot((a + b) / 2)
    assert 0.85 < np.median(ratio) < 1.15
    assert mesh_quality(m.nodes, m.elements)[0] > 0.6


def test_lines_stay_edges():
    line = np.array([(0.0, 0.31), (0.4, 0.42), (0.9, 0.77)])
    m = _run([SQUARE], 0.05, lines=[line])
    _check(m, [SQUARE])
    edges = {tuple(x) for x in np.sort(m.elements[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2), axis=1).tolist()}
    for chain in m.constraints:
        assert all(tuple(sorted(x)) in edges for x in zip(chain[:-1].tolist(), chain[1:].tolist()))
        ends = m.nodes[[chain[0], chain[-1]]]
        assert min(abs(ends - line[[0, -1]]).max(), abs(ends - line[[-1, 0]]).max()) < 1e-12


def test_fixed_points_stay():
    spot = np.array([[0.37, 0.61], [0.2, 0.2]])
    d = admesh.Domain.from_polygon([SQUARE])
    d = admesh.Domain(sdf=d.sdf, bbox=d.bbox, pts=d.pts, holes=d.holes, pfix=spot)
    m = admesh.triangulate(d, h_max=0.06, solver="fast", seed=0)
    assert all((m.nodes == x).all(axis=1).any() for x in spot)
    _check(m, [SQUARE])


def test_same_call_same_mesh():
    a, b = _run([COAST, HOLE], 0.05), _run([COAST, HOLE], 0.05)
    assert np.array_equal(a.nodes, b.nodes) and np.array_equal(a.elements, b.elements)


def test_max_iter_and_on_iter():
    seen = []
    _run([COAST], 0.15, size_field=_spot, max_iter=3, on_iter=lambda k, p, t: seen.append((k, len(p), t.max())))
    assert [k for k, *_ in seen] == [0, 1, 2] and all(top < n for _, n, top in seen)


def test_classic_runs_where_fast_cannot(monkeypatch):
    d = admesh.Domain.from_polygon([COAST])
    old = admesh.triangulate(d, h_max=0.15, seed=0, solver="classic")
    free = [admesh.triangulate(d, h_max=0.15, seed=0, boundary="free", solver=s).nodes for s in ("classic", "fast")]
    assert np.array_equal(*free)
    monkeypatch.setattr(relax, "delaunay", lambda p: None)
    assert np.array_equal(_run([COAST], 0.15).nodes, old.nodes)
    monkeypatch.setattr(relax, "AVAILABLE", False)
    assert np.array_equal(_run([COAST], 0.15).nodes, old.nodes)


def test_unknown_solver():
    with pytest.raises(ValueError, match="solver must be"):
        admesh.triangulate(admesh.Domain.from_polygon([SQUARE]), h_max=0.2, solver="quick")


def test_blunt_corner_gets_an_edge_into_the_water():
    """A corner of 101 degrees cut off by one triangle would be the worst of the mesh."""
    ring = np.array([(-1, -1), (1, -1), (1, 1), (-1, 1), (-1.4, 0)], dtype=float)
    m = _run([ring], 0.05)
    _check(m, [ring])
    assert mesh_quality(m.nodes, m.elements)[0] > 0.75


def test_default_is_classic_and_the_port_can_be_forced(monkeypatch):
    d = admesh.Domain.from_polygon([COAST])
    call = dict(h_max=0.15, seed=0, quality_gate=None)
    classic = admesh.triangulate(d, solver="classic", **call)
    fast = admesh.triangulate(d, solver="fast", **call)
    assert admesh.triangulate(d, **call).equals(classic)
    assert not np.array_equal(fast.nodes, classic.nodes)
    monkeypatch.setenv("ADMESH_ACCEL", "0")
    assert np.array_equal(admesh.triangulate(d, solver="fast", **call).nodes, classic.nodes)


def test_size_field_and_callback_see_no_points_far_out():
    seen = []

    def size(q):
        seen.append(np.array(q))
        return np.full(len(q), 0.2) + 0.05 * q[:, 0]

    admesh.triangulate(admesh.Domain.from_polygon([SQUARE]), h_max=0.3, size_field=size, seed=0, solver="fast",
                       on_iter=lambda k, p, t: seen.append(np.array(p)))
    lo, hi = np.min(SQUARE, axis=0), np.max(SQUARE, axis=0)
    seen = np.vstack(seen)
    assert (seen > lo - (hi - lo)).all() and (seen < hi + (hi - lo)).all()
