"""``Domain.from_mesh`` on meshes in several parts, and boundary ids after a remesh."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import admesh
from admesh.api import BoundarySegment, BoundaryType, Domain, Mesh

WEIR_MESH = Path(__file__).parent / "fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"


def _grid_mesh(cells: list[tuple[float, float, float]]) -> Mesh:
    """Mesh of square cells ``(x, y, size)``; cells share the corners they have in common."""
    index: dict[tuple[float, float], int] = {}
    elements = []
    for x, y, size in cells:
        corners = [(x, y), (x + size, y), (x + size, y + size), (x, y + size)]
        a, b, c, d = (index.setdefault(p, len(index)) for p in corners)
        elements += [(a, b, c), (a, c, d)]
    return Mesh(
        nodes=np.array(list(index), dtype=np.float64),
        elements=np.array(elements, dtype=np.int64),
        boundaries=(),
        bathymetry=None,
        quality=None,
        title="",
    )


def _centroids(mesh: Mesh) -> np.ndarray:
    return mesh.nodes[mesh.elements].mean(axis=1)


def _area(mesh: Mesh) -> float:
    p = mesh.nodes[mesh.elements]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    return float(0.5 * np.abs(u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]).sum())


def _boundary_edges(mesh: Mesh) -> set[tuple[int, int]]:
    e = mesh.elements
    edges = np.sort(np.vstack([e[:, [0, 1]], e[:, [1, 2]], e[:, [2, 0]]]), axis=1)
    unique, count = np.unique(edges, axis=0, return_counts=True)
    return {(int(a), int(b)) for a, b in unique[count == 1]}


def _reported_edges(mesh: Mesh) -> set[tuple[int, int]]:
    out = set()
    for seg in mesh.boundaries:
        ids = seg.node_ids.tolist()
        out |= {(min(a, b), max(a, b)) for a, b in zip(ids, ids[1:] + ids[:1])}
    return out


RING_OF_CELLS = [(float(x), float(y), 1.0) for x in range(3) for y in range(3) if (x, y) != (1, 1)]


@pytest.mark.parametrize(
    "cells",
    [
        pytest.param([(0.0, 0.0, 1.0), (3.0, 0.0, 1.0)], id="two-squares"),
        pytest.param([(0.0, 0.0, 4.0)] + [(x + 9.0, y, s) for x, y, s in RING_OF_CELLS], id="second-part-has-a-hole"),
        pytest.param([(1.25, 1.25, 0.5), *RING_OF_CELLS], id="part-inside-the-hole-of-another"),
    ],
)
def test_every_part_is_inside_the_domain(cells) -> None:
    mesh = _grid_mesh(cells)

    assert (Domain.from_mesh(mesh).sdf(_centroids(mesh)) < 0).all()


def test_holes_and_gaps_stay_outside() -> None:
    mesh = _grid_mesh([(0.0, 0.0, 4.0)] + [(x + 9.0, y, s) for x, y, s in RING_OF_CELLS])

    in_hole, in_gap = [10.5, 1.5], [6.0, 1.0]

    assert (Domain.from_mesh(mesh).sdf(np.array([in_hole, in_gap])) > 0).all()


def test_weir_mesh_is_fully_inside_its_own_domain() -> None:
    mesh = admesh.read_fort14(WEIR_MESH)

    outside = Domain.from_mesh(mesh).sdf(_centroids(mesh)) >= 0

    assert int(outside.sum()) == 0


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_remesh_keeps_every_part() -> None:
    mesh = _grid_mesh([(0.0, 0.0, 1.0), (3.0, 0.0, 1.0)])

    out = admesh.triangulate(Domain.from_mesh(mesh), h_max=0.25)

    assert _area(out) == pytest.approx(2.0, abs=1e-6)


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_remesh_reports_the_boundary_of_the_new_mesh() -> None:
    # The source has 4 nodes and the remesh more, so every source id is in range
    # but names an unrelated node.
    out = admesh.triangulate(Domain.from_mesh(_grid_mesh([(0.0, 0.0, 1.0)])), h_max=0.2)

    assert _reported_edges(out) == _boundary_edges(out)


@pytest.mark.filterwarnings("ignore::UserWarning")
def test_segments_declared_by_the_caller_are_passed_through() -> None:
    segment = BoundarySegment(np.array([0, 1], dtype=np.int64), BoundaryType.OPEN, True)
    corners = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
    source = Domain.from_mesh(_grid_mesh([(0.0, 0.0, 1.0)]))
    domain = Domain(sdf=source.sdf, bbox=source.bbox, pfix=corners, bc_segments=(segment,))

    out = admesh.triangulate(domain, h_max=0.2)

    assert len(out.boundaries) == 1
    assert out.boundaries[0] is segment
