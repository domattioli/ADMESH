"""``Domain.from_mesh`` on meshes in several parts, and boundary ids after a remesh."""

from __future__ import annotations

import dataclasses
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest

import admesh
from admesh.api import BoundarySegment, BoundaryType, Domain, Mesh

ADCIRC_EXAMPLES = Path(__file__).parent / "fixtures/fort14/adcirc_examples"
WEIR_MESH = ADCIRC_EXAMPLES / "wetting_and_drying_test.14"
WNAT_MESH = ADCIRC_EXAMPLES / "wnat_test.14"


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
        out |= {(min(a, b), max(a, b)) for a, b in pairwise(ids)}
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


def _turned(mesh: Mesh, which: slice) -> Mesh:
    """Copy of ``mesh`` with the selected elements turning the other way."""
    elements = mesh.elements.copy()
    elements[which] = elements[which][:, ::-1]
    return dataclasses.replace(mesh, elements=elements)


@pytest.mark.parametrize(
    "which", [slice(None), slice(None, None, 3)], ids=["all-clockwise", "mixed-winding"]
)
def test_winding_of_the_source_does_not_matter(which) -> None:
    # A 3 x 3 block with a hole, a part inside that hole, and a part to the right.
    counterclockwise = _grid_mesh([*RING_OF_CELLS, (1.25, 1.25, 0.5), (9.0, 0.0, 1.0)])
    mesh = _turned(counterclockwise, which)
    before = mesh.elements.copy()

    domain = Domain.from_mesh(mesh)

    probe = np.random.default_rng(0).uniform([-1.0, -1.0], [11.0, 4.0], (2000, 2))
    np.testing.assert_array_equal(
        domain.sdf(probe), Domain.from_mesh(counterclockwise).sdf(probe)
    )
    assert (domain.sdf(_centroids(mesh)) < 0).all()
    assert domain.sdf(np.array([[1.1, 1.1]]))[0] > 0  # hole, beside the inner part
    np.testing.assert_array_equal(mesh.elements, before)


@pytest.mark.parametrize("fixture", [WEIR_MESH, WNAT_MESH], ids=["weir-mesh", "wnat"])
def test_published_mesh_with_half_its_elements_turned_round(fixture) -> None:
    mesh = admesh.read_fort14(fixture)
    half = np.random.default_rng(0).random(mesh.n_elements) < 0.5
    elements = np.where(half[:, None], mesh.elements[:, ::-1], mesh.elements)

    turned = Domain.from_mesh(dataclasses.replace(mesh, elements=elements))

    np.testing.assert_array_equal(
        turned.sdf(_centroids(mesh)), Domain.from_mesh(mesh).sdf(_centroids(mesh))
    )


def _folded_mesh() -> Mesh:
    """4 x 4 block whose rim node (2, 0) is pushed up past the node (2, 1)."""
    mesh = _grid_mesh([(float(x), float(y), 1.0) for y in range(4) for x in range(4)])
    nodes = mesh.nodes.copy()
    nodes[(nodes == [2.0, 0.0]).all(axis=1)] = [2.0, 1.3]
    return dataclasses.replace(mesh, nodes=nodes)


def test_element_folded_over_the_rim_does_not_break_the_ring(tmp_path) -> None:
    # Two rim elements have negative area but fit their neighbours. Turning
    # them round would cut the outer ring open.
    mesh = _folded_mesh()
    path = tmp_path / "folded.14"
    admesh.write_fort14(mesh, path)
    inside, outside = [[3.5, 3.5], [0.5, 2.5]], [[2.0, 0.2], [5.0, 1.0]]

    for domain in (Domain.from_mesh(mesh), admesh.load_domain_from_fort14(path)):
        assert (domain.sdf(np.array(inside)) < 0).all()
        assert (domain.sdf(np.array(outside)) > 0).all()


def test_two_parts_that_touch_at_one_node_are_both_inside() -> None:
    mesh = _grid_mesh([(0.0, 0.0, 1.0), (1.0, 1.0, 1.0)])
    # The walk starts at the lowest node id, so the shared node is reached
    # mid-ring in one numbering and is the start of both rings in the other.
    for order in (np.arange(7), np.array([2, 1, 0, 3, 4, 5, 6])):
        renumbered = dataclasses.replace(
            mesh, nodes=mesh.nodes[order], elements=np.argsort(order)[mesh.elements]
        )
        sdf = Domain.from_mesh(renumbered).sdf

        assert (sdf(_centroids(renumbered)) < 0).all()
        assert (sdf(np.array([[1.5, 0.5], [0.5, 1.5]])) > 0).all()


@pytest.mark.parametrize(
    ("n_chain", "others"),
    [(5, []), (10, [(20.0, 0.0, 1.0)])],
    ids=["chain", "chain-beside-another-part"],
)
def test_ring_that_passes_many_pinch_nodes_is_not_lost(n_chain, others) -> None:
    # Each square touches the next at one corner, so one ring runs through the
    # whole chain and has more edges than the mesh has boundary nodes.
    mesh = _grid_mesh([(float(k), float(k), 1.0) for k in range(n_chain)] + others)

    domain = Domain.from_mesh(mesh)

    assert (domain.sdf(_centroids(mesh)) < 0).all()
    assert sum(seg.node_ids.size for seg in domain.bc_segments) == len(_boundary_edges(mesh))


def test_hole_that_touches_the_outer_ring_at_one_node_stays_a_hole() -> None:
    # Unit cells of a 3 x 3 block, without the centre cell, whose corner node
    # (1, 1) is moved onto the outer ring at (0, 1).
    block = _grid_mesh([*RING_OF_CELLS, (9.0, 0.0, 1.0)])
    corner, wall = (
        int(np.flatnonzero((block.nodes == p).all(axis=1))[0]) for p in ([1.0, 1.0], [0.0, 1.0])
    )
    elements = np.where(block.elements == corner, wall, block.elements)
    collapsed = (np.diff(np.sort(elements, axis=1), axis=1) == 0).any(axis=1)
    mesh = dataclasses.replace(block, elements=elements[~collapsed])

    domain = Domain.from_mesh(mesh)

    assert (domain.sdf(_centroids(mesh)) < 0).all()
    assert (domain.sdf(np.array([[1.5, 1.5], [6.0, 0.5]])) > 0).all()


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
    domain = dataclasses.replace(source, pfix=corners, bc_segments=(segment,))

    out = admesh.triangulate(domain, h_max=0.2)

    assert len(out.boundaries) == 1
    assert out.boundaries[0] is segment
