"""Weir, pipe and periodic boundary data in fort.14: kept on read, written back, never misplaced."""

from __future__ import annotations

import dataclasses
import io
import warnings
from pathlib import Path

import numpy as np
import pytest

import admesh
from admesh.api import BoundarySegment, BoundaryType, Domain, Mesh

WEIR_MESH = Path(__file__).parent / "fixtures/fort14/adcirc_examples/wetting_and_drying_test.14"

# Two unit squares, nodes 1 to 4 and 5 to 8, that face each other across a gap.
# Side 2-3 of the first square lies opposite side 5-8 of the second.
MESH_BLOCK = """two squares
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
"""

# IBTYPE -> land rows. All numbers differ, so a swapped row or column shows.
ROWS = {
    3: ["6 2.5 1.01", "7 2.75 1.02"],
    13: ["6 2.5 1.01", "7 2.75 1.02"],
    23: ["6 2.5 1.01", "7 2.75 1.02"],
    4: ["3 8 1.5 0.91 0.81", "2 5 1.25 0.92 0.82"],
    24: ["3 8 1.5 0.91 0.81", "2 5 1.25 0.92 0.82"],
    64: ["3 8 1.5 0.91 0.81", "2 5 1.25 0.92 0.82"],
    5: ["3 8 1.5 0.91 0.81 0.51 0.61 0.71", "2 5 1.25 0.92 0.82 0.52 0.62 0.72"],
    25: ["3 8 1.5 0.91 0.81 0.51 0.61 0.71", "2 5 1.25 0.92 0.82 0.52 0.62 0.72"],
    94: ["3 8", "2 5"],
}
COUNTED_TWICE = {4, 5, 24, 25, 64}


def _fort14(*segments: tuple[int, list[str]], nvel: int | None = None) -> str:
    if nvel is None:
        nvel = sum(len(rows) * (2 if code in COUNTED_TWICE else 1) for code, rows in segments)
    block = "".join(f"{len(rows)} {code}\n" + "\n".join(rows) + "\n" for code, rows in segments)
    return f"{MESH_BLOCK}{len(segments)}\n{nvel}\n{block}"


def _read(source: str) -> Mesh:
    """Read ``source``; a warning is an error."""
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        return admesh.read_fort14(io.StringIO(source))


def _written(mesh: Mesh) -> str:
    out = io.StringIO()
    admesh.write_fort14(mesh, out)
    return out.getvalue()


def _land_block(text: str) -> list[list[float]]:
    """NBOU, NVEL and every land row as numbers, comments dropped."""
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


# ---------------------------------------------------------------------------
# Read and write
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("code", ROWS)
def test_round_trip_returns_every_row(code) -> None:
    source = _fort14((code, ROWS[code]), (20, ["4", "1"]))
    mesh = _read(source)

    again = _written(mesh)

    assert _land_block(again) == _land_block(source)
    assert mesh.equals(_read(again))


def test_columns_land_in_the_right_fields() -> None:
    mesh = _read(_fort14((5, ROWS[5]), (23, ROWS[23]), (94, ROWS[94]), (20, ["4", "1"])))
    pipe, weir, periodic, plain = mesh.boundaries

    assert pipe.node_ids.tolist() == [2, 1]
    assert pipe.back_nodes.tolist() == [7, 4]  # 0-based
    assert pipe.heights.tolist() == [1.5, 1.25]
    assert pipe.coeffs.tolist() == [[0.91, 0.81, 0.51, 0.61, 0.71], [0.92, 0.82, 0.52, 0.62, 0.72]]
    assert weir.back_nodes is None
    assert weir.heights.tolist() == [2.5, 2.75]
    assert weir.coeffs.tolist() == [[1.01], [1.02]]
    assert periodic.back_nodes.tolist() == [7, 4]
    assert periodic.heights is None
    assert periodic.coeffs is None
    assert (plain.back_nodes, plain.heights, plain.coeffs) == (None, None, None)


def test_nvel_counts_pairs_twice_for_weirs_and_once_for_periodic_boundaries() -> None:
    source = _fort14((24, ROWS[24]), (94, ROWS[94]), (23, ROWS[23]))

    block = _land_block(_written(_read(source)))

    assert block == _land_block(source)
    assert block[:2] == [[3.0], [4.0 + 2.0 + 2.0]]


def test_real_weir_mesh_keeps_its_land_block() -> None:
    source = WEIR_MESH.read_text(encoding="utf-8")
    mesh = _read(source)

    again = _written(mesh)

    assert _land_block(again) == _land_block(source)
    assert _land_block(again)[1] == [403.0]
    assert mesh.equals(_read(again), atol=1e-6)


def test_numbers_survive_exactly_and_fortran_exponents_are_read() -> None:
    mesh = _read(_fort14((23, ["6 1.5D+00 0.1234567890123", "7 1e-9 3"])))

    (seg,) = _read(_written(mesh)).boundaries

    assert seg.heights.tolist() == [1.5, 1e-9]
    assert seg.coeffs.tolist() == [[0.1234567890123], [3.0]]


def test_comments_behind_the_columns_are_ignored() -> None:
    commented = [f"{row} ! crest 9.9" for row in ROWS[24]]

    mesh = _read(_fort14((24, commented)))

    assert mesh.equals(_read(_fort14((24, ROWS[24]))))


@pytest.mark.parametrize(
    "bad_row",
    ["2", "2 5", "2 5 1.25 0.92", "2 5 1.25 0.92 ! 0.82", "2 five 1.25 0.92 0.82", "2 99 1.25 0.92 0.82",
     "2 5 nan 0.92 0.82"],
    ids=["id-only", "no-height", "one-coefficient", "commented-out", "no-number", "no-such-node", "nan"],
)
def test_incomplete_rows_are_read_without_weir_data_and_reported(bad_row) -> None:
    source = _fort14((24, [ROWS[24][0], bad_row]), (23, ROWS[23]))

    with pytest.warns(UserWarning) as caught:
        mesh = admesh.read_fort14(io.StringIO(source))

    (warning,) = caught
    # 14 lines of nodes and elements, 2 for the open block, NBOU, NVEL, header, good row, bad row.
    assert "IBTYPE 24" in str(warning.message)
    assert "1 row" in str(warning.message)
    assert "line 21" in str(warning.message)
    assert warning.filename == __file__
    broken, intact = mesh.boundaries
    assert broken.node_ids.tolist() == [2, 1]
    assert (broken.back_nodes, broken.heights, broken.coeffs) == (None, None, None)
    assert intact.heights.tolist() == [2.5, 2.75]


@pytest.mark.parametrize("code", ROWS)
def test_code_without_its_data_is_written_as_node_ids_only(code) -> None:
    plain = _read(_fort14((20, ["2", "3"])))
    segment = BoundarySegment(np.array([1, 2], dtype=np.int64), code, False)
    mesh = dataclasses.replace(plain, boundaries=(segment,))

    text = _written(mesh)

    assert text.splitlines()[-5:] == ["1", "2", f"2 {code}", "2", "3"]
    # Such a file lacks columns that ADCIRC expects, so reading it is not silent.
    with pytest.warns(UserWarning, match=rf"2 rows .*IBTYPE {code}\).* line 20"):
        assert mesh.equals(admesh.read_fort14(io.StringIO(text)))


def test_numbers_behind_other_boundary_types_stay_comments() -> None:
    mesh = _read(_fort14((20, ["4 1.0 2.0", "1"]), (0, ["2 5 1.0 1.0 1.0", "3"])))

    assert mesh.equals(_read(_fort14((20, ["4", "1"]), (0, ["2", "3"]))))


# ---------------------------------------------------------------------------
# The segment itself
# ---------------------------------------------------------------------------

IDS = np.array([1, 2], dtype=np.int64)
BACK = np.array([4, 7], dtype=np.int64)
HEIGHTS = np.array([1.0, 2.0])


@pytest.mark.parametrize(
    ("code", "is_open", "data", "message"),
    [
        (24, False, {"back_nodes": BACK[:1], "heights": HEIGHTS, "coeffs": np.ones((2, 2))}, "back_nodes"),
        (24, False, {"back_nodes": BACK - 5, "heights": HEIGHTS, "coeffs": np.ones((2, 2))}, "negative"),
        (24, False, {"back_nodes": BACK, "heights": HEIGHTS[:1], "coeffs": np.ones((2, 2))}, "heights"),
        (24, False, {"back_nodes": BACK, "heights": HEIGHTS, "coeffs": np.ones((2, 5))}, r"coeffs .*\(2, 2\)"),
        (24, False, {"back_nodes": BACK, "heights": HEIGHTS}, "back_nodes, heights, coeffs together"),
        (23, False, {"back_nodes": BACK, "heights": HEIGHTS, "coeffs": np.ones((2, 1))}, "heights, coeffs together"),
        (94, False, {"back_nodes": BACK, "heights": HEIGHTS, "coeffs": np.ones((2, 1))}, "IBTYPE 94"),
        (BoundaryType.MAINLAND, False, {"heights": HEIGHTS}, "IBTYPE 1 "),
        (94, True, {"back_nodes": BACK}, "open"),
    ],
)
def test_data_that_does_not_fit_the_segment_is_refused(code, is_open, data, message) -> None:
    with pytest.raises(ValueError, match=message):
        BoundarySegment(IDS, code, is_open, **data)


def test_mesh_equality_sees_the_weir_data() -> None:
    mesh = _read(_fort14((24, ROWS[24])))
    (seg,) = mesh.boundaries
    others = [
        dataclasses.replace(seg, back_nodes=seg.back_nodes[::-1].copy()),
        dataclasses.replace(seg, heights=seg.heights + 0.1),
        dataclasses.replace(seg, coeffs=seg.coeffs[:, ::-1].copy()),
        BoundarySegment(seg.node_ids, seg.bc_type, seg.is_open),
    ]

    assert mesh.equals(dataclasses.replace(mesh, boundaries=(dataclasses.replace(seg),)))
    for other in others:
        assert not mesh.equals(dataclasses.replace(mesh, boundaries=(other,)))
        assert not dataclasses.replace(mesh, boundaries=(other,)).equals(mesh)


# ---------------------------------------------------------------------------
# Places that cannot keep the data
# ---------------------------------------------------------------------------


def _weir_file(tmp_path: Path) -> Path:
    path = tmp_path / "weir.14"
    path.write_text(_fort14((24, ROWS[24]), (94, ROWS[94]), (23, ROWS[23])), encoding="utf-8")
    return path


def test_the_warning_about_incomplete_rows_points_at_the_caller_of_a_loader(tmp_path) -> None:
    path = tmp_path / "weir.14"
    path.write_text(_fort14((24, [ROWS[24][0], "2 5"]), (23, ROWS[23])), encoding="utf-8")
    with pytest.warns(UserWarning) as caught:
        admesh.load_domain_from_fort14(path)
    assert [w.filename for w in caught if "unreadable columns" in str(w.message)] == [__file__]


@pytest.mark.parametrize(
    "step",
    [
        lambda path, mesh: Domain.from_mesh(mesh),
        lambda path, mesh: admesh.load_domain_from_fort14(path),
        lambda path, mesh: admesh.write_msh(mesh, io.StringIO()),
    ],
    ids=["from_mesh", "load_domain_from_fort14", "write_msh"],
)
def test_steps_that_lose_weirs_say_so_once(step, tmp_path) -> None:
    path = _weir_file(tmp_path)
    mesh = _read(path.read_text(encoding="utf-8"))

    with pytest.warns(UserWarning) as caught:
        step(path, mesh)

    (warning,) = caught
    assert "IBTYPE 23, 24, 94" in str(warning.message)
    assert warning.filename == __file__


def test_steps_are_silent_without_weirs(tmp_path) -> None:
    mesh = _read(_fort14((20, ["2", "3"]), (24, ["2 5 1.0 1.0 1.0"])))
    plain = dataclasses.replace(mesh, boundaries=mesh.boundaries[:1])
    path = tmp_path / "plain.14"
    admesh.write_fort14(plain, path)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        Domain.from_mesh(plain)
        admesh.load_domain_from_fort14(path)
        admesh.write_msh(plain, io.StringIO())


@pytest.mark.filterwarnings("ignore:triangulate\\(boundary='fixed'\\)")
def test_declared_weir_is_not_attached_to_nodes_the_new_mesh_lacks() -> None:
    square = dataclasses.replace(_read(_fort14((20, ["2", "3"]))), boundaries=())
    weir = BoundarySegment(IDS, 94, False, back_nodes=np.array([4, 100_000], dtype=np.int64))
    domain = dataclasses.replace(Domain.from_mesh(square), bc_segments=(weir,))

    with pytest.warns(UserWarning, match="max id 100000"):
        out = admesh.triangulate(domain, h_max=0.5)

    assert all(seg.back_nodes is None for seg in out.boundaries)
