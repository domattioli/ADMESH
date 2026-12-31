"""The own Delaunay triangulation of the distmesh loop (#216)."""

from __future__ import annotations

import numpy as np
import pytest
from scipy.spatial import Delaunay

import admesh
from admesh._accel import delaunay as own
from admesh._accel import distmesh2d as accel
from admesh._stages import distmesh as port
from admesh.loaders import _domain_from_polygon

pytestmark = pytest.mark.skipif(not own.AVAILABLE, reason="needs Numba")

_a = np.linspace(0, 2 * np.pi, 140, endpoint=False)
_r = 1.0 + 0.25 * np.sin(5 * _a)
COAST = _domain_from_polygon([np.column_stack([_r * np.cos(_a), _r * np.sin(_a)])])
GRID = np.stack(np.meshgrid(np.arange(30.0), np.arange(20.0)), -1).reshape(-1, 2)


def _rows(t):
    return set(map(tuple, np.sort(t, axis=1).tolist()))


def _areas(p, t):
    a, b, c = p[t[:, 0]], p[t[:, 1]], p[t[:, 2]]
    return 0.5 * ((b - a)[:, 0] * (c - a)[:, 1] - (b - a)[:, 1] * (c - a)[:, 0])


def _assert_tiles_hull(p, t):
    from scipy.spatial import ConvexHull

    areas = _areas(p, t)
    assert (areas > 0).all()
    assert areas.sum() == pytest.approx(ConvexHull(p).volume, rel=1e-9)


@pytest.mark.parametrize("n", [3, 4, 7, 50, 1000, 20000])
def test_same_triangles_as_scipy_on_random_points(n):
    for seed in range(3 if n > 5000 else 20):
        p = np.random.default_rng(seed).random((n, 2))
        assert _rows(own.delaunay(p)) == _rows(Delaunay(p).simplices)


def test_same_triangles_as_scipy_on_uneven_points():
    rng = np.random.default_rng(0)
    p = np.vstack([rng.normal(0, 1e-3, (2000, 2)), rng.normal(5, 1, (2000, 2)) * [1, 0.01]])
    assert _rows(own.delaunay(p)) == _rows(Delaunay(p).simplices)


@pytest.mark.parametrize("offset", [0.0, 4e6])
def test_grid(offset):
    """Every cell has four points on one circle, every side has points on one line."""
    p = GRID + offset
    t = own.delaunay(p)
    _assert_tiles_hull(GRID, t)
    assert len(t) == 2 * 29 * 19
    assert len(np.unique(t)) == len(p)


def test_insertion_starts_with_points_from_everywhere():
    """Row-by-row insertion took about 15 times longer on a million points in rows."""
    n = 120
    x, y = np.meshgrid(np.arange(n) * 1.0, np.arange(n) * np.sqrt(3) / 2)
    x[1::2] += 0.5
    p = np.column_stack([x.ravel(), y.ravel()])
    order = own._order(p)
    assert np.array_equal(np.sort(order), np.arange(len(p)))
    assert np.array_equal(order, own._order(p))
    t = own.delaunay(p)
    _assert_tiles_hull(p, t)
    # The rounds up to a sixteenth of the points cover all four quarters evenly.
    first = p[order[: len(p) // 16]]
    share = np.histogram2d(*first.T, bins=2, range=[[0, x.max()], [0, y.max()]])[0]
    assert share.min() > 0.8 * len(first) / 4


def test_points_on_a_circle():
    p = np.column_stack([np.cos(_a), np.sin(_a)])
    t = own.delaunay(p)
    _assert_tiles_hull(p, t)
    assert len(t) == len(p) - 2


def test_coincident_points_get_triangles_once():
    p = np.vstack([GRID, GRID[::7]])
    t = own.delaunay(p)
    _assert_tiles_hull(p, t)
    assert len(t) == 2 * 29 * 19
    assert len(np.unique(p[np.unique(t)], axis=0)) == len(np.unique(t)) == len(GRID)


def test_points_that_almost_coincide():
    rng = np.random.default_rng(3)
    p = rng.random((500, 2))
    p = np.vstack([p, p[:40] + rng.normal(0, 1e-9, (40, 2))])
    t = own.delaunay(p)
    assert t is not None
    _assert_tiles_hull(p, t)


@pytest.mark.parametrize(
    "p",
    [
        np.zeros((0, 2)),
        np.array([[0.0, 0.0], [1.0, 0.0]]),
        np.zeros((5, 2)),
        np.column_stack([np.arange(9.0), 2 * np.arange(9.0)]),
        np.vstack([GRID, [[np.nan, 0.0]]]),
    ],
    ids=["empty", "two", "one_place", "one_line", "nan"],
)
def test_returns_none_when_there_is_no_triangulation(p):
    assert own.delaunay(p) is None


def _spy(monkeypatch):
    calls = []
    monkeypatch.setattr(accel, "delaunay", lambda p: (calls.append(len(p)), own.delaunay(p))[1])
    return calls


def test_loop_uses_it_for_large_meshes_only(monkeypatch):
    calls = _spy(monkeypatch)
    admesh.triangulate(COAST, solver="classic", h_max=0.15, max_iter=5, quality_gate=(0, 0))
    assert calls == []
    monkeypatch.setattr(accel, "OWN_DELAUNAY_FROM", 100)
    admesh.triangulate(COAST, solver="classic", h_max=0.15, max_iter=5, quality_gate=(0, 0))
    assert calls and min(calls) >= 100
    calls.clear()
    monkeypatch.setenv("ADMESH_DELAUNAY", "scipy")
    admesh.triangulate(COAST, solver="classic", h_max=0.15, max_iter=5, quality_gate=(0, 0))
    assert calls == []


def test_loop_falls_back_to_scipy(monkeypatch):
    want = admesh.triangulate(COAST, solver="classic", h_max=0.15, quality_gate=(0, 0))
    monkeypatch.setattr(accel, "OWN_DELAUNAY_FROM", 0)
    monkeypatch.setattr(accel, "delaunay", lambda p: None)
    got = admesh.triangulate(COAST, solver="classic", h_max=0.15, quality_gate=(0, 0))
    assert np.array_equal(want.nodes, got.nodes)
    assert np.array_equal(want.elements, got.elements)


@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_large_mesh_is_as_good_as_the_ports(boundary, monkeypatch):
    calls = _spy(monkeypatch)
    meshes = {}
    for name in ("own", "scipy"):
        monkeypatch.setenv("ADMESH_DELAUNAY", name)
        m = admesh.triangulate(
            COAST, solver="classic", h_max=0.036, boundary=boundary, max_iter=150, quality_gate=(0, 0)
        )
        assert (_areas(m.nodes, m.elements) > 0).all()
        meshes[name] = m
    assert calls
    q = {k: port_quality(m) for k, m in meshes.items()}
    assert len(meshes["own"].nodes) == pytest.approx(len(meshes["scipy"].nodes), rel=0.01)
    assert q["own"].mean() == pytest.approx(q["scipy"].mean(), abs=0.01)
    assert q["own"].min() == pytest.approx(q["scipy"].min(), abs=0.05)
    area = {k: _areas(m.nodes, m.elements).sum() for k, m in meshes.items()}
    assert area["own"] == pytest.approx(area["scipy"], rel=1e-3)


def port_quality(m):
    from admesh._stages.quality import mesh_quality

    return mesh_quality(m.nodes, m.elements, element="triangle")[2]


def test_port_never_uses_it(monkeypatch):
    calls = _spy(monkeypatch)
    monkeypatch.setenv("ADMESH_ACCEL", "0")
    monkeypatch.setattr(accel, "OWN_DELAUNAY_FROM", 0)
    admesh.triangulate(COAST, solver="classic", h_max=0.2, max_iter=3, quality_gate=(0, 0))
    assert calls == [] and port._delaunay is not own.delaunay
