"""Tests for the API-layer gradient limiter ``admesh.size_field.limit_gradient``."""

from __future__ import annotations

import numpy as np
import pytest

from admesh.size_field import limit_gradient

BBOX = (0.0, 0.0, 2.0, 1.0)


def _step(p: np.ndarray) -> np.ndarray:
    p = np.atleast_2d(p)
    return np.where(p[:, 0] < 1.0, 0.03, 0.25)


def _central_grad_max(fn, pts: np.ndarray, eps: float = 0.005) -> float:
    gx = (fn(pts + [eps, 0.0]) - fn(pts - [eps, 0.0])) / (2 * eps)
    gy = (fn(pts + [0.0, eps]) - fn(pts - [0.0, eps])) / (2 * eps)
    return float(np.max(np.hypot(gx, gy)))


def test_step_field_gradient_is_limited():
    rng = np.random.default_rng(0)
    # Keep interior points away from the bbox edge so the finite-difference
    # stencil stays inside the limited region.
    pts = np.c_[rng.uniform(0.05, 1.95, 2000), rng.uniform(0.05, 0.95, 2000)]
    h_lim = limit_gradient(_step, BBOX, g=0.2, delta=0.01)
    assert _central_grad_max(h_lim, pts) <= 0.2 * 1.5


def test_output_never_exceeds_input():
    rng = np.random.default_rng(1)
    pts = np.c_[rng.uniform(0.0, 2.0, 2000), rng.uniform(0.0, 1.0, 2000)]
    h_lim = limit_gradient(_step, BBOX, g=0.2, delta=0.01)
    assert np.all(h_lim(pts) <= _step(pts) + 2 * 0.2 * 0.01)  # bilinear overshoot <= ~g*delta


def test_uniform_field_unchanged():
    def uniform(p: np.ndarray) -> np.ndarray:
        return np.full(np.atleast_2d(p).shape[0], 0.1)

    rng = np.random.default_rng(2)
    pts = np.c_[rng.uniform(0.0, 2.0, 500), rng.uniform(0.0, 1.0, 500)]
    h_lim = limit_gradient(uniform, BBOX, g=0.2, delta=0.01)
    np.testing.assert_allclose(h_lim(pts), 0.1, atol=1e-9)


def test_infinite_size_means_no_limit():
    """The solver would run forever on an infinite value."""

    def spot(p):
        return np.where(np.hypot(p[:, 0] - 0.5, p[:, 1] - 0.5) < 0.1, 0.05, np.inf)

    limited = limit_gradient(spot, (0.0, 0.0, 1.0, 1.0), g=0.2, delta=0.02)
    distance = np.linspace(0.12, 0.45, 12)
    values = limited(np.column_stack([0.5 + distance, np.full(12, 0.5)]))
    np.testing.assert_allclose(values, 0.05 + 0.2 * (distance - 0.1), atol=0.2 * 0.02 * 2)


@pytest.mark.parametrize("bad", [np.nan, -np.inf])
def test_nan_size_is_refused(bad):
    with pytest.raises(ValueError, match="must not be NaN"):
        limit_gradient(lambda p: np.where(p[:, 0] < 0.5, bad, 0.1), (0.0, 0.0, 1.0, 1.0), delta=0.05)


def test_field_without_a_finite_size_is_refused():
    with pytest.raises(ValueError, match="infinite everywhere"):
        limit_gradient(lambda p: np.full(len(p), np.inf), (0.0, 0.0, 1.0, 1.0), delta=0.05)


@pytest.mark.parametrize("unit", [1.0, 1e4])
def test_the_sweep_changes_the_time_but_not_the_field(monkeypatch, unit):
    """The solver ends at the same sizes from the swept start and from the sizes themselves."""
    from admesh import size_field

    def spots(p):
        near = np.minimum(np.hypot(*(p / unit - [0.4, 0.3]).T), np.hypot(*(p / unit - [1.5, 0.8]).T))
        return unit * np.where(near < 0.05, 0.01, 0.4)

    box = tuple(unit * v for v in BBOX)
    swept = limit_gradient(spots, box, g=0.2, delta=0.01 * unit)
    monkeypatch.setattr(size_field, "sweep_start", lambda h, g, delta: h)
    cold = limit_gradient(spots, box, g=0.2, delta=0.01 * unit)
    p = np.random.default_rng(0).uniform(box[:2], box[2:], (5000, 2))
    np.testing.assert_allclose(swept(p), cold(p), rtol=1e-4)


def test_a_small_spot_in_a_large_box_leaves_little_to_the_solver():
    """It took 90 s: one pass per grid cell between the spot and the edge of the box."""
    pytest.importorskip("numba")
    from admesh._accel.gradient_sweep import sweep_start

    x, y = np.meshgrid(*2 * [np.linspace(0.0, 10.0, 401)])
    h = np.where(np.hypot(x - 5.0, y - 5.0) < 0.05, 0.01, 1.0)
    start = sweep_start(h, 0.2, 0.025)
    away = np.hypot(x - 5.0, y - 5.0)
    want = np.minimum(1.0, 0.01 + 0.2 * away)
    inner = (slice(1, -1),) * 2
    assert np.abs(start - want)[inner].max() < 0.02
    assert (start <= h).all()
