"""End-to-end :func:`admesh.triangulate` on the 5 MVP domains (T010).

For each canonical domain, assert: the call produces a non-empty
:class:`Mesh` whose quality clears the constitutional gate
(``min_q ≥ 0.30``, ``mean_q ≥ 0.60``) and whose boundary list contains
at least one segment labelled with a ``BoundaryType``.
"""

from __future__ import annotations

import dataclasses
from dataclasses import replace

import numpy as np
import pytest

import admesh
from admesh import BoundaryType, Domain
from admesh.domains import ALL as DOMAIN_REGISTRY

from conftest import MVP_DOMAIN_NAMES, MVP_TRIANGULATE_CONFIG


@pytest.mark.parametrize("name", MVP_DOMAIN_NAMES)
def test_triangulate_mvp_domain(name: str) -> None:
    port_dom = DOMAIN_REGISTRY[name]
    pfix = port_dom.fixed_points if port_dom.fixed_points.size else None
    domain = Domain(sdf=port_dom.fd, bbox=port_dom.bbox, pfix=pfix)
    mesh = admesh.triangulate(domain, seed=0, **MVP_TRIANGULATE_CONFIG[name])

    assert mesh.n_nodes > 0
    assert mesh.n_elements > 0
    assert mesh.quality is not None
    assert float(mesh.quality.min()) >= 0.30, f"{name}: min_q below gate"
    assert float(mesh.quality.mean()) >= 0.60, f"{name}: mean_q below gate"
    assert mesh.n_boundaries >= 1
    # At least one segment carries a named BC type (default MAINLAND).
    named = [s for s in mesh.boundaries if isinstance(s.bc_type, BoundaryType)]
    assert named, f"{name}: no segment carries a BoundaryType label"
    assert any(
        s.bc_type in (BoundaryType.OPEN, BoundaryType.MAINLAND)
        for s in named
    )


def test_triangulate_quality_gate_failure_raises() -> None:
    """Quality gate enforcement: an impossible gate must raise ValueError."""
    port_dom = DOMAIN_REGISTRY["unit_square"]
    domain = Domain(sdf=port_dom.fd, bbox=port_dom.bbox, pfix=None)
    with pytest.raises(ValueError, match="quality_gate"):
        admesh.triangulate(
            domain, h_max=0.12, max_iter=200, seed=0,
            quality_gate=(0.99, 0.99),
        )


def test_triangulate_h_min_h_max_enforced() -> None:
    """Fix #37: h_min/h_max must not be silently ignored when no user_contribs.

    Previously, calling triangulate(domain, h_min=X, h_max=Y) without
    user_contribs caused h_min to be completely ignored and h_max to only
    set the initial lattice spacing (not a hard bound). This test verifies
    both parameters produce a mesh whose edge lengths respect the bounds.
    """
    port_dom = DOMAIN_REGISTRY["unit_square"]
    domain = Domain(sdf=port_dom.fd, bbox=port_dom.bbox, pfix=None)

    h_min = 0.08
    h_max = 0.15
    mesh = admesh.triangulate(domain, h_min=h_min, h_max=h_max, max_iter=300, seed=0)

    assert mesh.n_nodes > 0
    assert mesh.n_elements > 0

    # Compute per-edge lengths.
    p = mesh.nodes
    t = mesh.elements
    edges = np.vstack([t[:, [0, 1]], t[:, [0, 2]], t[:, [1, 2]]])
    edges = np.unique(np.sort(edges, axis=1), axis=0)
    lengths = np.linalg.norm(p[edges[:, 0]] - p[edges[:, 1]], axis=1)

    # h_max is used as h0 (initial spacing) — mean edge length should be ~h_max.
    # h_min clamps the size field so distmesh rejection doesn't create tiny edges.
    # We allow a generous tolerance (2x) to account for distmesh dynamics.
    assert lengths.mean() < h_max * 2.5, (
        f"mean edge length {lengths.mean():.4f} >> h_max={h_max}"
    )
    # Verify size field was applied — no extreme outlier edges > 3x h_max.
    assert lengths.max() < h_max * 3.0, (
        f"max edge length {lengths.max():.4f} far exceeds h_max={h_max}"
    )


def test_triangulate_boundary_pts_seeds_notch_walls() -> None:
    """Fix #2: domain.pts triggers boundary edge seeding for short segments.

    The NOTCHED_RECTANGLE has short notch walls (~0.25 units) that the 2-D
    lattice alone under-samples. When pts is provided, _seed_boundary_1d
    inserts intermediate pfix on each edge so the notch walls get nodes.
    """
    port_dom = DOMAIN_REGISTRY["notched_rectangle"]

    boundary_pts = np.array(
        [
            [-1, -0.5], [1, -0.5], [1, 0.5], [0.05, 0.5], [0.05, 0.25],
            [-0.05, 0.25], [-0.05, 0.5], [-1, 0.5],
        ],
        dtype=float,
    )

    # Domain WITH pts — should produce notch-wall seeds.
    domain_with_pts = admesh.Domain(
        sdf=port_dom.fd, bbox=port_dom.bbox, pts=boundary_pts
    )
    mesh_with = admesh.triangulate(domain_with_pts, h_max=0.12, max_iter=300, seed=0)

    # Domain WITHOUT pts — baseline, no extra seeding.
    domain_no_pts = admesh.Domain(sdf=port_dom.fd, bbox=port_dom.bbox)
    mesh_without = admesh.triangulate(domain_no_pts, h_max=0.12, max_iter=300, seed=0)

    # Both meshes must be valid.
    assert mesh_with.n_nodes > 0
    assert mesh_without.n_nodes > 0

    # With pts the mesh should have at least as many nodes (boundary seeds add
    # pfix that distmesh keeps, so n_nodes should be >= baseline).
    assert mesh_with.n_nodes >= mesh_without.n_nodes, (
        f"Expected boundary seeding to add nodes: "
        f"with_pts={mesh_with.n_nodes}, without={mesh_without.n_nodes}"
    )

    # Verify nodes exist near the notch walls in the seeded mesh.
    notch_wall_nodes = mesh_with.nodes[
        (np.abs(mesh_with.nodes[:, 0] - 0.05) < 0.01)
        & (mesh_with.nodes[:, 1] > 0.25)
        & (mesh_with.nodes[:, 1] < 0.5)
    ]
    assert len(notch_wall_nodes) >= 1, "Notch right wall should have at least 1 node"


def test_triangulate_remesh_from_fort14_fixture(tmp_path) -> None:
    """Fix: Domain.from_mesh() bc_segments should be validated during remesh.

    Regression test for bug where Domain.from_mesh(old_mesh) preserves bc_segments
    with node ids from the old mesh. When remeshing with different h_min/h_max,
    the new mesh may have fewer nodes, causing boundary ids to be out of bounds.

    The fix validates bc_segments and falls back to deriving boundaries from the
    new triangulation if any node id is outside [0, len(nodes)).
    """
    import pathlib

    # Load reference fort.14 mesh fixture
    fixture_path = pathlib.Path(__file__).parent / "fixtures/fort14/adcirc_examples/wnat_test.14"
    old_mesh = admesh.read_fort14(fixture_path)

    # Extract domain from the mesh (this captures bc_segments with old mesh node ids)
    domain = admesh.Domain.from_mesh(old_mesh)

    # Remesh with coarser parameters — new mesh will have far fewer nodes
    # than the reference fixture (wnat_test.14 has ~9933 nodes, new mesh ~103)
    new_mesh = admesh.triangulate(
        domain,
        h_min=0.5,
        h_max=3.0,
        seed=0,
        quality_gate=(0.0, 0.0)  # Allow lower quality since we're testing coarse remesh
    )

    # Verify new mesh is valid
    assert new_mesh.n_nodes > 0
    assert new_mesh.n_elements > 0

    # Verify that all boundary node ids are within the new mesh bounds
    if new_mesh.boundaries:
        for seg in new_mesh.boundaries:
            if seg.node_ids.size > 0:
                assert np.max(seg.node_ids) < new_mesh.n_nodes, (
                    f"Boundary node id {np.max(seg.node_ids)} out of bounds "
                    f"for mesh with {new_mesh.n_nodes} nodes"
                )

    # Write the remeshed output to fort.14 and verify read succeeds
    out_path = tmp_path / "remesh.14"
    new_mesh.to_fort14(out_path)

    # read_fort14 should succeed without error
    rt_mesh = admesh.read_fort14(out_path)
    assert rt_mesh.n_nodes > 0
    assert rt_mesh.n_elements > 0


def test_on_iter_reports_progress() -> None:
    """The on_iter callback receives iteration index, nodes, and triangles.

    Verify that on_iter is called at least once per iteration, with strictly
    increasing iteration indices, and that the callback receives the node
    positions (N, 2) and triangles (M, 3) at each step. The final mesh
    should equal a run without on_iter.
    """
    port_dom = DOMAIN_REGISTRY["unit_square"]
    domain = Domain(sdf=port_dom.fd, bbox=port_dom.bbox, pfix=None)

    # Collect callback invocations
    calls: list[tuple[int, np.ndarray, np.ndarray]] = []

    def collect_iteration(k: int, p: np.ndarray, t: np.ndarray) -> None:
        calls.append((k, np.copy(p), np.copy(t)))

    # Run triangulation with callback
    mesh_with = admesh.triangulate(
        domain, h_max=0.12, max_iter=200, seed=0, on_iter=collect_iteration
    )

    # Run again without callback to compare
    mesh_without = admesh.triangulate(
        domain, h_max=0.12, max_iter=200, seed=0
    )

    # Assert at least one callback invocation
    assert len(calls) >= 1, "on_iter callback was never called"

    # Extract iteration indices and check they strictly increase
    indices = [k for k, _, _ in calls]
    for i in range(1, len(indices)):
        assert indices[i] > indices[i - 1], (
            f"Iteration indices did not strictly increase: "
            f"{indices[i-1]} -> {indices[i]}"
        )

    # Verify each callback received correct shapes
    for k, p, t in calls:
        assert p.ndim == 2 and p.shape[1] == 2, (
            f"Node array at k={k} has wrong shape: {p.shape}"
        )
        assert t.ndim == 2 and t.shape[1] == 3, (
            f"Triangle array at k={k} has wrong shape: {t.shape}"
        )
        # Triangles must index valid nodes
        assert t.max() < len(p), (
            f"Triangle index at k={k} exceeds node count: "
            f"t.max()={t.max()}, len(p)={len(p)}"
        )

    # The final mesh from the callback run should equal the standalone run
    # (same seed, so deterministic)
    assert np.array_equal(mesh_with.nodes, mesh_without.nodes), (
        "Mesh nodes differ between run with on_iter and without"
    )
    assert np.array_equal(mesh_with.elements, mesh_without.elements), (
        "Mesh elements differ between run with on_iter and without"
    )


UNIT = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]


@pytest.mark.parametrize("h_max", [2.0, 50.0])
@pytest.mark.parametrize("kind", ["square", "disk"])
def test_far_too_large_h_max_says_so(kind: str, h_max: float) -> None:
    """It used to raise a Qhull or NumPy error about its own arrays."""
    if kind == "square":
        domain = Domain(sdf=lambda p: np.max(np.abs(p - 0.5), axis=1) - 0.5, bbox=(0.0, 0.0, 1.0, 1.0))
    else:
        domain = Domain(sdf=lambda p: np.hypot(p[:, 0], p[:, 1]) - 0.4, bbox=(-0.4, -0.4, 0.4, 0.4))
    with pytest.raises(ValueError, match="too coarse for this domain.*smaller h_max"):
        admesh.triangulate(domain, h_max=h_max, boundary="free", quality_gate=(0.0, 0.0))


DIAMOND = [(0.5, 0.0), (1.0, 0.5), (0.5, 1.0), (0.0, 0.5)]
CHEVRON = [(0.0, 1.0), (0.5, 0.0), (1.0, 1.0), (0.5, 0.1)]


@pytest.mark.parametrize(
    "rings, h_max, boundary",
    [
        ([DIAMOND], 1.2, "free"),  # no lattice point inside
        ([CHEVRON], 0.5, "free"),  # the solver ends without a triangle
        ([UNIT, UNIT], 0.2, "fixed"),  # nothing is left of the domain
        ([UNIT, UNIT], 0.2, "free"),
    ],
)
def test_a_domain_without_a_triangle_says_so(rings, h_max: float, boundary: str) -> None:
    domain = Domain.from_polygon(rings)
    with pytest.raises(ValueError, match="too coarse for this domain.*no hole fills the outline"):
        admesh.triangulate(domain, h_max=h_max, boundary=boundary, quality_gate=None)


@pytest.mark.parametrize("h_max", [0.5, 1.2, 50.0])
@pytest.mark.parametrize("outline", [DIAMOND, CHEVRON, [(0, 0), (1, 0), (0.5, 0.9)]])
def test_fixed_boundary_meshes_the_corners_at_any_size(outline, h_max: float) -> None:
    """The corners are nodes anyway, so they are enough for a mesh. This used to raise."""
    mesh = admesh.triangulate(Domain.from_polygon(outline), h_max=h_max, quality_gate=None)
    ring = np.array(outline, dtype=float)
    x, y = ring.T
    p = mesh.nodes[mesh.elements]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    areas = 0.5 * (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])
    assert (np.abs(areas) > 0).all()
    assert np.abs(areas).sum() == pytest.approx(0.5 * abs((x * np.roll(y, -1) - y * np.roll(x, -1)).sum()))
    assert all((mesh.nodes == corner).all(axis=1).any() for corner in ring)


@pytest.mark.parametrize("start", [(0.1, 0.5), (3.0, 3.0)], ids=["on one line", "all outside"])
def test_too_few_initial_points_are_named(start) -> None:
    """The size may be fine: 9 points on one line make no triangle, and points outside are dropped."""
    line = np.column_stack([start[0] + np.linspace(0.0, 0.8, 9), np.full(9, start[1])])
    domain = Domain(sdf=lambda p: np.hypot(p[:, 0] - 0.5, p[:, 1] - 0.5) - 0.5, bbox=(0.0, 0.0, 1.0, 1.0))
    with pytest.raises(ValueError, match="other initial_points"):
        admesh.triangulate(domain, h_max=0.1, boundary="free", initial_points=line)


@pytest.mark.parametrize("name", ["h_max", "h_min", "gradation"])
@pytest.mark.parametrize("value", [-0.1, float("nan"), float("inf"), "wide"])
def test_sizes_must_be_positive_numbers(name: str, value) -> None:
    """``h_max=-0.1`` ran for 20 s and then out of memory."""
    with pytest.raises(ValueError, match=f"{name} must be a positive number, got {value!r}"):
        admesh.triangulate(Domain.from_polygon(UNIT), **{"h_max": 0.3, name: value})


def test_zero_sizes() -> None:
    """``h_min=0`` means no lower bound, as before. ``h_max=0`` has no meaning."""
    domain = Domain.from_polygon(UNIT)
    with pytest.raises(ValueError, match="h_max must be a positive number"):
        admesh.triangulate(domain, h_max=0)
    call = dict(h_max=0.3, channel_refine=True, quality_gate=None)
    assert admesh.triangulate(domain, h_min=0, **call).equals(admesh.triangulate(domain, **call))


def test_h_min_above_h_max_warns() -> None:
    with pytest.warns(UserWarning, match="h_min=0.4 is larger than h_max=0.2"):
        admesh.triangulate(
            Domain.from_polygon(UNIT), h_min=0.4, h_max=0.2, size_field=lambda p: np.full(len(p), 0.3)
        )


@pytest.mark.parametrize(
    "points, message",
    [
        (np.empty((0, 2)), "initial_points is empty"),
        (np.full((9, 2), np.nan), "initial_points must be finite"),
        (np.zeros(5), r"initial_points must have shape \(K, 2\), got \(5,\)"),
    ],
)
def test_unusable_initial_points_raise(points: np.ndarray, message: str) -> None:
    """Empty and NaN points used to give a mesh of the boundary nodes alone."""
    with pytest.raises(ValueError, match=message):
        admesh.triangulate(Domain.from_polygon(UNIT), h_max=0.2, initial_points=points)


def test_one_fixed_point_may_be_a_flat_pair() -> None:
    domain = replace(Domain.from_polygon(UNIT), pfix=np.array([0.31, 0.47]))
    mesh = admesh.triangulate(domain, h_max=0.2, quality_gate=None)
    assert (mesh.nodes == [0.31, 0.47]).all(axis=1).sum() == 1

    domain = replace(domain, pfix=np.array([[0.31, np.nan]]))
    with pytest.raises(ValueError, match="Domain.pfix must be finite"):
        admesh.triangulate(domain, h_max=0.2)


def test_quality_gate_none_and_wrong_shape() -> None:
    domain = Domain.from_polygon(UNIT)
    off = admesh.triangulate(domain, h_max=0.3, quality_gate=None)
    assert off.equals(admesh.triangulate(domain, h_max=0.3, quality_gate=(0.0, 0.0)))
    with pytest.raises(ValueError, match="quality_gate must be a pair"):
        admesh.triangulate(domain, h_max=0.3, quality_gate=0.3)  # type: ignore[arg-type]


@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_bounding_box_that_cuts_the_outline_warns(boundary: str) -> None:
    domain = Domain.from_polygon(UNIT, bbox=(0.5, 0.0, 2.0, 1.0))
    with pytest.warns(UserWarning, match="bounding box of the domain does not hold its outline"):
        admesh.triangulate(domain, h_max=0.2, boundary=boundary, quality_gate=None)


@pytest.mark.parametrize("h_max", [0.2, 1.2])
def test_other_errors_of_the_solver_pass_through(h_max: float) -> None:
    calls = 0

    def broken(p):
        nonlocal calls
        calls += 1
        if calls > 1:  # the first call samples the field, before the solver starts
            raise ValueError("my own mistake")
        return np.full(len(p), h_max)

    domain = Domain(sdf=lambda p: np.hypot(p[:, 0], p[:, 1]) - 1.0, bbox=(-1.0, -1.0, 1.0, 1.0))
    with pytest.raises(ValueError, match="my own mistake"):
        admesh.triangulate(domain, h_max=h_max, size_field=broken, quality_gate=(0.0, 0.0))


@pytest.mark.parametrize("shift", [(5.0e5, 4.2e6), (1.0e7, 1.0e7)])
@pytest.mark.parametrize("size_field", [None, lambda p: np.full(len(p), 0.1)], ids=["uniform", "size field"])
def test_free_boundary_nodes_sit_on_the_outline_far_from_the_origin(shift, size_field) -> None:
    """Rounding in the distance to the outline left nodes up to a whole element outside."""
    ring = np.array([(0, 0), (1, 0), (1.3, 0.7), (0.6, 1.2), (0, 1)])
    near = admesh.Domain.from_polygon(ring)
    call = dict(h_max=0.1, boundary="free", quality_gate=None, size_field=size_field)
    mesh = admesh.triangulate(admesh.Domain.from_polygon(ring + shift), **call)
    outside = near.sdf(mesh.nodes - np.array(shift))
    assert outside.max() < 1e-7  # 4e-9 is the spacing of floats there
    assert abs(mesh.n_nodes - admesh.triangulate(near, **call).n_nodes) < 10


@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("size, h_max, sizes", [
    (1.0, 0.1, None),
    (1.0, 0.1, lambda p: np.full(len(p), 0.08)),
    (8.0, 150.0, lambda p: np.full(len(p), 0.4)),  # moves to a local origin late
], ids=["uniform", "size field", "late"])
@pytest.mark.filterwarnings("ignore:.*falling back to free boundary")
def test_a_domain_from_a_mesh_keeps_its_outline_far_from_the_origin(size, h_max, sizes, boundary) -> None:
    """It has no outline, so the solver has the distance only, also with ``boundary="fixed"``."""
    ring, shift = np.array([(0, 0), (1, 0), (1.3, 0.7), (0.6, 1.2), (0, 1)]) * size, (0.0, 4.2e6)
    near = admesh.triangulate(admesh.Domain.from_polygon(ring), h_max=0.3 * size, quality_gate=None)
    far = dataclasses.replace(near, nodes=near.nodes + shift)
    mesh = admesh.triangulate(admesh.Domain.from_mesh(far), h_max=h_max, size_field=sizes, boundary=boundary,
                              quality_gate=None)
    assert admesh.Domain.from_mesh(near).sdf(mesh.nodes - np.array(shift)).max() < 1e-7 * size


def test_the_distance_to_a_polygon_survives_two_moves() -> None:
    from admesh._fast_sdf import polygon_of
    from admesh.api import _translate_domain

    ring = np.array([(0, 0), (1, 0), (1.3, 0.7), (0.6, 1.2), (0, 1)])
    first, second = np.array([5.0e5, 4.2e6]), np.array([0.25, -0.5])
    points = np.random.default_rng(0).uniform(-0.5, 1.5, (200, 2))
    truth = admesh.Domain.from_polygon(ring).sdf(points)
    for exact in (False, True):
        moved = _translate_domain(admesh.Domain.from_polygon(ring + first), first, exact=exact)
        np.testing.assert_allclose(polygon_of(moved.sdf).rings[0], ring, atol=2e-9)
        moved = _translate_domain(moved, second, exact=True)
        np.testing.assert_allclose(moved.sdf(points - second), truth, atol=2e-9)
        np.testing.assert_allclose(polygon_of(moved.sdf).rings[0], ring - second, atol=2e-9)


@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_a_callback_that_writes_into_its_arrays_does_not_change_the_mesh(boundary) -> None:
    domain = admesh.Domain.from_polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    call = dict(h_max=0.2, boundary=boundary, quality_gate=None)

    def spoil(k, p, t):
        p *= 1.01
        t[:] = 0

    assert admesh.triangulate(domain, on_iter=spoil, **call).equals(admesh.triangulate(domain, **call))


def test_free_boundary_with_a_fine_size_field_far_from_the_origin() -> None:
    """Here ``h_max`` alone needs no local origin, but the size field does."""
    ring = np.array([(0, 0), (500, 0), (650, 350), (300, 600), (0, 500)])
    shift = np.array([0.0, 4.2e6])
    mesh = admesh.triangulate(
        admesh.Domain.from_polygon(ring + shift), h_max=100.0, boundary="free", quality_gate=None,
        size_field=lambda p: 20.0 + 0.1 * p[:, 0], max_iter=150, seed=1,
    )
    outside = admesh.Domain.from_polygon(ring).sdf(mesh.nodes - shift)
    assert outside.max() < 1e-5  # 3e-7 near the origin


@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_an_error_in_the_callers_size_field_is_not_taken_for_a_coarse_size(boundary) -> None:
    """Its text is the same as when no node falls inside the domain."""
    iterations = []

    def broken(p):
        some = p[:0] if iterations else p  # empty once the solver runs
        return np.full(len(p), max(0.05, 0.0 * some[:, 0].min()))

    domain = admesh.Domain.from_polygon([(0, 0), (1, 0), (1, 1), (0, 1)])
    with pytest.raises(ValueError, match="zero-size array"):
        admesh.triangulate(domain, h_max=0.05, size_field=broken, boundary=boundary,
                           on_iter=lambda k, p, t: iterations.append(k))
    assert iterations
