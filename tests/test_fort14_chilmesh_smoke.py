"""Optional chilmesh-installed smoke test (T033).

Skips cleanly when chilmesh is not on the dev machine. When it is
installed, exercise ``chilmesh.CHILmesh.read_from_fort14`` against an
admesh2D-produced file and confirm boundary structure matches.

Layered as a separate file (not glued into ``test_fort14_chilmesh_compat.py``)
so collection in vanilla CI is unaffected.

Relationship to ``test_fort14_chilmesh_compat.py`` (per audit #75):
- This file is the **real third-party interop** lane — requires
  ``chilmesh`` installed, hits its ``read_from_fort14`` reader, exits
  cleanly when the dep is missing.
- ``test_fort14_chilmesh_compat.py`` is the **self-consistency proxy**
  lane — uses only admesh's own reader/writer; runs in vanilla CI
  and asserts the round-trip preserves boundary identity. The
  hypothesis is that a clean self-consistent file is also chilmesh-
  readable, but we verify the second leg here when chilmesh is
  available.

Keep both: they cover different failure modes.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from admesh import BoundarySegment, BoundaryType, Mesh

# Skip the whole module when chilmesh isn't importable.
chilmesh = pytest.importorskip("chilmesh")


def _hand_built_mesh() -> Mesh:
    nodes = np.array(
        [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]], dtype=np.float64
    )
    elements = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)
    seg_open = BoundarySegment(
        node_ids=np.array([0, 1], dtype=np.int64),
        bc_type=BoundaryType.OPEN,
        is_open=True,
    )
    seg_main = BoundarySegment(
        node_ids=np.array([1, 2, 3, 0], dtype=np.int64),
        bc_type=BoundaryType.MAINLAND,
        is_open=False,
    )
    return Mesh(
        nodes=nodes, elements=elements, boundaries=(seg_open, seg_main),
    )


def test_chilmesh_can_read_admesh_output(tmp_path):
    """admesh writes → chilmesh reads → node/element counts agree."""
    mesh = _hand_built_mesh()
    out = tmp_path / "admesh_out.14"
    mesh.to_fort14(out)

    cm = chilmesh.CHILmesh.read_from_fort14(str(out))

    points = np.asarray(cm.points)
    connectivity = np.asarray(cm.connectivity_list)
    assert points.shape[0] == mesh.n_nodes
    assert connectivity.shape[0] == mesh.n_elements

    # Node coordinates round-trip (first two columns are x, y).
    np.testing.assert_allclose(points[:, :2], mesh.nodes, atol=1e-9)


def _deep_mesh() -> Mesh:
    """10 m of water at one corner, dry land at another, an open and a land boundary."""
    mesh = _hand_built_mesh()
    return Mesh(
        nodes=mesh.nodes, elements=mesh.elements, boundaries=mesh.boundaries,
        bathymetry=np.array([-10.0, -2.5, 1.25, 0.0]),
    )


def test_a_chilmesh_gmsh_file_keeps_its_depth_down_to_fort14(tmp_path):
    """CHILmesh .msh, read by ADMESH, written as fort.14: 10 m deep stays 10."""
    from admesh import read_fort14, read_msh, write_fort14

    mesh = _deep_mesh()
    points = np.column_stack([mesh.nodes, [10.0, 2.5, -1.25, 0.0]])  # depth, positive down
    chilmesh.CHILmesh(connectivity=mesh.elements, points=points).write_to_msh(
        str(tmp_path / "c.msh"), version="2.2"
    )
    with pytest.warns(UserWarning, match="does not say whether node z is depth"):
        loud = read_msh(tmp_path / "c.msh")
    back = read_msh(tmp_path / "c.msh", z="depth")
    assert loud.equals(back)
    np.testing.assert_allclose(back.bathymetry, mesh.bathymetry)
    write_fort14(back, tmp_path / "c.14")
    np.testing.assert_allclose(read_fort14(tmp_path / "c.14").bathymetry, mesh.bathymetry)
    again = chilmesh.CHILmesh.read_from_fort14(tmp_path / "c.14")
    np.testing.assert_allclose(again.points[:, 2], points[:, 2])


@pytest.mark.parametrize("fmt", ["fort14", "msh"])
def test_chilmesh_reads_the_same_depth_from_both_formats(tmp_path, fmt):
    from admesh import write_fort14, write_msh

    mesh = _deep_mesh()
    if fmt == "msh":
        write_msh(mesh, tmp_path / "m.msh")
        got = chilmesh.CHILmesh.read_from_msh(str(tmp_path / "m.msh"))
    else:
        write_fort14(mesh, tmp_path / "m.14")
        got = chilmesh.CHILmesh.read_from_fort14(tmp_path / "m.14")
    np.testing.assert_allclose(got.points[:, 2], [10.0, 2.5, -1.25, 0.0])


def test_the_adapter_gives_what_chilmesh_reads_from_the_file(tmp_path):
    from admesh import write_fort14
    from admesh.viz import to_chilmesh

    mesh = _deep_mesh()
    write_fort14(mesh, tmp_path / "m.14")
    read = chilmesh.CHILmesh.read_from_fort14(tmp_path / "m.14")
    # CHILmesh reads the open boundaries first, in whatever order the mesh has them.
    made = to_chilmesh(replace(mesh, boundaries=mesh.boundaries[::-1]))
    np.testing.assert_allclose(made.points, read.points)
    assert made.boundaries_present == read.boundaries_present
    assert len(made.boundary_segments) == len(read.boundary_segments) == 2
    for a, b in zip(made.boundary_segments, read.boundary_segments):
        assert (a["kind"], a["ibtype"]) == (b["kind"], b["ibtype"])
        np.testing.assert_array_equal(a["nodes"], b["nodes"])
    # Depth is not a third dimension for the shape of an element.
    flat = to_chilmesh(_hand_built_mesh())
    np.testing.assert_allclose(made.elem_quality()[0], flat.elem_quality()[0])
