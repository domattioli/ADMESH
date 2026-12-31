"""Tests for triangulate(boundary='fixed', simplify=...)."""
import dataclasses
import warnings

import numpy as np
import pytest
from scipy.spatial import cKDTree

import admesh
from admesh.boundary_relax import _simplify_ring
from admesh.loaders import _domain_from_polygon


def _dense_square(n=200):
    t = np.linspace(0, 1, n, endpoint=False)
    z, o = np.zeros(n), np.ones(n)
    return np.vstack([np.c_[t, z], np.c_[o, t], np.c_[1 - t, o], np.c_[z, 1 - t]])


def _dom(ring):
    return _domain_from_polygon([ring])


def _boundary_nodes(m):
    e = np.sort(np.vstack([m.elements[:, [0, 1]], m.elements[:, [1, 2]],
                           m.elements[:, [2, 0]]]), 1)
    u, c = np.unique(e, axis=0, return_counts=True)
    return np.unique(u[c == 1])


def test_subset_and_spacing():
    rng = np.random.default_rng(0)
    th = np.sort(rng.uniform(0, 2 * np.pi, 400))
    ring = np.c_[np.cos(th), np.sin(th)]
    tol = 0.05
    out = _simplify_ring(ring, tol)
    assert len(out) < len(ring)
    assert cKDTree(ring).query(out)[0].max() == 0.0
    d = np.linalg.norm(np.diff(out, axis=0), axis=1)
    assert d.min() >= tol - 1e-12


def test_collinear_collapses_to_corners():
    out = _simplify_ring(_dense_square(), 1e-3)
    assert len(out) == 4
    assert {tuple(p) for p in out} == {(0, 0), (1, 0), (1, 1), (0, 1)}


def test_fixed_simplify_dense_square():
    ring = _dense_square()
    h = 0.1
    m = admesh.triangulate(_dom(ring), h_max=h, seed=0, boundary="fixed",
                           simplify=0.5 * h, quality_gate=(0, 0))
    b = m.nodes[_boundary_nodes(m)]
    # every boundary node lies on the original square outline
    on = (np.isclose(b[:, 0], 0) | np.isclose(b[:, 0], 1)
          | np.isclose(b[:, 1], 0) | np.isclose(b[:, 1], 1))
    assert on.all()
    assert m.quality.min() > 0.3


def test_warning_dense_vs_coarse():
    few_close = np.array([[0, 0], [0.5, 0], [0.51, 0], [1, 0], [1, 1], [0, 1.0]])
    call = dict(h_max=0.1, seed=0, boundary="fixed", quality_gate=(0, 0), channel_refine=False)
    with pytest.warns(UserWarning, match="Pass simplify="):
        admesh.triangulate(_dom(few_close), **call)
    with pytest.warns(UserWarning, match="more detail than the elements can follow"):
        admesh.triangulate(_dom(_dense_square()), **call)
    coarse = np.array([[0, 0], [1, 0], [1, 1], [0, 1.0]])
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        admesh.triangulate(_dom(coarse), h_max=0.2, seed=0,
                           boundary="fixed", quality_gate=(0, 0))


@pytest.mark.parametrize("bad", [0, -1.0])
def test_nonpositive_raises(bad):
    with pytest.raises(ValueError):
        admesh.triangulate(_dom(_dense_square(10)), h_max=0.2, simplify=bad)


def test_fixed_dense_square_noise_robust():
    """Sub-ulp noise on a dense collinear ring must not create slivers.

    Node count may vary slightly if noise flips a simplify tie; the bound
    below allows a small spread, quality and area are checked per run.
    """
    base = _dense_square()
    counts = []
    for k in range(20):
        ring = base + np.random.default_rng(k).uniform(-1e-15, 1e-15, base.shape)
        m = admesh.triangulate(_dom(ring), h_max=0.1, seed=0, boundary="fixed",
                               simplify=0.05, quality_gate=(0, 0))
        q = m.nodes[m.elements]
        area = 0.5 * np.abs((q[:, 1, 0] - q[:, 0, 0]) * (q[:, 2, 1] - q[:, 0, 1])
                            - (q[:, 2, 0] - q[:, 0, 0]) * (q[:, 1, 1] - q[:, 0, 1]))
        assert area.min() > 1e-10
        b = m.nodes[_boundary_nodes(m)]
        on = (np.isclose(b[:, 0], 0) | np.isclose(b[:, 0], 1)
              | np.isclose(b[:, 1], 0) | np.isclose(b[:, 1], 1))
        assert on.all()
        assert m.quality.min() > 0.3
        counts.append(len(m.nodes))
    assert max(counts) - min(counts) <= 0.05 * min(counts)


def test_fixed_dense_square_noise_robust_channel_refine():
    """Same noise check with channel_refine=True (#240).

    The channel size field must not change with sub-ulp noise on the ring.
    """
    base = _dense_square()
    counts = []
    for k in range(20):
        ring = base + np.random.default_rng(k).uniform(-1e-15, 1e-15, base.shape)
        m = admesh.triangulate(_dom(ring), h_max=0.1, seed=0, boundary="fixed",
                               simplify=0.05, quality_gate=(0, 0),
                               channel_refine=True)
        q = m.nodes[m.elements]
        area = 0.5 * np.abs((q[:, 1, 0] - q[:, 0, 0]) * (q[:, 2, 1] - q[:, 0, 1])
                            - (q[:, 2, 0] - q[:, 0, 0]) * (q[:, 1, 1] - q[:, 0, 1]))
        assert area.min() > 1e-10
        assert m.quality.min() > 0.3
        counts.append(len(m.nodes))
    assert max(counts) - min(counts) <= 0.05 * min(counts)


def test_default_square_equals_channel_refine_false():
    sq = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1.0]])
    a = admesh.triangulate(_dom(sq), h_max=0.2, seed=0, boundary="fixed",
                           quality_gate=(0, 0))
    b = admesh.triangulate(_dom(sq), h_max=0.2, seed=0, boundary="fixed",
                           quality_gate=(0, 0), channel_refine=False)
    assert len(a.nodes) == len(b.nodes)


@pytest.mark.parametrize("offset", [0.0, 4.2e6])
@pytest.mark.parametrize("tol", [0.65, 1.0, 2.0])
def test_simplify_larger_than_an_island(tol, offset):
    """The island loses a corner; the mesh ends at the thinned ring."""
    box = np.array([[0, 0], [4, 0], [4, 3], [0, 3.0]]) + offset
    island = np.array([[1, 1], [1.6, 1], [1.6, 1.7], [1, 1.7]]) + offset
    m = admesh.triangulate(_domain_from_polygon([box, island]), h_max=0.4, seed=0,
                           simplify=tol, quality_gate=(0.2, 0.5))
    kept = _simplify_ring(island, tol)
    assert len(kept) == 3
    q = m.nodes[m.elements] - offset
    area = 0.5 * np.abs((q[:, 1, 0] - q[:, 0, 0]) * (q[:, 2, 1] - q[:, 0, 1])
                        - (q[:, 2, 0] - q[:, 0, 0]) * (q[:, 1, 1] - q[:, 0, 1])).sum()
    assert area == pytest.approx(12.0 - 0.5 * 0.6 * 0.7, rel=1e-6)
    assert len(m.boundaries) == 2


def _boxes(*boxes):
    return [np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], dtype=float) for x0, y0, x1, y1 in boxes]


@pytest.mark.parametrize("offset", [0.0, 4.2e6])
def test_an_island_behind_a_cape_that_is_cut_off_does_not_turn_into_water(offset):
    coast = np.array([[0, 0], [10, 0], [10, 10], [5, 11.5], [0, 10.0]]) + offset
    island = np.array([[4, 10.2], [6, 10.2], [5, 11.0]]) + offset
    lake = np.array([[2, 2], [4, 2], [4, 4], [2, 4.0]]) + offset
    with pytest.warns(UserWarning, match=r"simplify=1.6 cuts away the coast around 1 ring\(s\)"):
        m = admesh.triangulate(_domain_from_polygon([coast, island, lake]), h_max=1.0, seed=0,
                               simplify=1.6, quality_gate=(0, 0))
    assert [int(b.bc_type) for b in m.boundaries] == [0, 1]
    assert (m.nodes[:, 1] - offset).max() <= 10.0


def test_rings_that_keep_their_place_all_stay():
    """A second part, a lake on an island and an island in that lake."""
    from admesh.api import _depth_in_rings, _keep_nested

    rings = _boxes((0, 0, 9, 9), (1, 1, 8, 8), (2, 2, 7, 7), (3, 3, 6, 6), (20, 0, 22, 2))
    assert _depth_in_rings(rings).tolist() == [0, 1, 2, 3, 0]
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert len(_keep_nested(rings, rings, list(range(5)), "x")) == 5
    # Without the outer island its lake must go. The island in that lake then lies in the sea.
    for order in ([0, 2, 3, 4], [0, 4, 3, 2]):
        with pytest.warns(UserWarning, match="around 1 ring"):
            kept = _keep_nested(rings, [rings[k] for k in order], order, "x")
        assert sorted(r[0].tolist() for r in kept) == [[0, 0], [3, 3], [20, 0]]


def test_a_distance_function_made_from_that_of_a_polygon_is_used():
    """``functools.wraps`` copies the attributes of the polygon distance."""
    import functools

    for offset in (0.0, 4.2e6):
        polygon = _dom(np.array([[0, 0], [1, 0], [1, 1], [0, 1.0]]) + offset)

        @functools.wraps(polygon.sdf)
        def smaller(p, sdf=polygon.sdf):
            return sdf(p) + 0.2

        m = admesh.triangulate(admesh.Domain(sdf=smaller, bbox=polygon.bbox), h_max=0.1, seed=0,
                               boundary="free", quality_gate=(0, 0))
        assert np.ptp(m.nodes, axis=0).max() == pytest.approx(0.6, abs=0.02)


def test_too_much_thinning_for_another_distance_function_names_simplify():
    box, island = _boxes((0, 0, 4, 3), (1, 1, 1.6, 1.7))
    polygon = _domain_from_polygon([box, island])
    domain = dataclasses.replace(polygon, sdf=lambda p: polygon.sdf(p))
    with pytest.raises(ValueError, match="or a smaller simplify"):
        admesh.triangulate(domain, h_max=0.4, seed=0, simplify=1.0)
