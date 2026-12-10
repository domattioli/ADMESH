"""Fixed-boundary guarantees: every boundary edge lies on a ring, every boundary
node has boundary degree 2, every triangle has positive area (#223)."""
from __future__ import annotations

import warnings
from pathlib import Path

import numpy as np
import pytest
import shapely

import admesh
from admesh.loaders import _domain_from_polygon

WNAT = Path(__file__).resolve().parents[1] / "web" / "examples" / "wnat.json"


def _areas(m):
    p = m.nodes[m.elements]
    return 0.5 * ((p[:, 1, 0] - p[:, 0, 0]) * (p[:, 2, 1] - p[:, 0, 1])
                  - (p[:, 2, 0] - p[:, 0, 0]) * (p[:, 1, 1] - p[:, 0, 1]))


def _boundary_edges(m):
    t = m.elements
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    u, c = np.unique(e, axis=0, return_counts=True)
    return u, c


def _check(m, rings):
    """Assert the fixed-boundary guarantees of contracts/triangulate-fixed-boundary.md."""
    assert (_areas(m) > 0).all()
    u, c = _boundary_edges(m)
    assert (c <= 2).all()
    b = u[c == 1]
    deg = np.bincount(b.ravel(), minlength=len(m.nodes))
    assert not ((deg != 0) & (deg != 2)).any(), "boundary node with degree != 2"
    ring_lines = shapely.union_all([shapely.LineString(np.vstack([r, r[:1]])) for r in rings])
    mid = m.nodes[b].mean(axis=1)
    assert (shapely.distance(ring_lines, shapely.points(mid)) < 1e-6).all(), \
        "boundary edge off the input rings"
    length = np.linalg.norm(m.nodes[b[:, 0]] - m.nodes[b[:, 1]], axis=1).sum()
    perimeter = sum(np.linalg.norm(np.roll(r, -1, axis=0) - r, axis=1).sum() for r in rings)
    assert abs(length - perimeter) < 1e-6 * perimeter, "boundary does not cover every ring segment"


def _slot(w):
    return np.array([[0, 0], [4, 0], [4, 4], [2 + w / 2, 4], [2 + w / 2, 2],
                     [2 - w / 2, 2], [2 - w / 2, 4], [0, 4]], dtype=float)


def _bridge_rings(gap):
    t = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    outer = np.c_[2.0 * np.cos(t), 2.0 * np.sin(t)]
    t = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    hole = np.c_[(2.0 - gap - 1.0) + 1.0 * np.cos(t), 1.0 * np.sin(t)]
    return [outer, hole]


@pytest.mark.parametrize("h", [0.3, 0.5, 0.8])
def test_narrow_inlet_has_no_pinch(h):
    ring = _slot(0.1)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = admesh.triangulate(_domain_from_polygon([ring]), h_max=h, seed=0,
                               boundary="fixed", quality_gate=(0, 0))
    _check(m, [ring])


@pytest.mark.parametrize("h", [0.3, 0.8])
def test_narrow_land_bridge_has_no_pinch(h):
    rings = _bridge_rings(0.15)
    assert shapely.Polygon(rings[0], rings[1:]).is_valid
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = admesh.triangulate(_domain_from_polygon(rings), h_max=h, seed=0,
                               boundary="fixed", quality_gate=(0, 0))
    _check(m, rings)


@pytest.mark.xfail(strict=True, reason=(
    "spec 032 wants ValueError for a crossing ring, but the mesh-derived outline "
    "of wnat_test.14 crosses itself and tests/test_loaders_fixed.py meshes it; "
    "the crossing is a warning until the maintainer decides"))
def test_self_intersecting_ring_raises():
    bow = np.array([[0, 0], [2, 2], [2, 0], [0, 2]], dtype=float)  # bow tie
    with pytest.raises(ValueError, match="[Ss]elf-intersection"):
        admesh.triangulate(_domain_from_polygon([bow]), h_max=0.3, seed=0,
                           boundary="fixed", quality_gate=(0, 0))


def test_self_intersecting_ring_warns():
    bow = np.array([[0, 0], [2, 2], [2, 0], [0, 2]], dtype=float)
    with pytest.warns(UserWarning, match="self-intersection at"):
        try:
            admesh.triangulate(_domain_from_polygon([bow]), h_max=0.3, seed=0,
                               boundary="fixed", quality_gate=(0, 0))
        except ValueError:
            pass  # a degenerate mesh may fail a later check; the warning comes first


def test_cdt_recovers_missing_constraint():
    """Constraints missing from a Delaunay triangulation are recovered by flips."""
    from scipy.spatial import Delaunay

    from admesh._cdt import constrained_triangles, inside_triangles

    # Two rows of nodes; the constraint runs from the bottom-left to the
    # top-right node and crosses many Delaunay edges.
    x = np.arange(6, dtype=float)
    p = np.vstack([np.c_[x, 0.02 * np.sin(3 * x)], np.c_[x + 0.1, 1.0 + 0.02 * np.cos(2 * x)]])
    tris = Delaunay(p).simplices
    seg = np.array([[0, 11]])
    edges = {tuple(sorted(e)) for t in tris for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
    assert (0, 11) not in edges
    out = constrained_triangles(p, tris, seg)
    edges = {tuple(sorted(e)) for t in out for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0]))}
    assert (0, 11) in edges
    def area(t):
        d1, d2 = p[t[:, 1]] - p[t[:, 0]], p[t[:, 2]] - p[t[:, 0]]
        return 0.5 * np.abs(d1[:, 0] * d2[:, 1] - d1[:, 1] * d2[:, 0])

    assert abs(area(out).sum() - area(tris).sum()) < 1e-12
    # The constraint splits the strip; each side is one region.
    left = inside_triangles(p, out, seg, lambda c: np.where(c[:, 1] > 0.5 + 0.2 * (c[:, 0] - 2.5) / 2.5, -1.0, 1.0))
    assert 0 < len(left) < len(out)


@pytest.mark.slow
@pytest.mark.parametrize("h_max", [0.4, 0.5, 0.6, 1.0])
def test_wnat_example_is_watertight(h_max):
    import json

    d = admesh.load_domain_from_json(str(WNAT))
    rings = [np.asarray(r, dtype=float) for r in json.load(open(WNAT))["rings"]]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        m = admesh.triangulate(d, h_min=0.3, h_max=h_max, quality_gate=(0, 0))
    _check(m, rings)
