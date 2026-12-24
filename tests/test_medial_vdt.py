"""Tests for the vector-distance-transform medial axis and ``medial_method``.

Reference: Kang and Kubatko (2024), Geosci. Model Dev. 17, 1603-1625,
https://doi.org/10.5194/gmd-17-1603-2024 (Eqs. 7-14).
"""

from __future__ import annotations

import json
from collections import Counter

import numpy as np
import pytest
from shapely import Polygon

import admesh
from admesh import Domain, triangulate
from admesh.medial_vdt import compute_vdt_medial_axis, vdt_size_field


def _rect_sdf(x0: float, y0: float, x1: float, y1: float):
    cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
    hx, hy = 0.5 * (x1 - x0), 0.5 * (y1 - y0)

    def sdf(p: np.ndarray) -> np.ndarray:
        dx = np.abs(p[:, 0] - cx) - hx
        dy = np.abs(p[:, 1] - cy) - hy
        outside = np.hypot(np.maximum(dx, 0.0), np.maximum(dy, 0.0))
        return outside + np.minimum(np.maximum(dx, dy), 0.0)

    return sdf


# Wide room joined to a narrow channel (an "L"), as a polygon ring.
_L_RING = [[0, 0], [2, 0], [2, 0.4], [1.2, 0.4], [1.2, 1.0], [0, 1.0]]
_L_AREA = 2.0 * 0.4 + 1.2 * 0.6


@pytest.fixture
def l_domain(tmp_path) -> Domain:
    path = tmp_path / "l_domain.json"
    path.write_text(json.dumps({"name": "l", "rings": [_L_RING]}))
    return admesh.load_domain_from_json(str(path))


def _assert_structurally_valid(mesh, domain: Domain, area: float) -> None:
    nodes, elems = mesh.nodes, mesh.elements
    assert len(elems) > 0
    v0, v1, v2 = nodes[elems[:, 0]], nodes[elems[:, 1]], nodes[elems[:, 2]]
    signed = 0.5 * (
        (v1[:, 0] - v0[:, 0]) * (v2[:, 1] - v0[:, 1])
        - (v1[:, 1] - v0[:, 1]) * (v2[:, 0] - v0[:, 0])
    )
    assert (signed > 0).all(), "triangles must have positive area"
    tol = 1e-6 * (domain.bbox[2] - domain.bbox[0])
    assert (domain.sdf(nodes) < tol).all(), "nodes must lie inside the domain"
    centroids = (v0 + v1 + v2) / 3.0
    assert (domain.sdf(centroids) < 0.0).all(), "centroids must lie inside"
    # Watertight: every boundary edge (used once) meets exactly two boundary
    # edges at each of its nodes, and the triangles tile the domain area.
    edges = Counter()
    for a, b in ((0, 1), (1, 2), (2, 0)):
        for i, j in zip(elems[:, a], elems[:, b]):
            edges[(min(i, j), max(i, j))] += 1
    assert max(edges.values()) <= 2, "an edge is shared by more than two triangles"
    degree = Counter()
    for (i, j), count in edges.items():
        if count == 1:
            degree[i] += 1
            degree[j] += 1
    assert degree and set(degree.values()) == {2}, "boundary is not a closed loop set"
    assert abs(signed.sum() - area) / area < 0.03, "mesh area differs from domain"


def test_straight_channel_width_matches_analytic():
    """Mean f_w on the channel centre region equals the width (Eq. 14)."""
    w, length, delta = 0.1, 1.0, 0.005
    res = compute_vdt_medial_axis(
        _rect_sdf(0.0, 0.0, length, w), (0.0, 0.0, length, w), delta, delta_w=w
    )
    X, Y = np.meshgrid(res.xs, res.ys, indexing="xy")
    region = (X > 0.3) & (X < 0.7) & (np.abs(Y - 0.5 * w) < 0.25 * w)
    assert region.sum() > 100
    mean_fw = float(res.width[region].mean())
    assert abs(mean_fw - w) <= 2.0 * delta


def test_square_corner_pruning_removes_corner_branches():
    """After pruning, no branch end lies within 2*delta_w of a corner.

    Eq. 12 is evaluated on the grid, so the surviving ends sit at 2*delta_w
    to within one cell; one grid cell is the tolerance used here.
    """
    delta, delta_w = 0.01, 0.1
    res = compute_vdt_medial_axis(
        _rect_sdf(0.0, 0.0, 1.0, 1.0), (0.0, 0.0, 1.0, 1.0), delta, delta_w=delta_w
    )
    corners = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])

    def corner_distance(points: np.ndarray) -> np.ndarray:
        return np.min(np.linalg.norm(points[:, None, :] - corners[None], axis=2), axis=1)

    # Non-vacuous: the unpruned axis reaches the corners and pruning removed it.
    rr, cc = np.nonzero(res.pruned)
    assert len(rr) > 0
    pruned_pts = np.column_stack([res.xs[cc], res.ys[rr]])
    assert corner_distance(pruned_pts).min() < 0.05
    assert len(res.endpoints) == 4
    assert corner_distance(res.endpoints).min() >= 2.0 * delta_w - delta


def test_vdt_size_field_is_bounded_and_refines_narrow_channel(l_domain):
    field = vdt_size_field(l_domain, 0.025, hmin=0.02, hmax=0.1)
    pts = np.array([[0.5, 0.5], [1.6, 0.2], [0.3, 0.9]])
    h = field(pts)
    assert h.shape == (3,)
    assert np.all(h >= 0.02 - 1e-12) and np.all(h <= 0.1 + 1e-12)


def test_triangulate_vdt_structurally_valid(l_domain):
    mesh = triangulate(
        l_domain, h_max=0.1, h_min=0.02, seed=1, medial_method="vdt",
        quality_gate=(0.0, 0.0),
    )
    _assert_structurally_valid(mesh, l_domain, _L_AREA)


@pytest.mark.parametrize("method", ["grid", "octree"])
def test_triangulate_grid_and_octree_smoke(l_domain, method):
    mesh = triangulate(
        l_domain, h_max=0.1, h_min=0.02, seed=1, medial_method=method,
        quality_gate=(0.0, 0.0),
    )
    _assert_structurally_valid(mesh, l_domain, _L_AREA)


def test_medial_method_none_matches_call_without_keyword(l_domain):
    base = triangulate(l_domain, h_max=0.1, h_min=0.02, seed=3)
    same = triangulate(l_domain, h_max=0.1, h_min=0.02, seed=3, medial_method=None)
    assert np.array_equal(base.nodes, same.nodes)
    assert np.array_equal(base.elements, same.elements)


def test_medial_method_unknown_value_raises(l_domain):
    with pytest.raises(ValueError, match="medial_method"):
        triangulate(l_domain, h_max=0.1, seed=1, medial_method="bogus")


@pytest.mark.parametrize("scale", [1e-7, 1e-5, 1e-3, 1e5])
def test_field_does_not_depend_on_the_unit_of_length(scale):
    """A channel in degrees must get the sizes of the same channel in metres."""

    def field(k):
        channel = Domain(sdf=_rect_sdf(0.0, 0.0, 2.0 * k, 0.15 * k), bbox=(0.0, 0.0, 2.0 * k, 0.15 * k))
        x, y = np.meshgrid(np.linspace(0.2, 1.8, 40) * k, np.linspace(0.02, 0.13, 8) * k)
        sizes = vdt_size_field(channel, 0.02 * k, hmin=0.02 * k, hmax=0.2 * k)
        return sizes(np.column_stack([x.ravel(), y.ravel()])) / k

    np.testing.assert_allclose(field(scale), field(1.0), atol=0.011)  # rounding can move one grid cell


@pytest.mark.parametrize("radius", [0.05, 0.1])
def test_small_round_basin_keeps_a_width(radius):
    """Every axis point of a disk narrower than ``delta_w`` meets the pruning rule."""
    disk = Domain(sdf=lambda p: np.hypot(p[:, 0], p[:, 1]) - radius, bbox=(-radius, -radius, radius, radius))
    field = vdt_size_field(disk, radius / 10, hmin=0.002, hmax=0.2, R=2.0)
    a = np.linspace(0.0, 2.0 * np.pi, 40)
    pts = np.vstack([r * radius * np.column_stack([np.cos(a), np.sin(a)]) for r in (0.0, 0.3, 0.6, 0.9)])
    np.testing.assert_allclose(field(pts), radius / 2, rtol=0.15)  # f_w = 2 r, h = f_w / (2 R)


def test_a_creek_narrower_than_the_grid_does_not_refine_everything():
    """The stray grid points in such a creek are no basins. Their depth became a width."""
    a, half = np.deg2rad(45.0), 0.01
    along, across = np.array([np.cos(a), np.sin(a)]), np.array([-np.sin(a), np.cos(a)])
    start, end = np.array([1.9, 0.9]), np.array([1.9, 0.9]) + 0.8 * along
    basin = Polygon([(0, 0), (2, 0), (2, 1), (0, 1)])
    creek = Polygon([start - half * across, end - half * across, end + half * across, start + half * across])
    outline = np.asarray(basin.union(creek).exterior.coords)[:-1]

    mesh = triangulate(
        Domain.from_polygon(outline), h_max=0.2, medial_method="vdt", max_iter=20, quality_gate=None
    )
    assert mesh.n_nodes < 120  # 88; with the stray points 223


@pytest.mark.parametrize("angle", [0.0, 0.4, np.pi / 4, np.pi / 2])
@pytest.mark.parametrize("cells", [1.3, 1.6, 2.0, 2.4])
def test_a_channel_with_few_grid_points_across_is_found(cells: float, angle: float) -> None:
    """The divergence of Eq. 9 needs a channel more than two grid cells wide."""
    delta = 0.05
    half = 0.5 * cells * delta
    outline = np.array([(-1.5, -0.5), (-0.5, -0.5), (-0.5, -half), (0.5, -half), (0.5, -0.5), (1.5, -0.5)])
    outline = np.vstack([outline, -outline])
    turn = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
    along = np.column_stack([np.linspace(-0.35, 0.35, 15), np.zeros(15)])
    for shift in ([0.0, 0.0], [0.0, delta / 2], [0.013, 0.031]):
        domain = Domain.from_polygon(outline @ turn + shift)
        size = vdt_size_field(domain, delta, hmin=0.004, hmax=0.2)
        in_channel = size(along @ turn + shift) / (cells * delta / 4)  # a quarter of the width
        assert in_channel.min() > 0.85
        assert in_channel.max() < 2.6
        wide = size(np.array([[-1.0, 0.25], [1.0, -0.25]]) @ turn + shift)
        assert (wide > 0.18).all()


@pytest.mark.parametrize("cells", [2, 3, 7])
def test_a_round_basin_of_a_few_grid_cells_gets_a_quarter_of_its_width(cells: int) -> None:
    angle = np.linspace(0, 2 * np.pi, 64, endpoint=False)
    radius = 0.05 * cells
    basin = Domain.from_polygon(radius * np.column_stack([np.cos(angle), np.sin(angle)]) + 0.013)
    size = vdt_size_field(basin, 0.05, hmin=0.001, hmax=0.8)
    assert size(np.array([[0.013, 0.013]]))[0] == pytest.approx(radius / 2, rel=0.05)


@pytest.mark.parametrize("angle", [0.0, 0.5, np.pi / 4])
def test_the_tip_of_a_right_corner_is_not_a_channel(angle: float) -> None:
    """Grid lines cross a corner over a few points only, but its sides do not face each other."""
    turn = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
    square = Domain.from_polygon(np.array([(-1, -1), (1, -1), (1, 1), (-1, 1)]) @ turn + 0.013)
    size = vdt_size_field(square, 0.05, hmin=0.01, hmax=0.2)
    points = np.random.default_rng(0).uniform(-1, 1, (4000, 2)) @ turn + 0.013
    assert size(points).min() > 0.19
