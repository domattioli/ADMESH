"""``triangulate(gradation=...)`` limits how fast element sizes grow."""

from __future__ import annotations

import numpy as np
import pytest

import admesh
from admesh import Domain

BOX = Domain.from_polygon([(0, 0), (2, 0), (2, 1), (0, 1)])
DUMBBELL = Domain.from_polygon([
    (0, 0), (1, 0), (1, 0.45), (1.6, 0.45), (1.6, 0), (2.6, 0),
    (2.6, 1), (1.6, 1), (1.6, 0.55), (1, 0.55), (1, 1), (0, 1),
])


def step(p: np.ndarray) -> np.ndarray:
    """Fine left of x = 0.5, coarse right of it."""
    return np.where(p[:, 0] < 0.5, 0.04, 0.2)


def mean_edge(mesh, x0: float, x1: float) -> float:
    p = mesh.nodes[mesh.elements]
    x = p.mean(axis=1)[:, 0]
    length = np.linalg.norm(p - np.roll(p, 1, axis=1), axis=2).mean(axis=1)
    return float(length[(x >= x0) & (x < x1)].mean())


@pytest.mark.parametrize("how", [{}, {"boundary": "free"}, {"background": "octree"}])
@pytest.mark.parametrize("g", [0.05, 0.1])
def test_sizes_grow_as_asked(g: float, how: dict) -> None:
    mesh = admesh.triangulate(BOX, h_max=0.2, size_field=step, gradation=g, quality_gate=None, **how)
    assert mean_edge(mesh, 0.0, 0.4) == pytest.approx(0.04, rel=0.05)
    for x in (0.8, 1.2, 1.6):
        assert mean_edge(mesh, x, x + 0.1) == pytest.approx(min(0.04 + g * (x - 0.45), 0.2), rel=0.12)


def test_a_limited_step_has_better_triangles() -> None:
    call = dict(h_max=0.2, size_field=step, quality_gate=None, solver="classic")  # fast repairs them
    assert admesh.triangulate(BOX, **call).quality.min() < 0.3
    assert admesh.triangulate(BOX, gradation=0.2, **call).quality.min() > 0.6


def test_user_contributions_and_medial_sizes_are_limited() -> None:
    a = admesh.triangulate(BOX, h_max=0.2, size_field=step, gradation=0.1, quality_gate=None)
    b = admesh.triangulate(BOX, h_max=0.2, user_contribs=(step,), gradation=0.1, quality_gate=None)
    assert abs(a.n_nodes - b.n_nodes) <= 0.02 * a.n_nodes

    call = dict(h_max=0.2, medial_method="vdt", quality_gate=None)
    assert admesh.triangulate(DUMBBELL, gradation=0.02, **call).n_nodes > admesh.triangulate(DUMBBELL, **call).n_nodes


@pytest.mark.parametrize(
    "how", [{"channel_refine": True}, {"channel_refine": True, "boundary": "free"}, {"background": "octree"}]
)
def test_replaces_the_built_in_limit(how: dict) -> None:
    call = dict(h_max=0.2, quality_gate=None, solver="classic", **({"size_field": step} if "background" in how else {}), **how)
    default = admesh.triangulate(DUMBBELL, **call)
    assert default.equals(admesh.triangulate(DUMBBELL, gradation=0.2, **call))
    assert admesh.triangulate(DUMBBELL, gradation=0.08, **call).n_nodes > 1.2 * default.n_nodes
    assert admesh.triangulate(DUMBBELL, gradation=0.6, **call).n_nodes < default.n_nodes


def test_no_effect_on_a_uniform_size() -> None:
    assert admesh.triangulate(BOX, h_max=0.2, gradation=0.01).equals(admesh.triangulate(BOX, h_max=0.2))
