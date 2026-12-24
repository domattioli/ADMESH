"""The domain bbox must cover every ring, not only the first one."""

from __future__ import annotations

import json

import numpy as np
import pytest

import admesh
from admesh import load_domain_from_fort14, load_domain_from_json


def _json_domain(tmp_path, rings, **extra):
    path = tmp_path / "domain.json"
    path.write_text(json.dumps({"rings": rings, **extra}))
    return load_domain_from_json(path)


_LEFT = [[0, 0], [1, 0], [1, 1], [0, 1]]
_RIGHT = [[2, 0], [3, 0], [3, 1], [2, 1]]
_ISLAND = [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]]


@pytest.mark.parametrize("rings", [[_LEFT, _RIGHT], [_ISLAND, _RIGHT, _LEFT]])
def test_bbox_covers_every_ring(tmp_path, rings):
    domain = _json_domain(tmp_path, rings)
    pts = np.vstack(rings)
    assert domain.bbox == (*pts.min(axis=0), *pts.max(axis=0))


def test_fort14_domain_bbox_covers_a_mesh_in_several_parts():
    """Weirs cut this mesh into four parts; 602 nodes were outside the bbox."""
    path = "tests/fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"
    nodes = admesh.read_fort14(path).nodes
    domain = load_domain_from_fort14(path)
    assert domain.bbox == (*nodes.min(axis=0), *nodes.max(axis=0))


@pytest.mark.parametrize(
    ("rings", "area"), [([_LEFT, _RIGHT], 2.0), ([_ISLAND, _LEFT], 0.96)]
)
def test_free_mesh_fills_every_part_of_the_domain(tmp_path, rings, area):
    domain = _json_domain(tmp_path, rings)
    mesh = admesh.triangulate(
        domain, h_max=0.2, boundary="free", quality_gate=(0.0, 0.0), seed=0
    )
    a, b, c = (mesh.nodes[mesh.elements[:, k]] for k in range(3))
    u, v = b - a, c - a
    got = 0.5 * np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum()
    assert got == pytest.approx(area, rel=0.05)
