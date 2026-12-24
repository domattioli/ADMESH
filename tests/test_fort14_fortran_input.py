"""Files that ADCIRC's own Fortran reads accept.

ADCIRC reads every record after the title with ``READ(14,*)``. That form
skips blank lines and takes ``D`` as an exponent letter. The reader must give
the same mesh for such a file, or fail; it must never drop boundaries.
"""

from __future__ import annotations

import io
import pathlib

import numpy as np
import pytest

import admesh
from admesh import BoundarySegment, Fort14ParseError, Mesh, read_fort14

_REAL = (
    pathlib.Path(__file__).parent
    / "fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"
)


def _mesh() -> Mesh:
    def seg(ids, bc, is_open):
        return BoundarySegment(np.array(ids, dtype=np.int64), bc, is_open)

    return Mesh(
        nodes=np.array([[0.0, 0.0], [1.5, 0.0], [1.5, 1.25], [0.0, 1.25]]),
        elements=np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64),
        boundaries=(seg([0, 1], 0, True), seg([1, 2, 3, 0], 0, False)),
        bathymetry=np.array([-10.0, 0.5, 3.0, -0.25]),
        title="fortran input",
    )


def _lines(mesh: Mesh) -> list[str]:
    buf = io.StringIO()
    mesh.to_fort14(buf)
    return buf.getvalue().splitlines()


def _read(lines: list[str]) -> Mesh:
    return read_fort14(io.StringIO("\n".join(lines) + "\n"))


def test_blank_line_anywhere_after_the_title_changes_nothing() -> None:
    mesh = _mesh()
    lines = _lines(mesh)
    for k in range(1, len(lines) + 1):
        for blank in ("", "   \t"):
            got = _read([*lines[:k], blank, *lines[k:]])
            assert mesh.equals(got), f"blank line before line {k + 1}"


def test_blank_line_after_a_zero_count_keeps_the_land_boundary() -> None:
    """The blank line was taken as NETA, NETA as NBOU = 0, and the land segment was lost."""
    mesh = _mesh()
    land_only = Mesh(mesh.nodes, mesh.elements, mesh.boundaries[1:], title="land only")
    lines = _lines(land_only)
    nope = 2 + mesh.n_nodes + mesh.n_elements
    assert lines[nope : nope + 2] == ["0", "0"]
    got = _read([*lines[: nope + 1], "", *lines[nope + 1 :]])
    assert len(got.boundaries) == 1


def test_real_mesh_with_blank_lines_between_blocks() -> None:
    lines = _REAL.read_text().splitlines()
    want = read_fort14(_REAL)
    start = 2 + want.n_nodes + want.n_elements
    spaced = [
        part
        for k, line in enumerate(lines)
        for part in (([""] if k >= start and "=" in line else []) + [line])
    ]
    assert len(spaced) > len(lines)
    assert want.equals(_read(spaced))


def test_empty_title_line_is_still_the_title() -> None:
    mesh = _mesh()
    got = _read(["", *_lines(mesh)[1:]])
    assert got.title == ""
    assert mesh.equals(got)


def test_error_line_number_counts_blank_lines() -> None:
    lines = _lines(_mesh())
    lines[4] = "3 abc 1.25 0.0"
    with pytest.raises(Fort14ParseError) as ei:
        _read([*lines[:2], "", "", *lines[2:]])
    assert ei.value.line_no == 7


@pytest.mark.parametrize("letter", ["D", "d"])
def test_double_precision_exponent_letter(letter) -> None:
    mesh = _mesh()
    lines = _lines(mesh)
    for i in range(mesh.n_nodes):
        x, y = mesh.nodes[i]
        values = (x, y, -mesh.bathymetry[i])
        lines[2 + i] = f"{i + 1} " + " ".join(f"{v:.10E}".replace("E", letter) for v in values)
    assert mesh.equals(_read(lines))


@pytest.mark.parametrize("token", ["abc", "1.0D", "dad", "1.0DD+01", ""])
def test_other_text_in_a_coordinate_still_fails(token) -> None:
    lines = _lines(_mesh())
    lines[2] = f"1 {token} 0.0 0.0"
    with pytest.raises(Fort14ParseError) as ei:
        _read(lines)
    assert ei.value.line_no == 3


@pytest.mark.parametrize(
    ("index", "text"),
    [(8, "-1"), (10, "-2 0"), (13, "-1"), (15, "-4 0")],
    ids=["NOPE", "open segment", "NBOU", "land segment"],
)
def test_negative_boundary_count_is_a_parse_error(index, text) -> None:
    lines = _lines(_mesh())
    lines[index] = text
    with pytest.raises(Fort14ParseError) as ei:
        _read(lines)
    assert ei.value.line_no == index + 1


def test_line_break_in_the_title_does_not_break_the_file() -> None:
    mesh = _mesh()
    broken = Mesh(mesh.nodes, mesh.elements, mesh.boundaries, mesh.bathymetry,
                  title="first\nsecond\r\nthird")
    buf = io.StringIO()
    admesh.write_fort14(broken, buf)
    buf.seek(0)
    got = read_fort14(buf)
    assert mesh.equals(got)
    assert got.title == "first second third"
