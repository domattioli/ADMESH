"""Gmsh .msh (ASCII v2.2) reader/writer tests (issue #5)."""

from __future__ import annotations

import io
import json
import pathlib
from collections import Counter
from itertools import pairwise

import numpy as np
import pytest

import admesh
from admesh import BoundarySegment, BoundaryType, Mesh
from admesh.gmsh import GmshParseError, read_msh, write_msh

_FORT14 = pathlib.Path(__file__).parent / "fixtures" / "fort14" / "adcirc_examples"


def _square_mesh(*, bathymetry=None, boundaries=()) -> Mesh:
    """Unit square split into two triangles (4 nodes, 0-based)."""
    nodes = np.array(
        [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float64
    )
    elements = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    return Mesh(
        nodes=nodes,
        elements=elements,
        boundaries=tuple(boundaries),
        bathymetry=bathymetry,
    )


def _seg(node_ids, bc_type, is_open) -> BoundarySegment:
    return BoundarySegment(
        node_ids=np.array(node_ids, dtype=np.int64),
        bc_type=bc_type,
        is_open=is_open,
    )


def _assert_boundaries_equal(a_segs, b_segs) -> None:
    assert len(a_segs) == len(b_segs)
    for a, b in zip(a_segs, b_segs):
        assert int(a.bc_type) == int(b.bc_type)
        assert a.is_open == b.is_open
        assert np.array_equal(a.node_ids, b.node_ids)


def test_roundtrip_nodes_and_triangles() -> None:
    mesh = _square_mesh()
    buf = io.StringIO()
    write_msh(mesh, buf)
    buf.seek(0)
    rt = read_msh(buf)

    assert np.allclose(mesh.nodes, rt.nodes)
    assert np.array_equal(mesh.elements, rt.elements)
    assert rt.boundaries == ()
    assert rt.bathymetry is None


def test_roundtrip_with_boundaries() -> None:
    boundaries = [
        _seg([0, 1], BoundaryType.OPEN, True),
        _seg([1, 2, 3, 0], BoundaryType.MAINLAND, False),
    ]
    mesh = _square_mesh(boundaries=boundaries)

    buf = io.StringIO()
    write_msh(mesh, buf)
    buf.seek(0)
    rt = read_msh(buf)

    assert np.array_equal(mesh.elements, rt.elements)
    _assert_boundaries_equal(mesh.boundaries, rt.boundaries)


def test_physical_group_label_mapping() -> None:
    boundaries = [
        _seg([0, 1], BoundaryType.OPEN, True),
        _seg([1, 2], BoundaryType.MAINLAND, False),
        _seg([2, 3], BoundaryType.ISLAND, False),
        _seg([3, 0], BoundaryType.MAINLAND_FLUX, False),
    ]
    mesh = _square_mesh(boundaries=boundaries)
    buf = io.StringIO()
    write_msh(mesh, buf)

    # Each label's canonical name appears in the $PhysicalNames block.
    text = buf.getvalue()
    for label in ("open_0", "island_slip_0", "island_0", "mainland_flux_0"):
        assert f'"{label}"' in text

    buf.seek(0)
    rt = read_msh(buf)
    _assert_boundaries_equal(mesh.boundaries, rt.boundaries)
    # Mapped codes come back as BoundaryType members, not raw ints.
    assert all(isinstance(s.bc_type, BoundaryType) for s in rt.boundaries)


def test_unmapped_bc_code_roundtrips_as_int() -> None:
    mesh = _square_mesh(boundaries=[_seg([0, 1, 2], 99, False)])
    buf = io.StringIO()
    write_msh(mesh, buf)
    assert '"bc99_0"' in buf.getvalue()

    buf.seek(0)
    rt = read_msh(buf)
    assert len(rt.boundaries) == 1
    assert int(rt.boundaries[0].bc_type) == 99
    assert np.array_equal(rt.boundaries[0].node_ids, np.array([0, 1, 2]))


def test_repeated_label_segments_stay_distinct() -> None:
    boundaries = [
        _seg([0, 1], BoundaryType.MAINLAND, False),
        _seg([2, 3], BoundaryType.MAINLAND, False),
    ]
    mesh = _square_mesh(boundaries=boundaries)
    buf = io.StringIO()
    write_msh(mesh, buf)
    text = buf.getvalue()
    assert '"island_slip_0"' in text and '"island_slip_1"' in text

    buf.seek(0)
    rt = read_msh(buf)
    _assert_boundaries_equal(mesh.boundaries, rt.boundaries)


def test_bathymetry_roundtrips_via_node_z() -> None:
    bathy = np.array([1.5, -2.0, 0.25, 3.0], dtype=np.float64)
    mesh = _square_mesh(bathymetry=bathy)
    buf = io.StringIO()
    write_msh(mesh, buf)
    buf.seek(0)
    rt = read_msh(buf)
    assert rt.bathymetry is not None
    assert np.allclose(rt.bathymetry, bathy)


def test_to_msh_method_and_path_roundtrip(tmp_path) -> None:
    mesh = _square_mesh(boundaries=[_seg([0, 1, 2, 3, 0], BoundaryType.MAINLAND, False)])
    out = tmp_path / "mesh.msh"
    mesh.to_msh(out)
    rt = read_msh(out)
    assert np.array_equal(mesh.elements, rt.elements)
    _assert_boundaries_equal(mesh.boundaries, rt.boundaries)


def test_cross_format_gmsh_fort14_gmsh_preserves_labels() -> None:
    """Gmsh -> admesh -> fort.14 -> admesh -> Gmsh: BC labels survive."""
    boundaries = [
        _seg([0, 1], BoundaryType.OPEN, True),
        _seg([1, 2, 3, 0], BoundaryType.MAINLAND, False),
    ]
    mesh = _square_mesh(boundaries=boundaries)

    g1 = io.StringIO()
    write_msh(mesh, g1)
    g1.seek(0)
    m1 = read_msh(g1)

    f = io.StringIO()
    m1.to_fort14(f)
    f.seek(0)
    m2 = admesh.read_fort14(f)

    g2 = io.StringIO()
    write_msh(m2, g2)
    g2.seek(0)
    m3 = read_msh(g2)

    _assert_boundaries_equal(mesh.boundaries, m3.boundaries)


def test_public_api_exports() -> None:
    assert admesh.read_msh is read_msh
    assert admesh.write_msh is write_msh
    assert admesh.GmshParseError is GmshParseError


def test_parse_error_on_binary_header() -> None:
    binary = "$MeshFormat\n2.2 1 8\n$EndMeshFormat\n"
    with pytest.raises(GmshParseError):
        read_msh(io.StringIO(binary))


def test_parse_error_on_missing_nodes() -> None:
    only_fmt = "$MeshFormat\n2.2 0 8\n$EndMeshFormat\n"
    with pytest.raises(GmshParseError):
        read_msh(io.StringIO(only_fmt))


def test_reads_file_without_physical_names() -> None:
    """A minimal foreign-style file (no $PhysicalNames) still parses."""
    text = (
        "$MeshFormat\n2.2 0 8\n$EndMeshFormat\n"
        "$Nodes\n3\n1 0 0 0\n2 1 0 0\n3 0 1 0\n$EndNodes\n"
        "$Elements\n1\n1 2 2 1 1 1 2 3\n$EndElements\n"
    )
    mesh = read_msh(io.StringIO(text))
    assert mesh.n_nodes == 3
    assert np.array_equal(mesh.elements, np.array([[0, 1, 2]]))
    assert mesh.boundaries == ()


# ---------------------------------------------------------------------------
# Boundary fidelity: codes, per-dimension tags, line order in foreign files
# ---------------------------------------------------------------------------


def _roundtrip(mesh: Mesh) -> Mesh:
    buf = io.StringIO()
    write_msh(mesh, buf)
    buf.seek(0)
    return read_msh(buf)


def _msh(elements: list[str], names: tuple[str, ...] = ()) -> str:
    """A 2.2 file over a 3 x 3 unit lattice (node ids 1 to 9, row by row)."""
    nodes = [f"{3 * j + i + 1} {i} {j} 0" for j in range(3) for i in range(3)]
    out = ["$MeshFormat", "2.2 0 8", "$EndMeshFormat"]
    if names:
        out += ["$PhysicalNames", str(len(names)), *names, "$EndPhysicalNames"]
    out += ["$Nodes", str(len(nodes)), *nodes, "$EndNodes"]
    out += ["$Elements", str(len(elements))]
    out += [f"{k} {e}" for k, e in enumerate(elements, 1)]
    return "\n".join([*out, "$EndElements", ""])


def _node_lists(mesh: Mesh) -> list[list[int]]:
    return [s.node_ids.tolist() for s in mesh.boundaries]


@pytest.mark.parametrize(
    ("bc_type", "is_open"),
    [
        (0, False),  # ADCIRC external land boundary, the usual mainland code
        (1, True),
        (52, True),
        (0, True),
        (1, False),
        (24, False),
    ],
)
def test_code_and_block_survive_independently(bc_type, is_open) -> None:
    """A land segment with code 0 must not come back as open ocean."""
    rt = _roundtrip(_square_mesh(boundaries=[_seg([0, 1, 2], bc_type, is_open)]))
    _assert_boundaries_equal([_seg([0, 1, 2], bc_type, is_open)], rt.boundaries)


@pytest.mark.parametrize(
    ("label", "code", "is_open"),
    [
        ("open", 0, True), ("open_bc1", 1, True),
        ("mainland", 1, False), ("bc0", 0, False),  # written by older versions
        ("island", 11, False), ("mainland_flux", 20, False), ("bc24", 24, False),
        ("land", 0, False), ("island_slip", 1, False),
    ],
)
def test_labels_of_old_and_new_files_are_read(label, code, is_open) -> None:
    text = _msh(["1 2 7 7 1 2", "1 2 7 7 2 3"], names=(f'1 7 "{label}_0"',))
    _assert_boundaries_equal(
        [_seg([0, 1, 2], code, is_open)], read_msh(io.StringIO(text)).boundaries
    )


def test_every_boundary_edge_of_a_generated_mesh_is_a_line(tmp_path) -> None:
    """Rings used to lose their closing edge in the file."""
    square = [[0, 0], [10, 0], [10, 10], [0, 10]]
    island = [[4, 4], [4, 6], [6, 6], [6, 4]]
    (tmp_path / "bay.json").write_text(json.dumps({"rings": [square, island]}))
    mesh = admesh.triangulate(tmp_path / "bay.json", h_max=1.0, max_iter=60, seed=0)
    mesh.to_msh(tmp_path / "bay.msh")
    text = (tmp_path / "bay.msh").read_text()

    elements = [line.split() for line in text.split("$Elements\n")[1].splitlines()[1:-1]]
    lines = sorted(tuple(sorted(map(int, e[-2:]))) for e in elements if e[1] == "1")
    sides = Counter(
        tuple(sorted(side)) for a, b, c in mesh.elements + 1 for side in ((a, b), (b, c), (c, a))
    )
    assert lines == sorted(side for side, count in sides.items() if count == 1)
    assert '"land_0"' in text and '"island_slip_0"' in text


def test_real_mesh_keeps_its_open_boundary_count() -> None:
    path = _FORT14 / "wetting_and_drying_test.14"
    mesh = admesh.read_fort14(path)
    rt = _roundtrip(mesh)
    assert sum(s.is_open for s in mesh.boundaries) == 2
    _assert_boundaries_equal(mesh.boundaries, rt.boundaries)


def test_same_tag_in_two_dimensions_keeps_the_curve_name() -> None:
    """Gmsh numbers physical groups per dimension, so tags may repeat."""
    text = _msh(
        ["1 2 1 1 1 2", "1 2 1 1 2 3", "2 2 1 1 1 2 5"],
        names=('1 1 "open"', '2 1 "water"'),
    )
    (seg,) = read_msh(io.StringIO(text)).boundaries
    assert seg.bc_type is BoundaryType.OPEN
    assert seg.is_open


def test_closed_curves_in_one_group_become_separate_segments() -> None:
    text = _msh(
        ["1 2 7 1 1 2", "1 2 7 1 2 4", "1 2 7 1 4 1",
         "1 2 7 2 6 9", "1 2 7 2 9 8", "1 2 7 2 8 6"],
        names=('1 7 "island"',),
    )
    mesh = read_msh(io.StringIO(text))
    assert _node_lists(mesh) == [[0, 1, 3, 0], [5, 8, 7, 5]]
    assert all(s.bc_type is BoundaryType.ISLAND for s in mesh.boundaries)


def test_curve_drawn_backwards_is_joined_to_its_neighbours() -> None:
    # Path 1-2-3-6-9; the middle curve is stored from 9 to 3.
    text = _msh(
        ["1 2 7 1 1 2", "1 2 7 1 2 3", "1 2 7 2 9 6", "1 2 7 2 6 3"],
        names=('1 7 "mainland"',),
    )
    assert _node_lists(read_msh(io.StringIO(text))) == [[0, 1, 2, 5, 8]]


def test_lines_in_any_order_and_direction_give_the_same_path() -> None:
    path = [0, 1, 2, 5, 8, 7, 6, 3]
    rng = np.random.default_rng(0)
    for _ in range(50):
        lines = list(pairwise(path))
        lines = [lines[k] for k in rng.permutation(len(lines))]
        lines = [(b, a) if rng.random() < 0.5 else (a, b) for a, b in lines]
        text = _msh([f"1 2 7 1 {a + 1} {b + 1}" for a, b in lines],
                    names=('1 7 "mainland"',))
        (got,) = _node_lists(read_msh(io.StringIO(text)))
        assert got in (path, path[::-1])


def test_branching_lines_are_split_not_guessed() -> None:
    """Three curves meet at node 5: every line is kept, no step is invented."""
    lines = [(2, 5), (4, 5), (5, 6)]
    text = _msh([f"1 2 7 1 {a} {b}" for a, b in lines], names=('1 7 "mainland"',))
    steps = [
        frozenset(pair)
        for ids in _node_lists(read_msh(io.StringIO(text)))
        for pair in pairwise(ids)
    ]
    assert sorted(map(sorted, steps)) == sorted([a - 1, b - 1] for a, b in lines)


@pytest.mark.parametrize("element", ["2 2 1 1 1 2 99", "1 2 1 1 1 99"])
def test_element_with_unknown_node_is_a_parse_error(element) -> None:
    with pytest.raises(GmshParseError, match="99"):
        read_msh(io.StringIO(_msh([element])))
