"""Skew quality and scaled Jacobian, checked with a second, plain implementation."""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

import admesh
from admesh import quality_measures

ROOT = Path(__file__).parent
CORNER = [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0)]
STRIP = np.array([(0, 0), (1, 0), (0, 1), (1, 1), (0, 2), (1, 2)], dtype=float)
STRIP_TRIANGLES = np.array([(0, 1, 2), (1, 3, 2), (2, 3, 4), (3, 5, 4)])


def by_law_of_cosines(points) -> tuple[float, float]:
    """Both measures of one triangle from its side lengths."""
    a, b, c = (math.dist(points[i], points[j]) for i, j in ((1, 2), (2, 0), (0, 1)))
    angles = [
        math.acos((q * q + r * r - p * p) / (2 * q * r)) for p, q, r in ((a, b, c), (b, c, a), (c, a, b))
    ]
    degrees = [math.degrees(t) for t in angles]
    skew = 1 - max((max(degrees) - 60) / 120, (60 - min(degrees)) / 60)
    return skew, 2 / math.sqrt(3) * min(math.sin(t) for t in angles)


@pytest.mark.parametrize(
    "points, skew, jacobian",
    [
        ([(0, 0), (1, 0), (0.5, math.sqrt(3) / 2)], 1.0, 1.0),
        (CORNER, 0.75, math.sqrt(2 / 3)),
        ([(0, 0), (3, 0), (0, 4)], math.degrees(math.asin(0.6)) / 60, 1.2 / math.sqrt(3)),
        ([(0, 0), (2, 0), (1, 1 / math.sqrt(3))], 0.5, 1 / math.sqrt(3)),
    ],
    ids=["equilateral", "right isosceles", "3-4-5", "120 degrees"],
)
def test_known_triangles(points, skew: float, jacobian: float) -> None:
    got = quality_measures(points, [(0, 1, 2)])
    assert got.skew[0] == pytest.approx(skew, abs=1e-12)
    assert got.scaled_jacobian[0] == pytest.approx(jacobian, abs=1e-12)
    assert not got.broken[0]


def test_random_triangles_agree_with_the_law_of_cosines() -> None:
    points = np.random.default_rng(0).normal(size=(200, 3, 2))
    turn = points[:, 1] - points[:, 0], points[:, 2] - points[:, 0]
    clockwise = turn[0][:, 0] * turn[1][:, 1] < turn[0][:, 1] * turn[1][:, 0]
    points[clockwise] = points[clockwise][:, ::-1]
    got = quality_measures(points.reshape(-1, 2), np.arange(600).reshape(-1, 3))
    want = np.array([by_law_of_cosines(p) for p in points])
    np.testing.assert_allclose(got.skew, want[:, 0], atol=1e-9)
    np.testing.assert_allclose(got.scaled_jacobian, want[:, 1], atol=1e-9)
    assert not got.broken.any()


@pytest.mark.parametrize(
    "scale, shift", [(1e-200, 0.0), (1e200, 0.0), (100.0, 4_000_000.0)], ids=["tiny", "huge", "UTM"]
)
def test_size_and_place_do_not_matter(scale: float, shift: float) -> None:
    want = quality_measures(STRIP, STRIP_TRIANGLES)
    got = quality_measures(STRIP * scale + shift, STRIP_TRIANGLES)
    np.testing.assert_allclose(got.skew, want.skew, atol=1e-9)
    np.testing.assert_allclose(got.scaled_jacobian, want.scaled_jacobian, atol=1e-9)


@pytest.mark.parametrize(
    "third",
    [(2.0, 0.0), (0.0, 0.0), (0.5, 4e-7), (1.0, 9e-7), (math.nan, 1.0), (math.inf, 1.0)],
    ids=["on a line", "same point", "almost on a line", "almost the same point", "NaN", "infinite"],
)
@pytest.mark.filterwarnings("error")
def test_a_broken_triangle_has_zero_in_both(third: tuple[float, float]) -> None:
    got = quality_measures([*CORNER, third], [(0, 1, 2), (0, 1, 3)])
    assert got.broken.tolist() == [False, True]
    assert got.skew.tolist() == [pytest.approx(0.75), 0.0]
    assert got.scaled_jacobian[1] == 0.0


def test_a_flat_triangle_is_not_broken() -> None:
    got = quality_measures([(0, 0), (1, 0), (0.5, 1e-6)], [(0, 1, 2)])
    assert not got.broken[0] and 0 < got.skew[0] < 0.001 and 0 < got.scaled_jacobian[0] < 0.001


def test_a_triangle_that_turns_against_the_others_is_broken() -> None:
    folded = STRIP_TRIANGLES.copy()
    folded[1] = folded[1, ::-1]
    assert quality_measures(STRIP, folded).broken.tolist() == [False, True, False, False]
    # The direction of the mesh itself does not matter, and counterclockwise wins a tie.
    mirrored = quality_measures(STRIP, STRIP_TRIANGLES[:, ::-1])
    assert not mirrored.broken.any()
    np.testing.assert_allclose(mirrored.skew, quality_measures(STRIP, STRIP_TRIANGLES).skew, atol=1e-15)
    assert quality_measures(STRIP, folded[:2]).broken.tolist() == [False, True]


def test_the_printed_numbers_count_broken_triangles() -> None:
    points = [*CORNER, (2.0, 0.0), (10.0, 1.0)]
    got = quality_measures(points, [(0, 1, 2), (0, 1, 3), (0, 3, 4)])
    flat = by_law_of_cosines([(0, 0), (2, 0), (10, 1)])
    assert got.summary()["skew quality"] == pytest.approx(
        {"minimum": 0.0, "median": flat[0], "mean": (0.75 + flat[0]) / 3, "percent below 0.3": 200 / 3}
    )
    assert str(got) == (
        "3 elements, 1 broken\n"
        f"skew quality:    minimum 0.000, median {flat[0]:.3f}, mean {(0.75 + flat[0]) / 3:.3f}, below 0.3: 66.7 %\n"
        f"scaled Jacobian: minimum 0.000, median {flat[1]:.3f}, "
        f"mean {(math.sqrt(2 / 3) + flat[1]) / 3:.3f}, below 0.3: 66.7 %"
    )


@pytest.mark.parametrize("elements", [[], np.empty((0, 3), dtype=int)])
def test_a_mesh_without_triangles_has_no_numbers(elements) -> None:
    got = quality_measures(CORNER, elements)
    assert got.summary() == {"elements": 0, "broken": 0, "skew quality": None, "scaled Jacobian": None}
    assert str(got) == "0 elements, 0 broken\nskew quality:    no elements\nscaled Jacobian: no elements"


@pytest.mark.parametrize(
    "nodes, elements, text",
    [
        ([(0, 0, 0)] * 3, [(0, 1, 2)], "nodes must have shape"),
        (CORNER, [(0, 1, 2, 2)], "elements must have shape"),
        (CORNER, [(0, 1, 1.5)], "integers"),
        (CORNER, [(0, 1, math.nan)], "integers"),
        (CORNER, [(1, 2, 3)], "nodes from 0 to 2"),
        (CORNER, [(-1, 0, 1)], "nodes from 0 to 2"),
    ],
)
def test_wrong_arguments_are_named(nodes, elements, text: str) -> None:
    with pytest.raises(ValueError, match=text):
        quality_measures(nodes, elements)


def test_the_share_counts_values_below_three_tenths() -> None:
    def with_angle(degrees: float) -> list[tuple[float, float]]:
        t = math.radians(degrees)
        return [(0.0, 0.0), (1.0, 0.0), (math.cos(t), math.sin(t))]

    # Skew quality 0.3 is a smallest angle of 18 degrees, scaled Jacobian 0.3 one of 15.06 degrees.
    for degrees, below in ((14.9, (100.0, 100.0)), (15.2, (100.0, 0.0)), (17.9, (100.0, 0.0)), (18.1, (0.0, 0.0))):
        numbers = quality_measures(with_angle(degrees), [(0, 1, 2)]).summary()
        assert tuple(numbers[name]["percent below 0.3"] for name in ("skew quality", "scaled Jacobian")) == below


def test_a_real_mesh() -> None:
    mesh = admesh.read_fort14(ROOT / "fixtures" / "meshes" / "Block_O.14")
    got = quality_measures(mesh.nodes, mesh.elements)
    want = np.array([by_law_of_cosines(mesh.nodes[t]) for t in mesh.elements])
    np.testing.assert_allclose(got.skew, want[:, 0], atol=1e-9)
    np.testing.assert_allclose(got.scaled_jacobian, want[:, 1], atol=1e-9)
    assert (got.summary()["elements"], got.summary()["broken"]) == (5214, 0)


def test_the_measure_of_admesh_is_printed_with_its_name() -> None:
    mesh = admesh.triangulate(admesh.Domain.from_polygon([(0, 0), (1, 0), (1, 1), (0, 1)]), h_max=0.5, quality_gate=None)
    (line,) = [text for text in str(mesh).splitlines() if "quality:" in text]
    assert line.endswith("(2 x inradius / circumradius)")
    _, _, q = admesh.mesh_quality(CORNER, [(0, 1, 2)])
    assert q[0] == pytest.approx(2 * math.sqrt(2) - 2)  # 2 x inradius / circumradius of a right isosceles triangle
