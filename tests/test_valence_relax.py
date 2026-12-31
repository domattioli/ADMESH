"""Valence balancing keeps the quality of a mesh, and can move nodes to allow more flips."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from scipy.spatial import Delaunay

import admesh
from admesh import Domain, Mesh
from admesh.api import BoundarySegment
from admesh.valence import BalanceConfig, balance_valence_triangles, compute_valence

RELAX = BalanceConfig(relax=True)
L_SHAPE = Domain.from_polygon([(0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3)])
BLOCK_O = Path(__file__).parent / "fixtures" / "meshes" / "Block_O.14"


def random_mesh(seed: int) -> Mesh:
    """Delaunay triangles of jittered lattice points, so that many valences are not 6."""
    rng = np.random.default_rng(seed)
    x, y = np.meshgrid(np.arange(12.0), np.arange(9.0))
    p = np.column_stack([x.ravel(), y.ravel()])
    inner = (p[:, 0] > 0) & (p[:, 0] < 11) & (p[:, 1] > 0) & (p[:, 1] < 8)
    p[inner] += rng.uniform(-0.42, 0.42, (int(inner.sum()), 2))
    t = Delaunay(p).simplices.astype(np.int64)
    u, v = p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    t[area < 0] = t[area < 0][:, ::-1]
    return Mesh(nodes=p, elements=t[np.abs(area) > 1e-9])


def generated_l() -> Mesh:
    return admesh.triangulate(L_SHAPE, h_max=0.12, quality_gate=None)


def areas(mesh: Mesh) -> np.ndarray:
    p = mesh.nodes[mesh.elements]
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    return 0.5 * (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])


def edges(mesh: Mesh) -> tuple[np.ndarray, np.ndarray]:
    t = mesh.elements
    return np.unique(np.sort(np.vstack([t[:, :2], t[:, 1:], t[:, [2, 0]]]), axis=1), axis=0, return_counts=True)


def rim(mesh: Mesh) -> np.ndarray:
    pairs, count = edges(mesh)
    return np.unique(pairs[count == 1])


def deficit(mesh: Mesh) -> int:
    off = np.abs(compute_valence(mesh.elements) - 6)
    off[rim(mesh)] = 0
    return int(off.sum())


@pytest.mark.parametrize("config", [BalanceConfig(), RELAX], ids=["flip", "flip and relax"])
@pytest.mark.parametrize("seed", range(12))
def test_a_random_mesh_stays_valid_and_gets_no_worse(seed: int, config: BalanceConfig) -> None:
    mesh = random_mesh(seed)
    result = balance_valence_triangles(mesh, config)
    after = result.mesh

    assert result.edges_flipped > 0
    assert admesh.mesh_quality(after.nodes, after.elements)[0] >= (1 - 1e-9) * admesh.mesh_quality(mesh.nodes, mesh.elements)[0]
    assert deficit(after) < deficit(mesh)
    assert (areas(after) > 0).all()
    assert areas(after).sum() == pytest.approx(areas(mesh).sum(), rel=1e-12)
    assert edges(after)[1].max() == 2
    np.testing.assert_array_equal(rim(after), rim(mesh))
    np.testing.assert_array_equal(after.nodes[rim(mesh)], mesh.nodes[rim(mesh)])
    np.testing.assert_allclose(after.quality, admesh.mesh_quality(after.nodes, after.elements)[2])

    # No edge flips back: another run finds nothing to do.
    assert result.converged
    again = balance_valence_triangles(after, config)
    assert (again.edges_flipped, again.nodes_moved) == (0, 0)
    np.testing.assert_array_equal(again.mesh.elements, after.elements)


def test_relaxing_allows_more_flips_at_the_same_smallest_quality() -> None:
    mesh = admesh.read_fort14(BLOCK_O)
    low, flip, relax = (
        balance_valence_triangles(mesh, c) for c in (BalanceConfig(quality_gate=0.05), BalanceConfig(), RELAX)
    )
    before = admesh.mesh_quality(mesh.nodes, mesh.elements)[0]
    assert low.mesh.quality.min() < 0.5 * before  # what the old default did
    assert flip.mesh.quality.min() >= before - 1e-9
    assert relax.mesh.quality.min() >= before - 1e-9
    assert flip.edges_flipped < 10 < 20 < relax.edges_flipped
    assert relax.mesh.quality.mean() >= flip.mesh.quality.mean()
    assert flip.nodes_moved == low.nodes_moved == 0
    assert relax.nodes_moved == (relax.mesh.nodes != mesh.nodes).any(axis=1).sum() > 50


def test_an_explicit_gate_is_used_as_it_is() -> None:
    mesh = generated_l()
    loose = balance_valence_triangles(mesh, BalanceConfig(quality_gate=0.05))
    strict = balance_valence_triangles(mesh, BalanceConfig(quality_gate=0.99))
    assert loose.edges_flipped > 10
    assert loose.mesh.quality.min() < mesh.quality.min()
    assert strict.edges_flipped == 0


@pytest.mark.parametrize("config", [BalanceConfig(quality_gate=0.05), replace(RELAX, quality_gate=0.05)])
def test_edges_of_an_interior_segment_stay(config: BalanceConfig) -> None:
    """Each edge that flips by itself stays, with its nodes, as soon as a barrier names it."""
    met = 0
    for seed in range(12):
        mesh = random_mesh(seed)
        was, now = (set(map(tuple, edges(m)[0].tolist())) for m in (mesh, balance_valence_triangles(mesh, config).mesh))
        for line in sorted(e for e in was - now if not np.isin(e, rim(mesh)).any())[:3]:
            segment = BoundarySegment(node_ids=np.array(line), bc_type=24, is_open=False)
            kept = balance_valence_triangles(replace(mesh, boundaries=(segment,)), config).mesh
            assert line in set(map(tuple, edges(kept)[0].tolist()))
            np.testing.assert_array_equal(kept.nodes[list(line)], mesh.nodes[list(line)])
            met += 1
    assert met > 20


def graded_mesh(seed: int) -> Mesh:
    """Triangles that get longer from left to right, up to 6 times as long as high."""
    rng = np.random.default_rng(seed)
    x, y = np.meshgrid(np.arange(12.0), np.arange(9.0))
    p = np.column_stack([x.ravel(), y.ravel()])
    inner = (p[:, 0] > 0) & (p[:, 0] < 11) & (p[:, 1] > 0) & (p[:, 1] < 8)
    p[inner] += rng.uniform(-0.35, 0.35, (int(inner.sum()), 2))
    t = Delaunay(p).simplices.astype(np.int64)
    p[:, 0] = np.sinh(0.4 * p[:, 0])
    u, v = p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]
    area = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    t[area < 0] = t[area < 0][:, ::-1]
    return Mesh(nodes=p, elements=t[np.abs(area) > 1e-9])


@pytest.mark.parametrize("config", [BalanceConfig(), RELAX], ids=["flip", "flip and relax"])
@pytest.mark.parametrize("make", [random_mesh, graded_mesh])
def test_poor_triangles_do_not_become_more_or_worse(make, config: BalanceConfig) -> None:
    """Neither the two triangles of a flip nor their neighbours, which ``relax`` changes too."""
    flips = 0
    for seed in range(20):
        mesh = make(seed)
        before = admesh.mesh_quality(mesh.nodes, mesh.elements)[2]
        result = balance_valence_triangles(mesh, config)
        after = result.mesh.quality
        assert after.min() >= before.min() * (1 - 1e-8)
        assert (after < 0.3 * (1 - 1e-8)).sum() <= (before < 0.3).sum()
        flips += result.edges_flipped
    assert flips > 100


@pytest.mark.parametrize("config", [BalanceConfig(), RELAX], ids=["flip", "flip and relax"])
def test_one_bad_triangle_does_not_allow_others(config: BalanceConfig) -> None:
    mesh = admesh.read_fort14(BLOCK_O)
    pairs, count = edges(mesh)
    a, b = pairs[count == 1][0]
    tri = next(t for t in mesh.elements.tolist() if a in t and b in t)
    third = mesh.nodes[next(n for n in tri if n not in (a, b))]
    middle = mesh.nodes[[a, b]].mean(axis=0)
    a, b = next((u, v) for u, v in ((a, b), (b, a)) if tri[(tri.index(u) + 1) % 3] == v)
    sliver = Mesh(nodes=np.vstack([mesh.nodes, middle + 1e-3 * (middle - third)]),
                  elements=np.vstack([mesh.elements, [b, a, mesh.n_nodes]]))
    before = admesh.mesh_quality(sliver.nodes, sliver.elements)[2]
    assert (before < 0.3).sum() == 1

    after = balance_valence_triangles(sliver, config).mesh.quality
    assert (after < 0.3).sum() == 1


def test_an_empty_mesh_comes_back() -> None:
    mesh = Mesh(nodes=np.zeros((3, 2)), elements=np.empty((0, 3), dtype=np.int64))
    result = balance_valence_triangles(mesh)
    assert result.mesh.equals(mesh)
    assert (result.converged, result.edges_flipped) == (True, 0)


def test_nodes_on_the_far_side_of_a_weir_stay() -> None:
    mesh = random_mesh(3)
    moved = np.flatnonzero((balance_valence_triangles(mesh, RELAX).mesh.nodes != mesh.nodes).any(axis=1))
    front, back = moved[:4], moved[4:8]
    weir = BoundarySegment(node_ids=front, bc_type=24, is_open=False, back_nodes=back,
                           heights=np.ones(4), coeffs=np.ones((4, 2)))
    after = balance_valence_triangles(replace(mesh, boundaries=(weir,)), RELAX).mesh
    np.testing.assert_array_equal(after.nodes[moved[:8]], mesh.nodes[moved[:8]])


def test_fixed_nodes_do_not_move() -> None:
    mesh = generated_l()
    moved = np.flatnonzero((balance_valence_triangles(mesh, RELAX).mesh.nodes != mesh.nodes).any(axis=1))
    fixed = moved[::3]
    after = balance_valence_triangles(mesh, replace(RELAX, fixed_nodes=fixed)).mesh
    np.testing.assert_array_equal(after.nodes[fixed], mesh.nodes[fixed])
    mask = np.zeros(mesh.n_nodes, dtype=bool)
    mask[fixed] = True
    assert balance_valence_triangles(mesh, replace(RELAX, fixed_nodes=mask)).mesh.equals(after)
    with pytest.raises(ValueError, match="one value per node"):
        balance_valence_triangles(mesh, replace(RELAX, fixed_nodes=mask[:-1]))
    assert (after.nodes != mesh.nodes).any()


def test_depths_follow_the_moved_nodes() -> None:
    """Linear interpolation gives a plane back exactly, and leaves the other nodes alone."""
    mesh = random_mesh(4)

    def plane(p):
        return 3.0 - 0.25 * p[:, 0] + 0.5 * p[:, 1]

    result = balance_valence_triangles(replace(mesh, bathymetry=plane(mesh.nodes)), RELAX)
    assert result.nodes_moved > 10
    np.testing.assert_allclose(result.mesh.bathymetry, plane(result.mesh.nodes), rtol=1e-12)

    rough = np.random.default_rng(0).uniform(-9.0, -1.0, mesh.n_nodes)
    after = balance_valence_triangles(replace(mesh, bathymetry=rough), RELAX).mesh
    still = (after.nodes == mesh.nodes).all(axis=1)
    np.testing.assert_array_equal(after.bathymetry[still], rough[still])
    assert rough.min() <= after.bathymetry.min() and after.bathymetry.max() <= rough.max()
    assert balance_valence_triangles(mesh, RELAX).mesh.bathymetry is None


@pytest.mark.parametrize("change", ["utm", "clockwise", "millimetres"])
def test_place_unit_and_winding_do_not_matter(change: str) -> None:
    mesh = random_mesh(7)
    shift, scale = np.zeros(2), 1.0
    elements = mesh.elements
    if change == "utm":
        shift = np.array([4.5e5, 4.1e6])
    elif change == "millimetres":
        scale = 1e-3
    else:
        elements = elements[:, ::-1]
    base = balance_valence_triangles(mesh, RELAX)
    other = balance_valence_triangles(Mesh(nodes=mesh.nodes * scale + shift, elements=elements), RELAX)
    assert other.edges_flipped == base.edges_flipped
    np.testing.assert_allclose((other.mesh.nodes - shift) / scale, base.mesh.nodes, atol=1e-6)
    assert len({frozenset(t) for t in other.mesh.elements.tolist()} ^ {frozenset(t) for t in base.mesh.elements.tolist()}) == 0
    assert (np.sign(areas(other.mesh)) == (-1 if change == "clockwise" else 1)).all()


def test_the_same_result_without_numba(monkeypatch) -> None:
    from admesh._accel import patch_relax

    mesh = random_mesh(2)
    compiled = balance_valence_triangles(mesh, RELAX).mesh
    if not hasattr(patch_relax.relax_patch, "py_func"):
        pytest.skip("Numba is not installed")
    monkeypatch.setattr(patch_relax, "relax_patch", patch_relax.relax_patch.py_func)
    monkeypatch.setattr(patch_relax, "_node_energy", patch_relax._node_energy.py_func)
    plain = balance_valence_triangles(mesh, RELAX).mesh
    np.testing.assert_array_equal(plain.elements, compiled.elements)
    np.testing.assert_allclose(plain.nodes, compiled.nodes, atol=1e-9)


@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_triangulate_can_balance_its_mesh(boundary: str) -> None:
    inner = [(0.41, 1.37), (1.93, 0.52)]
    domain = replace(L_SHAPE, pfix=np.array(inner))
    # The fast solver leaves less to balance.
    call = dict(h_max=0.12, boundary=boundary, quality_gate=None, solver="classic")
    plain = admesh.triangulate(domain, **call)
    mesh = admesh.triangulate(domain, balance_valence=True, **call)

    assert deficit(mesh) < 0.8 * deficit(plain)
    assert mesh.quality.min() >= plain.quality.min() - 1e-9
    assert areas(mesh).sum() == pytest.approx(areas(plain).sum(), rel=1e-12)
    assert (np.abs(areas(mesh)) > 0).all()
    assert (domain.sdf(mesh.nodes) < 1e-9).all()
    for point in inner:
        assert (mesh.nodes == point).all(axis=1).sum() == 1
    for a, b in zip(mesh.boundaries, plain.boundaries, strict=True):
        assert a.bc_type == b.bc_type
        np.testing.assert_array_equal(np.unique(a.node_ids), np.unique(b.node_ids))
    assert plain.equals(admesh.triangulate(domain, balance_valence=False, **call))


def test_far_from_the_origin_triangulate_keeps_its_fixed_points() -> None:
    shift = np.array([5.0e5, 4.2e6])
    domain = Domain.from_polygon(np.array([(0, 0), (3, 0), (3, 1), (1, 1), (1, 3), (0, 3)]) * 100 + shift,
                                 pfix=[shift + (41.0, 137.0)])
    mesh = admesh.triangulate(domain, h_max=12.0, balance_valence=True, quality_gate=None)
    assert (mesh.nodes == shift + (41.0, 137.0)).all(axis=1).sum() == 1


def test_many_fixed_points_stay_when_triangulate_balances() -> None:
    """The nodes that would move are the points to keep, so that losing them shows."""
    call = dict(h_max=0.12, quality_gate=None, solver="classic")
    plain, balanced = (admesh.triangulate(L_SHAPE, balance_valence=on, **call) for on in (False, True))
    moved = plain.nodes[(plain.nodes != balanced.nodes).any(axis=1)]
    assert len(moved) >= 25
    mesh = admesh.triangulate(replace(L_SHAPE, pfix=moved), balance_valence=True, **call)
    have = set(map(tuple, mesh.nodes.tolist()))
    assert all(tuple(p) in have for p in moved.tolist())
