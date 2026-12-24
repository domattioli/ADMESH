"""The accelerated distmesh loop (#216) must return the port's mesh bit for bit."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

import admesh
from admesh._stages import distmesh as port
from admesh._stages import routine
from admesh._stages.domains import ALL as MVP_DOMAINS
from admesh.loaders import _domain_from_polygon, load_domain_from_fort14

pytest.importorskip("numba")
from admesh._accel import distmesh2d as accel

REPO = Path(__file__).resolve().parent.parent
WNAT = REPO / "tests/fixtures/fort14/adcirc_examples/wnat_test.14"
ENPAC = REPO / "benchmarks/data/enpac_boundary.json"

SQUARE = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=float)
_a = np.linspace(0, 2 * np.pi, 140, endpoint=False)
_r = 1.0 + 0.25 * np.sin(5 * _a) + 0.05 * np.sin(17 * _a)
COAST = np.column_stack([_r * np.cos(_a), _r * np.sin(_a)])  # more than 128 edges
HOLE = 0.3 * np.column_stack([np.cos(_a[::-4]), np.sin(_a[::-4])])
# The outline visits (1, 1) twice, so two pinned nodes share one position.
PINCHED = np.array([[0, 0], [2, 0], [1, 1], [2, 2], [0, 2], [1, 1]], dtype=float)


def _sizes(p):
    return 0.08 + 0.1 * np.abs(p[:, 0])


CASES = {
    "square": (_domain_from_polygon([SQUARE]), {"h_max": 0.11}),
    "coast_with_hole": (_domain_from_polygon([COAST, HOLE]), {"h_max": 0.12}),
    "pinched": (_domain_from_polygon([PINCHED]), {"h_max": 0.17}),
    "utm": (_domain_from_polygon([100.0 * COAST + [4e5, 4.1e6]]), {"h_max": 13.0}),
    "size_field": (_domain_from_polygon([COAST]), {"h_max": 0.08, "size_field": _sizes}),
    "one_step": (_domain_from_polygon([COAST]), {"h_max": 0.15, "max_iter": 1}),
    **{name: (dom, {"h_max": 0.13}) for name, dom in MVP_DOMAINS.items()},
}


@pytest.fixture(params=["numpy", "cpp"])
def force_step(request, monkeypatch):
    if request.param == "cpp" and not port._HAS_CPP:
        pytest.skip("compiled step not built")
    monkeypatch.setattr(port, "_HAS_CPP", request.param == "cpp")


def _mesh(monkeypatch, solver, dom, **kw):
    with monkeypatch.context() as m:
        m.setattr(routine, "distmesh2d", solver)
        return admesh.triangulate(dom, quality_gate=(0, 0), **kw)


def _assert_same(a, b):
    assert np.array_equal(a[0], b[0])
    assert np.array_equal(a[1], b[1])


@pytest.mark.filterwarnings("ignore::UserWarning")
@pytest.mark.parametrize("boundary", ["fixed", "free"])
@pytest.mark.parametrize("case", CASES)
def test_same_mesh_as_port(case, boundary, force_step, monkeypatch):
    dom, kw = CASES[case]
    want = _mesh(monkeypatch, port.distmesh2d, dom, boundary=boundary, **kw)
    got = _mesh(monkeypatch, accel.distmesh2d, dom, boundary=boundary, **kw)
    assert len(want.elements) > 0
    _assert_same((want.nodes, want.elements), (got.nodes, got.elements))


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


def test_polygon_domain_skips_distance_evaluations():
    """The saving exists: without it the accelerated loop has no point."""
    dom = _domain_from_polygon([COAST])
    counts = []
    for fd in (dom.sdf, lambda p: dom.sdf(p)):
        n = [0]
        kernel = accel._undecided_nodes

        def spy(*a, n=n):
            rows = kernel(*a)
            n[0] += len(rows)
            return rows

        with pytest.MonkeyPatch.context() as m:
            m.setattr(accel, "_undecided_nodes", spy)
            p, _ = accel.distmesh2d(fd, None, 0.1, dom.bbox, COAST, niter=30)
        counts.append(n[0])
    assert 0 < counts[0] < 0.5 * 30 * len(p)
    assert counts[1] == 0  # a wrapped function is not recognised, so nothing is skipped


@pytest.mark.slow
@pytest.mark.filterwarnings("ignore::UserWarning")
@pytest.mark.parametrize("boundary", ["fixed", "free"])
def test_same_mesh_as_port_wnat(boundary, force_step, monkeypatch):
    dom = load_domain_from_fort14(str(WNAT))
    want = _mesh(monkeypatch, port.distmesh2d, dom, h_max=0.5, boundary=boundary)
    got = _mesh(monkeypatch, accel.distmesh2d, dom, h_max=0.5, boundary=boundary)
    _assert_same((want.nodes, want.elements), (got.nodes, got.elements))


@pytest.mark.slow
@pytest.mark.parametrize("pinned", [True, False])
def test_same_mesh_as_port_enpac(pinned, force_step):
    """Solver level: the 1-D boundary pass before it needs about 9 GB on this outline."""
    from admesh.loaders import load_domain_from_json

    dom = load_domain_from_json(str(ENPAC))
    pfix = np.vstack([dom.pts, *(dom.holes or ())]) if pinned else None
    args = (dom.sdf, lambda p: np.full(len(p), 1.0), 1.0, dom.bbox, pfix)
    _assert_same(port.distmesh2d(*args), accel.distmesh2d(*args))
