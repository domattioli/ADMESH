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
    """A line of nodes through the mesh, such as a barrier, must stay a line of edges."""
    flipped_without = 0
    for seed in range(12):
        mesh = random_mesh(seed)
        pairs, count = edges(mesh)
        inner = pairs[(count == 2) & ~np.isin(pairs, rim(mesh)).any(axis=1)]
        line = [int(inner[0, 0])]  # a walk along inner edges
        while len(line) < 8:
            near = inner[(inner == line[-1]).any(axis=1)].ravel()
            line.append(next(int(n) for n in near if n not in line))
        wanted = {tuple(sorted(e)) for e in zip(line, line[1:])}

        plain = balance_valence_triangles(mesh, config).mesh
        flipped_without += not wanted <= set(map(tuple, edges(plain)[0].tolist()))
        segment = BoundarySegment(node_ids=np.array(line), bc_type=24, is_open=False)
        kept = balance_valence_triangles(replace(mesh, boundaries=(segment,)), config).mesh
        assert wanted <= set(map(tuple, edges(kept)[0].tolist()))
        np.testing.assert_array_equal(kept.nodes[line], mesh.nodes[line])
    assert flipped_without > 3  # the walk does meet edges that would flip


def test_fixed_nodes_do_not_move() -> None:
    mesh = generated_l()
    moved = np.flatnonzero((balance_valence_triangles(mesh, RELAX).mesh.nodes != mesh.nodes).any(axis=1))
    fixed = moved[::3]
    after = balance_valence_triangles(mesh, replace(RELAX, fixed_nodes=fixed)).mesh
    np.testing.assert_array_equal(after.nodes[fixed], mesh.nodes[fixed])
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
    call = dict(h_max=0.12, boundary=boundary, quality_gate=None)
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
