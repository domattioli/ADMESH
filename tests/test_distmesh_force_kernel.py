"""Numba force kernel (#216): parity with the NumPy step, binding, no-compiler path."""

from __future__ import annotations

import builtins
import importlib
import sys

import numpy as np
import pytest
from scipy.spatial import Delaunay

import admesh
from admesh._stages import distmesh as dm
from admesh.api import use_force_kernel

pytest.importorskip("numba")
from admesh._accel import distmesh_force  # noqa: E402


def _numpy_step(p, bars, hbars, Fscale, deltat, nfix):
    """The inline NumPy force step of ``admesh._stages.distmesh`` (the reference)."""
    barvec = p[bars[:, 0]] - p[bars[:, 1]]
    L = np.sqrt((barvec ** 2).sum(axis=1))
    L0 = hbars * Fscale * np.sqrt((L ** 2).sum() / (hbars ** 2).sum())
    F = np.maximum(L0 - L, 0.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        Fvec = np.where(L[:, None] > 0, (F / L)[:, None] * barvec, 0.0)
    Ftot = np.zeros_like(p)
    np.add.at(Ftot, bars[:, 0], Fvec)
    np.add.at(Ftot, bars[:, 1], -Fvec)
    if nfix > 0:
        Ftot[:nfix] = 0.0
    return p + deltat * Ftot


def _fixed_input(seed=3, n=400):
    rng = np.random.default_rng(seed)
    p = rng.uniform(0, 1, (n, 2))
    t = Delaunay(p).simplices
    t = np.sort(t, axis=1)
    bars = np.unique(np.vstack([t[:, [0, 1]], t[:, [0, 2]], t[:, [1, 2]]]), axis=0)
    hbars = 0.05 + 0.1 * rng.uniform(0, 1, len(bars))
    return p, bars.astype(np.int64), hbars


@pytest.mark.parametrize("nfix", [0, 12])
def test_kernel_matches_numpy_step(nfix):
    p, bars, hbars = _fixed_input()
    ref = _numpy_step(p, bars, hbars, 1.15, 0.3, nfix)
    got = distmesh_force.distmesh2d_step(p, bars, hbars, 1.15, 0.3, nfix)
    np.testing.assert_allclose(got, ref, rtol=0, atol=1e-10)
    assert np.array_equal(got[:nfix], p[:nfix])


def test_empty_bars_returns_copy():
    p = np.random.default_rng(0).uniform(size=(5, 2))
    out = distmesh_force.distmesh2d_step(p, np.empty((0, 2), np.int64), np.empty(0), 1.15, 0.3, 0)
    assert np.array_equal(out, p) and out is not p


def test_use_force_kernel_binds_and_restores():
    flag, step = dm._HAS_CPP, getattr(dm, "_cpp_distmesh_step", None)
    with use_force_kernel("numba"):
        assert dm._HAS_CPP is True
        assert dm._cpp_distmesh_step is distmesh_force.distmesh2d_step
    assert dm._HAS_CPP == flag
    assert getattr(dm, "_cpp_distmesh_step", None) is step
    with pytest.raises(ZeroDivisionError):
        with use_force_kernel("numpy"):
            assert dm._HAS_CPP is False
            1 / 0
    assert dm._HAS_CPP == flag
    with pytest.raises(ValueError):
        with use_force_kernel("fortran"):
            pass


def test_numba_route_end_to_end_parity_on_small_domain():
    sq = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
    from admesh.loaders import _domain_from_polygon
    dom = _domain_from_polygon([sq])
    with use_force_kernel("numpy"):
        ref = admesh.triangulate(dom, h_max=0.2, quality_gate=(0, 0))
    with use_force_kernel("numba"):
        got = admesh.triangulate(dom, h_max=0.2, quality_gate=(0, 0))
    assert ref.nodes.shape == got.nodes.shape
    np.testing.assert_allclose(got.nodes, ref.nodes, rtol=0, atol=1e-10)


def test_no_numba_path_still_works(monkeypatch):
    """With Numba not importable the kernel is unavailable and the numpy path runs."""
    monkeypatch.delitem(sys.modules, "admesh._accel.distmesh_force", raising=False)
    real_import = builtins.__import__

    def fake(name, *a, **k):
        if name == "numba" or name.startswith("numba."):
            raise ImportError("numba disabled for this test")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    with pytest.raises(RuntimeError, match="not available"):
        with use_force_kernel("numba"):
            pass
    monkeypatch.setattr(builtins, "__import__", real_import)
    sq = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
    from admesh.loaders import _domain_from_polygon
    with use_force_kernel("numpy"):
        m = admesh.triangulate(_domain_from_polygon([sq]), h_max=0.3, quality_gate=(0, 0))
    assert len(m.elements) > 0
