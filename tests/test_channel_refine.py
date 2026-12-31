"""Tests for triangulate(channel_refine=...) in boundary='fixed' mode."""
from __future__ import annotations

import numpy as np
import pytest

import admesh
from admesh.loaders import _domain_from_polygon


def _dumbbell():
    # Two 1x1 squares joined by a 0.05-wide, 1-long channel.
    return np.array([
        [0, 0], [1, 0], [1, 0.475], [2, 0.475], [2, 0], [3, 0], [3, 1],
        [2, 1], [2, 0.525], [1, 0.525], [1, 1], [0, 1],
    ], dtype=float)


def _dom():
    return _domain_from_polygon([_dumbbell()])


def _interior_in_channel(m, dom):
    x, y = m.nodes[:, 0], m.nodes[:, 1]
    inch = (x > 1.05) & (x < 1.95) & (np.abs(y - 0.5) < 0.025)
    return inch & (np.asarray(dom.sdf(m.nodes)) < -1e-9)


def test_opt_in_refines_channel():
    dom = _dom()
    m_on = admesh.triangulate(dom, h_max=0.25, seed=0, boundary="fixed", solver="classic",
                              quality_gate=(0, 0), channel_refine=True)
    m_off = admesh.triangulate(dom, h_max=0.25, seed=0, boundary="fixed", solver="classic",
                               quality_gate=(0, 0), channel_refine=False)
    assert _interior_in_channel(m_on, dom).any()
    assert (m_on.quality < 0.3).sum() < (m_off.quality < 0.3).sum()


def test_convex_polygon_not_overrefined():
    """A convex polygon has no channel; refinement must not inflate the mesh (#240)."""
    poly = np.array([[0, 0], [2, 0], [2.6, 1.2], [1, 2.2], [-0.4, 1.4]], dtype=float)
    dom = _domain_from_polygon([poly])
    on = admesh.triangulate(dom, h_max=0.2, seed=0, boundary="fixed",
                            quality_gate=(0, 0), channel_refine=True)
    off = admesh.triangulate(dom, h_max=0.2, seed=0, boundary="fixed",
                             quality_gate=(0, 0), channel_refine=False)
    assert abs(len(on.nodes) - len(off.nodes)) <= 0.15 * len(off.nodes)


def test_user_size_field_disables():
    dom = _dom()
    uni = lambda p: np.full(len(np.atleast_2d(p)), 0.25)
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        a = admesh.triangulate(dom, h_max=0.25, size_field=uni, seed=0,
                               boundary="fixed", quality_gate=(0, 0))
    with pytest.warns(UserWarning, match="channel_refine ignored"):
        b = admesh.triangulate(dom, h_max=0.25, size_field=uni, seed=0,
                               boundary="fixed", quality_gate=(0, 0),
                               channel_refine=True)
    assert len(a.nodes) == len(b.nodes)


def test_cost_guard_falls_back(monkeypatch):
    dom = _dom()
    import dataclasses
    big = dataclasses.replace(dom, bbox=(0.0, 0.0, 1e4, 1e4))
    import admesh._stages.mesh_size as ms

    def boom(*a, **k):
        raise AssertionError("build_h must not run")

    monkeypatch.setattr(ms, "build_h", boom)
    monkeypatch.setattr(admesh.api, "_routine_triangulate", None, raising=False)
    import admesh._stages.routine as routine
    monkeypatch.setattr(routine, "triangulate",
                        lambda *a, **k: (np.zeros((3, 2)), np.array([[0, 1, 2]])),
                        raising=True)
    with pytest.warns(UserWarning, match="too large for automatic channel"):
        try:
            admesh.triangulate(big, h_max=0.25, boundary="fixed", solver="classic",
                               quality_gate=(0, 0), channel_refine=True)
        except Exception as e:  # downstream steps may reject the stub mesh
            assert not isinstance(e, AssertionError)


def test_default_is_uniform():
    dom = _dom()
    a = admesh.triangulate(dom, h_max=0.25, seed=0, boundary="fixed", quality_gate=(0, 0))
    b = admesh.triangulate(dom, h_max=0.25, seed=0, boundary="fixed",
                           quality_gate=(0, 0), channel_refine=False)
    assert len(a.nodes) == len(b.nodes)


def test_opt_in_runs_positive_area():
    m = admesh.triangulate(_dom(), h_max=0.25, seed=0, boundary="fixed",
                           quality_gate=(0, 0), channel_refine=True)
    q = m.nodes[m.elements]
    area = 0.5 * ((q[:, 1, 0] - q[:, 0, 0]) * (q[:, 2, 1] - q[:, 0, 1])
                  - (q[:, 2, 0] - q[:, 0, 0]) * (q[:, 1, 1] - q[:, 0, 1]))
    assert (np.abs(area) > 1e-12).all()


@pytest.mark.parametrize("kind", ["polygon", "sdf"])
def test_free_boundary_without_a_channel_is_not_refined(kind):
    """A disk has no channel, so its size field is ``h_max`` everywhere."""
    if kind == "polygon":
        a = np.linspace(0.0, 2.0 * np.pi, 65)[:-1]
        dom = _domain_from_polygon([np.column_stack([np.cos(a), np.sin(a)])])
    else:
        dom = admesh.Domain(sdf=lambda p: np.hypot(p[:, 0], p[:, 1]) - 1.0,
                            bbox=(-1.0, -1.0, 1.0, 1.0))
    on, off = (
        admesh.triangulate(dom, h_max=0.2, seed=0, boundary="free",
                           quality_gate=(0, 0), channel_refine=refine)
        for refine in (True, False)
    )
    assert len(on.nodes) == len(off.nodes)
    assert len(on.nodes) < 120  # 88 on Linux; 3699 in release 1.2.0


def test_free_boundary_follows_the_channel_field():
    """The channel is resolved, and the squares beside it stay coarse."""
    dom = _dom()
    m = admesh.triangulate(dom, h_max=0.25, seed=0, boundary="free",
                           quality_gate=(0, 0), channel_refine=True)
    p = m.nodes[m.elements]
    size = np.linalg.norm(p - np.roll(p, 1, axis=1), axis=2).mean(axis=1)
    x, y = p.mean(axis=1).T
    assert np.median(size[(x > 1.1) & (x < 1.9)]) < 0.06
    assert np.median(size[(np.abs(x - 0.5) < 0.2) & (np.abs(y - 0.5) < 0.2)]) > 0.1


def _solver_input(monkeypatch, dom, **options):
    """Start spacing and size field that ``triangulate`` hands to the solver."""
    seen = {}

    def stop(port_domain, h0, fh, opts):
        seen.update(h0=h0, fh=fh)
        raise RuntimeError("stop before the solver")

    monkeypatch.setattr(admesh.api, "_solve", stop)
    # Without this the field is cut off at the spacing under test.
    monkeypatch.setattr(admesh.api, "_at_least", lambda fh, floor: fh)
    with pytest.raises(RuntimeError, match="stop before"):
        admesh.triangulate(dom, seed=0, quality_gate=(0, 0), channel_refine=True, **options)
    return seen["h0"], seen["fh"]


def _smallest(fh, dom):
    x0, y0, x1, y1 = dom.bbox
    x, y = np.meshgrid(np.linspace(x0, x1, 1201), np.linspace(y0, y1, 1201))
    p = np.column_stack([x.ravel(), y.ravel()])
    return float(np.min(fh(p[np.asarray(dom.sdf(p)) < 0.0])))


@pytest.mark.parametrize("boundary", ["free", "fixed"])
def test_lattice_starts_at_the_smallest_size_of_the_field(boundary, monkeypatch):
    """Coarser would lose the channel, finer would refine the whole domain."""
    dom = _dom()
    h0, fh = _solver_input(monkeypatch, dom, h_max=0.25, boundary=boundary, solver="classic")
    smallest = _smallest(fh, dom)
    assert smallest < 0.25 / 4
    assert 0.95 * smallest <= h0 <= 1.05 * smallest


def test_lattice_of_a_channel_wider_than_the_finest_size(monkeypatch):
    """The smallest size of this ring is far above ``h_max / 8``, the old spacing."""
    ring = admesh.Domain(
        sdf=lambda p: np.abs(np.hypot(p[:, 0], p[:, 1]) - 1.0) - 0.15,
        bbox=(-1.15, -1.15, 1.15, 1.15),
    )
    h0, fh = _solver_input(monkeypatch, ring, h_max=0.2, boundary="free")
    smallest = _smallest(fh, ring)
    assert 2 * 0.2 / 8 < smallest < 0.6 * 0.2
    assert 0.9 * smallest <= h0 <= 1.1 * smallest


def test_free_boundary_keeps_the_memory_limit(monkeypatch):
    monkeypatch.setattr(admesh.api, "_MAX_LATTICE_NODES", 2000)
    with pytest.warns(UserWarning, match="needs too much memory"):
        h0, _ = _solver_input(monkeypatch, _dom(), h_max=0.25, boundary="free")
    # 2000 lattice points on the 3 x 1 bounding box.
    assert h0 == pytest.approx((3.0 / 2000) ** 0.5, rel=0.1)
