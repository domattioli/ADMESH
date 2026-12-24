"""Tests for admesh.valence — edge-flip valence balancing.

Issue #27: balance node valence via edge flipping.
"""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from test_structural_fuzz import _random_rings

import admesh
from admesh.api import BoundarySegment, Mesh
from admesh.boundary_types import BoundaryType
from admesh.loaders import _domain_from_polygon
from admesh.valence import (
    BalanceConfig,
    BalanceResult,
    balance_valence_triangles,
    compute_valence,
    get_valence_report,
)


#: Allows flips that make bad triangles, so that these tests reach the other guards.
LOW_GATE = BalanceConfig(quality_gate=0.05)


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
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert isinstance(result, BalanceResult)

    def test_node_positions_unchanged(self):
        mesh = _make_grid_mesh()
        result = balance_valence_triangles(mesh, LOW_GATE)
        np.testing.assert_array_equal(result.mesh.nodes, mesh.nodes)

    def test_improves_overvalenced_center(self):
        """Fan-mesh center (valence=8) should be reduced toward 6."""
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh, LOW_GATE)
        val_after = compute_valence(result.mesh.elements)
        assert val_after[0] < 8

    def test_pct_at_ideal_improves_on_fan(self):
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert result.stats_after.pct_at_ideal >= result.stats_before.pct_at_ideal

    def test_element_count_preserved(self):
        """Edge flipping never creates or removes triangles."""
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert result.mesh.n_elements == mesh.n_elements

    def test_edges_flipped_positive_on_fan(self):
        """The over-valenced fan mesh should trigger at least one flip."""
        mesh = _make_fan_mesh()
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert result.edges_flipped >= 1

    def test_boundary_nodes_mask_respected(self):
        """With perimeter as boundary, those nodes are excluded from improvement metric."""
        mesh = _make_grid_mesh(with_boundary=True)
        result = balance_valence_triangles(mesh, LOW_GATE)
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
        result = balance_valence_triangles(mesh, LOW_GATE)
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
        result = balance_valence_triangles(mesh, LOW_GATE)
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
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert result.edges_flipped == 1  # a legal flip must still happen
        assert compute_valence(result.mesh.elements)[4] == 4
        assert (_signed_areas(result.mesh) > 0).all()
        _assert_same_region(mesh, result.mesh)

    def test_reflex_quad_is_not_flipped(self):
        """Segment 3-4 passes outside node 1, so the flip would overlap."""
        mesh = _make_valence3_mesh(tip=(7.0, -2.0))
        assert (_signed_areas(mesh) > 0).all()
        result = balance_valence_triangles(mesh, LOW_GATE)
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
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert (_signed_areas(result.mesh) > 0).all()
        _assert_same_region(mesh, result.mesh)

    def test_two_flips_in_one_pass_never_make_the_same_edge(self, monkeypatch):
        """Quads 0-2-1-3 and 0-4-1-5 share opposite nodes 0 and 1.

        Both flips want edge 0-1 in the same pass. Two such quads overlap, so
        this needs an input with two sheets, but edge 0-1 must still not end
        up with four triangles.
        """
        nodes = np.array(
            [[-1, 0], [1, 0], [0, -1], [0, 1], [0, -2], [0, 2]], dtype=np.float64
        )
        elements = np.array([[2, 3, 0], [3, 2, 1], [4, 5, 0], [5, 4, 1]], dtype=np.int64)
        mesh = Mesh(nodes=nodes, elements=elements)
        # Nodes 0 and 1 lie on the rim. Count them as interior: that makes both flips wanted.
        monkeypatch.setattr("admesh.valence._boundary_mask", lambda m: np.arange(m.n_nodes) > 1)
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert result.edges_flipped == 1
        assert _edge_counts(result.mesh)[(0, 1)] == 2
        assert (_signed_areas(result.mesh) > 0).all()

    @pytest.mark.parametrize("on_line", [0.5, 1.0 / 3.0, 0.7])
    def test_flat_flip_is_refused_near_and_far_from_the_origin(self, on_line):
        """Node 1 lies on segment 3-4, so the flip would make a flat triangle.

        At UTM coordinates rounding moves node 1 off the segment by about
        1e-10, to either side. That must not turn the flip into a legal one.
        The quality gate is off here because it would hide the difference.
        """
        base = _make_valence3_mesh(tip=(4.0, 4.0))
        nodes = base.nodes.copy()
        nodes[3] = nodes[4] + (nodes[1] - nodes[4]) / on_line
        cfg = BalanceConfig(quality_gate=0.0)
        for shift in ((0.0, 0.0), (4.5e5, 4.1e6), (123456.789, 987654.321), (-7.1e5, 3.3e5)):
            mesh = Mesh(
                nodes=nodes + np.array(shift),
                elements=base.elements,
                boundaries=base.boundaries,
            )
            assert balance_valence_triangles(mesh, cfg).edges_flipped == 0, shift

    @pytest.mark.parametrize("gate", [0.05, 0.0])
    def test_same_flips_at_utm_coordinates(self, gate):
        """A shifted copy of a jittered grid gets exactly the same flips."""
        n = 12
        rng = np.random.default_rng(3)
        x, y = np.meshgrid(np.arange(n), np.arange(n))
        nodes = np.column_stack([x.ravel(), y.ravel()]).astype(np.float64)
        inner = (nodes > 0).all(axis=1) & (nodes < n - 1).all(axis=1)
        # Leave half of the nodes on the grid: collinear triples are common.
        moved = inner & (rng.random(n * n) < 0.5)
        nodes[moved] += rng.uniform(-0.2, 0.2, (int(moved.sum()), 2))
        elements = []
        for j in range(n - 1):
            for i in range(n - 1):
                p, q, r, s = j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i
                if rng.random() < 0.5:
                    elements += [[p, q, r], [p, r, s]]
                else:
                    elements += [[p, q, s], [q, r, s]]
        mesh = Mesh(nodes=nodes, elements=np.array(elements, dtype=np.int64))
        cfg = BalanceConfig(quality_gate=gate)
        near = balance_valence_triangles(mesh, cfg)
        assert near.edges_flipped > 10
        _assert_same_region(mesh, near.mesh)
        for shift in ((4.5e5, 4.1e6), (123456.789, 987654.321)):
            moved_mesh = Mesh(nodes=nodes + np.array(shift), elements=mesh.elements)
            far = balance_valence_triangles(moved_mesh, cfg)
            np.testing.assert_array_equal(far.mesh.elements, near.mesh.elements)
            assert (_signed_areas(far.mesh) > 0).all()

    def test_clockwise_mesh_keeps_its_order(self):
        """The flip follows the input order instead of mixing both orders."""
        base = _make_valence3_mesh(tip=(4.0, 4.0))
        mesh = Mesh(
            nodes=base.nodes,
            elements=base.elements[:, ::-1].copy(),
            boundaries=base.boundaries,
        )
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert result.edges_flipped == 1
        assert (_signed_areas(result.mesh) < 0).all()

    def test_pair_with_mixed_order_is_not_flipped(self):
        """A pair that already mixes both orders has no order to keep."""
        base = _make_valence3_mesh(tip=(4.0, 4.0))
        elements = base.elements.copy()
        elements[3] = elements[3, ::-1]
        mesh = Mesh(nodes=base.nodes, elements=elements, boundaries=base.boundaries)
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert result.edges_flipped == 0
        np.testing.assert_array_equal(result.mesh.elements, elements)

    @pytest.mark.filterwarnings("ignore:.*input boundary has edges down to")
    def test_random_meshes_stay_valid(self):
        """Meshes after one solver step: thin triangles next to holes and sharp corners."""
        flips = 0
        for seed in range(40):
            rings, h = _random_rings(seed)
            mesh = admesh.triangulate(
                _domain_from_polygon(rings), h_max=min(h, 0.2), max_iter=1, seed=0,
                quality_gate=(0.0, 0.0),
            )
            result = balance_valence_triangles(mesh)
            assert (_signed_areas(result.mesh) > 0).all(), seed
            _assert_same_region(mesh, result.mesh)

            interior = np.setdiff1d(
                np.arange(mesh.n_nodes), np.concatenate([s.node_ids for s in mesh.boundaries])
            )
            before, after = (
                np.abs(np.bincount(m.elements.ravel(), minlength=mesh.n_nodes)[interior] - 6).sum()
                for m in (mesh, result.mesh)
            )
            assert after <= before - result.edges_flipped, seed  # every flip pays off
            flips += result.edges_flipped

            # Degrees, metres or millimetres: the same flips.
            for unit in (1e-7, 1e5):
                scaled = balance_valence_triangles(replace(mesh, nodes=mesh.nodes * unit))
                np.testing.assert_array_equal(scaled.mesh.elements, result.mesh.elements)
        assert flips > 0

    def test_real_mesh_stays_valid(self):
        """Block_O (2811 nodes): flips happen and every triangle stays valid."""
        path = Path(__file__).parent / "fixtures" / "meshes" / "Block_O.14"
        mesh = admesh.read_fort14(path)
        result = balance_valence_triangles(mesh, LOW_GATE)
        assert result.edges_flipped > 0
        assert result.stats_after.pct_at_ideal > result.stats_before.pct_at_ideal
        assert (_signed_areas(result.mesh) > 0).all()
        _assert_same_region(mesh, result.mesh)


def test_unused_last_node():
    """An unused last node counts like any other unused node: valence 0."""
    base = _make_valence3_mesh(tip=(4.0, 4.0))
    mesh = Mesh(
        nodes=np.vstack([base.nodes, [[9.0, 9.0]]]),
        elements=base.elements,
        boundaries=base.boundaries,
    )
    result = balance_valence_triangles(mesh, LOW_GATE)
    np.testing.assert_array_equal(
        result.mesh.elements, balance_valence_triangles(base).mesh.elements
    )
    assert result.stats_before.min_val == 0
    assert "Min/Mean/Max   : 0/1.50/3" in get_valence_report(mesh)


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


@pytest.mark.parametrize("named", [True, False])
def test_rim_nodes_are_not_interior_even_if_no_segment_names_them(named):
    """A mesh from a file without boundary lines has a rim but no segments."""
    mesh = _make_grid_mesh(with_boundary=True)
    if not named:
        mesh = Mesh(nodes=mesh.nodes, elements=mesh.elements)
    on_rim = np.unique([edge for edge, n in _edge_counts(mesh).items() if n == 1])

    assert f"Interior nodes : {mesh.n_nodes - len(on_rim)}\n" in get_valence_report(mesh)
    result = balance_valence_triangles(mesh, LOW_GATE)
    assert result.stats_before.min_val >= 4  # a corner of the grid has 1 or 2 triangles
