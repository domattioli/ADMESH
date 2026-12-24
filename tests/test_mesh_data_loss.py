"""The .msh reader says what it leaves out. For fort.14 see test_fort14_weirs.py."""

from __future__ import annotations

import io
import warnings

import pytest

import admesh
from admesh.gmsh import GmshParseError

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
