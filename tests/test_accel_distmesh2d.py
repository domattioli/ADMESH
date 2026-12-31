"""The accelerated distmesh loop (#216) must return the port's mesh bit for bit.

From 2,000 points on this holds with ``ADMESH_DELAUNAY=scipy`` only; the own
triangulation has its tests in ``test_accel_delaunay.py``.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from test_structural_fuzz import _random_rings

import admesh
from admesh import _fast_sdf
from admesh._accel import distmesh2d as accel
from admesh._stages import distmesh as port
from admesh._stages import routine
from admesh._stages.domains import ALL as MVP_DOMAINS
from admesh.loaders import _domain_from_polygon, load_domain_from_fort14

REPO = Path(__file__).resolve().parent.parent
WNAT = REPO / "tests/fixtures/fort14/adcirc_examples/wnat_test.14"
ENPAC = REPO / "benchmarks/data/enpac_boundary.json"

SQUARE = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
_a = np.linspace(0, 2 * np.pi, 140, endpoint=False)
_r = 1.0 + 0.25 * np.sin(5 * _a) + 0.05 * np.sin(17 * _a)
COAST = np.column_stack([_r * np.cos(_a), _r * np.sin(_a)])  # more than 128 edges
HOLE = 0.3 * np.column_stack([np.cos(_a[::-4]), np.sin(_a[::-4])])
UTM = np.array([4e5, 4.1e6])
# The outline visits (1, 1) twice, so two pinned nodes share one position.
PINCHED = np.array([[0, 0], [2, 0], [1, 1], [2, 2], [0, 2], [1, 1]], dtype=float)


def _sizes(p):
    return 0.08 + 0.1 * np.abs(p[:, 0])


def _spot(p):
    """0.02 at one place inside COAST, up to 0.2 away from it."""
    return np.clip(0.02 + 0.3 * np.hypot(p[:, 0] - 0.3, p[:, 1] - 0.2), 0.02, 0.2)


def _spot_utm(p):
    """``_spot`` in metres, for 100 * COAST at UTM coordinates."""
    return 100.0 * _spot((p - UTM) / 100.0)


def _spot_with_nan(p):
    return np.where(p[:, 0] < -0.5, np.nan, _spot(p))


# Sizes below ``h_max``: the solver runs with an ``h0`` smaller than ``h_max``.
FINER = {
    "spot": (_domain_from_polygon([COAST, HOLE]), {"h_max": 0.2, "size_field": _spot}),
    "spot_h_min": (
        _domain_from_polygon([COAST, HOLE]), {"h_max": 0.2, "h_min": 0.05, "size_field": _spot}
    ),
    "spot_nan": (_domain_from_polygon([COAST]), {"h_max": 0.2, "size_field": _spot_with_nan}),
    # ``h_max`` alone needs no local origin at these coordinates, the smallest size does.
    "spot_utm": (
        _domain_from_polygon([100.0 * COAST + UTM]), {"h_max": 200.0, "size_field": _spot_utm}
    ),
}
CASES = {
    **FINER,
    "square": (_domain_from_polygon([SQUARE]), {"h_max": 0.11}),
    "coast_with_hole": (_domain_from_polygon([COAST, HOLE]), {"h_max": 0.12}),
    "pinched": (_domain_from_polygon([PINCHED]), {"h_max": 0.17}),
    "utm": (_domain_from_polygon([100.0 * COAST + UTM]), {"h_max": 13.0}),
    "size_field": (_domain_from_polygon([COAST]), {"h_max": 0.08, "size_field": _sizes}),
    "one_step": (_domain_from_polygon([COAST]), {"h_max": 0.15, "max_iter": 1}),
    **{name: (dom, {"h_max": 0.13}) for name, dom in MVP_DOMAINS.items()},
}


@pytest.fixture(params=["numpy", "cpp"])
def force_step(request, monkeypatch):
    if request.param == "cpp" and not port._HAS_CPP:
        pytest.skip("compiled step not built")
    monkeypatch.setattr(port, "_HAS_CPP", request.param == "cpp")


def _both(monkeypatch, dom, **kw):
    """The mesh of ``triangulate`` with the port, then with the accelerated loop."""
    runs = []
    loop = accel.distmesh2d
    monkeypatch.setattr(accel, "distmesh2d", lambda *a, **k: (runs.append(1), loop(*a, **k))[1])
    out = []
    for switch in ("0", "1"):
        monkeypatch.setenv("ADMESH_ACCEL", switch)
        out.append(admesh.triangulate(dom, solver="classic", quality_gate=(0, 0), **kw))
        assert len(runs) == int(switch)
    return out


def _assert_same(a, b):
    a, b = ((m.nodes, m.elements) if hasattr(m, "nodes") else m for m in (a, b))
    assert np.array_equal(a[0], b[0])
    assert np.array_equal(a[1], b[1])
    assert a[1].dtype == b[1].dtype


@pytest.mark.filterwarnings("ignore::UserWarning")
@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("case", CASES)
def test_same_mesh_as_port(case, boundary, force_step, monkeypatch):
    dom, kw = CASES[case]
    want, got = _both(monkeypatch, dom, boundary=boundary, **kw)
    assert len(want.elements) > 0
    _assert_same(want, got)


@pytest.mark.filterwarnings("ignore::UserWarning")
@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_same_mesh_as_port_on_random_domains(boundary, monkeypatch):
    """Holes close to the coast are where skipping a distance is easiest to get wrong."""
    for seed in range(20):
        rings, h = _random_rings(seed)
        want, got = _both(
            monkeypatch, _domain_from_polygon(rings), h_max=h, max_iter=40, boundary=boundary
        )
        _assert_same(want, got)


def test_same_frames_and_warm_start_as_port():
    """``on_iter`` sees the same nodes and triangles, and ``initial_points`` works."""
    dom = _domain_from_polygon([COAST, HOLE])
    start = np.random.default_rng(1).uniform(-1.3, 1.3, (300, 2))
    frames = {}
    for solver in (port.distmesh2d, accel.distmesh2d):
        log = frames[solver] = []
        solver(dom.sdf, None, 0.15, dom.bbox, COAST[::3], initial_points=start, niter=60,
               on_iter=lambda k, p, t, log=log: log.append((p.copy(), t.copy())))
    want, got = frames.values()
    assert len(want) == len(got) > 1
    for a, b in zip(want, got):
        _assert_same(a, b)


def test_user_distance_function_gets_the_ports_calls():
    """Distances are only skipped for polygon domains, never for a user function."""
    dom = _domain_from_polygon([COAST])
    calls = {}
    for solver in (port.distmesh2d, accel.distmesh2d):
        log = calls[solver] = []

        def fd(p, log=log):
            log.append(np.array(p))
            return 3.0 * dom.sdf(p)  # not a distance: grows three times too fast

        solver(fd, None, 0.2, dom.bbox, COAST[::5], niter=20)
    want, got = calls.values()
    assert len(want) == len(got)
    assert all(np.array_equal(a, b) for a, b in zip(want, got))


@pytest.mark.parametrize("case", ["coast_with_hole", "utm", *FINER])
def test_polygon_domain_skips_distance_evaluations(case, monkeypatch):
    """Without this saving the loop has no point. UTM coordinates are moved to a
    local origin first, which must not hide the polygon distance."""
    dom, kw = CASES[case]
    if not _fast_sdf._HAVE_NUMBA:
        pytest.skip("counts the points that reach the Numba kernels")
    points = []
    for name in ("_sdf_numba", "_grid_sdf_numba"):
        kernel = getattr(_fast_sdf, name)
        monkeypatch.setattr(
            _fast_sdf, name,
            lambda px, *a, kernel=kernel: (points.append(len(px)), kernel(px, *a))[1],
        )
    counts = []
    for switch in ("0", "1"):
        monkeypatch.setenv("ADMESH_ACCEL", switch)
        points.clear()
        admesh.triangulate(dom, solver="classic", quality_gate=(0, 0), **kw)
        counts.append(sum(points))
    assert 0 < counts[1] < 0.5 * counts[0]


def test_classic_runs_the_loop_and_a_replaced_port_wins(monkeypatch):
    monkeypatch.delenv("ADMESH_ACCEL", raising=False)
    dom = CASES["square"][0]
    loop, runs = accel.distmesh2d, []
    monkeypatch.setattr(accel, "distmesh2d", lambda *a, **k: (runs.append(1), loop(*a, **k))[1])
    admesh.triangulate(dom, h_max=0.3, solver="classic", quality_gate=(0, 0))
    assert runs == [1]
    stub = (np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]), np.array([[0, 1, 2]]))
    for name in ("distmesh2d", "triangulate"):
        with monkeypatch.context() as m:
            m.setattr(routine, name, lambda *a, **k: stub)
            mesh = admesh.triangulate(dom, h_max=0.3, boundary="free", quality_gate=(0, 0))
        assert len(mesh.elements) == 1
    assert runs == [1]


@pytest.mark.slow
@pytest.mark.filterwarnings("ignore::UserWarning")
@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_same_mesh_as_port_wnat(boundary, force_step, monkeypatch):
    monkeypatch.setenv("ADMESH_DELAUNAY", "scipy")
    dom = load_domain_from_fort14(str(WNAT))
    _assert_same(*_both(monkeypatch, dom, h_max=0.5, boundary=boundary))


@pytest.mark.slow
@pytest.mark.parametrize("pinned", [True, False])
def test_same_mesh_as_port_enpac(pinned, force_step, monkeypatch):
    """Solver level: the 1-D boundary pass before it needs about 9 GB on this outline."""
    from admesh.loaders import load_domain_from_json

    dom = load_domain_from_json(str(ENPAC))
    pfix = np.vstack([dom.pts, *(dom.holes or ())]) if pinned else None
    args = (dom.sdf, lambda p: np.full(len(p), 1.0), 1.0, dom.bbox, pfix)
    monkeypatch.setenv("ADMESH_DELAUNAY", "scipy")
    kw = {"niter": 60}  # enough for several retriangulations
    _assert_same(port.distmesh2d(*args, **kw), accel.distmesh2d(*args, **kw))


@pytest.mark.parametrize("case", ["no_numba", "unwritable_cache"])
def test_same_mesh_and_no_note(case, tmp_path):
    """The loop needs no Numba, so neither a missing one nor a cache directory that
    cannot be created changes the mesh, hangs, or warns."""
    (tmp_path / "file").touch()
    env = {**os.environ, "NUMBA_CACHE_DIR": str(tmp_path / "file" / "cache")}
    code = (
        "import sys, os, warnings; warnings.simplefilter('error')\n"
        + ("sys.modules['numba'] = None\n" if case == "no_numba" else "")
        + "import numpy as np, admesh\n"
        "from admesh.loaders import _domain_from_polygon\n"
        "a = np.linspace(0, 2 * np.pi, 40, endpoint=False)\n"
        "dom = _domain_from_polygon([np.c_[np.cos(a), np.sin(a)]])\n"
        "out = []\n"
        "for switch in '01':\n"
        "    os.environ['ADMESH_ACCEL'] = switch\n"
        "    out.append(admesh.triangulate(dom, h_max=0.15, solver='classic', quality_gate=(0, 0)))\n"
        "assert np.array_equal(out[0].nodes, out[1].nodes)\n"
        "assert np.array_equal(out[0].elements, out[1].elements)\n"
        "assert 'admesh._accel.distmesh2d' in sys.modules\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True, timeout=120, env=env)
