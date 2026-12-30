"""Lines inside the mesh: ``Domain.constraints`` (#186)."""
from __future__ import annotations

import dataclasses

import numpy as np
import pytest

import admesh
from admesh import _lines

BOX = np.array([(0, 0), (10, 0), (10, 6), (0, 6)], dtype=float)
ISLAND = np.array([(6, 2.2), (7, 2.2), (7, 3), (6, 3)])
X = np.linspace(0, 10, 400)
RIVER = np.c_[X, 3.8 + 1.2 * np.sin(1.3 * X)]


def _mesh(lines, rings=(BOX,), h_max=0.5, **kw):
    domain = admesh.Domain.from_polygon(list(rings), constraints=lines)
    return admesh.triangulate(domain, h_max=h_max, seed=0, **kw)


def _areas(mesh):
    p = mesh.nodes[mesh.elements]
    a, b = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    return 0.5 * np.abs(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0])


def _check(mesh, area=60.0):
    """All line segments are edges, and the triangles tile the domain."""
    segments = _lines.chain_segments(mesh.constraints)
    assert len(segments)
    assert not len(_lines.missing_segments(mesh.elements, segments))
    assert _areas(mesh).min() > 0
    assert _areas(mesh).sum() == pytest.approx(area, rel=1e-9)
    edges = np.sort(np.vstack([mesh.elements[:, [0, 1]], mesh.elements[:, [1, 2]], mesh.elements[:, [2, 0]]]), axis=1)
    assert np.unique(edges, axis=0, return_counts=True)[1].max() == 2


def _distance(points, line):
    import shapely

    return shapely.distance(shapely.points(points), shapely.linestrings(line))


def test_a_curved_line_becomes_edges():
    mesh = _mesh([RIVER])
    _check(mesh)
    (chain,) = mesh.constraints
    xy = mesh.nodes[chain]
    assert _distance(xy, RIVER).max() < 0.1 * 0.5 + 1e-9
    steps = np.hypot(*np.diff(xy, axis=0).T)
    assert 0.35 < steps.min() and steps.max() < 0.6
    # Both ends lie on the shore and belong to it.
    assert xy[0, 0] == pytest.approx(0) and xy[-1, 0] == pytest.approx(10)
    shore = np.concatenate([b.node_ids for b in mesh.boundaries])
    assert {int(chain[0]), int(chain[-1])} <= set(shore.tolist())


def test_without_lines_nothing_changes():
    plain = admesh.triangulate(admesh.Domain.from_polygon(BOX), h_max=0.5, seed=0)
    empty = _mesh([])
    assert plain.equals(empty) and empty.constraints == ()


def test_corners_stay_corners():
    levee = np.array([(4, 1), (6, 1), (6, 0.4), (8.5, 0.4)])
    mesh = _mesh([levee])
    _check(mesh)
    xy = mesh.nodes[np.concatenate(mesh.constraints)]
    for corner in levee:
        assert np.hypot(*(xy - corner).T).min() < 1e-9


def test_crossing_lines_share_a_node():
    a, b = np.array([(1, 1), (9, 5)]), np.array([(1, 5), (9, 1)])
    mesh = _mesh([a, b])
    _check(mesh)
    assert len(mesh.constraints) == 4
    ends = [int(e) for c in mesh.constraints for e in (c[0], c[-1])]
    middle = max(set(ends), key=ends.count)
    assert ends.count(middle) == 4
    assert mesh.nodes[middle] == pytest.approx([5, 3])


def test_an_end_close_to_another_line_or_the_shore_joins_it():
    trunk = np.array([(1, 3), (9, 3)])
    branch = np.array([(4, 0.1), (4.2, 2.9)])
    mesh = _mesh([trunk, branch])
    _check(mesh)
    assert len(mesh.constraints) == 3
    xy = mesh.nodes[np.concatenate(mesh.constraints)]
    assert (np.abs(xy[:, 1]) < 1e-9).any()  # reached the shore


def test_the_part_outside_the_domain_is_cut_off():
    line = np.array([(-2, 3), (12, 3)])
    with pytest.warns(UserWarning, match="lies outside the domain"):
        mesh = _mesh([line], rings=(BOX, np.array([(4, 2), (6, 2), (6, 4), (4, 4)])))
    _check(mesh, area=56.0)
    assert len(mesh.constraints) == 2  # the island splits it


def test_edges_do_not_cut_across_a_neighboring_bend():
    a = np.linspace(-np.pi / 2, np.pi / 2, 60)
    outer = np.c_[4 + 1.0 * np.cos(a), 3 + 1.0 * np.sin(a)]
    spike = np.array([(2.0, 3.0), (4.93, 3.0)])  # ends just inside the bend
    mesh = _mesh([outer, spike], h_max=1.3, quality_gate=None)
    _check(mesh)


def test_lines_that_almost_touch_give_a_warning():
    pair = [np.array([(1, 3), (9, 3)]), np.array([(1, 4), (4, 3.02), (6, 3.02), (9, 4)])]
    with pytest.warns(UserWarning, match="much closer to each other"):
        mesh = _mesh(pair, quality_gate=None)
    _check(mesh)


def test_lines_on_top_of_each_other_become_one():
    mesh = _mesh([np.array([(1, 3), (9, 3)]), np.array([(9, 3.02), (1, 3.02)])])
    _check(mesh)
    assert len(mesh.constraints) == 1


def test_a_closed_line():
    a = np.linspace(0, 2 * np.pi, 200)
    ring = np.c_[5 + 1.5 * np.cos(a), 3 + 1.5 * np.sin(a)]
    ring[-1] = ring[0]
    mesh = _mesh([ring])
    _check(mesh)
    (chain,) = mesh.constraints
    assert chain[0] == chain[-1] and len(chain) > 12


def test_h_min_refines_the_bends_only():
    a = np.linspace(0, np.pi, 100)
    hook = np.vstack([[(1, 2.4)], np.c_[6 + 0.6 * np.sin(a), 3 - 0.6 * np.cos(a)], [(1, 3.6)]])
    mesh = _mesh([hook], h_min=0.05)
    _check(mesh)
    xy = mesh.nodes[np.concatenate(mesh.constraints)]
    steps = np.hypot(*np.diff(xy, axis=0).T)
    mid = 0.5 * (xy[1:] + xy[:-1])
    assert np.median(steps[mid[:, 0] > 6.1]) == pytest.approx(0.3, rel=0.25)  # half the radius
    assert steps[mid[:, 0] < 4].max() > 0.42
    assert mesh.n_nodes > _mesh([hook]).n_nodes


def test_raster_steps_do_not_refine():
    cells = np.round(np.c_[X, 1 + 0.4 * X] / 0.05) * 0.05
    stairs = np.vstack([cells[:1], *[[(b[0], a[1]), b] for a, b in zip(cells[:-1], cells[1:]) if (a != b).any()]])
    mesh = _mesh([stairs], h_min=0.4, h_max=0.6)
    _check(mesh)
    assert sum(map(len, mesh.constraints)) < 32


def test_line_size_grows_at_the_given_rate():
    a = np.linspace(0, 2 * np.pi, 400)
    field = _lines.line_size([np.c_[0.4 * np.cos(a), 0.4 * np.sin(a)]], 0.05, 1.0, 0.2)
    at = field(np.array([(0.4, 0.0), (1.4, 0.0), (9.0, 0.0)]))
    assert at == pytest.approx([0.2, 0.4, 1.0], rel=0.12)
    q = np.random.default_rng(0).uniform(-3, 3, (400, 2))
    h, d = field(q), np.hypot(*(q[:, None] - q[None]).transpose(2, 0, 1))
    assert (np.abs(h[:, None] - h[None]) <= 0.2 * d + 0.1 * 1.0).all()
    assert _lines.line_size([np.array([(0, 0), (5, 0)])], 0.05, 1.0, 0.2) is None


@pytest.mark.parametrize("kw", [
    {"balance_valence": True},
    {"channel_refine": True, "h_min": 0.15},
    {"size_field": lambda p: 0.25 + 0.05 * p[:, 0]},
    {"gradation": 0.1, "h_min": 0.15},
    {"background": "octree", "h_min": 0.2},
])
def test_other_options_keep_the_lines(kw):
    _check(_mesh([RIVER], rings=(BOX, ISLAND), quality_gate=(0.2, 0.6), **kw), area=59.2)


def test_projected_coordinates():
    origin = np.array([5e5, 4e6])
    mesh = _mesh([RIVER * 1e3 + origin], rings=(BOX * 1e3 + origin,), h_max=500, h_min=150)
    _check(mesh, area=60e6)
    assert _distance(mesh.nodes[mesh.constraints[0]], RIVER * 1e3 + origin).max() < 0.1 * 500


def test_fixed_points_and_lines_together():
    domain = admesh.Domain.from_polygon(BOX, pfix=[(5.0, 3.0), (2.0, 5.0)], constraints=[[(1, 3), (9, 3)]])
    mesh = admesh.triangulate(domain, h_max=0.5, seed=0, quality_gate=None)
    _check(mesh)
    for p in domain.pfix:
        assert np.hypot(*(mesh.nodes - p).T).min() < 1e-9


@pytest.mark.parametrize("bad, text", [
    ([[(1, 1)]], "at least 2 different points"),
    ([[(1, 1), (1, 1)]], "at least 2 different points"),
    ([[(1, 1), (np.nan, 2)]], "not finite"),
    ([[(1, 1, 1), (2, 2, 2)]], "shape"),
    ([[("a", 1), (2, 2)]], "array of numbers"),
])
def test_bad_lines_are_refused(bad, text):
    with pytest.raises(ValueError, match=text):
        admesh.Domain.from_polygon(BOX, constraints=bad)


def test_one_line_without_a_list():
    domain = admesh.Domain.from_polygon(BOX, constraints=[(1, 1), (9, 5)])
    assert len(domain.constraints) == 1


def test_needs_a_fixed_boundary():
    domain = admesh.Domain.from_polygon(BOX, constraints=[(1, 1), (9, 5)])
    with pytest.raises(ValueError, match="boundary='fixed'"):
        admesh.triangulate(domain, h_max=0.5, boundary="free")
    with pytest.raises(ValueError, match="outline"):
        admesh.triangulate(dataclasses.replace(domain, pts=None, holes=()), h_max=0.5)
