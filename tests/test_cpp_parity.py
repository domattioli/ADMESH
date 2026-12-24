"""The compiled distmesh step gives the NumPy mesh, bit for bit (#247).

distmesh retriangulates on a movement threshold, so one differing bit in one
node can grow into a different mesh. Every comparison here is exact on purpose:
a tolerance would hide the defect.

Without the extension the comparisons skip. Set ``ADMESH_REQUIRE_CPP=1`` (the
variable ``setup.py`` reads) to make a missing extension a failure instead.
"""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest
from conftest import MVP_TRIANGULATE_CONFIG

import admesh
from admesh import _cpp
from admesh._stages import distmesh as dm
from admesh._stages.boundary import PTS
from admesh.loaders import _domain_from_polygon, load_domain_from_fort14

WNAT = Path(__file__).parent / "fixtures" / "fort14" / "adcirc_examples" / "wnat_test.14"

# The NumPy step as a function. test_reference_step_is_the_inline_numpy_code
# ties it to the inline code of the locked distmesh module.
numpy_step = _cpp._distmesh2d_step_numpy


@pytest.fixture
def cpp_step():
    """The compiled step itself, not whatever is bound over the distmesh hook."""
    try:
        from admesh._cpp._distmesh_cpp import distmesh2d_step
    except ImportError as exc:
        why = f"compiled distmesh extension is not built: {exc}"
        if os.environ.get("ADMESH_REQUIRE_CPP", "0").strip() in ("1", "true"):
            pytest.fail(f"ADMESH_REQUIRE_CPP is set but the {why}")
        pytest.skip(why)
    return distmesh2d_step


def _random_input(n_bars, seed=0, scale=1.0):
    rng = np.random.default_rng(seed)
    n = max(4, n_bars // 3)
    p = scale * rng.uniform(-90.0, 30.0, (n, 2))
    bars = rng.integers(0, n, (n_bars, 2))
    hbars = scale * rng.uniform(20.0, 120.0, n_bars)
    return p, bars, hbars


def _assert_same_bits(got, ref):
    assert got.dtype == ref.dtype and got.shape == ref.shape
    n = int((got != ref).sum())
    assert got.tobytes() == ref.tobytes(), (
        f"{n} of {ref.size} values differ, max {np.max(np.abs(got - ref)):.3g}"
    )


# ---------------------------------------------------------------------------
# one step
# ---------------------------------------------------------------------------
# NumPy sums in blocks of 8 and 128, so a running sum shows from there on.
@pytest.mark.parametrize("nfix", [0, 3])
@pytest.mark.parametrize("n_bars", [1, 8, 9, 128, 129, 1000, 20000])
def test_step_random_input(cpp_step, n_bars, nfix):
    for seed in range(5):
        p, bars, hbars = _random_input(n_bars, seed)
        args = (p, bars, hbars, 1.2, 0.2, nfix)
        _assert_same_bits(cpp_step(*args), numpy_step(*args))


# 1e-17: bars far below 1e-14, which still push in the NumPy step.
# 1e-157: L**2 is subnormal or underflows to zero.
@pytest.mark.parametrize("scale", [1e-17, 1e-157, 1e140])
def test_step_extreme_lengths(cpp_step, scale):
    p, bars, hbars = _random_input(500, scale=scale)
    ref = numpy_step(p, bars, hbars, 1.15, 0.3, 0)
    assert (ref != p).any()
    _assert_same_bits(cpp_step(p, bars, hbars, 1.15, 0.3, 0), ref)


def test_step_duplicate_points_and_mixed_lengths(cpp_step):
    p, bars, hbars = _random_input(3000)
    p[10:200] = p[10]                 # bars of length zero between distinct nodes
    p[200:300] = p[200] + 1e-15 * np.arange(100)[:, None]
    bars[:50, 1] = bars[:50, 0]       # bars from a node to itself
    bars[50:100] = [11, 12]
    hbars[::7] = 0.0
    hbars[::11] *= -1.0
    p[0] = -0.0                       # sign of zero survives or not, same as NumPy
    for nfix in (0, 1, 250, len(p), len(p) + 5):
        args = (p, bars, hbars, 1.2, 0.2, nfix)
        _assert_same_bits(cpp_step(*args), numpy_step(*args))


def test_step_without_bars_returns_a_new_array(cpp_step):
    p = np.random.default_rng(0).uniform(size=(5, 2))
    out = cpp_step(p, np.empty((0, 2), np.int64), np.empty(0), 1.2, 0.2, 0)
    _assert_same_bits(out, p)
    assert not np.shares_memory(out, p)


@pytest.mark.parametrize("case", ["nan_h", "inf_h", "zero_h", "nan_p"])
def test_step_non_finite_values_propagate_like_numpy(cpp_step, case):
    p, bars, hbars = _random_input(300)
    if case == "nan_h":
        hbars[5] = np.nan
    elif case == "inf_h":
        hbars[5] = np.inf
    elif case == "zero_h":
        hbars[:] = 0.0
    else:
        p[3, 1] = np.nan
    with np.errstate(all="ignore"):
        ref = numpy_step(p, bars, hbars, 1.2, 0.2, 2)
        got = cpp_step(p, bars, hbars, 1.2, 0.2, 2)
    assert np.isnan(ref).any()
    np.testing.assert_array_equal(got, ref)


@pytest.mark.parametrize("dtype", [np.float32, np.int64])
def test_step_size_field_of_another_dtype(cpp_step, dtype):
    p, bars, hbars = _random_input(1000)
    args = (p, bars, hbars.astype(dtype), 1.2, 0.2, 0)
    _assert_same_bits(cpp_step(*args), numpy_step(*args))


@pytest.mark.parametrize("bad", [-1, 5, 2**40, -(2**40)])
@pytest.mark.parametrize("col", [0, 1])
def test_step_rejects_out_of_range_index(cpp_step, bad, col):
    p = np.random.default_rng(0).uniform(size=(5, 2))
    bars = np.array([[0, 1], [2, 3]])
    bars[1, col] = bad
    with pytest.raises(IndexError):
        cpp_step(p, bars, np.ones(2), 1.2, 0.2, 0)


@pytest.mark.parametrize("p_shape, bars_shape, h_shape", [
    ((5, 2), (2, 2), (1,)), ((5, 2), (2, 2), (3,)), ((5, 2), (2, 2), (2, 1)),
    ((5, 2), (2, 1), (2,)), ((5, 1), (2, 2), (2,)),
])
def test_step_rejects_wrong_shape(cpp_step, p_shape, bars_shape, h_shape):
    with pytest.raises(ValueError):
        cpp_step(np.ones(p_shape), np.zeros(bars_shape, np.int64), np.ones(h_shape), 1.2, 0.2, 0)


def test_package_wrapper_does_not_depend_on_the_build(cpp_step, monkeypatch):
    p, bars, hbars = _random_input(1000)
    compiled = _cpp.distmesh2d_step(p, bars, hbars, nfix=4)
    monkeypatch.setattr(_cpp, "HAS_CPP_DISTMESH", False)
    _assert_same_bits(_cpp.distmesh2d_step(p, bars, hbars, nfix=4), compiled)


# ---------------------------------------------------------------------------
# whole meshes
# ---------------------------------------------------------------------------
def _mvp(name, **kw):
    def build():
        m = admesh.triangulate(admesh.domains.ALL[name], quality_gate=(0, 0),
                               **MVP_TRIANGULATE_CONFIG[name], **kw)
        return m.nodes, m.elements
    return build


def _square_with_hole():
    outer = np.array([[0, 0], [3, 0], [3, 2], [0, 2]], dtype=float)
    hole = np.array([[1, 0.7], [1.6, 0.7], [1.6, 1.3], [1, 1.3]])
    return [outer, hole]


def _fixed_ring_graded():
    m = admesh.triangulate(
        _domain_from_polygon(_square_with_hole()), h_max=0.15, quality_gate=(0, 0), max_iter=60,
        size_field=lambda q: 0.05 + 0.1 * np.hypot(q[:, 0] - 1.0, q[:, 1] - 0.7))
    return m.nodes, m.elements


def _float32_size_field():
    def fh(q):
        return (0.05 + 0.1 * np.hypot(q[:, 0], q[:, 1])).astype(np.float32)
    return dm.distmesh2d(lambda q: np.hypot(q[:, 0], q[:, 1]) - 1.0, fh, 0.06,
                         (-1.0, -1.0, 1.0, 1.0), pfix=[[1.0, 0.0]], niter=100)


def _pts_driver():
    """The second loop, ``distmesh2d_admesh``, with two fixed points."""
    outer, hole = _square_with_hole()
    pts = PTS.from_polygons(outer, [hole])
    out = dm.distmesh2d_admesh(pts, fh=None, h0=0.15, pfix=[[0.0, 0.0], [3.0, 0.0]], niter=160)
    return out.p, out.t


MESHES = {
    **{name: _mvp(name) for name in MVP_TRIANGULATE_CONFIG},
    "fixed_ring_graded": _fixed_ring_graded,
    "float32_size_field": _float32_size_field,
    "pts_driver": _pts_driver,
}


def _mesh_with(monkeypatch, step, build):
    """Build a mesh with ``step`` in the hook, or on the inline code if None."""
    with monkeypatch.context() as mp:
        mp.setattr(dm, "_HAS_CPP", step is not None)
        if step is not None:
            mp.setattr(dm, "_cpp_distmesh_step", step, raising=False)
        return build()


def _assert_same_mesh(got, ref):
    assert len(ref[1]) > 0
    np.testing.assert_array_equal(got[1], ref[1])
    _assert_same_bits(got[0], ref[0])


@pytest.mark.parametrize("name", MESHES)
def test_mesh_is_the_numpy_mesh(cpp_step, monkeypatch, name):
    ref = _mesh_with(monkeypatch, None, MESHES[name])
    _assert_same_mesh(_mesh_with(monkeypatch, cpp_step, MESHES[name]), ref)


@pytest.mark.parametrize("name", ["unit_square", "fixed_ring_graded", "pts_driver"])
def test_reference_step_is_the_inline_numpy_code(monkeypatch, name):
    """Needs no extension: ties ``numpy_step`` to the locked inline branches."""
    ref = _mesh_with(monkeypatch, None, MESHES[name])
    _assert_same_mesh(_mesh_with(monkeypatch, numpy_step, MESHES[name]), ref)


@pytest.mark.slow
def test_wnat_mesh_is_the_numpy_mesh(cpp_step, monkeypatch):
    def build():
        m = admesh.triangulate(load_domain_from_fort14(str(WNAT)), h_max=0.5,
                               quality_gate=(0, 0))
        return m.nodes, m.elements
    ref = _mesh_with(monkeypatch, None, build)
    _assert_same_mesh(_mesh_with(monkeypatch, cpp_step, build), ref)
