"""The three medial axis methods of ``triangulate`` against channels of known width.

``medial_method`` picks how the medial axis is found; all three share the grid
spacing ``h_max / 4`` and must ask for a quarter of the width of a channel, at
any angle, place and unit of the coordinates.
"""
from __future__ import annotations

import numpy as np
import pytest

import admesh
from admesh.api import _medial_contribution
from admesh.loaders import _domain_from_polygon

H_MAX = 0.2
METHODS = ["grid", "octree", "vdt"]


@pytest.mark.parametrize(
    "unit, origin", [(1.0, (0.0, 0.0)), (1000.0, (5e5, 4.2e6)), (1e-3, (-77.0, 37.0))],
    ids=["unit", "utm", "small"],
)
@pytest.mark.parametrize("method", METHODS)
def test_channel_size_is_a_quarter_of_the_width(method, unit, origin):
    origin = np.array(origin)
    s = np.linspace(-0.6, 0.6, 25)[:, None]
    for width in (0.15, 0.2, 0.3, 0.4):
        for angle in np.deg2rad([0, 15, 30, 45, 60, 80]):
            along = np.array([np.cos(angle), np.sin(angle)])
            across = np.array([-along[1], along[0]])

            def channel(p, along=along, across=across, width=width):
                q = (np.asarray(p) - origin) / unit
                return unit * np.maximum(np.abs(q @ along) - 1.0, np.abs(q @ across) - width / 2)

            field, smallest = _medial_contribution(
                method, channel, (*(origin - 1.2 * unit), *(origin + 1.2 * unit)),
                h_max=H_MAX * unit, h_min=0.01 * unit,
            )
            size = field(s * along * unit + origin) / unit
            # The grid finds each bank to within one cell.
            assert np.abs(4 * size - width).max() <= 2 * (H_MAX / 4) * (1 + 1e-6), (width, angle)
            assert smallest / unit <= size.min() + 1e-12


@pytest.mark.parametrize("method", METHODS)
def test_mesh_is_refined_in_a_narrow_channel_only(method):
    """Two rooms of 1 x 1 joined by a channel of width 0.15, turned by 25 degrees."""
    ring = np.array([[0, 0], [1, 0], [1, 0.425], [2, 0.425], [2, 0], [3, 0], [3, 1], [2, 1],
                     [2, 0.575], [1, 0.575], [1, 1], [0, 1]])
    a = np.deg2rad(25)
    turn = np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])
    m = admesh.triangulate(
        _domain_from_polygon([ring @ turn.T]), h_max=H_MAX, h_min=0.02, medial_method=method,
        max_iter=60, seed=0, quality_gate=(0.0, 0.0),
    )
    p = m.nodes[m.elements]
    longest = np.linalg.norm(p - np.roll(p, 1, axis=1), axis=2).max(axis=1)
    x, y = (p.mean(axis=1) @ turn).T
    in_channel = (x > 1.2) & (x < 1.8)
    in_a_room = (np.abs(x - 0.5) < 0.2) & (np.abs(y - 0.5) < 0.2)
    # The size is 0.15 / 4 in the channel and h_max in the middle of a room.
    assert np.median(longest[in_channel]) < 0.075
    assert np.median(longest[in_a_room]) > 0.1
