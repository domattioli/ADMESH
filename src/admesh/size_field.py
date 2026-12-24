"""Two-phase size-field composition (T041, T042).

Phase 1 — built-in stages — always combined with ``np.minimum.reduce``
(Constitution Principle I, non-negotiable: the faithful-port stack is
numerically identical to MATLAB's ``MeshSizeFunction``).

Phase 2 — user contributions — combined with the Phase-1 result via a
caller-chosen reduction (default: elementwise minimum).

User contributions whose output contains NaN, ``≤ 0``, or ``> hmax``
values are clamped to ``[hmin, hmax]`` and a :class:`UserWarning`
names the offending callable and the affected count.
"""

from __future__ import annotations

import warnings
from typing import Callable, Iterable

import numpy as np
from scipy.interpolate import RegularGridInterpolator

from admesh._accel.gradient_sweep import sweep_start
from admesh._stages.mesh_size import solve_iter

__all__ = ["SizeFieldFn", "compose_size_field", "limit_gradient"]

SizeFieldFn = Callable[[np.ndarray], np.ndarray]


def _evaluate(fn: SizeFieldFn, pts: np.ndarray) -> np.ndarray:
    """Call ``fn`` and coerce the result to a 1-D float64 array."""
    out = np.asarray(fn(pts), dtype=np.float64)
    if out.ndim != 1 or out.shape[0] != pts.shape[0]:
        raise ValueError(
            f"size-field {getattr(fn, '__qualname__', fn)!r} returned shape "
            f"{out.shape}; expected ({pts.shape[0]},)"
        )
    return out


def _sanitize_user_value(
    fn: SizeFieldFn,
    values: np.ndarray,
    *,
    hmin: float | None,
    hmax: float | None,
    warn: bool = True,
) -> tuple[np.ndarray, bool]:
    """Clamp NaN / non-positive / out-of-range values.

    Returns the values and whether any changed. ``None`` for ``hmin`` or
    ``hmax`` means "no clamp on that side". An invalid value then counts as "no
    opinion": it becomes infinity, which the default minimum ignores.
    """
    cleaned = values.copy()
    bad_nan = np.isnan(cleaned)
    bad_nonpositive = ~bad_nan & (cleaned <= 0.0)
    bad_too_large = (
        ~bad_nan & ~bad_nonpositive & (cleaned > hmax)
        if hmax is not None
        else np.zeros_like(cleaned, dtype=bool)
    )
    bad_too_small = (
        ~bad_nan & ~bad_nonpositive & (cleaned < hmin)
        if hmin is not None
        else np.zeros_like(cleaned, dtype=bool)
    )

    n_bad = int(
        bad_nan.sum() + bad_nonpositive.sum()
        + bad_too_large.sum() + bad_too_small.sum()
    )
    if n_bad == 0:
        return cleaned, False

    fill_hi = hmax if hmax is not None else np.inf
    fill_lo = hmin if hmin is not None else fill_hi
    cleaned[bad_nan] = fill_hi
    cleaned[bad_nonpositive] = fill_lo
    cleaned[bad_too_large] = fill_hi
    cleaned[bad_too_small] = fill_lo

    if warn:
        name = getattr(fn, "__qualname__", repr(fn))
        warnings.warn(
            f"size-field contribution {name!r} produced {n_bad} invalid value(s) "
            f"(NaN / non-positive / out of [hmin, hmax]); clamped to "
            f"[{hmin!r}, {hmax!r}]",
            UserWarning,
            stacklevel=3,
        )
    return cleaned, True


def compose_size_field(
    builtins: Iterable[SizeFieldFn],
    user_contribs: Iterable[SizeFieldFn] = (),
    combine: Callable[[list[np.ndarray]], np.ndarray] = np.minimum.reduce,
    *,
    hmin: float | None = None,
    hmax: float | None = None,
) -> SizeFieldFn:
    """Return a closure that evaluates the two-phase size field at points.

    Parameters
    ----------
    builtins
        Phase-1 built-in stages — wrapped faithful-port functions
        (curvature, medial axis, bathymetry, tide, etc.). Always
        combined with ``np.minimum.reduce`` regardless of ``combine``.
    user_contribs
        Phase-2 user-supplied contributions. Each is sanitized against
        ``hmin``/``hmax`` (NaN, non-positive, out-of-range values
        clamped with a :class:`UserWarning`, once per contribution).
    combine
        Phase-2 reduction: takes a list of ``(N,)`` arrays, returns
        ``(N,)``. Default ``np.minimum.reduce`` (refinement-only). The first
        array is the Phase-1 result; without ``builtins`` the list holds the
        user contributions alone.
    hmin, hmax
        Optional clamp bounds applied to user contributions before
        Phase 2 combination. ``None`` disables clamping on that side.

    Returns
    -------
    Callable[[np.ndarray], np.ndarray]
        A pure function ``(N, 2) -> (N,)`` suitable for passing to
        :func:`admesh.api.triangulate` as ``size_field=``.
    """
    builtins_t = tuple(builtins)
    user_t = tuple(user_contribs)
    warned = [False] * len(user_t)

    def _composed(pts: np.ndarray) -> np.ndarray:
        pts_arr = np.asarray(pts, dtype=np.float64)
        if pts_arr.ndim != 2 or pts_arr.shape[1] != 2:
            raise ValueError(
                f"size-field input must be (N, 2); got shape {pts_arr.shape}"
            )

        # Phase 1 — always min-stack.
        parts = []
        if builtins_t:
            parts.append(np.minimum.reduce([_evaluate(f, pts_arr) for f in builtins_t]))
        elif not user_t:
            return np.full(pts_arr.shape[0], np.inf, dtype=np.float64)
        if not user_t:
            return parts[0]

        # Phase 2 — sanitize each user contribution, then combine.
        for i, f in enumerate(user_t):
            values, changed = _sanitize_user_value(
                f, _evaluate(f, pts_arr), hmin=hmin, hmax=hmax, warn=not warned[i]
            )
            warned[i] |= changed
            parts.append(values)
        return np.asarray(combine(parts), dtype=np.float64)

    return _composed


def limit_gradient(
    fh: SizeFieldFn,
    bbox: tuple[float, float, float, float],
    *,
    g: float = 0.2,
    delta: float | None = None,
) -> SizeFieldFn:
    """Return ``fh`` with ``|grad h| <= g`` over the whole ``bbox``.

    API-layer helper, not a MATLAB port. It is for any size field, with no
    signed distance at hand. It runs the ported MATLAB solver
    (:func:`admesh._stages.mesh_size.solve_iter`) on a regular grid with
    ``D = 0``, so the solver updates every cell except the outermost ones.

    Parameters
    ----------
    fh
        Size field, ``(N, 2) -> (N,)``. Infinity means "no limit here"; the
        result is then set by the sizes around it.
    bbox
        ``(xmin, ymin, xmax, ymax)`` of the region to limit.
    g
        Target maximum gradient magnitude.
    delta
        Grid spacing. Default is half the minimum of ``fh`` over a coarse
        64 x 64 pre-sample, but never below ``(bbox diagonal) / 2000``.

    Returns
    -------
    Callable[[np.ndarray], np.ndarray]
        Bilinear interpolant of the limited grid, ``(N, 2) -> (N,)``.
        Points outside the padded grid are extrapolated. Bilinear lookup
        can exceed ``fh`` by up to about ``g * delta`` next to a jump.

    Raises
    ------
    ValueError
        If ``fh`` returns NaN, minus infinity, or no finite value at all. The
        solver would never finish.
    """
    x0, y0, x1, y1 = (float(v) for v in bbox)
    diag = float(np.hypot(x1 - x0, y1 - y0))
    if delta is None:
        gx, gy = np.meshgrid(
            np.linspace(x0, x1, 64), np.linspace(y0, y1, 64)
        )
        coarse = fh(np.c_[gx.ravel(), gy.ravel()])
        delta = max(float(np.min(coarse)) / 2.0, diag / 2000.0)
    delta = float(delta)

    xs = np.arange(x0 - 2 * delta, x1 + 2 * delta, delta)
    ys = np.arange(y0 - 2 * delta, y1 + 2 * delta, delta)
    X, Y = np.meshgrid(xs, ys)
    H = np.asarray(fh(np.c_[X.ravel(), Y.ravel()]), dtype=np.float64).reshape(X.shape)
    finite = np.isfinite(H)
    if not finite.all():
        if not finite.any() or not (finite | (H == np.inf)).all():
            raise ValueError("limit_gradient: the size field must not be NaN, -inf or infinite everywhere")
        # No limited size can be larger than this, so it acts as infinity.
        H = np.where(finite, H, H[finite].max() + g * (diag + 8 * delta))
    Hs = solve_iter(sweep_start(H, g, delta), np.zeros_like(H), H.max(), H.min(), g, delta)
    interp = RegularGridInterpolator(
        (ys, xs), Hs, bounds_error=False, fill_value=None
    )

    def _limited(pts: np.ndarray) -> np.ndarray:
        pts_arr = np.asarray(pts, dtype=np.float64)
        # Grid axes are (y, x); input points are (x, y).
        return np.asarray(interp(pts_arr[:, ::-1]), dtype=np.float64)

    return _limited
