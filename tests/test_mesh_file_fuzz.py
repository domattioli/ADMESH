"""Random meshes and damaged text for the fort.14 and Gmsh readers and writers."""
from __future__ import annotations

import io
import warnings
from collections import Counter
from itertools import pairwise

import numpy as np
import pytest

from admesh import (
    BoundarySegment,
    Fort14ParseError,
    GmshParseError,
    Mesh,
    read_fort14,
    read_msh,
    write_fort14,
    write_msh,
)

FORMATS = {
    "fort14": (write_fort14, read_fort14, Fort14ParseError),
    "msh": (write_msh, read_msh, GmshParseError),
}
#: Land codes with columns behind the node id: (paired node, height, number of coefficients).
WEIR_COLUMNS = {3: (False, True, 1), 24: (True, True, 2), 25: (True, True, 5), 94: (True, False, 0)}


def _text(write, mesh: Mesh) -> str:
    out = io.StringIO()
    write(mesh, out)
    return out.getvalue()


def _segment(rng, n_nodes: int, code: int, is_open: bool) -> BoundarySegment:
    size = int(rng.integers(2, 9))
    data = {}
    if code in WEIR_COLUMNS and not is_open:
        paired, height, n_coeffs = WEIR_COLUMNS[code]
        if paired:
            data["back_nodes"] = rng.integers(0, n_nodes, size)
        if height:
            data["heights"] = rng.uniform(-5, 5, size).round(4)
        if n_coeffs:
            data["coeffs"] = rng.uniform(0, 2, (size, n_coeffs)).round(4)
    return BoundarySegment(rng.integers(0, n_nodes, size), code, is_open, **data)


def _random_mesh(rng, codes, offset=0.0) -> Mesh:
    """Any triangles and boundary paths: the files must not care whether they make sense."""
    n = int(rng.integers(4, 12))
    segments = [
        _segment(rng, n, int(rng.choice(codes)), bool(rng.integers(2)))
        for _ in range(rng.integers(0, 6))
    ]
    return Mesh(
        nodes=(rng.uniform(-180, 180, (n, 2)) + offset).round(6),
        elements=np.array([rng.choice(n, 3, replace=False) for _ in range(rng.integers(1, 6))]),
        # Both files hold the open boundaries first.
        boundaries=tuple(sorted(segments, key=lambda s: not s.is_open)),
        bathymetry=rng.uniform(-9, 9, n).round(6),
    )


@pytest.mark.parametrize("offset", [0.0, 4.2e6], ids=["degrees", "utm"])
@pytest.mark.parametrize("fmt", FORMATS)
def test_random_meshes_come_back_unchanged(fmt, offset) -> None:
    """Open segments, repeated nodes and every kind of boundary code, all in one file."""
    write, read, _ = FORMATS[fmt]
    codes = [-1, 0, 1, 2, 10, 11, 20, 52]
    if fmt == "fort14":
        codes += WEIR_COLUMNS  # a Gmsh file has no place for their columns
    rng = np.random.default_rng(1)
    for case in range(150):
        mesh = _random_mesh(rng, codes, offset)
        back = read(io.StringIO(_text(write, mesh)))
        assert mesh.equals(back, atol=1e-8), case


def _damaged(rng, lines: list[str]) -> list[str]:
    """``lines`` with one line lost, repeated or changed, or the end cut off."""
    lines = list(lines)
    k = int(rng.integers(1, len(lines)))  # line 0 is a free title in fort.14
    tokens = lines[k].split()
    match rng.integers(6):
        case 0:
            del lines[k]
        case 1:
            lines.insert(k, lines[int(rng.integers(len(lines)))])
        case 2:
            del lines[k:]
        case 3:
            lines[k] = " ".join(tokens[:-1])
        case 4:
            lines[k] = " ".join([*tokens, "7"])
        case 5 if tokens:
            wrong = ["-1", "0", "99", "x", "1e3", "2.0", "", "3 3", "nan", "9" * 13, "9" * 20]
            tokens[int(rng.integers(len(tokens)))] = str(rng.choice(wrong))
            lines[k] = " ".join(tokens)
    return lines


@pytest.mark.parametrize("fmt", FORMATS)
def test_damaged_file_is_a_parse_error_or_a_usable_mesh(fmt) -> None:
    """No IndexError, KeyError or bare ValueError, and no node number out of range."""
    write, read, error = FORMATS[fmt]
    ids = np.array
    mesh = Mesh(
        nodes=np.array([[0, 0], [1.5, 0], [1.5, 1.25], [0, 1.25], [3, 3]]),
        elements=np.array([[0, 1, 2], [0, 2, 3], [2, 4, 3]]),
        boundaries=(
            BoundarySegment(ids([0, 1]), 0, True),
            BoundarySegment(ids([1, 2]), 0, False),
            BoundarySegment(
                ids([2, 4]), 24, False, back_nodes=ids([3, 0]), heights=np.array([1.5, 2.5]),
                coeffs=np.array([[0.25, 0.5], [0.75, 1.0]]),
            ),
            BoundarySegment(ids([4, 3, 0]), 1, False),
        ),
        bathymetry=np.array([1.0, 2, 3, 4, 5]),
    )
    rng = np.random.default_rng(3)
    outcomes = Counter()
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")  # weir data that no longer fits is reported and dropped
        lines = _text(write, mesh).splitlines()
        for _ in range(3000):
            text = "\n".join(_damaged(rng, lines))
            try:
                got = read(io.StringIO(text))
            except error:
                outcomes["error"] += 1
                continue
            except Exception as exc:
                raise AssertionError(f"{type(exc).__name__}: {exc}\n{text}") from exc
            outcomes["mesh"] += 1
            used = [got.elements.ravel()]
            for s in got.boundaries:
                used += [s.node_ids, *([] if s.back_nodes is None else [s.back_nodes])]
            used = np.concatenate(used)
            assert used.size == 0 or (used.min() >= 0 and used.max() < got.n_nodes), text
            # What the reader accepts, the writer can write and the reader reads again.
            assert got.equals(read(io.StringIO(_text(write, got))), atol=1e-6), text
    assert min(outcomes["error"], outcomes["mesh"]) > 300


def test_random_lines_are_neither_lost_nor_invented() -> None:
    """Lines of one Gmsh group are joined into paths, whatever graph they form."""
    nodes = "".join(f"{k} {k % 3} {k // 3} 0\n" for k in range(1, 9))
    rng = np.random.default_rng(2)
    for _ in range(400):
        n = int(rng.integers(3, 9))
        lines = [rng.choice(n, 2, replace=False) for _ in range(rng.integers(1, 12))]
        text = (
            "$MeshFormat\n2.2 0 8\n$EndMeshFormat\n"
            '$PhysicalNames\n1\n1 7 "land"\n$EndPhysicalNames\n'
            f"$Nodes\n8\n{nodes}$EndNodes\n$Elements\n{len(lines) + 1}\n1 2 2 1 1 1 2 4\n"
            + "".join(f"{k} 1 2 7 1 {a + 1} {b + 1}\n" for k, (a, b) in enumerate(lines, 2))
            + "$EndElements\n"
        )
        steps = Counter(
            frozenset(step)
            for s in read_msh(io.StringIO(text)).boundaries
            for step in pairwise(s.node_ids.tolist())
        )
        assert steps == Counter(frozenset(line.tolist()) for line in lines), text


@pytest.mark.parametrize("fmt", FORMATS)
@pytest.mark.parametrize("wrong", ["triangle", "segment", "paired node"])
def test_a_mesh_that_names_a_missing_node_is_not_written(fmt, wrong, tmp_path) -> None:
    """The reader would refuse the file, so the writer says it first and leaves no file."""
    write, _, _ = FORMATS[fmt]
    mesh = Mesh(
        nodes=np.array([[0.0, 0], [1, 0], [0, 1]]),
        elements=np.array([[0, 1, 3 if wrong == "triangle" else 2]]),
        boundaries=(
            BoundarySegment(np.array([0, 3 if wrong == "segment" else 1]), 0, False),
            BoundarySegment(
                np.array([0, 1]), 94, False, back_nodes=np.array([3 if wrong == "paired node" else 2, 1])
            ),
        ),
    )
    with pytest.raises(ValueError, match=r"names node 3, but the mesh has 3 nodes"):
        write(mesh, tmp_path / "mesh.txt")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("value", ["nan", "inf"])
def test_gmsh_node_without_a_place_is_refused(value) -> None:
    mesh = Mesh(nodes=np.array([[0.0, 0], [1, 0], [0, 1]]), elements=np.array([[0, 1, 2]]))
    text = _text(write_msh, mesh).replace("2 1.0000000000 ", f"2 {value} ")
    with pytest.raises(GmshParseError, match="finite x and y"):
        read_msh(io.StringIO(text))
