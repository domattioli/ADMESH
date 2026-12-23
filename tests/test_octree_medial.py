"""Tests for the medial axis on quadtree leaves (``medial_method="octree"``).

Every expected value is analytic: the local feature size of a disk is its
radius everywhere, and the medial axis of a straight channel is its centreline.
"""

from __future__ import annotations

import numpy as np
import pytest

from admesh import Domain, triangulate
from admesh._stages.octree_grid import build_octree
from admesh._stages.octree_medial import (
    medial_distance,
    medial_leaves,
    size_field_octree,
)


def _disk(radius: float) -> Domain:
    return Domain(
        sdf=lambda p: np.hypot(p[:, 0], p[:, 1]) - radius,
        bbox=(-radius, -radius, radius, radius),
    )


def _slanted_channel(slope: float, width: float, scale: float = 1.0) -> Domain:
    """Channel of length 2 through the origin; the size is multiplied by ``scale``."""
    ux, uy = np.array([1.0, slope]) / np.hypot(1.0, slope)

    def sdf(p: np.ndarray) -> np.ndarray:
        x, y = np.asarray(p).T / scale
        along, across = ux * x + uy * y, -uy * x + ux * y
        return scale * np.maximum(np.abs(along) - 1.0, np.abs(across) - 0.5 * width)

    b = 1.1 * scale
    return Domain(sdf=sdf, bbox=(-b, -b, b, b))


def _centers(tree) -> np.ndarray:
    return np.array([leaf.center for leaf in tree.leaves])


@pytest.mark.parametrize("radius, h_max", [(1.0, 0.5), (0.3, 0.2)])
def test_disk_feature_size_is_the_radius(radius, h_max):
    """|D| + MAD equals the radius up to one cell and the graph-path factor."""
    tree = build_octree(_disk(radius), h_min=h_max / 4, h_max=h_max)
    lfs, _ = size_field_octree(tree, R=1.0, hmin=0.0, hmax=np.inf)
    inside = np.array([leaf.D < 0.0 for leaf in tree.leaves])
    cell = max(leaf.size for leaf in tree.leaves)
    assert lfs[inside].min() >= radius - cell
    assert lfs[inside].max() <= np.sqrt(2.0) * radius + cell


@pytest.mark.parametrize("slope", [0.0, 0.25, 0.5, 0.75, 1.0])
def test_channel_axis_has_no_gap(slope):
    width = 0.4
    tree = build_octree(_slanted_channel(slope, width), h_min=0.05, h_max=0.2)
    axis_leaves = _centers(tree)[medial_leaves(tree)]
    t = np.linspace(-1.0 + width, 1.0 - width, 101)
    line = np.outer(t, np.array([1.0, slope]) / np.hypot(1.0, slope))
    gap = np.min(np.linalg.norm(line[:, None] - axis_leaves[None], axis=2), axis=1)
    assert gap.max() <= max(leaf.size for leaf in tree.leaves if leaf.D < 0.0)


def test_right_angle_corner_is_not_medial():
    square = Domain(
        sdf=lambda p: np.maximum(np.abs(p[:, 0]), np.abs(p[:, 1])) - 0.5,
        bbox=(-0.5, -0.5, 0.5, 0.5),
    )
    tree = build_octree(square, h_min=0.025, h_max=0.25)
    mask = medial_leaves(tree)
    assert mask.any()
    assert np.abs(_centers(tree)[mask]).max() <= 0.125, "only the centre is medial"


@pytest.mark.parametrize("scale", [1e-5, 1e-3, 1e3])
def test_medial_leaves_do_not_depend_on_the_length_unit(scale):
    ref = build_octree(_slanted_channel(0.5, 0.2), h_min=0.05, h_max=0.2)
    tree = build_octree(
        _slanted_channel(0.5, 0.2, scale), h_min=0.05 * scale, h_max=0.2 * scale
    )
    expected = medial_leaves(ref)
    assert expected.any()
    assert np.array_equal(medial_leaves(tree), expected)


def test_no_interior_leaf_gives_large_distance():
    """Without a medial axis the size field must saturate at hmax, not vanish."""
    outside = Domain(sdf=lambda p: np.full(len(p), 0.3), bbox=(0.0, 0.0, 1.0, 1.0))
    tree = build_octree(outside, h_min=0.1, h_max=0.25)
    mask = medial_leaves(tree)
    assert not mask.any()
    np.testing.assert_allclose(medial_distance(tree, mask), np.sqrt(2.0))


def test_wide_disk_is_not_refined():
    """The disk is wide everywhere, so the contribution must leave it at h_max."""
    kwargs = {"h_max": 0.25, "h_min": 0.05, "seed": 0, "quality_gate": (0.0, 0.0)}
    plain = triangulate(_disk(1.0), **kwargs)
    medial = triangulate(_disk(1.0), medial_method="octree", **kwargs)
    assert abs(medial.n_nodes - plain.n_nodes) <= 0.1 * plain.n_nodes
