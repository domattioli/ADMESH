"""ADCIRC boundary codes of generated meshes: coast 0, islands 1, rings closed.

ADCIRC closes only island codes (1, 11, 21) itself, so a coast with code 0 must
repeat its first node. See ``docs/research/fort14-boundary-codes.md``.
"""

from __future__ import annotations

import dataclasses
import io
import json
import re
from itertools import pairwise
from pathlib import Path

import numpy as np
import pytest
from test_from_mesh_multipart import RING_OF_CELLS, _boundary_edges, _grid_mesh

import admesh
from admesh import BoundarySegment, BoundaryType, Domain, Mesh, api
from admesh import _registry_client as registry_client
from admesh.loaders import _domain_from_polygon
from admesh.registry import load_domain_from_registry
from admesh.valence import balance_valence_triangles

SQUARE = np.array([[0, 0], [10, 0], [10, 10], [0, 10]], dtype=float)
ISLAND = np.array([[4, 4], [4, 6], [6, 6], [6, 4]], dtype=float)
UTM = np.array([500_000.0, 9_500_000.0])

pytestmark = pytest.mark.filterwarnings("ignore:triangulate")


def _bay(offset=0.0, **options) -> Mesh:
    domain = _domain_from_polygon([SQUARE + offset, ISLAND + offset])
    return admesh.triangulate(domain, h_max=1.0, max_iter=60, seed=0, quality_gate=(0.0, 0.0), **options)


def _signed_area(points: np.ndarray) -> float:
    x, y = (points - points[0]).T
    return float(x @ np.roll(y, -1) - y @ np.roll(x, -1)) / 2


def _codes(mesh: Mesh) -> list[int]:
    """Codes of the segments, after checking that they are closed and cover the boundary once."""
    steps = []
    for seg in mesh.boundaries:
        ids = seg.node_ids.tolist()
        assert not seg.is_open
        assert ids[0] == ids[-1], "ring is not closed"
        steps += [(min(a, b), max(a, b)) for a, b in pairwise(ids)]
    assert sorted(steps) == sorted(_boundary_edges(mesh))
    return [int(seg.bc_type) for seg in mesh.boundaries]


def _labelled(mesh: Mesh) -> Mesh:
    rings = api._derive_boundary_segments(mesh.elements, mesh.nodes)
    return dataclasses.replace(mesh, boundaries=api._coast_and_islands(rings, mesh.nodes))


def _in_node_order(mesh: Mesh, order: np.ndarray) -> Mesh:
    return dataclasses.replace(
        mesh, nodes=mesh.nodes[order], elements=np.argsort(order)[mesh.elements]
    )


def _moved(cells, dx: float):
    return [(x + dx, y, size) for x, y, size in cells]


# --- Which ring gets which code ----------------------------------------------


@pytest.mark.parametrize(
    ("cells", "areas_by_code"),
    [
        pytest.param([(0.0, 0.0, 1.0)], {0: 1.0, 1: 0.0}, id="one-part"),
        # The larger part has no island, so "the first ring is the coast" fails.
        pytest.param(
            [(0.0, 0.0, 4.0), *_moved(RING_OF_CELLS, 9.0)], {0: 25.0, 1: -1.0},
            id="two-parts-and-an-island",
        ),
        pytest.param(
            [*RING_OF_CELLS, (1.25, 1.25, 0.5)], {0: 9.25, 1: -1.0},
            id="part-inside-the-hole-of-another",
        ),
        # The squares of the chain touch at single nodes. Depending on where the
        # walk starts they share one ring or have several; every one is a coast.
        pytest.param(
            [*((float(k), float(k), 1.0) for k in range(5)), *_moved(RING_OF_CELLS, 9.0)],
            {0: 14.0, 1: -1.0}, id="island-and-a-chain-of-parts",
        ),
        pytest.param(
            [(1.0, 0.0, 1.0), (0.0, 1.0, 1.0), (2.0, 1.0, 1.0), (1.0, 2.0, 1.0)],
            {0: 5.0, 1: -1.0}, id="chain-that-closes-around-an-island",
        ),
    ],
)
def test_a_counterclockwise_ring_is_coast_and_a_clockwise_ring_is_island(cells, areas_by_code) -> None:
    rng = np.random.default_rng(0)
    source = _grid_mesh(cells)
    for _ in range(20):
        mesh = _labelled(_in_node_order(source, rng.permutation(source.n_nodes)))
        codes = _codes(mesh)
        areas = [_signed_area(mesh.nodes[seg.node_ids[:-1]]) for seg in mesh.boundaries]
        assert {c: sum(a for a, k in zip(areas, codes) if k == c) for c in (0, 1)} == areas_by_code


def test_a_ring_that_touches_itself_gets_one_code_from_its_whole_area() -> None:
    """A part of area 1/4 in a hole of area 1 touches the rim at one corner of the hole."""
    source = _grid_mesh([*RING_OF_CELLS, (1.0, 1.0, 0.5)])
    pinch = int(np.flatnonzero((source.nodes == [1.0, 1.0]).all(axis=1))[0])
    others = np.delete(np.arange(source.n_nodes), pinch)

    def rings(order) -> list[tuple[int, float]]:
        mesh = _labelled(_in_node_order(source, order))
        areas = [_signed_area(mesh.nodes[seg.node_ids[:-1]]) for seg in mesh.boundaries]
        return list(zip(_codes(mesh), areas))

    # One ring, an island as a whole, whether the walk passes the shared node on
    # its way or starts there.
    assert rings(np.append(others, pinch)) == [(0, 9.0), (1, -0.75)]
    assert rings(np.insert(others, 0, pinch)) == [(0, 9.0), (1, -0.75)]


@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("offset", [0.0, UTM], ids=["local", "utm"])
def test_triangulate_labels_coast_and_island(boundary, offset) -> None:
    assert _codes(_bay(offset, boundary=boundary)) == [0, 1]


def test_triangulate_labels_every_part() -> None:
    parts = _grid_mesh([(0.0, 0.0, 4.0), *_moved(RING_OF_CELLS, 9.0), (10.25, 1.25, 0.5)])

    mesh = admesh.triangulate(
        Domain.from_mesh(parts), h_max=0.25, max_iter=60, seed=0, quality_gate=(0.0, 0.0)
    )

    assert _codes(mesh) == [0, 0, 1, 0]


@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("offset", [0.0, UTM], ids=["local", "utm"])
def test_the_ring_walk_gets_counterclockwise_elements(monkeypatch, boundary, offset) -> None:
    """The code comes from the direction of the ring, and that from the elements."""
    walk, seen = api._derive_boundary_segments, []

    def spy(elements, nodes, **kwargs):
        seen.append([_signed_area(nodes[tri]) for tri in elements])
        return walk(elements, nodes, **kwargs)

    monkeypatch.setattr(api, "_derive_boundary_segments", spy)
    # The outline of the domain runs the other way here; the elements must not follow it.
    domain = _domain_from_polygon([SQUARE[::-1] + offset, ISLAND[::-1] + offset])
    admesh.triangulate(
        domain, h_max=1.0, h_min=0.3, max_iter=60, seed=0, boundary=boundary, quality_gate=(0.0, 0.0)
    )

    assert len(seen) == 1
    assert min(seen[0]) > 0.0


@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_labelling_leaves_nodes_and_triangles_alone(monkeypatch, boundary) -> None:
    labelled = _bay(boundary=boundary)
    monkeypatch.setattr(api, "_coast_and_islands", lambda rings, nodes: rings)
    plain = _bay(boundary=boundary)

    np.testing.assert_array_equal(labelled.nodes, plain.nodes)
    np.testing.assert_array_equal(labelled.elements, plain.elements)
    np.testing.assert_array_equal(labelled.quality, plain.quality)
    for ring, open_ring in zip(labelled.boundaries, plain.boundaries, strict=True):
        np.testing.assert_array_equal(ring.node_ids[:-1], open_ring.node_ids)


def test_printed_mesh_tells_the_coast_from_open_ocean() -> None:
    mesh = _bay()
    coast, island = mesh.boundaries
    ocean = BoundarySegment(coast.node_ids[:3], BoundaryType.OPEN, True)

    lines = str(dataclasses.replace(mesh, boundaries=(ocean, coast, island))).splitlines()

    words = [line.split() for line in lines if line.startswith("    [")]
    assert [w[:3] for w in words] == [
        ["[0]", "OPEN", "code=0"], ["[1]", "LAND", "code=0"], ["[2]", "ISLAND", "code=1"],
    ]


# --- Every way to a fort.14 file ----------------------------------------------


def _from_fort14(tmp_path, monkeypatch) -> Mesh:
    path = tmp_path / "source.14"
    _bay().to_fort14(path)
    return admesh.triangulate(path, h_max=0.7, max_iter=60, seed=0, quality_gate=(0.0, 0.0))


def _from_mesh(tmp_path, monkeypatch) -> Mesh:
    return admesh.triangulate(Domain.from_mesh(_bay()), h_max=0.7, max_iter=60, seed=0, quality_gate=(0.0, 0.0))


def _from_registry(tmp_path, monkeypatch) -> Mesh:
    text = io.StringIO()
    _bay().to_fort14(text)
    answer = (text.getvalue().encode(), {"sha256": "b" * 64})
    monkeypatch.setattr(registry_client, "fetch_mesh", lambda name: answer)
    return admesh.triangulate(load_domain_from_registry("bay"), h_max=0.7, max_iter=60, seed=0, quality_gate=(0.0, 0.0))


def _from_gmsh(tmp_path, monkeypatch) -> Mesh:
    path = tmp_path / "bay.msh"
    _bay().to_msh(path)
    return admesh.read_msh(path)


def _with_unusable_declared_ids(tmp_path, monkeypatch) -> Mesh:
    declared = BoundarySegment(np.array([0, 10**6], dtype=np.int64), BoundaryType.OPEN, True)
    domain = _domain_from_polygon([SQUARE, ISLAND])
    domain = dataclasses.replace(domain, bc_segments=(declared,))
    return admesh.triangulate(domain, h_max=1.0, max_iter=60, seed=0, quality_gate=(0.0, 0.0))


def _from_mesh_free(tmp_path, monkeypatch) -> Mesh:
    return admesh.triangulate(
        Domain.from_mesh(_bay()), h_max=0.7, max_iter=60, seed=0, boundary="free", quality_gate=(0.0, 0.0)
    )


def _from_polygon_file(tmp_path, monkeypatch) -> Mesh:
    path = tmp_path / "bay.json"
    path.write_text(json.dumps({"rings": [SQUARE.tolist(), ISLAND.tolist()]}))
    return admesh.triangulate(path, h_max=1.0, max_iter=60, seed=0, quality_gate=(0.0, 0.0))


def _from_batch_in_process(tmp_path, monkeypatch) -> Mesh:
    return _from_batch(tmp_path, monkeypatch, n_jobs=1)


def _from_sdf(tmp_path, monkeypatch) -> Mesh:
    domain = Domain(sdf=_domain_from_polygon([SQUARE, ISLAND]).sdf, bbox=(0.0, 0.0, 10.0, 10.0))
    return admesh.triangulate(domain, h_max=1.0, max_iter=60, seed=0, quality_gate=(0.0, 0.0))


def _with_octree(tmp_path, monkeypatch) -> Mesh:
    return _bay(background="octree")


def _with_medial_method(tmp_path, monkeypatch) -> Mesh:
    return _bay(medial_method="grid")


def _with_simplify(tmp_path, monkeypatch) -> Mesh:
    return _bay(simplify=0.1)


def _with_channel_refine(tmp_path, monkeypatch) -> Mesh:
    return _bay(channel_refine=True)


def _with_channel_refine_free(tmp_path, monkeypatch) -> Mesh:
    return _bay(channel_refine=True, boundary="free")


def _with_size_field(tmp_path, monkeypatch) -> Mesh:
    return _bay(size_field=lambda p: 0.6 + 0.04 * p[:, 0])


def _balanced(tmp_path, monkeypatch) -> Mesh:
    return balance_valence_triangles(_bay()).mesh


def _from_batch(tmp_path, monkeypatch, n_jobs=2) -> Mesh:
    path = tmp_path / "source.14"
    _bay().to_fort14(path)
    options = {"h_max": 0.7, "max_iter": 60, "seed": 0, "quality_gate": (0.0, 0.0)}
    return admesh.triangulate_batch([path, path], n_jobs=n_jobs, **options)[1]


WAYS = [
    _from_fort14,
    _from_mesh,
    _from_mesh_free,
    _from_registry,
    _from_polygon_file,
    _from_gmsh,
    _from_batch,
    _from_batch_in_process,
    _from_sdf,
    _with_octree,
    _with_medial_method,
    _with_simplify,
    _with_channel_refine,
    _with_channel_refine_free,
    _with_size_field,
    _with_unusable_declared_ids,
    _balanced,
]


@pytest.mark.parametrize("make", WAYS)
def test_every_path_writes_closed_rings(make, tmp_path, monkeypatch) -> None:
    mesh = make(tmp_path, monkeypatch)
    assert _codes(mesh) == [0, 1]

    mesh.to_fort14(tmp_path / "out.14")
    assert _codes(admesh.read_fort14(tmp_path / "out.14")) == [0, 1]


# Worker processes do not see the patch below.
@pytest.mark.parametrize("make", [way for way in WAYS if way is not _from_batch])
def test_the_code_of_the_ring_walk_never_reaches_a_mesh(make, tmp_path, monkeypatch) -> None:
    """``_derive_boundary_segments`` gives every ring one code; no mesh may show it."""
    walk = api._derive_boundary_segments
    monkeypatch.setattr(
        api, "_derive_boundary_segments", lambda *args: walk(*args, default_bc=BoundaryType.MAINLAND_FLUX)
    )

    assert _codes(make(tmp_path, monkeypatch)) == [0, 1]


def test_segments_declared_by_the_caller_are_not_relabelled_or_closed() -> None:
    def segment(ids, code, is_open=False) -> BoundarySegment:
        return BoundarySegment(np.array(ids, dtype=np.int64), code, is_open)

    declared = (
        segment([0, 1], BoundaryType.OPEN, True),
        segment([1, 2, 3], BoundaryType.OPEN),  # mainland, ends at the open boundary
        segment([3, 0], 24),  # weir
        segment([4, 5], 3),
        segment([6, 7, 8], BoundaryType.MAINLAND),
        segment([9, 10, 11], BoundaryType.ISLAND),
    )
    domain = dataclasses.replace(_domain_from_polygon([SQUARE, ISLAND]), bc_segments=declared)

    mesh = admesh.triangulate(domain, h_max=1.0, max_iter=60, seed=0, quality_gate=(0.0, 0.0))

    assert len(mesh.boundaries) == len(declared)
    assert all(out is given for out, given in zip(mesh.boundaries, declared))


# --- Files written before the change -------------------------------------------


def test_old_file_with_code_1_on_the_coast_still_works(tmp_path) -> None:
    new = _bay()
    rings = api._derive_boundary_segments(new.elements, new.nodes)  # code 1, not closed
    assert {int(seg.bc_type) for seg in rings} == {1}
    old_path, new_path, copy = (tmp_path / f"{name}.14" for name in ("old", "new", "copy"))
    dataclasses.replace(new, boundaries=rings).to_fort14(old_path)
    new.to_fort14(new_path)

    old = admesh.read_fort14(old_path)
    old.to_fort14(copy)

    assert [int(seg.bc_type) for seg in old.boundaries] == [1, 1]
    assert copy.read_bytes() == old_path.read_bytes()
    from_old, from_new = (admesh.triangulate(p, h_max=0.7, max_iter=60, seed=0, quality_gate=(0.0, 0.0)) for p in (old_path, new_path))
    assert from_old.equals(from_new)


def test_the_converter_in_the_docs_gives_the_new_file(tmp_path, monkeypatch) -> None:
    page = Path(__file__).parents[1] / "docs/api/io.md"
    if not page.exists():
        pytest.skip("docs/api not present (installed-package run)")
    (converter,) = re.findall(r"```python\n(.*?)```", page.read_text(encoding="utf-8"), re.DOTALL)
    new = _bay()
    rings = api._derive_boundary_segments(new.elements, new.nodes)  # code 1, not closed
    monkeypatch.chdir(tmp_path)
    dataclasses.replace(new, boundaries=rings).to_fort14("old.14")
    new.to_fort14("want.14")

    exec(converter, {})  # noqa: S102

    assert Path("new.14").read_bytes() == Path("want.14").read_bytes()


PINCHED = {  # one character per cell, "#" is water
    "two parts share a corner": (["#.", ".#"], [0]),
    "two holes share a corner": (["####", "##.#", "#.##", "####"], [0, 1, 1]),
    "a part in a hole touches its rim": (["#####", "##..#", "#.#.#", "#...#", "#####"], [0, 1]),
    "a hole touches the coast": (["###.", "##.#", "####"], [0, 1]),
}


@pytest.mark.parametrize("shape", PINCHED)
def test_codes_do_not_depend_on_the_numbering_of_the_nodes(shape) -> None:
    rows, codes = PINCHED[shape]
    mesh = _grid_mesh([
        (float(x), float(y), 1.0)
        for y, row in enumerate(reversed(rows)) for x, cell in enumerate(row) if cell == "#"
    ])
    rng = np.random.default_rng(0)
    seen = set()
    for _ in range(200):
        shuffled = _in_node_order(mesh, rng.permutation(mesh.n_nodes))
        rings = admesh.mesh_boundaries(shuffled.nodes, shuffled.elements)
        assert _codes(dataclasses.replace(shuffled, boundaries=rings)) == codes
        seen.add(frozenset(
            (*shuffled.nodes[a], *shuffled.nodes[b], int(ring.bc_type), len(ring.node_ids))
            for ring in rings for a, b in pairwise(ring.node_ids)
        ))
    assert len(seen) == 1


def test_mesh_boundaries_labels_a_mesh_as_triangulate_does() -> None:
    mesh = _bay()
    flipped = mesh.elements.copy()
    flipped[::2] = flipped[::2, ::-1]  # half of the triangles turn the other way

    for elements in (mesh.elements, flipped, mesh.elements.tolist()):
        rings = admesh.mesh_boundaries(mesh.nodes, elements)
        assert dataclasses.replace(mesh, boundaries=rings).equals(mesh)


def test_mesh_boundaries_refuses_triangles_on_top_of_each_other() -> None:
    mesh = _bay()
    for twice in (mesh.elements[0], mesh.elements[0][::-1], np.roll(mesh.elements[-1], 1)):
        with pytest.raises(ValueError, match="listed twice"):
            admesh.mesh_boundaries(mesh.nodes, np.vstack([mesh.elements, twice]))
    alone = np.array([[0, 1, 2], [1, 2, 0]])
    with pytest.raises(ValueError, match="listed twice"):
        admesh.mesh_boundaries(np.array([[0, 0], [1, 0], [0, 1.0]]), alone)
    fan = np.array([[0, 1, 2], [0, 1, 3], [0, 1, 4]])
    with pytest.raises(ValueError, match="more than two triangles share an edge"):
        admesh.mesh_boundaries(np.array([[0, 0], [1, 0], [0, 1], [0, 2], [0, -1.0]]), fan)
    with pytest.raises(ValueError, match="names a node twice"):
        admesh.mesh_boundaries(np.array([[0, 0], [1, 0.0]]), np.array([[0, 0, 1]]))
    # Each edge has one or two triangles here, but they do not lie side by side.
    nodes = np.array([[3, 4], [3, 1], [2, 4], [2, 4], [2, 1], [3, 0.0]])
    with pytest.raises(ValueError, match="on top of each other"):
        admesh.mesh_boundaries(nodes, np.array([[1, 5, 2], [5, 3, 1]]))
    assert admesh.mesh_boundaries(np.empty((0, 2)), np.empty((0, 3), dtype=int)) == ()


def test_published_file_with_weirs_keeps_its_codes_and_nodes() -> None:
    source = Path(__file__).parent / "fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"
    mesh, text = admesh.read_fort14(source), io.StringIO()
    mesh.to_fort14(text)

    assert admesh.read_fort14(io.StringIO(text.getvalue())).equals(mesh, atol=1e-5)
    assert {int(seg.bc_type) for seg in mesh.boundaries if not seg.is_open} == {0, 3, 24}


def test_rings_of_a_source_mesh_have_the_codes_too() -> None:
    mesh = _bay()
    rings = Domain.from_mesh(mesh).bc_segments

    assert [int(ring.bc_type) for ring in rings] == [0, 1]
    # They stay open: each node once.
    assert all(len(np.unique(ring.node_ids)) == ring.node_ids.size for ring in rings)
