"""``Domain.from_polygon``: the public way from coordinates to a domain."""

from __future__ import annotations

import json

import numpy as np
import pytest

import admesh
from admesh import Domain

OUTLINE = [(0, 0), (4, 0), (4, 2), (0, 2)]
ISLAND = [(1.0, 0.8), (1.5, 0.8), (1.5, 1.2), (1.0, 1.2)]


def test_same_mesh_as_from_a_file(tmp_path) -> None:
    path = tmp_path / "domain.json"
    path.write_text(json.dumps({"rings": [OUTLINE, ISLAND]}))
    mesh = admesh.triangulate(Domain.from_polygon([OUTLINE, ISLAND]), h_max=0.25)
    assert mesh.equals(admesh.triangulate(str(path), h_max=0.25))
    p = mesh.nodes[mesh.elements]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    assert 0.5 * np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum() == pytest.approx(8.0 - 0.2)


@pytest.mark.parametrize("form", ["list", "array", "closed", "clockwise", "one-ring list"])
def test_forms_of_one_ring(form: str) -> None:
    ring = np.array(OUTLINE, dtype=float)
    rings = {
        "list": OUTLINE, "array": ring, "closed": np.vstack([ring, ring[:1]]),
        "clockwise": ring[::-1], "one-ring list": [ring],
    }[form]
    domain = Domain.from_polygon(rings)
    assert domain.bbox == (0.0, 0.0, 4.0, 2.0)
    assert domain.holes == ()
    assert len(domain.pts) == 4
    np.testing.assert_allclose(domain.sdf(np.array([[2.0, 1.0], [5.0, 1.0]])), [-1.0, 1.0])


def test_fixed_points_become_nodes() -> None:
    points = [[0.7, 0.9], [2.2, 1.3]]
    mesh = admesh.triangulate(Domain.from_polygon(OUTLINE, pfix=points), h_max=0.4, quality_gate=None)
    for point in points:
        assert (mesh.nodes == point).all(axis=1).sum() == 1


@pytest.mark.parametrize(
    "rings, message",
    [
        ([], "rings is empty"),
        ([[(0, 0), (1, 0)]], "the outline needs at least 3 different points"),
        ([OUTLINE, [(1, 1), (2, 1), (1, 1)]], "island ring 1 needs at least 3 different points"),
        ([OUTLINE, np.empty((0, 2))], "island ring 1 needs at least 3 different points"),
        ([(0, 0), (1, 0), (np.nan, 1)], "the outline has a coordinate that is not finite"),
        ([np.zeros((4, 3))], r"the outline must have shape \(M, 2\), got \(4, 3\)"),
        ([OUTLINE, [(1, 1), (2,), (1, 2)]], r"island ring 1 must be an \(M, 2\) array of numbers"),
    ],
)
def test_unusable_rings_are_named(rings, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        Domain.from_polygon(rings)


def test_unusable_fixed_points_and_box() -> None:
    with pytest.raises(ValueError, match=r"Domain.from_polygon: pfix must have shape \(K, 2\)"):
        Domain.from_polygon(OUTLINE, pfix=np.zeros((2, 3)))
    with pytest.raises(ValueError, match="xmin"):
        Domain.from_polygon(OUTLINE, bbox=(4, 0, 0, 2))


def test_points_on_one_line_and_no_fixed_points() -> None:
    for line in ([(0, 0), (1, 0), (2, 0)], [(5e5, 4e6), (5e5 + 100, 4e6 + 100), (5e5 + 300, 4e6 + 300)]):
        with pytest.raises(ValueError, match="the outline has all its points on one line"):
            admesh.Domain.from_polygon(line)
    thin = [(5e5, 4e6), (5.1e5, 4e6), (5.1e5, 4e6 + 1), (5e5, 4e6 + 1)]
    assert admesh.Domain.from_polygon(thin, pfix=[]).pfix is None


def test_the_old_helpers_stay_removed() -> None:
    assert not hasattr(admesh, "domain_from_polygon")
    assert not hasattr(admesh, "domain_from_sdf")
