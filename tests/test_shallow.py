"""Smaller elements in shallow water: ``triangulate(shallow=(share, depth))``."""
from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

import admesh

BOX = admesh.Domain.from_polygon([(0, 0), (4, 0), (4, 2), (0, 2)])
SLOPE = replace(BOX, bathymetry=lambda q: -100.0 * q[:, 0])  # 0 at the left, 400 at the right


def sizes(mesh):
    """Mean edge length where the water is shallower than 50, and where it is deeper than 250."""
    p = mesh.nodes[mesh.elements]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    edge = np.sqrt(np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]) * 2 / np.sqrt(3))
    x = p[:, :, 0].mean(axis=1)
    return edge[x < 0.5].mean(), edge[x > 2.5].mean()


def test_elements_shrink_towards_the_shore_only():
    call = dict(h_max=0.12, seed=0)
    near, far = sizes(admesh.triangulate(SLOPE, shallow=(0.5, 200.0), **call))
    plain_near, plain_far = sizes(admesh.triangulate(SLOPE, **call))
    # At a depth of 25 on average the share is 0.56.
    assert 0.48 < near / plain_near < 0.68
    assert far == pytest.approx(plain_far, rel=0.08)


@pytest.mark.parametrize("solver", ["fast", "classic"])
def test_works_with_a_size_field_far_from_the_origin(solver):
    shift = np.array([5.0e5, 4.2e6])
    ring = np.array([(0, 0), (4, 0), (4, 2), (0, 2)]) * 1000.0 + shift
    domain = replace(
        admesh.Domain.from_polygon(ring), bathymetry=lambda q: -0.1 * (q[:, 0] - shift[0]),
    )
    call = dict(h_max=200.0, size_field=lambda q: np.full(len(q), 150.0), seed=0, solver=solver)
    more = admesh.triangulate(domain, shallow=(0.5, 200.0), **call)
    assert more.n_nodes > 1.2 * admesh.triangulate(domain, **call).n_nodes
    np.testing.assert_allclose(more.bathymetry, -0.1 * (more.nodes[:, 0] - shift[0]), atol=1e-6)


def test_h_min_holds_and_places_without_a_depth_keep_their_size():
    call = dict(h_max=0.12, seed=0)
    near, _ = sizes(admesh.triangulate(SLOPE, shallow=(0.1, 200.0), h_min=0.08, **call))
    assert near > 0.07
    size = admesh.api._smaller_in_shallow_water(None, 2.0, lambda q: np.array([np.nan, 0.0, -50.0, -900.0, 3.0]),
                                                0.5, 100.0, None)
    assert size(np.zeros((5, 2))).tolist() == [2.0, 1.0, 1.5, 2.0, 1.0]


def test_a_share_of_one_changes_nothing_in_the_sizes():
    call = dict(h_max=0.12, seed=0, size_field=lambda q: 0.08 + 0.01 * q[:, 0])
    a, b = admesh.triangulate(SLOPE, shallow=(1.0, 200.0), **call), admesh.triangulate(SLOPE, **call)
    assert a.n_nodes == b.n_nodes


@pytest.mark.parametrize("bad", [0.5, (0.0, 10), (1.1, 10), (0.5, 0), (0.5, float("nan")), (0.5, 1, 2), "ab"])
def test_wrong_values(bad):
    with pytest.raises(ValueError, match="shallow must be a pair"):
        admesh.triangulate(SLOPE, h_max=0.3, shallow=bad)


def test_needs_depths_and_no_channel_refinement():
    with pytest.raises(ValueError, match="needs a domain with depths"):
        admesh.triangulate(BOX, h_max=0.3, shallow=(0.8, 100))
    with pytest.raises(ValueError, match="channel_refine"):
        admesh.triangulate(SLOPE, h_max=0.3, shallow=(0.8, 100), channel_refine=True)
