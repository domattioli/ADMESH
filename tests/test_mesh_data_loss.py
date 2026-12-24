"""The mesh readers say what they leave out."""

from __future__ import annotations

import io
import warnings
from pathlib import Path

import pytest

import admesh
from admesh.gmsh import GmshParseError

WEIR_MESH = Path(__file__).parent / "fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"

QUAD = "3 2 1 1 1 2 3 4"
TRIANGLES = ["2 2 1 1 2 5 6", "2 2 1 1 2 6 3"]
SIX_NODE_TRIANGLE = "9 2 1 1 1 2 3 7 8 9"
THREE_NODE_LINE = "8 2 1 1 1 2 7"
UNNAMED_CELL = "99 2 1 1 1 2 3"
POINT = "15 2 1 1 1"


def _msh(cells: list[str]) -> io.StringIO:
    points = [(0, 0), (1, 0), (1, 1), (0, 1), (2, 0), (2, 1), (0.5, 0), (1, 0.5), (0.5, 0.5)]
    nodes = "".join(f"{i} {x} {y} 0\n" for i, (x, y) in enumerate(points, 1))
    elements = "".join(f"{i} {c}\n" for i, c in enumerate(cells, 1))
    return io.StringIO(
        "$MeshFormat\n2.2 0 8\n$EndMeshFormat\n"
        f"$Nodes\n{len(points)}\n{nodes}$EndNodes\n"
        f"$Elements\n{len(cells)}\n{elements}$EndElements\n"
    )


def test_msh_warning_counts_the_skipped_cells_per_type() -> None:
    cells = [QUAD, *TRIANGLES, QUAD, THREE_NODE_LINE, UNNAMED_CELL, POINT]

    with pytest.warns(UserWarning) as caught:
        mesh = admesh.read_msh(_msh(cells))

    (warning,) = caught
    assert "2 x 4-node quadrangle, 1 x 3-node line, 1 x cell of Gmsh type 99" in str(warning.message)
    assert warning.filename == __file__

    assert mesh.n_elements == 2


@pytest.mark.parametrize("cell", [QUAD, SIX_NODE_TRIANGLE], ids=["quad", "six-node-triangle"])
def test_msh_without_a_single_readable_cell_is_an_error(cell) -> None:
    with pytest.raises(GmshParseError, match="3-node triangle"):
        admesh.read_msh(_msh([cell]))


@pytest.mark.parametrize("cells", [[], [POINT, *TRIANGLES]], ids=["nodes-only", "points"])
def test_msh_that_loses_no_surface_reads_without_a_warning(cells) -> None:
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        mesh = admesh.read_msh(_msh(cells))

    assert mesh.n_elements == max(len(cells) - 1, 0)


WEIR_FORT14 = """two squares joined by a weir
4 8
1 0.0 0.0 1.0
2 1.0 0.0 1.0
3 1.0 1.0 1.0
4 0.0 1.0 1.0
5 1.5 0.0 1.0
6 2.5 0.0 1.0
7 2.5 1.0 1.0
8 1.5 1.0 1.0
1 3 1 2 3
2 3 1 3 4
3 3 5 6 7
4 3 5 7 8
0
0
3 = NBOU
8 = NVEL
2 24
2 5 1.25 0.9 0.8
3 8 1.50 0.9 0.8
2 23
6 2.5 1.0
7 2.75 1.0
2 20
4
1
"""


def _read_with_warnings(source: str) -> tuple[admesh.Mesh, list[str]]:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        mesh = admesh.read_fort14(io.StringIO(source))
    return mesh, [str(w.message) for w in caught]


def test_fort14_warning_names_the_lost_weir_columns() -> None:
    _, (message,) = _read_with_warnings(WEIR_FORT14)

    assert "paired nodes, heights and coefficients on 4 rows (IBTYPE 23, 24) are lost" in message
    assert "NVEL will not count the 2 paired nodes" in message


def test_fort14_warning_for_one_sided_weirs_speaks_of_no_pairs() -> None:
    one_sided = WEIR_FORT14.replace("2 24\n2 5 1.25 0.9 0.8\n3 8 1.50 0.9 0.8\n", "2 20\n2\n3\n")

    _, (message,) = _read_with_warnings(one_sided)

    assert "The heights and coefficients on 2 rows (IBTYPE 23) are lost" in message
    assert "paired" not in message
    assert "NVEL" not in message


def test_fort14_warning_on_a_real_weir_mesh() -> None:
    _, (message,) = _read_with_warnings(WEIR_MESH.read_text(encoding="utf-8"))

    assert "on 224 rows (IBTYPE 3, 24)" in message
    assert "132 paired nodes" in message


def test_fort14_written_again_is_what_the_warning_says() -> None:
    mesh, _ = _read_with_warnings(WEIR_FORT14)
    out = io.StringIO()

    admesh.write_fort14(mesh, out)

    land_block = out.getvalue().splitlines()[-11:]
    assert land_block == ["3", "6", "2 24", "2", "3", "2 23", "6", "7", "2 20", "4", "1"]
    # Nothing is left to lose, so reading that file is silent.
    assert _read_with_warnings(out.getvalue())[1] == []


def test_fort14_comments_behind_node_ids_are_no_weir_columns() -> None:
    commented = (
        WEIR_FORT14.replace("2 5 1.25 0.9 0.8", "2 ! crest")
        .replace("3 8 1.50 0.9 0.8", "3 = node")
        .replace("6 2.5 1.0\n7 2.75 1.0", "6\n7")
        .replace("2 20\n4\n1\n", "2 20\n4 1.0 2.0\n1\n")
    )

    assert _read_with_warnings(commented)[1] == []
