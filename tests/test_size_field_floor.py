"""``triangulate`` must honour sizes smaller than ``h_max``.

The solver seeds a lattice of one spacing and only thins it, so a spacing of
``h_max`` cannot give edges shorter than that. These tests compare the mean
edge length of each triangle with the size asked for at its centroid.
"""
from __future__ import annotations

import re
import warnings
from dataclasses import replace

import numpy as np
import pytest

import admesh
from admesh import api
from admesh.loaders import _domain_from_polygon

SQUARE = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
KW = {"seed": 0, "quality_gate": (0.0, 0.0)}


def _spot(p):
    """0.02 at the centre of the unit square, 0.1 away from it."""
    return np.clip(0.02 + 0.3 * np.hypot(p[:, 0] - 0.5, p[:, 1] - 0.5), 0.02, 0.1)


def _edge_lengths(m):
    p = m.nodes[m.elements]
    return np.linalg.norm(p - np.roll(p, -1, axis=1), axis=2), p.mean(axis=1)


def _boundary_and_interior_edges(m):
    """Lengths of the boundary edges and of the interior edges."""
    t = m.elements
    e = np.sort(np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]]), axis=1)
    e, count = np.unique(e, axis=0, return_counts=True)
    length = np.linalg.norm(m.nodes[e[:, 0]] - m.nodes[e[:, 1]], axis=1)
    return length[count == 1], length[count == 2]


@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("how", [
    {"size_field": _spot, "h_max": 0.1},
    {"user_contribs": (_spot,), "h_max": 0.1},
    {"size_field": _spot},
], ids=["size_field", "user_contribs", "no-h_max"])
def test_edges_follow_a_size_field_finer_than_h_max(how, boundary):
    m = admesh.triangulate(_domain_from_polygon([SQUARE]), boundary=boundary, **how, **KW)
    length, cen = _edge_lengths(m)
    ratio = length.mean(axis=1) / _spot(cen)
    assert 0.8 < np.median(ratio) < 1.2
    assert np.percentile(ratio, 95) < 1.4


def test_h_min_bounds_a_finer_size_field():
    m = admesh.triangulate(_domain_from_polygon([SQUARE]), h_max=0.1, h_min=0.04,
                           size_field=_spot, **KW)
    length, cen = _edge_lengths(m)
    ratio = length.mean(axis=1) / np.maximum(_spot(cen), 0.04)
    assert 0.8 < np.median(ratio) < 1.2


@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_h_min_alone_does_not_shrink_the_boundary_edges(boundary):
    """The default ``h_max`` is the target; ``h_min`` is only a lower bound."""
    domain = _domain_from_polygon([SQUARE])
    plain, _ = _boundary_and_interior_edges(admesh.triangulate(domain, boundary=boundary, **KW))
    m = admesh.triangulate(domain, h_min=0.02, boundary=boundary, **KW)
    on_ring, _ = _boundary_and_interior_edges(m)
    assert np.median(on_ring) == pytest.approx(np.median(plain), rel=0.05)


def test_medial_method_without_h_max_does_not_depend_on_the_unit():
    """A size cap of 1.0 coordinate unit used to apply to a domain in metres."""
    small = admesh.triangulate(_domain_from_polygon([SQUARE]), medial_method="grid", **KW)
    large = admesh.triangulate(_domain_from_polygon([100.0 * SQUARE]), medial_method="grid", **KW)
    assert abs(len(large.nodes) - len(small.nodes)) <= 0.05 * len(small.nodes)


@pytest.mark.parametrize("bad", [np.nan, np.inf, 0.0, -1.0])
def test_invalid_sizes_are_replaced_with_one_warning(bad):
    def size(p):
        return np.where(p[:, 0] > 0.8, bad, 0.1)

    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        m = admesh.triangulate(_domain_from_polygon([SQUARE]), h_max=0.1, size_field=size, **KW)
    text = [str(x.message) for x in w if "size field" in str(x.message)]
    assert len(text) == 1
    assert int(re.search(r"produced (\d+) invalid value", text[0])[1]) > 100
    plain = admesh.triangulate(_domain_from_polygon([SQUARE]), h_max=0.1, **KW)
    np.testing.assert_array_equal(m.elements, plain.elements)


def test_plain_and_coarse_calls_keep_the_lattice_spacing(monkeypatch):
    """Only a size below ``h_max`` may change the spacing given to the solver."""
    from admesh._stages import routine

    seen = []
    real = routine.triangulate

    def spy(*args, **kwargs):
        seen.append(kwargs["h0"])
        return real(*args, **kwargs)

    monkeypatch.setattr(routine, "triangulate", spy)
    domain = _domain_from_polygon([SQUARE])
    admesh.triangulate(domain, solver="classic", h_max=0.2, **KW)
    admesh.triangulate(domain, solver="classic", h_max=0.2, h_min=0.01, **KW)
    admesh.triangulate(domain, solver="classic", h_max=0.2, size_field=lambda p: np.full(len(p), 0.3), **KW)
    assert seen == [0.2, 0.2, 0.2]


@pytest.mark.parametrize("limit, value", [("_MAX_SEED_PAIRS", 30_000), ("_MAX_LATTICE_NODES", 600)])
def test_size_that_needs_too_much_memory_is_coarsened(monkeypatch, limit, value):
    """The warning names the size asked for and the size used, and the mesh has it."""
    monkeypatch.setattr(api, limit, value)
    with pytest.warns(UserWarning, match="needs too much memory") as w:
        m = admesh.triangulate(_domain_from_polygon([SQUARE]), h_max=0.1,
                               size_field=lambda p: np.full(len(p), 0.02), **KW)
    text = next(str(x.message) for x in w if "memory" in str(x.message))
    used = float(re.search(r"down to 0\.02,.*using ([0-9.]+) as", text)[1])
    assert 0.03 < used < 0.09
    assert np.median(_edge_lengths(m)[0]) == pytest.approx(used, rel=0.1)


def test_memory_guard_counts_the_nodes_kept_not_the_lattice():
    """A small fine spot is cheap, although its lattice covers the whole domain."""
    def spot(p):
        return np.clip(0.002 + 0.3 * np.hypot(p[:, 0] - 0.5, p[:, 1] - 0.5), 0.002, 0.1)

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        m = admesh.triangulate(_domain_from_polygon([SQUARE]), h_max=0.1, max_iter=30,
                               size_field=spot, **KW)
    assert _edge_lengths(m)[0].min() < 0.004


def test_fine_field_at_projected_coordinates():
    """``h_max`` alone needs no local origin here, the smallest size does."""
    origin = np.array([500_000.0, 9_500_000.0])
    seen = []

    def size(p):
        seen.append(np.array(p))
        d = p - origin - 500.0
        return np.clip(0.8 + 0.2 * np.hypot(d[:, 0], d[:, 1]), 0.8, 200.0)

    kw = {"h_max": 200.0, "max_iter": 200, **KW}
    corner = origin + [[250.0, 250.0]]
    domain = replace(_domain_from_polygon([1000.0 * SQUARE + origin]), pfix=corner)
    m = admesh.triangulate(domain, size_field=size, on_iter=lambda k, p, t: seen.append(p), **kw)
    assert (np.abs(np.vstack(seen) - origin - 500.0) < 1000.0).all()
    assert tuple(corner[0]) in {tuple(x) for x in m.nodes.tolist()}
    p = m.nodes[m.elements] - origin
    u, v = p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]
    assert (0.5 * (u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0])).sum() == pytest.approx(1e6, rel=1e-9)
    assert m.quality.min() > 0.5
