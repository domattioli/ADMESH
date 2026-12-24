"""Tests for admesh.valence — edge-flip valence balancing.

Issue #27: balance node valence via edge flipping.
"""

from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pytest

import admesh
from admesh.api import BoundarySegment, Mesh
from admesh.boundary_types import BoundaryType
from admesh.valence import (
    BalanceConfig,
    BalanceResult,
    balance_valence_triangles,
    compute_valence,
    get_valence_report,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_grid_mesh(with_boundary: bool = False) -> Mesh:
    """Return a 3x3 node grid mesh (8 triangles).

    Center node 4 already has ideal valence 6.  Corner nodes have valence <= 2.
    The mesh has no boundary segments by default so all 9 nodes are treated
    as interior during valence balancing.
    """
    nodes = np.array(
        [
            [0.0, 0.0], [1.0, 0.0], [2.0, 0.0],  # row 0
            [0.0, 1.0], [1.0, 1.0], [2.0, 1.0],  # row 1
            [0.0, 2.0], [1.0, 2.0], [2.0, 2.0],  # row 2
        ],
        dtype=np.float64,
    )
    elements = np.array(
        [
            [0, 1, 4], [0, 4, 3],  # lower-left cell
            [1, 2, 5], [1, 5, 4],  # lower-right cell
            [3, 4, 7], [3, 7, 6],  # upper-left cell
            [4, 5, 8], [4, 8, 7],  # upper-right cell
        ],
        dtype=np.int64,
    )
    if not with_boundary:
        return Mesh(nodes=nodes, elements=elements)

    perimeter = np.array([0, 1, 2, 5, 8, 7, 6, 3], dtype=np.int64)
    seg = BoundarySegment(
        node_ids=perimeter,
        bc_type=BoundaryType.MAINLAND,
        is_open=False,
    )
    return Mesh(nodes=nodes, elements=elements, boundaries=(seg,))


def _make_fan_mesh() -> Mesh:
    """Return a fan mesh: center node surrounded by 8 triangles (valence 8).

    Node 0 (center) has valence 8 (over-valenced vs ideal 6).
    Nodes 1-8 (ring) each have valence 2 (under-valenced).
    No boundary segments -- all nodes treated as interior.
    At least one edge flip should reduce center valence toward 6.
    """
    # 8 ring nodes (not 9) so nodes 0..8 are exactly 9 total
    angles = np.linspace(0, 2 * np.pi, 8, endpoint=False)
    ring = np.stack([np.cos(angles), np.sin(angles)], axis=1)
    nodes = np.vstack([[[0.0, 0.0]], ring]).astype(np.float64)  # shape (9, 2)
    elements = np.array(
        [[0, i, i % 8 + 1] for i in range(1, 9)],
        dtype=np.int64,
    )
    return Mesh(nodes=nodes, elements=elements)


# ---------------------------------------------------------------------------
# compute_valence
# ---------------------------------------------------------------------------

class TestComputeValence:
    def test_empty(self):
        val = compute_valence(np.zeros((0, 3), dtype=np.int64))
        assert val.shape == (0,)

    def test_known_grid_valences(self):
        mesh = _make_grid_mesh()
        val = compute_valence(mesh.elements)
        assert val.dtype == np.int32
        assert len(val) == 9
        # center node (4) has ideal valence 6
        assert val[4] == 6
        # corner nodes have low valence
        for corner in [0, 2, 6, 8]:
            assert val[corner] <= 2

    def test_fan_center_valence(self):
        mesh = _make_fan_mesh()
        val = compute_valence(mesh.elements)
        assert val[0] == 8   # center over-valenced
        for i in range(1, 9):
            assert val[i] == 2  # ring under-valenced

    def test_single_triangle(self):
        elems = np.array([[0, 1, 2]], dtype=np.int64)
        val = compute_valence(elems)
        assert val.tolist() == [1, 1, 1]


# ---------------------------------------------------------------------------
# balance_valence_triangles
# ---------------------------------------------------------------------------

class TestBalanceValenceTriangles:
    def test_returns_balance_result(self):
        mesh = _make_grid_mesh()
        result = balance_valence_triangles(mesh)
        assert isinstance(result, BalanceResult)

    def test_node_positions_unchanged(self):
        mesh = _make_grid_mesh()
        result = balance_valence_triangles(mesh)
        np.testing.assert_array_equal(result.mesh.nodes, mesh.nodes)

    def test_improves_overvalenced_center(self):
        """Fan-mesh center (valence=8) should be reduced toward 6."""
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh)
        val_after = compute_valence(result.mesh.elements)
        assert val_after[0] < 8

    def test_pct_at_ideal_improves_on_fan(self):
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh)
        assert result.stats_after.pct_at_ideal >= result.stats_before.pct_at_ideal

    def test_element_count_preserved(self):
        """Edge flipping never creates or removes triangles."""
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh)
        assert result.mesh.n_elements == mesh.n_elements

    def test_edges_flipped_positive_on_fan(self):
        """The over-valenced fan mesh should trigger at least one flip."""
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh)
        assert result.edges_flipped >= 1

    def test_boundary_nodes_mask_respected(self):
        """With perimeter as boundary, those nodes are excluded from improvement metric."""
        mesh = _make_grid_mesh(with_boundary=True)
        result = balance_valence_triangles(mesh)
        # Boundary node positions must be identical
        bnd_ids = mesh.boundaries[0].node_ids
        np.testing.assert_array_equal(
            result.mesh.nodes[bnd_ids], mesh.nodes[bnd_ids]
        )

    def test_already_balanced_converges(self):
        """A single equilateral triangle needs no flips."""
        s = 3.0 ** 0.5 / 2.0
        nodes = np.array([[0, 0], [1, 0], [0.5, s]], dtype=np.float64)
        elems = np.array([[0, 1, 2]], dtype=np.int64)
        mesh = Mesh(nodes=nodes, elements=elems)
        result = balance_valence_triangles(mesh)
        assert result.edges_flipped == 0
        assert result.converged

    def test_quality_gate_respected(self):
        """Very strict quality gate (1.0) should block all flips."""
        mesh = _make_grid_mesh()
        cfg = BalanceConfig(quality_gate=1.0)
        result = balance_valence_triangles(mesh, config=cfg)
        assert result.edges_flipped == 0

    def test_custom_config_max_iterations(self):
        mesh = _make_grid_mesh()
        cfg = BalanceConfig(max_iterations=1)
        result = balance_valence_triangles(mesh, config=cfg)
        assert result.iterations <= 1

    def test_output_mesh_quality_populated(self):
        """The returned mesh should have a quality array."""
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh)
        assert result.mesh.quality is not None
        assert len(result.mesh.quality) == mesh.n_elements


# ---------------------------------------------------------------------------
# Structural validity of the balanced mesh
# ---------------------------------------------------------------------------

def _signed_areas(mesh: Mesh) -> np.ndarray:
    """Signed triangle areas; positive means counter-clockwise."""
    p = mesh.nodes[mesh.elements]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    return 0.5 * (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])


def _edge_counts(mesh: Mesh) -> dict[tuple[int, int], int]:
    """Number of triangles on each undirected edge."""
    t = mesh.elements
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    edges, counts = np.unique(e, axis=0, return_counts=True)
    return {(int(a), int(b)): int(c) for (a, b), c in zip(edges, counts)}


def _assert_same_region(before: Mesh, after: Mesh) -> None:
    """The triangles of *after* tile the region of *before* without overlap."""
    rim = {e for e, c in _edge_counts(before).items() if c == 1}
    counts = _edge_counts(after)
    assert max(counts.values()) <= 2
    assert {e for e, c in counts.items() if c == 1} == rim
    assert np.abs(_signed_areas(after)).sum() == pytest.approx(
        np.abs(_signed_areas(before)).sum(), rel=1e-12
    )


def _make_valence3_mesh(tip: tuple[float, float]) -> Mesh:
    """Smallest mesh where the default config wants a flip (5 nodes, 4 triangles).

    Interior node 4 has valence 3 inside triangle (0, 1, 2). Triangle (2, 1, 3)
    with apex *tip* sits outside edge 1-2. Flipping 1-2 to 3-4 lifts node 4 to
    valence 4. *tip* decides whether the quad 4-1-3-2 is convex.
    """
    nodes = np.array([[0, 0], [4, 0], [0, 4], tip, [1, 1]], dtype=np.float64)
    elements = np.array([[0, 1, 4], [1, 2, 4], [2, 0, 4], [2, 1, 3]], dtype=np.int64)
    seg = BoundarySegment(
        node_ids=np.array([0, 1, 3, 2], dtype=np.int64),
        bc_type=BoundaryType.MAINLAND,
        is_open=False,
    )
    return Mesh(nodes=nodes, elements=elements, boundaries=(seg,))


class TestFlipsKeepMeshValid:
    def test_flip_keeps_counter_clockwise_order(self):
        mesh = _make_valence3_mesh(tip=(4.0, 4.0))
        result = balance_valence_triangles(mesh)
        assert result.edges_flipped == 1  # a legal flip must still happen
        assert compute_valence(result.mesh.elements)[4] == 4
        assert (_signed_areas(result.mesh) > 0).all()
        _assert_same_region(mesh, result.mesh)

    def test_reflex_quad_is_not_flipped(self):
        """Segment 3-4 passes outside node 1, so the flip would overlap."""
        mesh = _make_valence3_mesh(tip=(7.0, -2.0))
        assert (_signed_areas(mesh) > 0).all()
        result = balance_valence_triangles(mesh)
        assert result.edges_flipped == 0
        np.testing.assert_array_equal(result.mesh.elements, mesh.elements)

    def test_flip_never_duplicates_an_existing_edge(self):
        """Node 7 has valence 3 inside triangle (0, 1, 2) of a hexagon fan.

        Flipping 0-7 would create 1-2, which is already a rim edge, and would
        list triangle (1, 2, 7) twice.
        """
        ang = np.arange(6) * np.pi / 3
        ring = np.column_stack([np.cos(ang), np.sin(ang)])
        nodes = np.vstack([[[0.0, 0.0]], ring, [(ring[0] + ring[1]) / 3]])
        elements = np.array(
            [[7, 0, 1], [1, 2, 7], [2, 0, 7]]
            + [[0, k, k % 6 + 1] for k in range(2, 7)],
            dtype=np.int64,
        )
        mesh = Mesh(nodes=nodes, elements=elements)
        result = balance_valence_triangles(mesh)
        assert (_signed_areas(result.mesh) > 0).all()
        _assert_same_region(mesh, result.mesh)

    def test_real_mesh_stays_valid(self):
        """Block_O (2811 nodes): flips happen and every triangle stays valid."""
        path = Path(__file__).parent / "fixtures" / "meshes" / "Block_O.14"
        mesh = admesh.read_fort14(path)
        result = balance_valence_triangles(mesh)
        assert result.edges_flipped > 0
        assert result.stats_after.pct_at_ideal > result.stats_before.pct_at_ideal
        assert (_signed_areas(result.mesh) > 0).all()
        _assert_same_region(mesh, result.mesh)


def test_quickstart_valence_snippet_runs():
    """The valence code block in docs/quickstart.md runs as written."""
    page = Path(__file__).parents[1] / "docs" / "quickstart.md"
    if not page.exists():
        pytest.skip("docs/quickstart.md not present (installed-package run)")
    section = page.read_text(encoding="utf-8").split("## Valence balancing", 1)[1]
    code = re.search(r"```python\n(.*?)```", section, re.DOTALL).group(1)
    exec(code, {"admesh": admesh, "mesh": _make_valence3_mesh(tip=(4.0, 4.0))})  # noqa: S102


# ---------------------------------------------------------------------------
# get_valence_report
# ---------------------------------------------------------------------------

class TestGetValenceReport:
    def test_returns_string(self):
        mesh = _make_grid_mesh()
        report = get_valence_report(mesh)
        assert isinstance(report, str)

    def test_contains_ideal_line(self):
        mesh = _make_grid_mesh()
        report = get_valence_report(mesh)
        assert "ideal=6" in report

    def test_contains_at_ideal_percentage(self):
        mesh = _make_grid_mesh()
        report = get_valence_report(mesh)
        assert "At ideal" in report

    def test_custom_ideal_valence(self):
        mesh = _make_grid_mesh()
        cfg = BalanceConfig(ideal_valence=4)
        report = get_valence_report(mesh, config=cfg)
        assert "ideal=4" in report
