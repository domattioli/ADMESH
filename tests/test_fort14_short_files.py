"""``read_fort14`` on files without a boundary section and with unusual element ids."""

from __future__ import annotations

import dataclasses
import io
import warnings
from pathlib import Path

import numpy as np
import pytest

import admesh
from admesh import Domain, Fort14ParseError, load_domain_from_fort14, read_fort14, write_fort14

FIXTURES = Path(__file__).parent / "fixtures" / "fort14"
HEAD = ["grid", "2 4", "1 0 0 5", "2 1 0 5", "3 1 1 5", "4 0 1 5", "1 3 1 2 3", "2 3 1 3 4"]
NO_SECTION = "ends without a boundary section"


def read(text: str) -> tuple[admesh.Mesh, list[str]]:
    """The mesh and the warnings, all of which must point at this file."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        mesh = read_fort14(io.StringIO(text))
    assert all(w.filename == __file__ for w in caught)
    return mesh, [str(w.message) for w in caught]


def rings(mesh: admesh.Mesh) -> list[tuple[int, list[int]]]:
    return [(int(seg.bc_type), seg.node_ids.tolist()) for seg in mesh.boundaries]


@pytest.fixture(scope="module")
def island() -> tuple[admesh.Mesh, str]:
    """A small mesh with an island and depths, and its complete file."""
    square, hole = [(0, 0), (4, 0), (4, 3), (0, 3)], [(1, 1), (2, 1), (2, 2), (1, 2)]
    mesh = admesh.triangulate(Domain.from_polygon([square, hole]), h_max=1.0, quality_gate=None)
    mesh = dataclasses.replace(mesh, bathymetry=-1.0 - mesh.nodes[:, 0])
    out = io.StringIO()
    write_fort14(mesh, out)
    return mesh, out.getvalue()


@pytest.mark.parametrize("rest", [[], ["", "  "], ["0 = open boundaries"], ["0", "0"]])
def test_a_file_that_says_nothing_about_land_gets_the_rings_of_its_mesh(rest: list[str]) -> None:
    mesh, messages = read("\n".join([*HEAD, *rest]) + "\n")
    assert rings(mesh) == [(0, [0, 1, 2, 3, 0])]
    assert not mesh.boundaries[0].is_open
    (message,) = messages
    assert NO_SECTION in message and "1 outer coast(s) and 0 island(s)" in message and "line end" not in message


@pytest.mark.parametrize("rest", [["0", "0", "0"], ["0 0", "0", "0"], ["0", "0", "0", "0"]])
def test_a_file_that_says_it_has_no_boundaries_has_none(rest: list[str]) -> None:
    mesh, messages = read("\n".join([*HEAD, *rest]) + "\n")
    assert mesh.boundaries == () and messages == []


@pytest.mark.parametrize("rest", [["1"], ["1", "2"], ["1", "2", "2 0", "1"], ["1", "2", "2 0", "1", "2"], ["0", "0", "1"]])
def test_a_file_that_ends_inside_its_boundaries_is_an_error(rest: list[str]) -> None:
    with pytest.raises(Fort14ParseError) as caught:
        read("\n".join([*HEAD, *rest]) + "\n")
    assert caught.value.actual == "<EOF>"


def test_the_fixture_without_a_boundary_section() -> None:
    with pytest.warns(UserWarning, match=NO_SECTION):
        mesh = read_fort14(FIXTURES / "no_boundary_section" / "missing_open_boundary_block.14")
    assert rings(mesh) == [(0, [0, 1, 2, 3, 0])]


def test_a_file_cut_at_any_place_before_the_end_of_its_elements_is_an_error(island) -> None:
    mesh, text = island
    lines = text.splitlines(keepends=True)
    end = len("".join(lines[: 2 + mesh.n_nodes + mesh.n_elements]))
    last = len(lines[1 + mesh.n_nodes + mesh.n_elements].split()[-1])
    for cut in range(1, end - last):
        with pytest.raises(Fort14ParseError):
            read_fort14(io.StringIO(text[:cut]))
    # Nothing in a file shows that its last number lost digits, so the warning says that it may.
    for cut in range(end - last, end + 1):
        got, (message,) = read(text[:cut])
        assert ("the last number may be wrong" in message) == (cut < end)
        assert (got.elements == mesh.elements).all() == (cut >= end - 1)


def test_the_rings_and_depths_of_a_short_file_are_those_of_the_complete_file(island, tmp_path: Path) -> None:
    mesh, text = island
    short = "".join(text.splitlines(keepends=True)[: 2 + mesh.n_nodes + mesh.n_elements])
    got, (message,) = read(short)
    assert "1 outer coast(s) and 1 island(s)" in message
    assert got.equals(read(text)[0]) and rings(got) == rings(mesh)

    out = io.StringIO()
    write_fort14(got, out)
    again, messages = read(out.getvalue())
    assert again.equals(got) and messages == []

    (tmp_path / "short.14").write_text(short)
    (tmp_path / "full.14").write_text(text)
    with pytest.warns(UserWarning, match=NO_SECTION):
        domain = load_domain_from_fort14(tmp_path / "short.14")
    whole = load_domain_from_fort14(tmp_path / "full.14")
    np.testing.assert_array_equal(domain.pts, whole.pts)
    np.testing.assert_array_equal(domain.holes[0], whole.holes[0])


def test_a_mesh_whose_edges_give_no_rings_is_read_without_boundaries() -> None:
    mesh, (message,) = read("\n".join([*HEAD[:7], "2 3 1 2 3"]) + "\n")
    assert mesh.n_elements == 2 and mesh.boundaries == ()
    assert "has no boundaries" in message and "listed twice" in message


def test_a_file_without_elements_is_read_too() -> None:
    mesh, (message,) = read("points\n0 2\n1 0 0 1\n2 1 0 1\n")
    assert (mesh.n_nodes, mesh.n_elements, mesh.boundaries) == (2, 0, ())
    assert NO_SECTION in message


@pytest.mark.parametrize("ids", [(374, 374), (0, 1), (5, 6), (2, 1), (1, 3)])
def test_any_integers_are_element_ids(ids: tuple[int, int]) -> None:
    rows = [f"{ids[0]} 3 1.000000 2. 3", f"{ids[1]} 3 1 3.0 4.000000"]
    mesh, (message,) = read("\n".join([*HEAD[:6], *rows, "0", "0", "0", "0"]) + "\n")
    assert mesh.elements.tolist() == [[0, 1, 2], [0, 2, 3]]
    first = 7 if ids[0] != 1 else 8
    assert f"line {first} has the id {ids[first - 7]}" in message


@pytest.mark.parametrize("row", ["x 3 1 3 4", "2.5 3 1 3 4", "2 3 1 3.5 4", "2 3 1 3 1e0", "2 3 1 3 .0", "2 3 1 3 5.0"])
def test_other_text_in_an_element_is_still_an_error(row: str) -> None:
    with pytest.raises(Fort14ParseError) as caught:
        read("\n".join([*HEAD[:7], row, "0", "0", "0", "0"]) + "\n")
    assert caught.value.line_no == 8


def test_node_ids_must_still_count_from_one() -> None:
    with pytest.raises(Fort14ParseError, match="monotonic 1-based node id 1"):
        read("\n".join([*HEAD[:2], "374 0 0 5", *HEAD[3:], "0", "0", "0", "0"]) + "\n")
