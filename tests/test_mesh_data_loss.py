"""The mesh readers and writers keep what they read, or say what they left out."""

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


def test_msh_with_quads_warns_and_returns_the_triangles() -> None:
    with pytest.warns(UserWarning, match=r"1 4-node quadrangle"):
        mesh = admesh.read_msh(_msh([QUAD, *TRIANGLES]))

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


def _land_block(text: str) -> list[list[float]]:
    """NBOU, NVEL and every land-segment row as numbers, comments dropped."""
    lines = text.splitlines()
    n_elements, n_nodes = (int(t) for t in lines[1].split()[:2])
    at = 2 + n_nodes + n_elements
    n_open = int(lines[at].split()[0])
    at += 2
    for _ in range(n_open):
        at += 1 + int(lines[at].split()[0])
    rows = []
    for line in lines[at:]:
        row = []
        for token in line.split():
            try:
                row.append(float(token))
            except ValueError:
                break
        rows.append(row)
    return rows


def _rewritten(source: str) -> str:
    out = io.StringIO()
    admesh.write_fort14(admesh.read_fort14(io.StringIO(source)), out)
    return out.getvalue()


def test_fort14_round_trip_keeps_weir_pairs_heights_and_coefficients() -> None:
    assert _land_block(_rewritten(WEIR_FORT14)) == _land_block(WEIR_FORT14)


def test_fort14_round_trip_keeps_the_weirs_of_a_real_mesh() -> None:
    source = WEIR_MESH.read_text(encoding="utf-8")

    assert _land_block(_rewritten(source)) == _land_block(source)
